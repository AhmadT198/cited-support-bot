"""Add a document or a new version of one: read it, cut it up, make vectors, then store it."""

from cited_engine import Document, to_passages
from cited_engine.engine import Embedder

from bot import demo
from bot.db import Database
from bot.parsing import BadFile, Parsed, read


def add(db: Database, embedder: Embedder, workspace_id: str, parsed: Parsed, source: str,
        replaces: str | None = None, version: int | None = None) -> dict:
    passages = to_passages(Document(source, parsed.title, version or 0, parsed.blocks))
    if not passages:
        raise BadFile("No text was found in this file.")
    db.check_room(workspace_id, len(passages))  # before the search budget is spent on them
    # The slow part comes first: nothing changes for visitors until every vector is ready.
    vectors = embedder.documents([p.content for p in passages])
    return db.save_version(workspace_id, parsed.title, source[:300], parsed.pages, passages,
                           vectors, replaces, version)


def seed(db: Database, embedder: Embedder) -> None:
    """Create the shop, or bring its documents and orders up to date. Safe to run again."""
    db.run("INSERT INTO cited.workspaces (kind) VALUES ('shop') ON CONFLICT DO NOTHING")
    shop = db.shop()
    have = {d["source"] for d in db.documents(shop)}
    for name, version in demo.DOCUMENTS:
        if name not in have:
            add(db, embedder, shop, read((demo.FILES / name).read_bytes(), name), name,
                version=version)
    for o in demo.ORDERS:
        db.run("INSERT INTO cited.orders VALUES (%s, %s, %s, %s, %s) ON CONFLICT (order_no) DO "
               "UPDATE SET email = excluded.email, status = excluded.status, "
               "expected = excluded.expected, items = excluded.items", *o)
