"""F01-D.4 CP4: first durable owner is independent of dialogue admission."""
from pathlib import Path
import json
import subprocess
import sys
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied, check_background_authority
from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from test_stage05_f01_daemon_execution_generation_fence import _wait_for
from test_stage05_f01_execution_settlement_fence import _server, _submit


def _assert_empty_owner(server: daemon.JaznDaemonServer) -> None:
    assert server._chat_authority_claimed
    assert not server._chat_execution_recovery_required
    ledger = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
    witness = json.loads(server._chat_ledger_guard_path.read_text(encoding="utf-8"))
    assert ledger["persistence_contract"] == "daemon_chat_recovery_metadata/v2"
    assert ledger["execution_daemon_instance_id"] == server.daemon_instance_id
    assert ledger["admission_identity_witness_required"] is True
    assert ledger["active_worker_generation"] == 0
    assert ledger["jobs"] == []
    assert witness == admission_identity_witness([])
    assert server.chat_jobs == {}
    assert server._chat_queue.empty()
    assert server.chat_job_summary()["submitted_total"] == 0


def test_active_bootstrap_without_dialogue_and_empty_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as first:
        _assert_empty_owner(first)
        assert first.rest_cycle_controller is not None
        with first._background_authority.scope("memory_sync", resources=(first.config.memory_tier_db_path,)):
            check_background_authority()
        original_owner = first.daemon_instance_id
        witness = first._chat_ledger_guard_path.read_bytes()
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as second:
        _assert_empty_owner(second)
        assert second.daemon_instance_id != original_owner
        assert second._chat_ledger_guard_path.read_bytes() == witness
        assert second.rest_cycle_controller is not None
        with second._background_authority.scope("memory_sync", resources=(second.config.memory_tier_db_path,)):
            check_background_authority()


def test_bootstrap_migrates_known_empty_legacy_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = tmp_path / "workspace_runtime"
    workspace.mkdir()
    ledger = workspace / "daemon_chat_jobs.json"
    ledger.write_text(json.dumps({
        "persistence_contract": "daemon_chat_recovery_metadata/v1",
        "contains_user_text": False, "jobs": [],
    }), encoding="utf-8")
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        _assert_empty_owner(server)
        assert server.rest_cycle_controller is not None


def test_active_restart_preserves_admitted_identity_without_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as first:
        job, created, error = _submit(first, "cp4-existing")
        assert job is not None and created and error is None
        before = json.loads(first._chat_state_path.read_text(encoding="utf-8"))["jobs"][0]
        witness = first._chat_ledger_guard_path.read_bytes()
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as successor:
        assert successor._chat_authority_claimed
        assert not successor._chat_execution_recovery_required
        ledger = json.loads(successor._chat_state_path.read_text(encoding="utf-8"))
        assert ledger["execution_daemon_instance_id"] == successor.daemon_instance_id
        assert len(ledger["jobs"]) == 1
        after = ledger["jobs"][0]
        assert after["request_id"] == before["request_id"]
        assert after["request_fingerprint"] == before["request_fingerprint"]
        assert after["admission_owner_sha256"] == before["admission_owner_sha256"]
        assert successor._chat_ledger_guard_path.read_bytes() == witness
        assert successor._chat_queue.empty()
        duplicate, created, error = _submit(successor, "cp4-existing")
        assert duplicate is not None and not created and error is None
        assert successor._chat_queue.empty()


def test_passive_constructor_preserves_first_admission_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch) as first:
        with _server(tmp_path, monkeypatch) as stale:
            assert first._chat_recovery_snapshot == stale._chat_recovery_snapshot == (None, None)
            assert not first._chat_state_path.exists()
            assert not first._chat_ledger_guard_path.exists()
            assert first.rest_cycle_controller is None
            assert not first.config.rest_cycle_db_path.exists()
            assert first._establish_background_owner()
            _assert_empty_owner(first)
            before = first._chat_state_path.read_bytes()
            witness = first._chat_ledger_guard_path.read_bytes()
            assert not stale._establish_background_owner()
            assert stale._chat_execution_recovery_required
            assert not stale._chat_authority_claimed
            assert first._chat_state_path.read_bytes() == before
            assert first._chat_ledger_guard_path.read_bytes() == witness
            assert stale._chat_queue.empty()


@pytest.mark.parametrize("damage", ["ledger", "witness", "both", "owner_header"])
def test_established_history_cannot_be_replaced_by_virgin_bootstrap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as first:
        _assert_empty_owner(first)
        ledger, witness = first._chat_state_path, first._chat_ledger_guard_path
        assert first._background_authority._path("rest_maintenance").is_file()
    if damage in {"ledger", "both"}:
        ledger.unlink()
    if damage in {"witness", "both"}:
        witness.unlink()
    if damage == "owner_header":
        payload = json.loads(ledger.read_text(encoding="utf-8"))
        payload.pop("execution_daemon_instance_id")
        ledger.write_text(json.dumps(payload), encoding="utf-8")
    before = {path: path.read_bytes() if path.exists() else None for path in (ledger, witness)}
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as second:
        assert not second._chat_authority_claimed
        assert second._chat_execution_recovery_required
        assert second.rest_cycle_controller is None
        with pytest.raises(BackgroundAuthorityDenied):
            with second._background_authority.scope("memory_sync", resources=(second.config.memory_tier_db_path,)):
                pytest.fail("unverified owner issued grant")
        assert "daemon_background_owner_not_ready" in second.lite_status_payload()["readiness_reasons"]
        assert second._chat_queue.empty()
    assert {path: path.read_bytes() if path.exists() else None for path in before} == before


