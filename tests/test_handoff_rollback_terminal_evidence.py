"""Fault injection at the canonical reload transaction boundary (not process E2E)."""
from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon, runtime_lifecycle as lifecycle


def active(root: Path, instance: str, pid: int) -> dict:
    return {
        "active_state": "active_trusted", "endpoint_reachable": True,
        "endpoint_probe_performed": True, "endpoint_root_matches": True,
        "endpoint_identity_matches": True, "endpoint_instance_matches": True,
        "endpoint_pid_matches": True, "pid_alive_os_probe": True,
        "process_identity_confirmed": True, "process_fingerprint_match": True,
        "heartbeat_fresh": True, "pid": pid, "daemon_instance_id": instance,
        "marker_daemon_instance_id": instance, "endpoint_daemon_instance_id": instance,
        "active_root": str(root), "subject_runtime_root": str(root),
        "endpoint_reported_active_root": str(root),
    }


def started(instance: str, pid: int) -> dict:
    return {"ok": True, "started": True, "daemon_instance_id": instance, "pid": pid}


@pytest.fixture
def transaction(tmp_path, monkeypatch):
    old = tmp_path / "old"
    target = tmp_path / "target"
    old.mkdir()
    target.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(workspace))
    marker = workspace / "JAZN_ACTIVE_RUNTIME.json"
    initial = json.dumps({"active_root": str(old), "daemon_status": "running"}).encode()
    terminal = json.dumps({"active_root": str(old), "daemon_status": "stopped", "daemon_pid": 41}).encode()
    target_bytes = json.dumps({"active_root": str(target)}).encode()
    marker.write_bytes(initial)
    starts = []
    state = {
        "old": old, "target": target, "marker": marker, "terminal": terminal,
        "target_bytes": target_bytes, "starts": starts,
        "start": {"ok": False, "started": False, "process_spawn_attempted": False,
                  "error_code": "package_integrity_verification_failed"},
        "target_status": {
            "active_state": "inactive", "endpoint_probe_performed": True,
            "endpoint_reachable": False, "pid_alive_os_probe": False,
            "subject_runtime_root": str(target),
        },
        "rollback_status": active(old, "old-new", 43), "change_marker": False,
    }

    def stop(*args, **kwargs):
        marker.write_bytes(terminal)
        return {"ok": True, "stopped": True}

    def publish(*args, **kwargs):
        marker.write_bytes(target_bytes)
        return {"active_root": str(target)}

    def start(config, **kwargs):
        root = Path(config.root)
        starts.append(root)
        if root == target:
            if state["change_marker"]:
                marker.write_bytes(b'{"daemon_status":"shutdown_degraded"}')
            return state["start"]
        return started("old-new", 43)

    def status(config, **kwargs):
        if Path(config.root) == target:
            return state["target_status"]
        if old in starts:
            return state["rollback_status"]
        return active(old, "old-before", 41)

    monkeypatch.setattr(lifecycle, "_target_preflight", lambda *_: {"ok": True})
    monkeypatch.setattr(lifecycle, "resolve_active_runtime_root", lambda *a, **kw:
                        SimpleNamespace(marker_found=True, marker_valid=True, root=old, error=None))
    monkeypatch.setattr(lifecycle, "status_daemon", status)
    monkeypatch.setattr(lifecycle, "stop_daemon", stop)
    monkeypatch.setattr(lifecycle, "start_daemon", start)
    monkeypatch.setattr(lifecycle, "write_active_runtime_marker", publish)
    return state


def reload(state):
    return lifecycle.reload_daemon(JaznConfig(root=state["old"]), target_root=state["target"],
                                   marker_output=state["marker"])


