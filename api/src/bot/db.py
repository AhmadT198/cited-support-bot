"""Everything that touches the database. Every read of documents names its workspace."""

import re
from collections.abc import Sequence
from pathlib import Path

from cited_engine import Passage
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

SCHEMA = Path(__file__).resolve().parents[2] / "sql" / "schema.sql"
MAX_DOCUMENTS, MAX_PASSAGES = 10, 400  # per sandbox
SANDBOX_MINUTES = 60
MAX_FAILED_LOOKUPS = 5
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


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
                          kwargs={"row_factory": dict_row, "connect_timeout": 5})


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
                    INSERT INTO cited.documents (id, workspace_id, title, active_version)
                    SELECT new_id, %s, title, active_version FROM old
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
        return self.run("DELETE FROM cited.workspaces WHERE expires_at < now()")

    # ------------------------------------------------------------ documents

    def documents(self, workspace_id: str) -> list[dict]:
        return self.all("""
            SELECT d.id::text, d.title, v.version, v.source, v.pages, v.created_at,
                   count(p.id) AS passages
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

    def save_version(self, workspace_id: str, title: str, source: str, pages: int | None,
                     passages: Sequence[Passage], vectors: Sequence[Sequence[float]],
                     replaces: str | None = None, version: int | None = None) -> dict:
        """Store a document, or a new version of one, and make it the only one searched.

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
                if ws["kind"] == "sandbox":
                    n = c.execute(
                        "SELECT count(DISTINCT d.id) AS docs, count(p.id) AS passages "
                        "FROM cited.documents d LEFT JOIN cited.passages p ON p.document_id = d.id "
                        "WHERE d.workspace_id = %s", (workspace_id,)).fetchone()
                    if not old and n["docs"] >= MAX_DOCUMENTS:
                        raise Conflict(f"This demo holds up to {MAX_DOCUMENTS} documents.")
                    if n["passages"] + len(passages) > MAX_PASSAGES:
                        raise Conflict("This demo has no room for more text.")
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
        """Pressing the button twice keeps one request; a contact added later is kept."""
        return self.one("""
            INSERT INTO cited.handoffs (conversation_id, contact) VALUES (%s, %s)
            ON CONFLICT (conversation_id)
            DO UPDATE SET contact = coalesce(excluded.contact, cited.handoffs.contact)
            RETURNING id, contact, delivered_at, created_at""", conversation_id, contact)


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
