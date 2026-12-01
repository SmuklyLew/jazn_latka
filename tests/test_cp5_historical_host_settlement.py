"""Synthetic historical-format records: no private data or historical runtime execution.

The v109 (9a45016cba7525afbed0e513663b2f11a3718f28) and v116.0.33
(4f54eef75c578af93dc622191ae134b467859589) canonical writers passed the
phase-1 hash into prepared_projection.client_context. Historical bindings
did not require daemon_instance_id; one-shot bindings omit daemon_request_id.
The fixtures reproduce these binding differences, not old production records.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from latka_jazn.core import chatgpt_host_pending_store as store
from tests.test_finalization_crash_atomicity import _request, _finalize
from tests.test_finalization_projection_recovery import _records, _recover


@pytest.mark.parametrize("runtime_version", [
    "16.3.25.5.109-engine-lifecycle-finalization-decomposition-convergence",
    "16.3.25.5.116.0.33-chatgpt-host-continuity",
])
@pytest.mark.parametrize("daemon_bound", [True, False])
def test_historical_binding_readable_without_rehashing_or_replay(
    tmp_path: Path, runtime_version: str, daemon_bound: bool,
) -> None:
    reply = _request(tmp_path)
    result, errors = _finalize(tmp_path, reply)
    assert result is not None and not errors
    path = next(tmp_path.rglob("consumed/*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    binding = record["binding"]
    binding["runtime_version"] = runtime_version
    binding.pop("daemon_instance_id", None)
    if daemon_bound:
        binding["daemon_request_id"] = "synthetic-historical-request"
    else:
        binding.pop("daemon_request_id", None)
    # Construct the synthetic fixture with the old writer's exact JSON hash
    # recipe; no production migration or recomputation by the recovery reader.
    original_hash = hashlib.sha256(json.dumps(
        binding, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    record["request_contract_hash"] = original_hash
    record["generation_context"]["daemon_request_id"] = binding.get("daemon_request_id", "")
    record["final_visible_capture"]["prepared_projection"]["client_context"]["host_request_contract_hash"] = original_hash
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()
    count = len(_records(tmp_path))
    for _ in range(2):
        restored = store.read_committed_host_request(tmp_path, turn_id=reply["turn_id"])
        assert restored == record
        assert restored["binding"]["runtime_version"] == runtime_version
        with pytest.raises(store.HostRequestStoreError, match="host_request_replay_detected"):
            store.claim_pending_host_request(tmp_path, turn_id=reply["turn_id"], request_contract_hash=original_hash)
    assert path.read_bytes() == before
    assert len(_records(tmp_path)) == count
    assert not list(tmp_path.rglob("pending/*.json"))
    assert not list(tmp_path.rglob("claimed/*.json"))


@pytest.mark.parametrize("bad_hash", [None, "", "f" * 63, "ą" * 64, "G" * 64])
def test_malformed_stored_binding_hash_rejected_without_state_change(
    tmp_path: Path, bad_hash: str | None,
) -> None:
    reply = _request(tmp_path)
    path = next(tmp_path.rglob("pending/*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    record["request_contract_hash"] = bad_hash
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()
    error = "stored_host_request_binding_invalid" if bad_hash is None else "stored_host_request_binding_hash_mismatch"
    with pytest.raises(store.HostRequestStoreError, match=error):
        store.claim_pending_host_request(tmp_path, turn_id=reply["turn_id"],
                                         request_contract_hash=reply["host_request_contract_hash"])
    assert path.read_bytes() == before
    assert not list(tmp_path.rglob("claimed/*.json"))


@pytest.mark.parametrize("context", [{}, {"host_request_contract_hash": "0" * 64}])
def test_missing_or_foreign_projection_hash_cannot_be_repaired_by_replay(
    tmp_path: Path, context: dict[str, str],
) -> None:
    reply = _request(tmp_path)
    result, errors = _finalize(tmp_path, reply)
    assert result is not None and not errors
    path = next(tmp_path.rglob("consumed/*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    record["final_visible_capture"]["prepared_projection"]["client_context"] = context
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()
    count = len(_records(tmp_path))
    with pytest.raises(store.HostRequestStoreError, match="committed_host_request_projection_binding_mismatch"):
        _recover(tmp_path, reply["turn_id"])
    replay, errors = _finalize(tmp_path, reply)
    assert replay is None and errors == ["host_request:host_request_replay_detected"]
    assert path.read_bytes() == before
    assert len(_records(tmp_path)) == count
