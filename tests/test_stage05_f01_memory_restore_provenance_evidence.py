"""Actual tier record and source-link consistency, not external truth claims."""
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.tools.memory_restore_provenance_evidence import audit_closed_record_provenance
from test_memory_cloud_sync import _stage_runtime_event


@pytest.fixture
def memory(tmp_path: Path):
    path = tmp_path / "memory.sqlite3"
    with MemoryTierStore(path) as store:
        _, short_id = _stage_runtime_event(store)
    return path, short_id


def test_canonical_records_and_source_links_are_checked(memory):
    path, _ = memory
    before = path.read_bytes()
    result = audit_closed_record_provenance(path)
    assert result["counts"]["local_source_bindings_verified"] == 2
    assert result["counts"]["orphan_source_rows"] == 0
    assert not result["external_source_bytes_verified"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("damage", ["content", "source_id", "missing_source", "orphan_source"])
def test_changed_content_or_source_bindings_are_not_accepted(memory, damage):
    path, short_id = memory
    with closing(sqlite3.connect(path)) as con:
        if damage == "content":
            con.execute("UPDATE memory_records SET content='different' WHERE memory_id=?", (short_id,))
        elif damage == "source_id":
            con.execute("UPDATE memory_evidence SET source_id='different' WHERE memory_id=?", (short_id,))
        elif damage == "missing_source":
            con.execute("DELETE FROM memory_evidence WHERE memory_id=?", (short_id,))
        else:
            con.execute("PRAGMA foreign_keys=OFF")
            con.execute("UPDATE memory_evidence SET memory_id='orphan' WHERE memory_id=?", (short_id,))
        con.commit()
    result = audit_closed_record_provenance(path)
    assert result["counts"]["record_or_source_binding_conflict"] == 1
    assert result["counts"]["orphan_source_rows"] == (1 if damage == "orphan_source" else 0)
    assert not result["history_continuity_verified"] and not result["publication_allowed"]
