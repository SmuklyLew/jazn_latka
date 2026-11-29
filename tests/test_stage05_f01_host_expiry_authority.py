"""F01-D.4: read-only host observation and scoped pending expiry."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import subprocess
import sys

import pytest

from latka_jazn.core import chatgpt_host_pending_store as store
from latka_jazn.core.chatgpt_host_recovery import recover_pending_host_request
from test_chatgpt_mcp_two_phase_protocol import _bridge
from test_stage05_f01_daemon_execution_generation_fence import _wait_for
from test_stage05_f01_execution_settlement_fence import _server
from test_stage05_f01_phase2_settlement_fence import _pending


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def _past_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "_utc_now",
                        lambda: datetime.now(timezone.utc) + timedelta(days=2))


@pytest.mark.parametrize("claimed", [False, True])
def test_expired_observation_never_changes_durable_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claimed: bool,
) -> None:
    bridge = _bridge("read-only")
    turn = bridge["turn_id"]
    digest = bridge["host_request_contract_hash"]
    store.persist_pending_host_request(tmp_path, bridge, ttl_seconds=30)
    token = store.issue_continuation_token(tmp_path, turn_id=turn, request_contract_hash=digest)
    if claimed:
        store.claim_pending_host_request(tmp_path, turn_id=turn, request_contract_hash=digest)
        store.mark_claimed_host_request_indeterminate(tmp_path, turn_id=turn, error="unknown")
    _past_deadline(monkeypatch)
    before = _snapshot(tmp_path)
    lifecycle = store.host_request_lifecycle_state(tmp_path, turn_id=turn)
    assert lifecycle["state"] == ("indeterminate" if claimed else "pending")
    assert lifecycle["ttl_elapsed"] is (not claimed)
    assert store.host_request_store_status(tmp_path)["cleanup"]["pending_expired"] == 0
    with pytest.raises(store.HostRequestStoreError, match=(
        "host_request_persistence_indeterminate" if claimed else "host_request_expired"
    )):
        store.resolve_continuation_token(tmp_path, token["continuation_token"])
    with pytest.raises(store.HostRequestStoreError):
        recover_pending_host_request(tmp_path, daemon_request_id=turn)
    assert _snapshot(tmp_path) == before
    if claimed:
        assert store.cleanup_expired_host_requests(tmp_path)["claimed_expired"] == 0
        with pytest.raises(store.HostRequestStoreError, match="persistence_indeterminate"):
            store.release_claimed_host_request(tmp_path, turn_id=turn)
        with pytest.raises(store.HostRequestStoreError, match="persistence_indeterminate"):
            store.request_host_regeneration(tmp_path, turn_id=turn, reason="retry")
        assert _snapshot(tmp_path) == before


def test_resolving_token_never_recreates_missing_secret(tmp_path: Path) -> None:
    bridge = _bridge("missing-secret")
    store.persist_pending_host_request(tmp_path, bridge)
    token = store.issue_continuation_token(
        tmp_path, turn_id=bridge["turn_id"], request_contract_hash=bridge["host_request_contract_hash"],
    )
    store._continuation_secret_path(tmp_path).unlink()
    before = _snapshot(tmp_path)
    with pytest.raises(store.HostRequestStoreError, match="continuation_secret_missing"):
        store.resolve_continuation_token(tmp_path, token["continuation_token"])
    with pytest.raises(store.HostRequestStoreError, match="continuation_secret_missing"):
        store.issue_continuation_token(
            tmp_path, turn_id=bridge["turn_id"], request_contract_hash=bridge["host_request_contract_hash"],
        )
    assert _snapshot(tmp_path) == before


def test_daemon_expiry_requires_current_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch) as first:
        job = _pending(first, monkeypatch)
        assert job.host_turn_id and job.host_request_contract_hash
        _past_deadline(monkeypatch)
        path = store._path(tmp_path, "pending", job.host_turn_id)
        before = path.read_bytes()
        assert store.cleanup_expired_host_requests(tmp_path)["pending_expired"] == 0
        with pytest.raises(store.HostRequestStoreError, match="owner_unverified"):
            store.expire_pending_host_request(
                tmp_path, turn_id=job.host_turn_id, request_contract_hash=job.host_request_contract_hash,
            )
        assert path.read_bytes() == before
        # Simulate ownership loss in the durable ledger, not an always-true verifier.
        ledger = json.loads(first._chat_state_path.read_text(encoding="utf-8"))
        ledger["execution_daemon_instance_id"] = "replacement"
        first._chat_state_path.write_text(json.dumps(ledger), encoding="utf-8")
        with first._chat_jobs_lock:
            with pytest.raises(store.HostRequestStoreError, match="owner_unverified"):
                first._expire_pending_host_job_locked(job)
        assert first._chat_execution_recovery_required
        assert path.read_bytes() == before
        assert not store._path(tmp_path, "expired", job.host_turn_id).exists()


def test_daemon_expiry_only_moves_exact_pending_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        assert job.host_turn_id and job.host_request_contract_hash
        unrelated = _bridge("unrelated")
        store.persist_pending_host_request(tmp_path, unrelated, ttl_seconds=30)
        other = store._path(tmp_path, "pending", unrelated["turn_id"])
        before = other.read_bytes()
        _past_deadline(monkeypatch)
        with server._chat_jobs_lock:
            result = server._expire_pending_host_job_locked(job)
        assert result["state"] == "expired"
        assert other.read_bytes() == before
        with pytest.raises(store.HostRequestStoreError, match="host_request_expired"):
            store.claim_pending_host_request(
                tmp_path, turn_id=job.host_turn_id, request_contract_hash=job.host_request_contract_hash,
            )


@pytest.mark.parametrize("after_move", [False, True])
def test_expiry_rename_failure_preserves_single_authoritative_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, after_move: bool,
) -> None:
    bridge = _bridge("rename-fault")
    turn = bridge["turn_id"]
    digest = bridge["host_request_contract_hash"]
    store.persist_pending_host_request(tmp_path, bridge, ttl_seconds=30)
    _past_deadline(monkeypatch)
    original = store._replace_path

    def fail(source: Path, destination: Path) -> None:
        if source == store._path(tmp_path, "pending", turn):
            if after_move:
                original(source, destination)
            raise OSError("synthetic expiry rename failure")
        original(source, destination)

    with monkeypatch.context() as fault:
        fault.setattr(store, "_replace_path", fail)
        with pytest.raises(OSError, match="synthetic expiry"):
            store.expire_pending_host_request(tmp_path, turn_id=turn, request_contract_hash=digest)
    assert store.host_request_lifecycle_state(tmp_path, turn_id=turn)["state"] == (
        "expired" if after_move else "pending"
    )
    assert sum(store._path(tmp_path, state, turn).is_file()
               for state in ("pending", "claimed", "consumed", "expired")) == 1
    with pytest.raises(store.HostRequestStoreError, match="host_request_expired"):
        store.claim_pending_host_request(tmp_path, turn_id=turn, request_contract_hash=digest)

_CLAIM_PROBE = """
from pathlib import Path
import sys
import time
from latka_jazn.core import chatgpt_host_pending_store as store

