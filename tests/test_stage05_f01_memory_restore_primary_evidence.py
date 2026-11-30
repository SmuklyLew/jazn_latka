"""Real original JSON, canonical L0 import and tier records, no private data."""
from contextlib import closing
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import zlib

import pytest

from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.source_archive_gateway import SourceArchiveGateway
from latka_jazn.tools.chat_export_importer import ChatExportImporter
from latka_jazn.tools.chat_export_reader import build_conversation_graph
from latka_jazn.tools.memory_restore_primary_evidence import (
    PrimarySourceEvidenceError, ReviewedChatSource, audit_reviewed_chat_source,
)
from test_chat_export_pipeline import conversation
from test_memory_cloud_sync import _record_pair


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def source_bundle(tmp_path: Path):
    original, archive, tier = (tmp_path / name for name in ("conversations.json", "l0.sqlite3", "tier.sqlite3"))
    original.write_text(json.dumps([conversation()], ensure_ascii=False), encoding="utf-8")
    imported = ChatExportImporter().import_one(original, archive)
    assert imported.ok
    with SourceArchiveGateway(archive) as gateway:
        evidence = gateway.context_for_node("conv-1", "assistant-a").to_evidence()
    _, short = _record_pair("Synthetic derived record, not an original quote")
    with MemoryTierStore(tier) as store:
        store.save_record(replace(short, evidence=(evidence,)))
    return original, archive, tier


def _review(bundle):
    return ReviewedChatSource(*(_hash(path) for path in bundle))


def _audit(bundle):
    return audit_reviewed_chat_source(*bundle, review=_review(bundle))


def test_original_actual_payload_and_alternate_branch_verified(source_bundle):
    before = tuple(path.read_bytes() for path in source_bundle)
    result = _audit(source_bundle)
    assert result["counts"] == {"verified_chat_links": 1}
    assert result["verified_conversations"] == 1
    assert result["reviewed_chat_links_verified"]
    assert not result["all_primary_sources_verified"] and not result["publication_allowed"]
    assert _audit(source_bundle) == result
    assert tuple(path.read_bytes() for path in source_bundle) == before
    assert "Synthetic derived record" not in json.dumps(result)


def test_original_review_cannot_be_substituted(source_bundle):
    review = _review(source_bundle)
    source_bundle[0].write_text("[]", encoding="utf-8")
    with pytest.raises(PrimarySourceEvidenceError, match="review_conflict"):
        audit_reviewed_chat_source(*source_bundle, review=review)


def _remove_archive_node_for_test(con: sqlite3.Connection, original: Path, *,
                                  conversation_id: str, node_id: str) -> None:
    """Remove a synthetic node, leaving the original source commitments intact."""
    assert con.execute("PRAGMA foreign_keys").fetchone() == (1,)
    source = json.loads(original.read_text(encoding="utf-8-sig"))
    graphs = [build_conversation_graph(item) for item in source if item.get("id") == conversation_id]
    assert len(graphs) == 1
    node = graphs[0].node_index()[node_id]
    assert node.text
    key = (conversation_id, node_id)
    indexed = con.execute(
        "SELECT rowid,text_sha256 FROM fts_docs WHERE conversation_id=? AND node_id=?", key,
    ).fetchall()
    assert len(indexed) == 1
    rowid, text_sha256 = indexed[0]
    assert text_sha256 == node.text_sha256
    # FTS5 contentless tables require the exact original indexed text.
    phrase = '"' + node.text.replace('"', '""') + '"'
    assert con.execute(
        "SELECT rowid FROM message_fts WHERE message_fts MATCH ? AND rowid=?", (phrase, rowid),
    ).fetchall() == [(rowid,)]
    con.execute("INSERT INTO message_fts(message_fts,rowid,text) VALUES('delete',?,?)",
                (rowid, node.text))
    assert con.execute("DELETE FROM fts_docs WHERE conversation_id=? AND node_id=?", key).rowcount == 1
    con.execute("DELETE FROM message_assets WHERE conversation_id=? AND node_id=?", key)
    assert con.execute("DELETE FROM nodes WHERE conversation_id=? AND node_id=?", key).rowcount == 1
    assert con.execute("SELECT rowid FROM message_fts WHERE message_fts MATCH ? AND rowid=?",
                       (phrase, rowid)).fetchall() == []
    assert con.execute("SELECT rowid FROM fts_docs WHERE conversation_id=? AND node_id=?", key).fetchall() == []
    assert con.execute("SELECT asset_pointer FROM message_assets WHERE conversation_id=? AND node_id=?",
                       key).fetchall() == []
    assert con.execute("SELECT node_id FROM nodes WHERE conversation_id=? AND node_id=?", key).fetchall() == []
    con.execute("INSERT INTO message_fts(message_fts) VALUES('integrity-check')")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("damage", ["payload", "node_hash", "branch", "missing_node", "import"])
