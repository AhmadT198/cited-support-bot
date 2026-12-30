"""The Google Drive sync, with a stand-in for Google that behaves like its real API."""

import io
import json

import httpx
import jwt
import pytest
from cited_engine import Block
from conftest import WordEmbedder
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from docx import Document as Word
from fastapi.testclient import TestClient

from bot import app as app_module
from bot import demo, drive, library
from bot.db import WorkspaceStore
from bot.guard import Guard, Limits
from bot.parsing import Parsed
from bot.refresh import refresh
from bot.saved import Store

E = WordEmbedder()
SECRET = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEY = {"client_email": "bot@example.iam", "token_uri": "https://oauth2.googleapis.com/token",
       "private_key": SECRET.private_bytes(
           serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
           serialization.NoEncryption()).decode()}


def word(title, text):
    d, out = Word(), io.BytesIO()
    d.core_properties.title = title
    d.add_heading("Cover", 1)
    d.add_paragraph(text)
    d.save(out)
    return out.getvalue()


class Google:
    """Files by id: (name, kind, stamp, bytes). `down` lists the parts that fail."""

    def __init__(self):
        self.files, self.down, self.incomplete, self.asked = {}, set(), False, []

    def put(self, id, title, text, stamp="1", kind=drive.GOOGLE_DOC, data=None):
        self.files[id] = (title, kind, stamp, data or word(title, text))

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path, q = r.url.path, r.url.params
        if r.url.host == "oauth2.googleapis.com":
            proof = dict(httpx.QueryParams(r.content.decode()))["assertion"]
            claims = jwt.decode(proof, SECRET.public_key(), ["RS256"], audience=KEY["token_uri"])
            assert claims["scope"].endswith("drive.readonly")
            return httpx.Response(200, json={"access_token": "t0ken"})
        assert r.headers["authorization"] == "Bearer t0ken"
        id = path.removeprefix("/drive/v3/files").strip("/")
        if id == "folder":
            ok = "folder" not in self.down
            return httpx.Response(200 if ok else 404, json={"id": id, "trashed": False})
        if not id:
            page = int(q.get("pageToken", 0))
            if f"page {page}" in self.down:
                return httpx.Response(503)
            rows = [{"id": i, "name": n, "mimeType": k, "modifiedTime": s}
                    for i, (n, k, s, _) in self.files.items()]
            more = {"nextPageToken": str(page + 1)} if page + 1 < len(rows) else {}
            return httpx.Response(200, json={"files": rows[page:page + 1], **more,
                                             "incompleteSearch": self.incomplete})
        self.asked.append(id)
        id, _, export = id.partition("/")
        if id in self.down:
            return httpx.Response(500)
        assert bool(export) == (self.files[id][1] == drive.GOOGLE_DOC)
        return httpx.Response(200, content=self.files[id][3])


@pytest.fixture
def google():
    return Google()


@pytest.fixture
def folder(google):
    return drive.Drive(KEY, "folder", httpx.Client(transport=httpx.MockTransport(google)))


@pytest.fixture
def run(db, folder):
    """Syncs, and puts the shop back afterwards."""
    yield lambda **kw: drive.sync(db, E, folder, **kw)
    db.run("DELETE FROM cited.documents WHERE drive_id IS NOT NULL")
    db.run("DELETE FROM cited.drive_sync")
    db.run("DELETE FROM cited.saved_answers")
    library.seed(db, E)


def docs(db):
    return {d["title"]: d for d in db.documents(db.shop())}


def text(db, title):
    return " ".join(db.contents(docs(db)[title]["id"], docs(db)[title]["version"]))


def test_the_warranty_document_is_taken_over_and_then_follows_drive(db, google, run):
    before = docs(db)
    google.put("w", "Warranty and Repairs", "Two years.")
    assert run()["updated"] == ["Warranty and Repairs"]
    first = docs(db)["Warranty and Repairs"]
    assert (first["id"], first["version"], first["drive"]) == (
        before["Warranty and Repairs"]["id"], 2, True)
    assert set(docs(db)) == set(before) and first["drive_checked_at"]

    google.asked.clear()
    assert run()["updated"] == [] and not google.asked  # unchanged: not even downloaded

    google.put("w", "Warranty and Repairs", "Three years.", stamp="2")
    assert run()["updated"] and "Three years" in text(db, "Warranty and Repairs")
    assert docs(db)["Warranty and Repairs"]["version"] == 3
    library.seed(db, E)  # a deployment leaves it alone
    assert "Three years" in text(db, "Warranty and Repairs")

    google.put("w", "Warranty and Repairs", "Three years.", stamp="3")  # say, a comment
    assert run()["updated"] == [] and docs(db)["Warranty and Repairs"]["version"] == 3


def test_a_visitors_copy_shows_that_a_document_is_from_drive(db, google, run):
    google.put("w", "Warranty and Repairs", "Two years.")
    run()
    ws = db.new_sandbox()["id"]
    mine = {d["title"]: d for d in db.documents(ws)}
    warranty = mine["Warranty and Repairs"]
    assert warranty["drive"] and warranty["drive_checked_at"]
    assert not mine["Delivery FAQ"]["drive"]
    library.add(db, E, ws, Parsed("Warranty and Repairs", None, [Block("Mine")]), "mine.html")
    mine = {d["title"]: d for d in db.documents(ws)}
    assert not mine["Warranty and Repairs"]["drive"]  # the visitor's own version isn't


