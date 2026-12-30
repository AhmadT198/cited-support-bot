"""Add a document or a new version of one: read it, cut it up, make vectors, then store it."""

from cited_engine import Document, to_passages
from cited_engine.engine import Embedder

from bot import demo
from bot.db import Database
from bot.parsing import BadFile, Parsed, read


def add(db: Database, embedder: Embedder, workspace_id: str, parsed: Parsed, source: str,
        replaces: str | None = None, version: int | None = None, fresh: bool = False,
        drive: tuple[str, str] | None = None) -> dict:
    passages = to_passages(Document(source, parsed.title, version or 0, parsed.blocks))
    if not passages:
        raise BadFile("No text was found in this file.")
    db.check_room(workspace_id, len(passages))  # before the search budget is spent on them
    # The slow part comes first: nothing changes for visitors until every vector is ready.
    vectors = embedder.documents([p.content for p in passages])
    return db.save_version(workspace_id, parsed.title, source[:300], parsed.pages, passages,
                           vectors, replaces, version, fresh, drive)


def seed(db: Database, embedder: Embedder) -> None:
    """Create the shop, or make its documents and orders match demo.py. Safe to run again.

    A document that Google Drive has taken over is left alone: the sync looks after it.
    """
    db.run("INSERT INTO cited.workspaces (kind) VALUES ('shop') ON CONFLICT DO NOTHING")
    shop = db.shop()
    have = {d["title"].lower(): d for d in db.documents(shop)}
    keep = set()
    for name, version in demo.DOCUMENTS:
        parsed = read((demo.FILES / name).read_bytes(), name)
        keep.add(parsed.title.lower())
        old = have.get(parsed.title.lower())
        if old and (old["drive"] or old["version"] == version
                    and db.contents(old["id"], version) == contents(parsed, name)):
            continue
        add(db, embedder, shop, parsed, name, version=version, fresh=True)
    for title, old in have.items():
        if title not in keep and not old["drive"]:
            db.run("DELETE FROM cited.documents WHERE id = %s", old["id"])
    for o in demo.ORDERS:
        db.run("INSERT INTO cited.orders VALUES (%s, %s, %s, %s, %s) ON CONFLICT (order_no) DO "
               "UPDATE SET email = excluded.email, status = excluded.status, "
               "expected = excluded.expected, items = excluded.items", *o)
    db.run("DELETE FROM cited.orders WHERE order_no <> ALL(%s)", [o[0] for o in demo.ORDERS])


def contents(parsed: Parsed, source: str) -> list[str]:
    return [p.content for p in to_passages(Document(source, parsed.title, 0, parsed.blocks))]