@pytest.mark.parametrize("case", [
    "unknown-spawn", "live-spawn", "terminated-direct-child", "endpoint-live",
    "pid-live", "probe-absent", "foreign-subject", "pid-residue",
])
def test_unsafe_target_failure_must_not_rollback(transaction, case):
    state = transaction
    if case == "unknown-spawn":
        del state["start"]["process_spawn_attempted"]
    elif case in {"live-spawn", "terminated-direct-child"}:
        state["start"].update(process_spawn_attempted=True, pid=42, daemon_instance_id="target-new",
                              process_cleanup={"terminated": case == "terminated-direct-child"})
    elif case == "endpoint-live":
        state["target_status"]["endpoint_reachable"] = True
    elif case == "pid-live":
        state["target_status"]["pid_alive_os_probe"] = True
    elif case == "probe-absent":
        state["target_status"]["endpoint_probe_performed"] = False
    elif case == "foreign-subject":
        state["target_status"]["subject_runtime_root"] = str(state["old"])
    elif case == "pid-residue":
        path = daemon.daemon_pid_path(state["target"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("4242", encoding="utf-8")
    result = reload(state)
    assert result["state"] == "target_start_unresolved"
    assert result["ok"] is False and result["rollback"] is None
    assert state["starts"] == [state["target"]]
    assert state["marker"].read_bytes() == state["target_bytes"]


@pytest.mark.parametrize("case", ["root", "instance", "pid", "heartbeat", "warm-reuse"])
def test_handoff_requires_live_spawn_identity(transaction, case):
    state = transaction
    state["start"] = started("target-new", 42)
    state["target_status"] = active(state["target"], "target-new", 42)
    if case == "root":
        state["target_status"]["endpoint_reported_active_root"] = str(state["old"])
    elif case == "instance":
        state["target_status"] = active(state["target"], "foreign", 42)
    elif case == "pid":
        state["target_status"] = active(state["target"], "target-new", 44)
    elif case == "heartbeat":
        state["target_status"]["heartbeat_fresh"] = False
    elif case == "warm-reuse":
        state["start"].update(started=False, already_running=True)
    result = reload(state)
    assert result["state"] == "target_start_unresolved"
    assert result["ok"] is False and result["rollback"] is None
    assert state["starts"] == [state["target"]]


@pytest.mark.parametrize("case", ["root", "instance", "pid"])
def test_rollback_requires_live_spawn_identity(transaction, case):
    state = transaction
    if case == "root":
        state["rollback_status"]["endpoint_reported_active_root"] = str(state["target"])
    elif case == "instance":
        state["rollback_status"] = active(state["old"], "foreign", 43)
    elif case == "pid":
        state["rollback_status"] = active(state["old"], "old-new", 44)
    result = reload(state)
    assert result["state"] == "target_start_failed_rollback_failed"
    assert result["ok"] is False and result["rollback"]["ok"] is False
    assert state["starts"] == [state["target"], state["old"]]
    assert state["marker"].read_bytes() == state["terminal"]


def test_confirmed_no_spawn_allows_rollback(transaction):
    state = transaction
    result = reload(state)
    assert result["state"] == "target_start_failed_rolled_back"
    assert result["rollback"]["ok"] is True
    assert state["starts"] == [state["target"], state["old"]]
    assert state["marker"].read_bytes() == state["terminal"]


def test_confirmed_new_instance_allows_handoff(transaction):
    state = transaction
    state["start"] = started("target-new", 42)
    state["target_status"] = active(state["target"], "target-new", 42)
    result = reload(state)
    assert result["ok"] is True and result["state"] == "handoff_committed"
    assert state["starts"] == [state["target"]]


def test_changed_target_marker_preserved(transaction):
    state = transaction
    state["change_marker"] = True
    result = reload(state)
    assert result["state"] == "target_start_unresolved" and result["rollback"] is None
    assert state["starts"] == [state["target"]]
    assert state["marker"].read_bytes() == b'{"daemon_status":"shutdown_degraded"}'


def test_canonical_start_preflight_exposes_no_spawn_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace"))
    monkeypatch.setattr(daemon, "require_restore_write_allowed", lambda *_: None)
    monkeypatch.setattr(daemon, "_probe_daemon_status", lambda *a, **kw: (None, "no endpoint", None))
    monkeypatch.setattr(daemon, "verify_package_integrity_manifest", lambda *_: {"ok": False})
    result = daemon.start_daemon(JaznConfig(root=tmp_path))
    assert result["error_code"] == "package_integrity_verification_failed"
    assert result["started"] is False
    assert result.get("process_spawn_attempted") is False