def test_even_reviewed_database_bytes_need_actual_cross_store_content(source_bundle, damage):
    original, archive, tier = source_bundle
    source_before, tier_before = original.read_bytes(), tier.read_bytes()
    with closing(sqlite3.connect(archive)) as con:
        con.execute("PRAGMA foreign_keys=ON")
        assert con.execute("PRAGMA foreign_keys").fetchone() == (1,)
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        if damage == "payload":
            payload = conversation()
            payload["mapping"]["assistant-a"]["message"]["content"]["parts"] = ["Tampered"]
            raw = json.dumps(payload).encode()
            compressed = zlib.compress(raw)
            con.execute("UPDATE conversations SET payload_blob=?,payload_size_uncompressed=?,payload_size_compressed=?",
                        (compressed, len(raw), len(compressed)))
            expected = "archive_payload_conflict"
        elif damage == "import":
            con.execute("UPDATE import_sources SET status='failed'")
            expected = "import_unverified"
        else:
            if damage == "node_hash":
                con.execute("UPDATE nodes SET text_sha256=? WHERE node_id='assistant-a'", ("a" * 64,))
            elif damage == "branch":
                con.execute("UPDATE nodes SET parent_node_id='assistant-b' WHERE node_id='assistant-a'")
            else:
                _remove_archive_node_for_test(con, original, conversation_id="conv-1", node_id="assistant-a")
                assert con.execute("SELECT node_id FROM nodes WHERE conversation_id=? AND node_id=?",
                                   ("conv-1", "assistant-b")).fetchone() == ("assistant-b",)
            expected = "archive_node_conflict"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.commit()
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    assert original.read_bytes() == source_before
    assert tier.read_bytes() == tier_before
    before = tuple(path.read_bytes() for path in source_bundle)
    with pytest.raises(PrimarySourceEvidenceError, match=expected):
        _audit(source_bundle)
    assert tuple(path.read_bytes() for path in source_bundle) == before


def test_primary_evidence_rejects_orphaned_fts_document(source_bundle):
    _, archive, _ = source_bundle
    with closing(sqlite3.connect(archive)) as con:
        # Deliberately corrupt only this isolated synthetic fixture.
        con.execute("PRAGMA foreign_keys=OFF")
        assert con.execute("PRAGMA foreign_keys").fetchone() == (0,)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        key = ("conv-1", "assistant-a")
        assert con.execute("SELECT rowid FROM fts_docs WHERE conversation_id=? AND node_id=?",
                           key).fetchone() is not None
        assert con.execute("DELETE FROM nodes WHERE conversation_id=? AND node_id=?", key).rowcount == 1
        con.commit()
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        violations = con.execute("PRAGMA foreign_key_check").fetchall()
        assert any(row[0] == "fts_docs" and row[2] == "nodes" for row in violations)
    before = tuple(path.read_bytes() for path in source_bundle)
    with pytest.raises(PrimarySourceEvidenceError, match=r"^primary_source_database_integrity$"):
        _audit(source_bundle)
    assert tuple(path.read_bytes() for path in source_bundle) == before


def test_source_index_is_not_a_substitute_for_original(source_bundle):
    _, _, tier = source_bundle
    with closing(sqlite3.connect(tier)) as con:
        con.execute("DELETE FROM memory_evidence")
        con.commit()
    with pytest.raises(PrimarySourceEvidenceError, match="tier_binding"):
        _audit(source_bundle)


def test_primary_evidence_rejects_sidecar(source_bundle):
    path = source_bundle[1]
    path.with_name(path.name + "-wal").write_bytes(b"synthetic stale sidecar")
    with pytest.raises(PrimarySourceEvidenceError, match="sidecar_unverified"):
        _audit(source_bundle)


def test_duplicate_json_keys_are_rejected(source_bundle):
    original, _, _ = source_bundle
    original.write_text('[{"id":"one","id":"two","mapping":{}}]', encoding="utf-8")
    with pytest.raises(PrimarySourceEvidenceError, match="duplicate_json_key"):
        _audit(source_bundle)


@pytest.mark.parametrize("damage", ["excerpt", "cross_branch", "wrong_import", "source_name"])
def test_well_formed_record_with_false_source_link_is_rejected(source_bundle, damage):
    original, archive, tier = source_bundle
    with SourceArchiveGateway(archive) as gateway:
        evidence = gateway.context_for_node("conv-1", "assistant-a").to_evidence()
    if damage == "excerpt":
        evidence = replace(evidence, exact_excerpt_sha256="b" * 64)
        expected = "excerpt_conflict"
    elif damage == "cross_branch":
        evidence = replace(evidence, node_ids=("root", "user", "assistant-b", "assistant-a"))
        expected = "excerpt_branch"
    elif damage == "source_name":
        evidence = replace(evidence, metadata={**evidence.metadata, "source_name": "other.json"})
        expected = "excerpt_conflict"
    else:
        evidence = replace(evidence, source_id="other-import")
        expected = "import_binding"
    wrong_tier = tier.parent / "wrong.sqlite3"
    _, short = _record_pair("Synthetic derived record with false evidence")
    with MemoryTierStore(wrong_tier) as store:
        store.save_record(replace(short, evidence=(evidence,)))
    with pytest.raises(PrimarySourceEvidenceError, match=expected):
        _audit((original, archive, wrong_tier))
