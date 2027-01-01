"""Everything that touches the database. Every read of documents names its workspace."""

import re
from collections.abc import Callable, Sequence
from pathlib import Path

from cited_engine import Passage
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

SCHEMA = Path(__file__).resolve().parents[2] / "sql" / "schema.sql"
MAX_DOCUMENTS, MAX_PASSAGES = 10, 400  # per sandbox
SANDBOX_MINUTES = 60
NO_ROOM = "This demo has no room for more text."
ROOM = ("SELECT count(DISTINCT d.id) AS docs, count(p.id) AS passages FROM cited.documents d "
        "LEFT JOIN cited.passages p ON p.document_id = d.id WHERE d.workspace_id = %s")
MAX_FAILED_LOOKUPS = 5
CHAT_IDLE_HOURS = 12  # after this, a Telegram chat starts a new conversation
KEEP_CHAT_DAYS = 30  # Telegram conversations; website ones go with their sandbox
CLAIM_SECONDS = 90  # longer than the 45 s for an answer plus the slowest sending
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


# Start of the current minute, hour or day
STARTS = ("date_trunc(%s, now() AT TIME ZONE 'America/Los_Angeles') "
          "AT TIME ZONE 'America/Los_Angeles'")


def clock(period: str) -> tuple[str, str]:
    """SQL for the start of the period, and its unit. A "utc day" starts at midnight UTC."""
    if period == "utc day":
        return STARTS.replace("America/Los_Angeles", "UTC"), "day"
    return STARTS, period


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    """The message is shown to the visitor."""


def mask_emails(text: str) -> str:
    return EMAIL.sub(lambda m: f"{m[0][0]}***@{m[0].split('@')[1]}", text)


def to_pgvector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in vec) + "]"


def open_pool(url: str, size: int = 5) -> ConnectionPool:
    # `check` replaces connections the database has closed in the meantime
    return ConnectionPool(url, min_size=1, max_size=size, timeout=5, open=True,
                          check=ConnectionPool.check_connection,
                          # Supabase's shared connections can't keep prepared statements
                          kwargs={"row_factory": dict_row, "connect_timeout": 5,
                                  "prepare_threshold": None})


