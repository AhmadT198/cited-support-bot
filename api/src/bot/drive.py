"""Keep the shop's documents in step with one Google Drive folder.

The bot signs in as a Google "service account": a robot user that can only read, and only sees the
folder shared with it. Every file's change stamp is compared with the stored one, and only changed
files are downloaded. A change becomes a new version, like an upload.

When Drive can't be read, nothing is changed: no answer never means "the folder is empty".
"""

import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import httpx
import jwt
from cited_engine.engine import Embedder

from bot import library
from bot.db import Conflict, Database
from bot.guard import LimitReached
from bot.parsing import MAX_BYTES, BadFile, Parsed, read
from bot.vectors import SearchDown

log = logging.getLogger("bot")
API = "https://www.googleapis.com/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.readonly"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
GOOGLE_DOC = "application/vnd.google-apps.document"
KINDS = {"application/pdf": ".pdf", WORD: ".docx", "text/html": ".html", GOOGLE_DOC: ".docx"}
TAKES_OVER = "Warranty and Repairs"  # stands in for its Drive original until the first sync
DOWNLOAD_S = 30  # after a quiet hour, Google took over 15 s to export a small document
START_S = 25  # no new file is started after this, so a sync fits into one call of the service
LEASE_S = 110  # longer than one call can last, so a crashed sync blocks nobody for long


class DriveDown(Exception):
    """The folder couldn't be read completely. Says nothing about what is in it."""