root, turn, digest = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
with store._host_turn_mutation_guard(root, turn):
    (root / "claim-probe-ready").touch()
    deadline = time.monotonic() + 30
    while not (root / "claim-probe-release").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("claim barrier")
        time.sleep(0.01)
    store.claim_pending_host_request(root, turn_id=turn, request_contract_hash=digest)
"""


def test_expiry_and_claim_serialize_across_processes(tmp_path: Path) -> None:
    bridge = _bridge("claim-race")
    turn = bridge["turn_id"]
    digest = bridge["host_request_contract_hash"]
    store.persist_pending_host_request(tmp_path, bridge, ttl_seconds=3600)
    future = datetime.now(timezone.utc) + timedelta(days=2)
    child = subprocess.Popen([sys.executable, "-X", "utf8", "-c",
                              _CLAIM_PROBE, str(tmp_path), turn, digest])
    try:
        _wait_for(tmp_path / "claim-probe-ready")
        with pytest.raises(store.HostRequestStoreError, match="host_request_mutation_lock_failed"):
            store.expire_pending_host_request(
                tmp_path, turn_id=turn, request_contract_hash=digest, now=future,
            )
        assert store.host_request_lifecycle_state(tmp_path, turn_id=turn)["state"] == "pending"
        (tmp_path / "claim-probe-release").touch()
        assert child.wait(timeout=30) == 0
        path = store._path(tmp_path, "claimed", turn)
        before = path.read_bytes()
        result = store.expire_pending_host_request(
            tmp_path, turn_id=turn, request_contract_hash=digest, now=future,
        )
        assert result["state"] == "claimed"
        assert path.read_bytes() == before
        assert not store._path(tmp_path, "expired", turn).exists()
        assert not store._path(tmp_path, "pending", turn).exists()
    finally:
        if child.poll() is None:
            (tmp_path / "claim-probe-release").touch()
            child.terminate()
            child.wait(timeout=15)