class Database:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def migrate(self) -> None:
        with self.pool.connection() as c:
            c.execute(SCHEMA.read_text())

    def one(self, sql: str, *args) -> dict | None:
        with self.pool.connection() as c:
            return c.execute(sql, args).fetchone()

    def all(self, sql: str, *args) -> list[dict]:
        with self.pool.connection() as c:
            return c.execute(sql, args).fetchall()

    def run(self, sql: str, *args) -> int:
        with self.pool.connection() as c:
            return c.execute(sql, args).rowcount

    # ------------------------------------------------------------ workspaces

    def shop(self) -> str:
        row = self.one("SELECT id FROM cited.workspaces WHERE kind = 'shop'")
        if not row:
            raise NotFound("the shop has not been set up")
        return str(row["id"])

    def workspace(self, workspace_id: str) -> dict:
        """An expired sandbox is gone from this moment, whenever the cleanup runs."""
        row = self.one("SELECT id::text, kind, expires_at FROM cited.workspaces WHERE id = %s "
                       "AND (expires_at IS NULL OR expires_at > now())", workspace_id)
        if not row:
            raise NotFound("This demo space has ended.")
        return row

    def new_sandbox(self) -> dict:
        """A private copy of the shop's current documents."""
        with self.pool.connection() as c:
            ws = c.execute(
                "INSERT INTO cited.workspaces (kind, expires_at) VALUES ('sandbox', now() + "
                "make_interval(mins => %s)) RETURNING id::text, kind, expires_at",
                (SANDBOX_MINUTES,)).fetchone()
            c.execute("""
                WITH old AS (
                    SELECT d.*, gen_random_uuid() AS new_id FROM cited.documents d
                    JOIN cited.workspaces w ON w.id = d.workspace_id AND w.kind = 'shop'
                ), docs AS (
                    INSERT INTO cited.documents (id, workspace_id, title, active_version,
                                                 drive_id, drive_stamp, drive_checked_at)
                    SELECT new_id, %s, title, active_version, drive_id, drive_stamp,
                           drive_checked_at FROM old
                ), vers AS (
                    INSERT INTO cited.versions (document_id, version, source, pages, created_at)
                    SELECT o.new_id, v.version, v.source, v.pages, v.created_at FROM old o
                    JOIN cited.versions v ON v.document_id = o.id AND v.version = o.active_version
                )
                INSERT INTO cited.passages (document_id, version, idx, heading, page, last_page,
                                            content, text, embedding)
                SELECT o.new_id, p.version, p.idx, p.heading, p.page, p.last_page, p.content,
                       p.text, p.embedding
                FROM old o JOIN cited.passages p
                  ON p.document_id = o.id AND p.version = o.active_version
                """, (ws["id"],))
        return ws

    def delete_expired(self) -> int:
        """Everything past its time: visitors' copies, counters, old Telegram chats."""
        self.run("DELETE FROM cited.usage WHERE starts_at < now() - interval '2 days'")
        self.run("""
            DELETE FROM cited.conversations c WHERE chat_id IS NOT NULL AND greatest(c.created_at,
                (SELECT max(created_at) FROM cited.messages WHERE conversation_id = c.id))
                < now() - make_interval(days => %s)""", KEEP_CHAT_DAYS)
        # Telegram stops repeating an update after 24 hours
        self.run("DELETE FROM cited.telegram_updates WHERE created_at < now() - interval '2 days'")
        return self.run("DELETE FROM cited.workspaces WHERE expires_at < now()")

    def live_sandboxes(self) -> int:
        return self.one("SELECT count(*) AS n FROM cited.workspaces WHERE expires_at > now()")["n"]

    # ------------------------------------------------------------ limits

    def spend(self, key: str, period: str, limit: int, n: int = 1) -> int:
        """Count n uses. Returns 0 if it is allowed, or the seconds until there is room again.

        One statement, so uses at the same moment can't both take the last place. Days change at
        midnight in California, when Gemini's free requests start again. A "utc day" follows
        Cloudflare.
        """
        starts, unit = clock(period)
        row = n <= limit and self.one(f"""
            INSERT INTO cited.usage AS u (key, starts_at, used) VALUES (%s, {starts}, %s)
            ON CONFLICT (key, starts_at) DO UPDATE SET used = u.used + excluded.used
            WHERE u.used + excluded.used <= %s RETURNING used""", key, unit, n, limit)
        if row:
            return 0
        return self.one(f"""SELECT greatest(1, ceil(extract(epoch FROM
            {starts} + %s::interval - now())))::int AS s""",
                        unit, f"1 {unit}")["s"]

    def take(self, wanted: Sequence[tuple[str, int]]) -> tuple[int | None, object]:
        """Count one use of every (key, limit) today, or of none of them.

        Returns (None, the day) when all had room, or the position of the first that is full.
        """
        with self.pool.connection() as c:
            day = c.execute(f"SELECT {STARTS} AS d", ("day",)).fetchone()["d"]
            for i, (key, limit) in enumerate(wanted):
                if limit < 1 or not c.execute("""
                        INSERT INTO cited.usage AS u (key, starts_at, used) VALUES (%s, %s, 1)
                        ON CONFLICT (key, starts_at) DO UPDATE SET used = u.used + 1
                        WHERE u.used < %s RETURNING used""", (key, day, limit)).fetchone():
                    c.rollback()
                    return i, day
        return None, day

    def give_back(self, keys: Sequence[str], day: object) -> None:
        """`day` is the one it was taken on, which may be over by now."""
        self.run("UPDATE cited.usage SET used = used - 1 WHERE key = ANY(%s) AND starts_at = %s "
                 "AND used > 0", list(keys), day)

    def used(self, key: str, period: str) -> int:
        starts, unit = clock(period)
        row = self.one(f"SELECT used FROM cited.usage WHERE key = %s AND starts_at = {starts}",
                       key, unit)
        return row["used"] if row else 0

    # ------------------------------------------------------------ documents

    def documents(self, workspace_id: str) -> list[dict]:
        return self.all("""
            SELECT d.id::text, d.title, v.version, v.source, v.pages, v.created_at,
                   count(p.id) AS passages, d.drive_id IS NOT NULL AS drive, d.drive_checked_at
            FROM cited.documents d
            JOIN cited.versions v ON v.document_id = d.id AND v.version = d.active_version
            JOIN cited.passages p ON p.document_id = d.id AND p.version = v.version
            WHERE d.workspace_id = %s
            GROUP BY d.id, v.document_id, v.version ORDER BY d.title""", workspace_id)

    def document(self, workspace_id: str, document_id: str, version: int) -> dict:
        doc = self.one("""
            SELECT d.id::text, d.title, d.active_version, v.version, v.source, v.pages
            FROM cited.documents d JOIN cited.versions v ON v.document_id = d.id
            WHERE d.workspace_id = %s AND d.id = %s AND v.version = %s""",
                       workspace_id, document_id, version)
        if not doc:
            raise NotFound("This document doesn't exist.")
        doc["passages"] = self.all(
            "SELECT id, heading, page, last_page, text FROM cited.passages "
            "WHERE document_id = %s AND version = %s ORDER BY idx", document_id, version)
        return doc

    def contents(self, document_id: str, version: int) -> list[str]:
        return [r["content"] for r in self.all(
            "SELECT content FROM cited.passages WHERE document_id = %s AND version = %s "
            "ORDER BY idx", document_id, version)]

    def check_room(self, workspace_id: str, n: int) -> None:
        """An early no. `save_version` checks again, when nobody else can add at the same time."""
        if n > MAX_PASSAGES or self.one(ROOM, workspace_id)["passages"] + n > MAX_PASSAGES:
            raise Conflict(NO_ROOM)

    def save_version(self, workspace_id: str, title: str, source: str, pages: int | None,
                     passages: Sequence[Passage], vectors: Sequence[Sequence[float]],
                     replaces: str | None = None, version: int | None = None,
                     fresh: bool = False, drive: tuple[str, str] | None = None) -> dict:
        """Store a document, or a new version of one, and make it the only one searched.

        `fresh` forgets the document's earlier versions. `drive` is the file's id and change
        stamp in Google Drive.

        One transaction: a question sees either the old version or the new one, never both.
        """
        try:
            with self.pool.connection() as c:
                # Two uploads into one workspace take turns, so the limits below hold.
                ws = c.execute("SELECT kind FROM cited.workspaces WHERE id = %s FOR UPDATE",
                               (workspace_id,)).fetchone()
                if not ws:
                    raise NotFound("This demo space has ended.")
                old = c.execute(
                    "SELECT id, title, active_version FROM cited.documents WHERE workspace_id = %s "
                    "AND " + ("id = %s" if replaces else "lower(title) = lower(%s)"),
                    (workspace_id, replaces or title)).fetchone()
                if replaces and not old:
                    raise NotFound("The document to replace doesn't exist.")
                if old and fresh:
                    c.execute("DELETE FROM cited.documents WHERE id = %s", (old["id"],))
                    old = None
                if ws["kind"] == "sandbox":
                    n = c.execute(
                        ROOM, (workspace_id,)).fetchone()
                    if not old and n["docs"] >= MAX_DOCUMENTS:
                        raise Conflict(f"This demo holds up to {MAX_DOCUMENTS} documents.")
                    if n["passages"] + len(passages) > MAX_PASSAGES:
                        raise Conflict(NO_ROOM)
                if old:
                    doc_id, new = old["id"], version or old["active_version"] + 1
                    if new <= old["active_version"]:
                        raise Conflict(f"Version {old['active_version']} is already in use.")
                    c.execute("UPDATE cited.documents SET active_version = %s WHERE id = %s",
                              (new, doc_id))
                else:
                    new = version or 1
                    doc_id = c.execute(
                        "INSERT INTO cited.documents (workspace_id, title, active_version) "
                        "VALUES (%s, %s, %s) RETURNING id",
                        (workspace_id, title, new)).fetchone()["id"]
                # Without `drive` this version is somebody's own file, no longer the one in Drive
                c.execute("UPDATE cited.documents SET drive_id = %s, drive_stamp = %s, "
                          "drive_checked_at = CASE WHEN %s THEN now() END WHERE id = %s",
                          (*(drive or (None, None)), bool(drive), doc_id))
                c.execute("INSERT INTO cited.versions (document_id, version, source, pages) "
                          "VALUES (%s, %s, %s, %s)", (doc_id, new, source, pages))
                with c.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO cited.passages (document_id, version, idx, heading, page, "
                        "last_page, content, text, embedding) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)",
                        [(doc_id, new, i, p.heading, p.page, p.last_page, p.content, p.text,
                          to_pgvector(v)) for i, (p, v) in enumerate(
                              zip(passages, vectors, strict=True))])
        except UniqueViolation:
            raise Conflict("Another upload of this document just finished. Try again.") from None
        return {"id": str(doc_id), "title": old["title"] if old else title, "version": new,
                "replaced": old["active_version"] if old else None, "passages": len(passages)}

    # ------------------------------------------------------------ Google Drive

    def start_sync(self, seconds: int) -> bool:
        """Take the only place. It frees itself after `seconds`, in case the sync never ends."""
        return bool(self.one("""
            INSERT INTO cited.drive_sync AS s (one, busy_until)
            VALUES (true, now() + make_interval(secs => %s))
            ON CONFLICT (one) DO UPDATE SET busy_until = excluded.busy_until
            WHERE s.busy_until < now() RETURNING one""", seconds))

    def end_sync(self, result: dict, changed: bool) -> None:
        """A change means the saved answers have to be looked at again."""
        self.run("UPDATE cited.drive_sync SET busy_until = '-infinity', ended_at = now(), "
                 "result = %s, answers_due = answers_due OR %s", Jsonb(result), changed)

    def answers_due(self) -> bool:
        row = self.one("SELECT answers_due FROM cited.drive_sync")
        return bool(row and row["answers_due"])

    def answers_done(self) -> None:
        self.run("UPDATE cited.drive_sync SET answers_due = false")

    def drive_documents(self, workspace_id: str) -> dict[str, dict]:
        return {r["drive_id"]: r for r in self.all(
            "SELECT id::text, title, active_version AS version, drive_id, drive_stamp "
            "FROM cited.documents WHERE workspace_id = %s AND drive_id IS NOT NULL",
            workspace_id)}

    def link_drive(self, document_id: str, drive_id: str, stamp: str) -> None:
        self.run("UPDATE cited.documents SET drive_id = %s, drive_stamp = %s, "
                 "drive_checked_at = now() WHERE id = %s", drive_id, stamp, document_id)

    def checked(self, document_ids: Sequence[str]) -> None:
        self.run("UPDATE cited.documents SET drive_checked_at = now() WHERE id = ANY(%s::uuid[])",
                 list(document_ids))

    # ------------------------------------------------------------ saved answers

    def saved_answer(self, fingerprint: str) -> dict | None:
        return self.one("SELECT model, text FROM cited.saved_answers WHERE fingerprint = %s",
                        fingerprint)

    def save_answer(self, fingerprint: str, question: str, model: str, text: str) -> None:
        self.run("INSERT INTO cited.saved_answers (fingerprint, question, model, text) "
                 "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                 fingerprint, question, model, text)

    # ------------------------------------------------------------ conversations

    def new_conversation(self, workspace_id: str, channel: str) -> str:
        return self.one("INSERT INTO cited.conversations (workspace_id, channel) VALUES (%s, %s) "
                        "RETURNING id::text", workspace_id, channel)["id"]

    def conversation(self, conversation_id: str) -> dict:
        row = self.one("""
            SELECT c.id::text, c.workspace_id::text, c.channel, c.waiting_for, c.order_no,
                   c.failed_lookups
            FROM cited.conversations c JOIN cited.workspaces w ON w.id = c.workspace_id
            WHERE c.id = %s AND (w.expires_at IS NULL OR w.expires_at > now())""",
                       conversation_id)
        if not row:
            raise NotFound("This conversation has ended.")
        return row

    def wait_for(self, conversation_id: str, what: str | None, order_no: str | None = None):
        self.run("UPDATE cited.conversations SET waiting_for = %s, order_no = %s WHERE id = %s",
                 what, order_no, conversation_id)

    def add_message(self, conversation_id: str, role: str, text: str, *, kind=None, reason=None,
                    draft=None, model=None, confidence=None, citations=()) -> int:
        return self.one(
            "INSERT INTO cited.messages (conversation_id, role, text, kind, reason, draft, model, "
            "confidence, citations) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            conversation_id, role, mask_emails(text.replace("\x00", "")), kind, reason,
            draft, model, confidence, Jsonb(list(citations)))["id"]

    def transcript(self, conversation_id: str) -> list[dict]:
        return self.all("SELECT role, text, kind, reason, citations, created_at "
                        "FROM cited.messages WHERE conversation_id = %s ORDER BY id",
                        conversation_id)

    def gaps(self, workspace_id: str) -> list[dict]:
        """Questions the documents didn't answer. Outages are not gaps."""
        return self.all("""
            SELECT min(q.text) AS question, count(*) AS times, max(m.created_at) AS last_asked
            FROM cited.messages m
            JOIN cited.conversations c ON c.id = m.conversation_id
            JOIN LATERAL (SELECT text FROM cited.messages WHERE conversation_id = c.id
                          AND role = 'customer' AND id < m.id ORDER BY id DESC LIMIT 1) q ON true
            WHERE c.workspace_id = %s AND m.reason IN ('not_found', 'uncited', 'bad_citation')
            GROUP BY lower(q.text) ORDER BY times DESC, last_asked DESC LIMIT 100""", workspace_id)

    # ------------------------------------------------------------ orders and handoff

    def find_order(self, conversation_id: str, order_no: str, email: str) -> dict | None:
        """None for an unknown number, for a wrong email and after too many tries, so the reply
        can't reveal which order numbers exist."""
        with self.pool.connection() as c:
            tries = c.execute("SELECT failed_lookups FROM cited.conversations WHERE id = %s "
                              "FOR UPDATE", (conversation_id,)).fetchone()["failed_lookups"]
            row = c.execute("SELECT order_no, status, expected, items FROM cited.orders "
                            "WHERE order_no = %s AND lower(email) = lower(%s)",
                            (order_no, email)).fetchone()
            if row and tries < MAX_FAILED_LOOKUPS:
                return row
            c.execute("UPDATE cited.conversations SET failed_lookups = failed_lookups + 1 "
                      "WHERE id = %s", (conversation_id,))
        return None

    def hand_off(self, conversation_id: str, contact: str | None) -> dict:
        """Pressing the button twice keeps one request; a contact added later is kept.

        A request that was delivered goes out again only if there is something new to read.
        """
        return self.one("""
            INSERT INTO cited.handoffs AS h (conversation_id, contact) VALUES (%s, %s)
            ON CONFLICT (conversation_id) DO UPDATE SET
                contact = coalesce(excluded.contact, h.contact),
                delivered_at = CASE
                    WHEN excluded.contact IS DISTINCT FROM h.contact
                         AND excluded.contact IS NOT NULL THEN NULL
                    WHEN EXISTS (SELECT 1 FROM cited.messages m
                                 WHERE m.conversation_id = h.conversation_id
                                   AND m.role = 'customer' AND m.created_at > h.delivered_at)
                    THEN NULL ELSE h.delivered_at END
            RETURNING id, contact, delivered_at, created_at""", conversation_id, contact)

    def deliver(self, handoff_id: int, send: Callable[[], None]) -> None:
        """Run `send` unless the request was already delivered. The row stays locked meanwhile,
        so two presses can't both send, and it stays undelivered if `send` fails."""
        with self.pool.connection() as c:
            row = c.execute("SELECT delivered_at FROM cited.handoffs WHERE id = %s FOR UPDATE",
                            (handoff_id,)).fetchone()
            if row and row["delivered_at"] is None:
                send()
                c.execute("UPDATE cited.handoffs SET delivered_at = clock_timestamp() "
                          "WHERE id = %s", (handoff_id,))

    def undelivered(self) -> list[int]:
        """Requests nobody has seen yet. The newest minute is left to the visitor's own try."""
        rows = self.all("SELECT id FROM cited.handoffs WHERE delivered_at IS NULL "
                        "AND created_at < now() - interval '1 minute' ORDER BY id LIMIT 20")
        return [r["id"] for r in rows]

    def handoff(self, handoff_id: int) -> dict | None:
        return self.one("""
            SELECT h.contact, c.id::text AS conversation_id, c.channel, c.chat_id
            FROM cited.handoffs h JOIN cited.conversations c ON c.id = h.conversation_id
            WHERE h.id = %s""", handoff_id)

    # ------------------------------------------------------------ Telegram

    def chat_conversation(self, chat_id: int) -> str:
        """The chat's current conversation, or a new one after a long silence."""
        row = self.one("""
            SELECT c.id::text FROM cited.conversations c
            JOIN cited.workspaces w ON w.id = c.workspace_id
            WHERE c.chat_id = %s AND (w.expires_at IS NULL OR w.expires_at > now())
              AND greatest(c.created_at, (SELECT max(created_at) FROM cited.messages
                                          WHERE conversation_id = c.id))
                  > now() - make_interval(hours => %s)
            ORDER BY c.created_at DESC LIMIT 1""", chat_id, CHAT_IDLE_HOURS)
        return row["id"] if row else self.new_chat(chat_id, self.shop())

    def new_chat(self, chat_id: int, workspace_id: str) -> str:
        """Failed order lookups carry over, or /start would hand out five more guesses."""
        return self.one("""
            INSERT INTO cited.conversations (workspace_id, channel, chat_id, failed_lookups)
            SELECT %s, 'telegram', %s, coalesce(max(failed_lookups), 0) FROM cited.conversations
            WHERE chat_id = %s AND created_at > now() - interval '1 day'
            RETURNING id::text""", workspace_id, chat_id, chat_id)["id"]

    def chat_of(self, conversation_id: str) -> int | None:
        row = self.one("SELECT chat_id FROM cited.conversations WHERE id = %s", conversation_id)
        return row and row["chat_id"]

    def claim_update(self, update_id: int) -> dict | None:
        """Take an update to work on. None means someone else has it, or it is done."""
        return self.one("""
            INSERT INTO cited.telegram_updates AS u (update_id) VALUES (%s)
            ON CONFLICT (update_id) DO UPDATE SET claimed_at = now(), attempts = u.attempts + 1
            WHERE u.done_at IS NULL AND u.claimed_at < now() - make_interval(secs => %s)
            RETURNING outbox, sent, attempts""", update_id, CLAIM_SECONDS)

    def update_is_done(self, update_id: int) -> bool:
        row = self.one("SELECT done_at FROM cited.telegram_updates WHERE update_id = %s", update_id)
        return bool(row and row["done_at"])

    def save_outbox(self, update_id: int, outbox: list[dict]) -> None:
        self.run("UPDATE cited.telegram_updates SET outbox = %s WHERE update_id = %s",
                 Jsonb(outbox), update_id)

    def mark_sent(self, update_id: int, sent: int) -> None:
        self.run("UPDATE cited.telegram_updates SET sent = %s WHERE update_id = %s",
                 sent, update_id)

    def finish_update(self, update_id: int) -> None:
        # The replies are dropped here: the conversation already has them, with emails masked
        self.run("UPDATE cited.telegram_updates SET done_at = now(), outbox = NULL "
                 "WHERE update_id = %s", update_id)

    def release_update(self, update_id: int) -> None:
        self.run("UPDATE cited.telegram_updates SET claimed_at = '-infinity' "
                 "WHERE update_id = %s AND done_at IS NULL", update_id)


class WorkspaceStore:
    """The engine's view of one workspace: only its passages, only current versions."""

    def __init__(self, db: Database, workspace_id: str):
        self.db, self.workspace_id = db, workspace_id

    def search(self, vector: list[float], n: int) -> list[Passage]:
        rows = self.db.all("""
            SELECT p.id, p.document_id::text, d.title, p.content, p.text, p.heading, p.page,
                   p.last_page, p.version, 1 - (p.embedding <=> %s::vector) AS score
            FROM cited.documents d JOIN cited.passages p
              ON p.document_id = d.id AND p.version = d.active_version
            WHERE d.workspace_id = %s ORDER BY score DESC, p.id LIMIT %s""",
                           to_pgvector(vector), self.workspace_id, n)
        return [Passage(**r) for r in rows]

    def whole(self, document_id: str) -> list[Passage]:
        """Every passage of a document's current version, in the document's order."""
        return [Passage(**r) for r in self.db.all("""
            SELECT p.id, p.document_id::text, d.title, p.content, p.text, p.heading, p.page,
                   p.last_page, p.version
            FROM cited.documents d JOIN cited.passages p
              ON p.document_id = d.id AND p.version = d.active_version
            WHERE d.workspace_id = %s AND d.id = %s ORDER BY p.idx""",
                                                  self.workspace_id, document_id)]