def test_a_new_file_is_added_and_a_removed_one_goes(db, google, run):
    google.put("a", "Store news", "We moved."), google.put("b", "Holidays", "Closed on Monday.")
    assert run()["updated"] == ["Holidays", "Store news"]
    del google.files["a"]
    out = run()
    assert out["removed"] == ["Store news"] and "Holidays" in docs(db)
    assert "Store news" not in docs(db)


@pytest.mark.parametrize("broken", ["folder", "page 0", "page 1", "incomplete", "sign-in"])
def test_when_the_folder_cannot_be_read_nothing_is_deleted(db, google, run, folder, broken):
    google.put("a", "Store news", "We moved."), google.put("b", "Holidays", "Closed on Monday.")
    run()
    before = docs(db)
    google.incomplete = broken == "incomplete"
    google.down = {broken}
    if broken == "sign-in":
        folder._key = {**KEY, "private_key": "nonsense"}
        folder._token = ""
    else:
        google.files.pop("a")
        google.put("c", "Third", "x")
    out = run()
    assert out["state"] == "failed" and docs(db) == before
    assert "t0ken" not in json.dumps(out)
    google.down, google.incomplete, folder._key = set(), False, KEY
    assert run()["state"] == "done"  # the next one works again


def test_a_file_that_cannot_be_used_is_reported_and_the_old_version_stays(db, google, run):
    google.put("a", "Store news", "We moved.")
    run()
    google.put("a", "Store news", "", stamp="2", kind="application/pdf", data=b"not a pdf")
    google.put("d", "Delivery FAQ", "Everything costs nothing.")  # the title of another document
    google.put("s", "Prices", "", kind="application/vnd.google-apps.spreadsheet")
    google.put("x", "Broken", "x"), google.down.add("x")
    google.put("ok", "Holidays", "Closed on Monday.")
    out = run()
    assert set(out["skipped"]) == {"Store news", "Delivery FAQ", "Prices", "Broken"}
    assert out["updated"] == ["Holidays"] and out["removed"] == []
    assert "We moved" in text(db, "Store news") and "costs nothing" not in text(db, "Delivery FAQ")


def test_only_one_sync_runs_and_a_crashed_one_frees_its_place(db, google, run):
    assert db.start_sync(60)
    assert run() == {"state": "already running"}
    db.run("UPDATE cited.drive_sync SET busy_until = now() - interval '1 second'")
    assert run()["state"] == "done"


def test_a_sync_stops_in_time_and_the_next_one_continues(db, google, run):
    google.put("a", "Store news", "We moved."), google.put("b", "Holidays", "Closed on Monday.")
    ticks = iter([0, 1, 99, 99])
    out = run(clock=lambda: next(ticks))
    assert (out["updated"], out["left"], out["removed"]) == (["Holidays"], 1, [])
    assert run()["updated"] == ["Store news"]


def test_after_a_change_the_suggested_questions_are_asked_again(db, google, run, bot, ask_model):
    bot.saved, bot.min_score = Store({}, db), 0.05
    assert refresh(bot) == {"saved": 0} and not ask_model.seen  # nothing changed

    google.put("w", "Warranty and Repairs", "Headphones: three years.")
    run()
    ask_model.answer = "Something odd [1]."  # not what these questions should say
    out = refresh(bot)
    assert out["saved"] == 0 and out["failed"] and not db.answers_due()

    google.put("w", "Warranty and Repairs", "Headphones: four years.", stamp="2")
    run()
    ask_model.answer = "It is 14 or 30 days [1]."
    assert refresh(bot, more_time=lambda: False)["left"] and db.answers_due()
    assert refresh(bot)["saved"] == 2  # both policies
    seen = len(ask_model.seen)
    db.run("UPDATE cited.drive_sync SET answers_due = true")
    refresh(bot)
    assert "headphones" not in " ".join(ask_model.seen[seen:]).split("Question: ")[-1].lower()


def test_upkeep_does_the_rest_even_if_drive_fails(db, bot, folder, google, run, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "s")
    state = app_module.app.state
    state.bot, state.guard, state.drive = bot, Guard(db, Limits.all(10_000)), folder
    try:
        web = TestClient(app_module.app)
        go = lambda: web.post("/upkeep", headers={"Authorization": "Bearer s"})  # noqa: E731
        google.down = {"folder"}
        assert go().json()["drive"]["state"] == "failed"
        google.down = set()
        assert go().json()["drive"]["state"] == "done"
        monkeypatch.setattr(drive, "sync", lambda *a: 1 / 0)
        r = go()
        assert r.status_code == 200 and "deleted" in r.json()
        assert r.json()["drive"] == {"state": "failed", "reason": "ZeroDivisionError"}
    finally:
        del state.bot, state.guard, state.drive


def test_search_store_uses_the_drive_version(db, google, run):
    google.put("w", "Warranty and Repairs", "The warranty is ten years.")
    run()
    found = WorkspaceStore(db, db.shop()).search(E.question("warranty"), 3)
    assert any("ten years" in p.text for p in found)


def test_the_suggested_questions_have_expectations():
    for v in (2, 3):
        for q in demo.SUGGESTIONS:
            assert q == demo.NOT_COVERED or (v, q) in demo.EXPECTED
