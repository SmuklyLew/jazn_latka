"""CP5: verify recovery-only publication and real abrupt SQLite child exit."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from latka_jazn.core.epistemic_decision_ledger import EpistemicDecisionLedger
from latka_jazn.core.finalization_projection_recovery import append_epistemic_projection_once
from latka_jazn.memory.event_ledger import LedgerAppendResult, RuntimeEventLedger
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction
from tests.test_memory_tier_store import short_record
from tests.test_finalization_crash_atomicity import _request, _finalize
from tests.test_finalization_projection_recovery import _records, _recover


def test_missing_event_bytes_cannot_be_certified_by_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reply = _request(tmp_path)
    original = RuntimeEventLedger.append_event
    def phantom(ledger, event_type, **kwargs):
        if event_type == "final_visible_assistant_reply":
            return LedgerAppendResult(str(ledger.runtime_events_path), "synthetic-phantom",
                                      event_type, "a" * 64, 10)
        return original(ledger, event_type, **kwargs)
    with monkeypatch.context() as fault:
        fault.setattr(RuntimeEventLedger, "append_event", phantom)
        result, errors = _finalize(tmp_path, reply)
    assert result is not None and not errors
    assert result["host_visible_reply_capture"]["projection_status"] == "pending_recovery"
    committed = next(tmp_path.rglob("consumed/*.json"))
    before = committed.read_bytes()
    for _ in range(2):
        recovered = _recover(tmp_path, reply["turn_id"])
        assert recovered["acceptance_state"] == "already_committed"
        assert recovered["capture"]["projection_status"] == "published"
    assert committed.read_bytes() == before
    rows = _records(tmp_path)
    assert len([r for r in rows if r.get("event_type") == "final_visible_assistant_reply"]) == 1
    assert len([r for r in rows if r.get("role") == "assistant"]) == 1
    replay, errors = _finalize(tmp_path, reply)
    assert replay is None and errors == ["host_request:host_request_replay_detected"]


def test_epistemic_recovery_refuses_trace_conflict_for_existing_turn(tmp_path: Path) -> None:
    capture = {"turn_id": "synthetic-turn", "trace_id": "trace-original", "epistemic_claims": [
        {"kind": "runtime_state", "status": "grounded", "matched_text": "synthetic", "reason": "evidence"}]}
    path = tmp_path / "epistemic.sqlite3"
    with EpistemicDecisionLedger(path) as ledger:
        first = append_epistemic_projection_once(ledger, capture)
    with EpistemicDecisionLedger(path) as ledger:
        with pytest.raises(ValueError, match="epistemic_projection_trace_conflict"):
            append_epistemic_projection_once(ledger, {**capture, "trace_id": "trace-foreign"})
        assert ledger.con.execute("SELECT COUNT(*) FROM epistemic_decisions").fetchone()[0] == 1
        assert append_epistemic_projection_once(ledger, capture)[0]["entry_sha256"] == first[0]["entry_sha256"]
        assert ledger.validate_chain()["ok"] is True


@pytest.mark.parametrize("field,value", [("turn_id", ""), ("trace_id", "x" * 161)])
def test_epistemic_recovery_refuses_lossy_lineage(tmp_path: Path, field: str, value: str) -> None:
    capture = {"turn_id": "turn", "trace_id": "trace", "epistemic_claims": [{"kind": "test"}]}
    capture[field] = value
    with EpistemicDecisionLedger(tmp_path / "epistemic.sqlite3") as ledger:
        with pytest.raises(ValueError, match="epistemic_projection_lineage_invalid"):
            append_epistemic_projection_once(ledger, capture)
        assert ledger.con.execute("SELECT COUNT(*) FROM epistemic_decisions").fetchone()[0] == 0


@pytest.mark.parametrize("crash_before_commit", [True, False])
def test_memory_transaction_recovers_after_real_child_exit(tmp_path: Path, crash_before_commit: bool) -> None:
    database = tmp_path / "synthetic-tiers.sqlite3"
    with MemoryTierStore(database) as store:
        store.save_record(short_record("synthetic baseline"))
    root = Path(__file__).resolve().parents[1]
    code = """
import os
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from tests.test_memory_tier_store import short_record
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction
with MemoryTierStore(Path(sys.argv[2])) as store:
    tx = TurnMemoryTransaction(store)
    tx.stage_record(short_record("synthetic child record"))
    tx.stage_outbox(event_type="memory.test", aggregate_id="synthetic-turn",
                    payload={"value": 1}, idempotency_key="synthetic-turn:test")
    if sys.argv[3] == "before":
        tx.stage_before_commit_hook(lambda: os._exit(73))
    assert tx.commit().committed
    os._exit(74)
"""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("JAZN_", "LATKA_", "PYTHON", "PYTEST_"))}
    env.update(JAZN_MEMORY_MODE="off", JAZN_MEMORY_ROOT=str(tmp_path / "synthetic-memory"),
               JAZN_DEPENDENCY_AUTOBOOTSTRAP="0", PIP_NO_INDEX="1")
    child = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", code, str(root), str(database),
                            "before" if crash_before_commit else "after"],
                           cwd=root, env=env, capture_output=True, timeout=60, check=False)
    assert child.returncode == (73 if crash_before_commit else 74), child.stderr.decode("utf-8", "replace")
    with MemoryTierStore(database) as store:
        stats = store.stats()
        assert stats["memory_records"] == (1 if crash_before_commit else 2)
        assert stats["memory_evidence"] == (2 if crash_before_commit else 4)
        assert stats["memory_outbox"] == (0 if crash_before_commit else 1)
        assert store.validate()["ok"] is True
        tx = TurnMemoryTransaction(store)
        tx.stage_record(short_record("synthetic child record"))
        tx.stage_outbox(event_type="memory.test", aggregate_id="synthetic-turn",
                        payload={"value": 1}, idempotency_key="synthetic-turn:test")
        assert tx.commit().committed
        assert store.stats()["memory_records"] == 2
        assert store.stats()["memory_evidence"] == 4
        assert store.stats()["memory_outbox"] == 1
        assert store.validate()["ok"] is True
