from concurrent.futures import ThreadPoolExecutor

import pytest
from cited_engine import Block
from conftest import WordEmbedder

from bot import db as dbm
from bot import demo, library
from bot.db import Conflict, NotFound, WorkspaceStore
from bot.parsing import Parsed, read

E = WordEmbedder()


def policy_v3():
    return read((demo.FILES / demo.NEWER_POLICY).read_bytes(), demo.NEWER_POLICY)


def note(title="Note", text="We wash every tent."):
    return Parsed(title, None, [Block(text)])


def opened_items(db, ws):
    return next(p for p in WorkspaceStore(db, ws).search(E.question("return opened"), 40)
                if p.heading == "3. Opened items")


def test_uploading_a_newer_policy_replaces_the_old_one_in_that_sandbox_only(db, sandbox):
    old = opened_items(db, sandbox)
    assert old.version == 2 and "14 days" in old.text
    saved = library.add(db, E, sandbox, policy_v3(), demo.NEWER_POLICY)
    assert (saved["version"], saved["replaced"]) == (3, 2)
    found = WorkspaceStore(db, sandbox).search(E.question("return opened"), 100)
    assert {p.version for p in found if p.title == "Returns Policy"} == {3}
    assert "30 days" in opened_items(db, sandbox).text
    assert opened_items(db, db.shop()).version == 2  # the shop didn't change
    # an older answer can still open what it cited
    assert "14 days" in str(db.document(sandbox, old.document_id, 2)["passages"])


def test_a_document_can_replace_one_with_another_title(db, sandbox):
    target = next(d for d in db.documents(sandbox) if d["title"] == "Shipping FAQ")
    saved = library.add(db, E, sandbox, note("Delivery 2027"), "d.html", replaces=target["id"])
    assert (saved["title"], saved["version"], saved["id"]) == ("Shipping FAQ", 2, target["id"])
    assert len(db.documents(sandbox)) == 4


def test_one_sandbox_cannot_see_replace_or_open_anothers_documents(db, sandbox):
    other = db.new_sandbox()["id"]
    mine = library.add(db, E, sandbox, note("Private plan"), "p.html")
    assert "Private plan" not in [d["title"] for d in db.documents(other)]
    assert "Private plan" not in [
        p.title for p in WorkspaceStore(db, other).search(E.question("wash tent"), 100)]
    with pytest.raises(NotFound):
        db.document(other, mine["id"], 1)
    with pytest.raises(NotFound):
        library.add(db, E, other, note(), "n.html", replaces=mine["id"])


def test_two_uploads_at_once_become_two_versions(db, sandbox):
    with ThreadPoolExecutor(4) as ex:
        saved = list(ex.map(lambda i: library.add(db, E, sandbox, note(text=f"tent {i}"), "n"),
                            range(4)))
    assert sorted(s["version"] for s in saved) == [1, 2, 3, 4]
    found = WorkspaceStore(db, sandbox).search(E.question("tent"), 100)
    assert [p.version for p in found if p.title == "Note"] == [4]


def test_a_failed_upload_changes_nothing(db, sandbox, monkeypatch):
    monkeypatch.setattr(dbm, "to_pgvector", lambda v: "broken")
    before = db.documents(sandbox)
    with pytest.raises(Exception, match="vector"):
        library.add(db, E, sandbox, policy_v3(), "p.pdf")
    monkeypatch.undo()
    assert db.documents(sandbox) == before and opened_items(db, sandbox).version == 2


def test_a_sandbox_has_limits(db, sandbox, monkeypatch):
    monkeypatch.setattr(dbm, "MAX_DOCUMENTS", 4)
    with pytest.raises(Conflict, match="up to 4 documents"):
        library.add(db, E, sandbox, note(), "n.html")
    library.add(db, E, sandbox, policy_v3(), "p.pdf")  # a new version is still fine
    monkeypatch.setattr(dbm, "MAX_PASSAGES", 10)
    with pytest.raises(Conflict, match="no room"):
        library.add(db, E, sandbox, policy_v3(), "p.pdf")


def test_an_expired_sandbox_is_gone_at_once_and_then_deleted(db):
    ws = db.new_sandbox()["id"]
    conv = db.new_conversation(ws, "web")
    db.run("UPDATE cited.workspaces SET expires_at = now() - interval '1 second' WHERE id = %s", ws)
    with pytest.raises(NotFound):
        db.workspace(ws)
    with pytest.raises(NotFound):
        db.conversation(conv)
    assert db.delete_expired() >= 1
    assert not db.all("SELECT 1 FROM cited.documents WHERE workspace_id = %s", ws)
    assert len(db.documents(db.shop())) == 4


def test_setting_up_the_shop_twice_changes_nothing(db):
    before = db.documents(db.shop())
    library.seed(db, E)
    assert db.documents(db.shop()) == before