class Drive:
    def __init__(self, key: dict, folder: str, client: httpx.Client | None = None):
        self._key, self.folder, self._token = key, folder, ""
        self._client = client or httpx.Client(timeout=DOWNLOAD_S)

    def _sign_in(self) -> str:
        now, where = int(time.time()), self._key["token_uri"]
        proof = jwt.encode({"iss": self._key["client_email"], "scope": SCOPE, "aud": where,
                            "iat": now, "exp": now + 600}, self._key["private_key"], "RS256")
        r = self._client.post(where, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": proof})
        if r.status_code != 200:
            raise DriveDown(f"sign-in: HTTP {r.status_code}")
        return r.json()["access_token"]

    def _get(self, path: str = "", **params) -> bytes:
        try:
            self._token = self._token or self._sign_in()
            data, end = b"", time.monotonic() + DOWNLOAD_S
            with self._client.stream("GET", API + path, params=params, headers={
                    "Authorization": f"Bearer {self._token}"}) as r:
                if r.status_code != 200:
                    raise DriveDown(f"HTTP {r.status_code}")
                for chunk in r.iter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise BadFile(f"This file is larger than {MAX_BYTES // 1_000_000} MB.")
                    if time.monotonic() > end:
                        raise DriveDown("too slow")
            return data
        # The message could hold the request, and with it the token: only its kind is kept
        except (httpx.HTTPError, ValueError, KeyError, TypeError, jwt.PyJWTError) as e:
            if isinstance(e, BadFile):
                raise
            raise DriveDown(type(e).__name__) from None

    def _json(self, path: str = "", **params) -> dict:
        try:
            data = json.loads(self._get(path, **params))
        except (ValueError, BadFile):
            raise DriveDown("unreadable reply") from None
        if not isinstance(data, dict):
            raise DriveDown("unreadable reply")
        return data

    def files(self) -> list[dict]:
        """Everything in the folder, or DriveDown. Never a part of it."""
        # A folder that isn't shared any more must be an error, not an empty list
        folder = self._json(f"/{self.folder}", fields="id,trashed", supportsAllDrives="true")
        if folder.get("trashed") is not False:
            raise DriveDown("the folder is in the bin")
        found, page = [], {}
        while True:
            r = self._json(q=f"'{self.folder}' in parents and trashed = false", pageSize="100",
                           fields="nextPageToken,incompleteSearch,"
                                  "files(id,name,mimeType,modifiedTime,md5Checksum)",
                           supportsAllDrives="true", includeItemsFromAllDrives="true", **page)
            if r.get("incompleteSearch") or not isinstance(r.get("files"), list):
                raise DriveDown("an incomplete list")
            found += r["files"]
            if not r.get("nextPageToken"):
                return sorted(found, key=lambda f: f["name"])
            page = {"pageToken": r["nextPageToken"]}

    def read(self, file: dict) -> Parsed:
        """Google Docs come as Word files."""
        if file["mimeType"] == GOOGLE_DOC:
            data = self._get(f"/{file['id']}/export", mimeType=WORD)
        else:
            data = self._get(f"/{file['id']}", alt="media", supportsAllDrives="true")
        kind = KINDS[file["mimeType"]]
        return read(data, file["name"].removesuffix(kind) + kind)


def connect() -> Drive | None:
    """GOOGLE_DRIVE_KEY is the service account's key: the JSON itself, or the path of the file."""
    key = os.environ.get("GOOGLE_DRIVE_KEY", "").strip()
    folder = os.environ.get("GOOGLE_DRIVE_FOLDER", "").strip()
    if not key or not folder:
        return None
    if not key.startswith("{"):
        key = Path(key).expanduser().read_text(encoding="utf-8")
    return Drive(json.loads(key), folder)


def sync(db: Database, embedder: Embedder, drive: Drive,
         clock: Callable[[], float] = time.monotonic) -> dict:
    """Bring the shop up to date with the folder. Returns what happened, which is also stored."""
    if not db.start_sync(LEASE_S):
        return {"state": "already running"}
    changed = False
    try:
        out = _sync(db, embedder, drive, clock)
        changed = bool(out["updated"] or out["removed"])
    except DriveDown as e:
        log.error("Drive can't be read: %s", e)
        out = {"state": "failed", "reason": str(e)}
    except BaseException:
        db.end_sync({"state": "failed", "reason": "stopped"}, True)
        raise
    db.end_sync(out, changed)
    return out


def _sync(db: Database, embedder: Embedder, drive: Drive, clock: Callable[[], float]) -> dict:
    began, shop = clock(), db.shop()
    files = drive.files()
    have = db.drive_documents(shop)
    out = {"state": "done", "updated": [], "removed": [], "skipped": {}, "left": 0}
    unchanged = []
    for f in files:
        name, stamp = f["name"], f.get("md5Checksum") or f["modifiedTime"]
        old = have.get(f["id"])
        if old and old["drive_stamp"] == stamp:
            unchanged.append(old["id"])
            continue
        if f["mimeType"] not in KINDS:
            out["skipped"][name] = "Only Google Docs, PDF, Word and HTML files can be read."
            continue
        if clock() - began > START_S:
            out["left"] += 1
            continue
        try:
            if _update(db, embedder, shop, f, stamp, old, drive.read(f)):
                out["updated"].append(name)
        except (BadFile, Conflict, LimitReached) as e:
            out["skipped"][name] = str(e)
        except DriveDown as e:
            out["skipped"][name] = f"The download failed ({e})."
        except SearchDown:
            out["skipped"][name] = "The search service isn't responding."
    db.checked(unchanged)
    here = {f["id"] for f in files}
    for drive_id, d in have.items():
        if drive_id not in here:
            db.run("DELETE FROM cited.documents WHERE id = %s", d["id"])
            out["removed"].append(d["title"])
    return out


def _update(db: Database, embedder: Embedder, shop: str, f: dict, stamp: str, old: dict | None,
            parsed: Parsed) -> bool:
    """Returns whether the document's text changed."""
    if not old:
        same = next((d for d in db.documents(shop)
                     if d["title"].lower() == parsed.title.lower()), None)
        if same and (same["drive"] or same["title"] != TAKES_OVER):
            raise Conflict("Another document already has this title.")
        old = same
    # The stamp also moves for changes that don't matter here, such as a comment
    if old and db.contents(old["id"], old["version"]) == library.contents(parsed, f["name"]):
        db.link_drive(old["id"], f["id"], stamp)
        return False
    library.add(db, embedder, shop, parsed, f["name"], replaces=old and old["id"],
                drive=(f["id"], stamp))
    return True