@pytest.mark.parametrize("fault", ["before_witness", "after_witness", "before_ledger", "after_ledger", "wrong_readback"])
def test_bootstrap_publication_fault_never_authorizes_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    original = daemon.write_json_atomic
    name = "daemon_chat_jobs.admission-established" if fault.endswith("witness") else "daemon_chat_jobs.json"

    def inject(path: Path, payload: dict[str, Any], *, durable: bool = False) -> None:
        if path.name != name:
            original(path, payload, durable=durable)
            return
        if fault.startswith("before"):
            raise OSError("synthetic before bootstrap publication")
        if fault == "wrong_readback":
            original(path, {**payload, "execution_daemon_instance_id": "unexpected-owner"}, durable=durable)
            return
        original(path, payload, durable=durable)
        raise OSError("synthetic after bootstrap publication")

    with monkeypatch.context() as patch:
        patch.setattr(daemon, "write_json_atomic", inject)
        with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
            assert not server._chat_authority_claimed
            assert server._chat_execution_recovery_required
            assert server.rest_cycle_controller is None
            assert not server.config.rest_cycle_db_path.exists()
            assert not server._background_authority._path("rest_maintenance").exists()
            assert server._chat_queue.empty()
            ledger, witness = server._chat_state_path, server._chat_ledger_guard_path
            assert ledger.exists() is (fault in {"after_ledger", "wrong_readback"})
            assert witness.exists() is (fault != "before_witness")
            with pytest.raises(BackgroundAuthorityDenied):
                with server._background_authority.scope("memory_sync", resources=(server.config.memory_tier_db_path,)):
                    pytest.fail("ambiguous owner issued grant")
    before = {path: path.read_bytes() if path.exists() else None for path in (ledger, witness)}
    if fault in {"after_witness", "before_ledger"}:
        with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as successor:
            assert successor._chat_execution_recovery_required
            assert not successor._chat_authority_claimed
        assert {path: path.read_bytes() if path.exists() else None for path in before} == before
    elif fault in {"before_witness", "after_ledger"}:
        # A new owner may independently verify an intact pair, or a genuinely
        # virgin workspace. The failed original instance never receives ACK.
        with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as successor:
            _assert_empty_owner(successor)


_BOOTSTRAP_PROBE = """
from pathlib import Path
import json
import sys
import time
from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_daemon import JaznDaemonServer, JaznDaemonHandler
root, label = Path(sys.argv[1]), sys.argv[2]
config = JaznConfig(root=root, memory_mode="off", rest_cycle_enabled=False)
server = JaznDaemonServer(("127.0.0.1", 0), JaznDaemonHandler, config=config,
    marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
    hard_worker_process_isolation=False)
try:
    assert server._chat_recovery_snapshot == (None, None)
    (root / (label + ".ready")).touch()
    deadline = time.monotonic() + 30
    while not (root / "bootstrap.release").exists():
        if time.monotonic() > deadline:
            raise TimeoutError("bootstrap barrier")
        time.sleep(0.01)
    claimed = server._establish_background_owner()
    assert server._chat_queue.empty()
    (root / (label + ".result")).write_text(json.dumps({
        "claimed": claimed, "instance": server.daemon_instance_id,
        "recovery_required": server._chat_execution_recovery_required,
    }), encoding="utf-8")
finally:
    server.close_sessions()
    server.server_close()
"""


def test_two_processes_cannot_bootstrap_same_virgin_snapshot(tmp_path: Path) -> None:
    children: list[subprocess.Popen[bytes]] = []
    try:
        for label in ("first", "second"):
            child = subprocess.Popen([sys.executable, "-X", "utf8", "-c",
                                      _BOOTSTRAP_PROBE, str(tmp_path), label])
            children.append(child)
            _wait_for(tmp_path / (label + ".ready"))
        (tmp_path / "bootstrap.release").touch()
        for child in children:
            assert child.wait(timeout=40) == 0
        results = [json.loads((tmp_path / (label + ".result")).read_text(encoding="utf-8"))
                   for label in ("first", "second")]
        assert sum(result["claimed"] for result in results) == 1
        winner = next(result for result in results if result["claimed"])
        loser = next(result for result in results if not result["claimed"])
        assert winner["recovery_required"] is False
        assert loser["recovery_required"] is True
        workspace = tmp_path / "workspace_runtime"
        ledger = json.loads((workspace / "daemon_chat_jobs.json").read_text(encoding="utf-8"))
        witness = json.loads((workspace / "daemon_chat_jobs.admission-established").read_text(encoding="utf-8"))
        assert ledger["execution_daemon_instance_id"] == winner["instance"]
        assert ledger["jobs"] == []
        assert witness == admission_identity_witness([])
    finally:
        (tmp_path / "bootstrap.release").touch()
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=15)
