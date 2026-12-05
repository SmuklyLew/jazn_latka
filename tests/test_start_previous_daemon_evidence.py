"""Exercise launch admission without spawning a daemon or opening a MEMORY store."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import daemon_autostart, runtime_daemon as daemon, runtime_lifecycle as lifecycle


@pytest.mark.parametrize("route", ["start", "reload", "restart", "ensure", "run"])
@pytest.mark.parametrize("state", ["shutdown_degraded", "active_without_host", "lost_marker_with_pid"])
def test_unresolved_previous_instance_preserves_evidence(tmp_path: Path, monkeypatch, route, state):
    root = tmp_path / "system"
    (root / "latka_jazn").mkdir(parents=True)
    (root / "latka_jazn" / "version.py").write_text('PACKAGE_VERSION = "test"', encoding="utf-8")
    (root / "run.py").touch()
    cfg = JaznConfig(root=root, memory_mode="off")
    marker = daemon.resolve_active_runtime_marker_path(root)
    marker.parent.mkdir(parents=True, exist_ok=True)
    data = {"active_root": str(root), "daemon_instance_id": "previous",
            "daemon_status": "shutdown_degraded" if state == "shutdown_degraded" else daemon.DAEMON_MARKER_STATUS_ACTIVE,
            "daemon_pid": 12345, "runtime_process_active": False}
    if state == "lost_marker_with_pid":
        daemon.daemon_pid_path(root).write_text("12345", encoding="utf-8")
        original = None
    else:
        original = json.dumps(data).encode()
        marker.write_bytes(original)

    monkeypatch.setattr(daemon, "pid_is_alive", lambda pid: False)
    monkeypatch.setattr(daemon, "_probe_daemon_status", lambda *a, **kw: (None, "connection refused", None))
    monkeypatch.setattr(daemon, "verify_package_integrity_manifest", lambda *_: {"ok": True})
    monkeypatch.setattr(daemon, "read_source_provenance", lambda *a, **kw: SimpleNamespace(
        to_dict=lambda: {"status": "verified_export_without_git_history"}))
    monkeypatch.setattr(lifecycle, "_target_preflight", lambda *_: {"ok": True})
    memory_init = Mock(side_effect=AssertionError("launch crossed the admission boundary"))
    monkeypatch.setattr(daemon, "build_runtime_write_access_status", memory_init)
    if route == "start":
        result = daemon.start_daemon(cfg)
    elif route == "ensure":
        result = daemon_autostart.ensure_daemon_for_runtime_turn(cfg, command="chat", explicit_ensure=True).to_dict()
    elif route == "run":
        assert daemon.run_daemon(cfg) != 0
        result = {"ok": False}
    else:
        result = lifecycle.restart_daemon(cfg) if route == "restart" else lifecycle.reload_daemon(cfg)
    assert result["ok"] is False
    memory_init.assert_not_called()
    assert (marker.read_bytes() if marker.exists() else None) == original
