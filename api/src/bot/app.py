"""The web service.   uv run uvicorn bot.app:app --port 8010"""

import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from cited_engine import CachedEmbedder, ModelNotAllowed
from cited_engine.embedding import load_qwen
from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field

from bot import demo, library, web_page
from bot.chat import MAX_QUESTION, Bot
from bot.db import Conflict, Database, NotFound, open_pool
from bot.parsing import MAX_BYTES, BadFile, read
from bot.telegram import Api, Busy, Telegram

log = logging.getLogger("bot")
VECTORS = Path(os.environ.get("VECTOR_CACHE", Path(__file__).parents[2] / "data" / "vectors.db"))


def make_embedder() -> CachedEmbedder:
    allowed = os.environ.get("ALLOW_EMBEDDING_MODEL") == "1"
    VECTORS.parent.mkdir(parents=True, exist_ok=True)
    return CachedEmbedder(VECTORS, load_qwen if allowed else None)


def make_telegram(b: Bot) -> Telegram | None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_SUPPORT_CHAT_ID", "").strip()
    return Telegram(b, Api(token), int(chat) if chat else None) if token else None


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "bot"):  # the tests bring their own
        db = Database(open_pool(os.environ["DATABASE_URL"]))
        db.migrate()
        embedder = make_embedder()
        library.seed(db, embedder)
        app.state.bot = Bot(db, embedder, demo.PROMPT, demo.MODELS, min_score=demo.MIN_SCORE)
        app.state.telegram = make_telegram(app.state.bot)
    yield
    app.state.bot.db.pool.close()


app = FastAPI(title="Cited Answers", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)


def bot(request: Request) -> Bot:
    return request.app.state.bot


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
# 501, not 503: trying again can't help, so the website offers no retry
app.add_exception_handler(ModelNotAllowed, problem(501, (
    "This copy of the bot runs without its search model, so it only knows the prepared questions "
    "and files.")))
for down in (PoolTimeout, psycopg.OperationalError):
    app.add_exception_handler(down, problem(503, "The bot's database isn't responding. Please try "
                                                 "again in a minute."))


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_QUESTION, pattern=r"\S")


class Contact(BaseModel):
    contact: str | None = Field(default=None, max_length=200)


# Plain `def` on purpose: each request runs in a worker thread, so a slow one blocks no other.


@app.get("/health")
def health(request: Request):
    bot(request).db.one("SELECT 1")
    return {"ok": True}


@app.post("/sandboxes", status_code=201)
def new_sandbox(request: Request):
    """A visitor's private copy of the shop, for one hour. Its id is the key to it."""
    db = bot(request).db
    db.delete_expired()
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
def new_conversation(request: Request, workspace_id: UUID):
    return {"id": bot(request).db.new_conversation(sandbox(request, workspace_id), "web")}


@app.get("/sandboxes/{workspace_id}/documents")
def documents(request: Request, workspace_id: UUID):
    return bot(request).db.documents(sandbox(request, workspace_id))


@app.get("/sandboxes/{workspace_id}/documents/{document_id}/versions/{version}")
def document(request: Request, workspace_id: UUID, document_id: UUID, version: int):
    return bot(request).db.document(sandbox(request, workspace_id), str(document_id), version)


@app.post("/sandboxes/{workspace_id}/documents", status_code=201)
def upload(request: Request, workspace_id: UUID, file: UploadFile | None = None,
           url: Annotated[str | None, Form(max_length=2000)] = None,
           replaces: Annotated[UUID | None, Form()] = None):
    ws, b = sandbox(request, workspace_id), bot(request)
    if (file is None) == (not url):
        raise HTTPException(422, "Send a file or a web address.")
    if file:
        source = file.filename or "document"
        parsed = read(file.file.read(MAX_BYTES + 1), source)
    else:
        html, source = web_page.fetch(url.strip())
        parsed = read(html, "page.html")
    return library.add(b.db, b.embedder, ws, parsed, source, str(replaces) if replaces else None)


@app.get("/sandboxes/{workspace_id}/gaps")
def gaps(request: Request, workspace_id: UUID):
    return bot(request).db.gaps(sandbox(request, workspace_id))


def web_conversation(request: Request, conversation_id: UUID) -> str:
    conv = bot(request).db.conversation(str(conversation_id))
    if conv["channel"] != "web":
        raise NotFound("This conversation has ended.")
    return conv["id"]


@app.post("/conversations/{conversation_id}/messages")
def ask(request: Request, conversation_id: UUID, q: Question):
    return bot(request).reply(web_conversation(request, conversation_id), q.text)


@app.post("/conversations/{conversation_id}/handoff", status_code=201)
def hand_off(request: Request, conversation_id: UUID, body: Contact):
    """Returns exactly what the support agent receives, so the demo can show it."""
    conv, db = web_conversation(request, conversation_id), bot(request).db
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
    if not hmac.compare_digest(sent.encode(), secret.encode()):
        raise HTTPException(403)
    try:
        tg.handle(update)
    except Busy:
        raise HTTPException(503, headers={"Retry-After": "10"}) from None
    return {"ok": True}
