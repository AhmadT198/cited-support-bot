"""The web service.   uv run uvicorn bot.app:app --port 8010"""

import hmac
import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from cited_engine import ModelNotAllowed
from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, BeforeValidator, Field
from starlette.exceptions import HTTPException as AnyHTTPException

from bot import demo, drive, library, saved, web_page
from bot.chat import MAX_QUESTION, Bot
from bot.db import Conflict, Database, NotFound, open_pool
from bot.guard import (
    CheckDown,
    Guard,
    LimitReached,
    Refused,
    budgeted,
    check_settings,
    network,
)
from bot.parsing import MAX_BYTES, BadFile, read
from bot.refresh import refresh, until
from bot.telegram import Api, Busy, Telegram
from bot.vectors import Embedder, SearchDown, make_embedder

log = logging.getLogger("bot")
NEW_WORK_S = 50  # the upkeep starts nothing slow after this: its caller waits 90 seconds


def make_bot(guard: Guard, embedder: Embedder) -> Bot:
    return Bot(guard.db, embedder, demo.PROMPT, budgeted(demo.MODELS, guard.db, guard.limits),
               min_score=demo.MIN_SCORE, prepared=demo.SUGGESTIONS,
               saved=saved.Store(saved.load(), guard.db))


def make_telegram(b: Bot, guard: Guard) -> Telegram | None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_SUPPORT_CHAT_ID", "").strip()
    return Telegram(b, Api(token), int(chat) if chat else None, guard) if token else None


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "bot"):  # the tests bring their own
        check_settings()
        db = Database(open_pool(os.environ["DATABASE_URL"]))
        embedder = make_embedder()
        if not os.environ.get("VERCEL"):  # there, scripts/live_db.py does this before a deployment
            db.migrate()
            library.seed(db, embedder)
        app.state.guard = Guard(
            db, turnstile_secret=os.environ.get("TURNSTILE_SECRET_KEY", "").strip())
        embedder.allow = app.state.guard.new_text
        app.state.bot = make_bot(app.state.guard, embedder)
        app.state.telegram = make_telegram(app.state.bot, app.state.guard)
        app.state.drive = drive.connect()
    yield
    app.state.bot.db.pool.close()


app = FastAPI(title="Cited Answers", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)


def bot(request: Request) -> Bot:
    return request.app.state.bot


def guard(request: Request) -> Guard:
    return request.app.state.guard


def visitor(request: Request) -> str:
    """Who is asking. Only the website can say so, by proving itself with the shared secret.
    Without that, anyone calling the service directly could make up a new address each time."""
    secret = os.environ.get("SITE_SECRET", "").strip()
    if not secret:  # a local copy; check_settings() doesn't allow this on Vercel
        return "local"
    if not same(request.headers.get("X-Site-Secret", ""), secret):
        raise HTTPException(403, "Please use the website.")
    return network(request.headers.get("X-Visitor", "unknown"))


Visitor = Annotated[str, Depends(visitor)]


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def telegram(request: Request) -> Telegram | None:
    return getattr(request.app.state, "telegram", None)


def problem(status: int, message: str):
    async def handler(_: Request, e: Exception):
        if status >= 500:
            log.error("%s: %s", type(e).__name__, e)
        return JSONResponse({"error": message or str(e)}, status)
    return handler


app.add_exception_handler(NotFound, problem(404, ""))
app.add_exception_handler(Conflict, problem(409, ""))
app.add_exception_handler(BadFile, problem(422, ""))
app.add_exception_handler(Refused, problem(403, ""))
app.add_exception_handler(CheckDown, problem(503, "The robot check isn't responding. Please try "
                                                  "again in a minute."))
app.add_exception_handler(SearchDown, problem(503, "The document wasn't added, because the search "
                                                   "service isn't responding. Please try again "
                                                   "later."))


@app.exception_handler(LimitReached)
async def limit_reached(_: Request, e: LimitReached):
    return JSONResponse({"error": str(e)}, 429, {"Retry-After": str(e.seconds)})


# 501, not 503: trying again can't help, so the website offers no retry
app.add_exception_handler(ModelNotAllowed, problem(501, (
    "This copy of the bot runs without its search model, so it only knows the prepared questions "
    "and files.")))
for down in (PoolTimeout, psycopg.OperationalError):
    app.add_exception_handler(down, problem(503, "The bot's database isn't responding. Please try "
                                                 "again in a minute."))


# The website shows what is in "error", so every refusal needs one
@app.exception_handler(AnyHTTPException)
async def refused(_: Request, e: AnyHTTPException):
    return JSONResponse({"error": str(e.detail)}, e.status_code, e.headers)


@app.exception_handler(RequestValidationError)
async def not_valid(_: Request, e: RequestValidationError):
    return JSONResponse({"error": "That can't be sent. It may be empty or too long."}, 422)


def storable(text: object) -> object:
    """Half characters and NUL can't be stored, and nobody types them on purpose."""
    if not isinstance(text, str):
        return text
    return text.encode("utf-8", "ignore").decode().replace("\x00", "")


Text = Annotated[str, BeforeValidator(storable)]


class Question(BaseModel):
    text: Text = Field(min_length=1, max_length=MAX_QUESTION, pattern=r"\S")
    # A random id the browser keeps, so starting over doesn't give new custom questions. Clearing
    # it does, up to the network's limit.
    visitor: UUID | None = None


class Opening(BaseModel):
    robot_check: str | None = Field(default=None, max_length=4096)


class Contact(BaseModel):
    contact: Text | None = Field(default=None, max_length=200)


# Plain `def` on purpose: each request runs in a worker thread, so a slow one blocks no other.


@app.get("/health")
def health(request: Request):
    bot(request).db.one("SELECT 1")
    return {"ok": True}


@app.post("/sandboxes", status_code=201)
def new_sandbox(request: Request, who: Visitor, body: Opening | None = None):
    """A visitor's private copy of the shop, for one hour. Its id is the key to it."""
    db = bot(request).db
    db.delete_expired()
    guard(request).new_sandbox(who, body.robot_check if body else None)
    ws = db.new_sandbox()
    return {"id": ws["id"], "expires_at": ws["expires_at"], "shop": demo.SHOP,
            "suggestions": demo.SUGGESTIONS, "documents": db.documents(ws["id"]),
            "conversation_id": db.new_conversation(ws["id"], "web")}


def sandbox(request: Request, workspace_id: UUID) -> str:
    """The shop's own workspace is never open to the web: its questions are real customers'."""
    ws = bot(request).db.workspace(str(workspace_id))
    if ws["kind"] != "sandbox":
        raise NotFound("This demo space has ended.")
    return ws["id"]


@app.post("/sandboxes/{workspace_id}/conversations", status_code=201)
def new_conversation(request: Request, who: Visitor, workspace_id: UUID):
    guard(request).question(who)
    return {"id": bot(request).db.new_conversation(sandbox(request, workspace_id), "web")}


@app.get("/sandboxes/{workspace_id}/documents")
def documents(request: Request, _: Visitor, workspace_id: UUID):
    return bot(request).db.documents(sandbox(request, workspace_id))


@app.get("/sandboxes/{workspace_id}/documents/{document_id}/versions/{version}")
def document(request: Request, _: Visitor, workspace_id: UUID, document_id: UUID, version: int):
    return bot(request).db.document(sandbox(request, workspace_id), str(document_id), version)


@app.post("/sandboxes/{workspace_id}/documents", status_code=201)
def upload(request: Request, who: Visitor, workspace_id: UUID, file: UploadFile | None = None,
           url: Annotated[str | None, Form(max_length=2000)] = None,
           replaces: Annotated[UUID | None, Form()] = None):
    ws, b = sandbox(request, workspace_id), bot(request)
    if (file is None) == (not url):
        raise HTTPException(422, "Send a file or a web address.")
    guard(request).upload(who)
    if file:
        source = file.filename or "document"
        parsed = read(file.file.read(MAX_BYTES + 1), source)
    else:
        html, source = web_page.fetch(url.strip())
        parsed = read(html, "page.html")
    return library.add(b.db, b.embedder, ws, parsed, source, str(replaces) if replaces else None)


@app.get("/sandboxes/{workspace_id}/gaps")
def gaps(request: Request, _: Visitor, workspace_id: UUID):
    return bot(request).db.gaps(sandbox(request, workspace_id))


def web_conversation(request: Request, conversation_id: UUID) -> str:
    conv = bot(request).db.conversation(str(conversation_id))
    if conv["channel"] != "web":
        raise NotFound("This conversation has ended.")
    return conv["id"]


@app.post("/conversations/{conversation_id}/messages")
def ask(request: Request, who: Visitor, conversation_id: UUID, q: Question):
    conv = web_conversation(request, conversation_id)
    guard(request).question(who)
    allowance = guard(request).allowance(f"browser:{q.visitor}" if q.visitor else who, who)
    return bot(request).reply(conv, q.text, allowance)


@app.post("/conversations/{conversation_id}/handoff", status_code=201)
def hand_off(request: Request, who: Visitor, conversation_id: UUID, body: Contact):
    """Returns exactly what the support agent receives, so the demo can show it."""
    conv, db = web_conversation(request, conversation_id), bot(request).db
    guard(request).request_person(who)
    contact = (body.contact or "").strip() or None
    h, tg = db.hand_off(conv, contact), telegram(request)
    delivered = tg.deliver(h["id"]) if tg else False
    return {"id": h["id"], "contact": h["contact"], "delivered": delivered,
            "transcript": db.transcript(conv)}


@app.post("/telegram")
def telegram_update(request: Request, update: dict):
    """Telegram calls this for every message. It repeats the call until it gets a 200, so the
    work is finished before the reply."""
    tg, secret = telegram(request), os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not tg or not secret:
        raise HTTPException(404)
    sent = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not same(sent, secret):
        raise HTTPException(403)
    try:
        tg.handle(update)
    except Busy:
        raise HTTPException(503, headers={"Retry-After": "10"}) from None
    return {"ok": True}


@app.post("/upkeep")
def upkeep(request: Request):
    """Called every hour. Deletes what has expired, passes on requests that got stuck, reads the
    Google Drive folder, and keeps the free database from being paused."""
    secret = os.environ.get("CRON_SECRET", "").strip()
    if not secret:
        raise HTTPException(404)
    if not same(request.headers.get("Authorization", ""), f"Bearer {secret}"):
        raise HTTPException(403)
    b, tg, more_time = bot(request), telegram(request), until(NEW_WORK_S)
    out = {"deleted": b.db.delete_expired(),
           "delivered": sum(tg.deliver(i) for i in b.db.undelivered()) if tg else 0}
    if folder := getattr(request.app.state, "drive", None):
        try:
            out["drive"] = drive.sync(b.db, b.embedder, folder)
            out["answers"] = refresh(b, more_time)
        except Exception as e:  # the rest of the upkeep is done, and the next hour tries again
            log.exception("the Drive sync stopped")
            out["drive"] = {"state": "failed", "reason": type(e).__name__}
    return out
