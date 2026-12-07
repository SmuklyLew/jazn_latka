import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from latka_jazn import cli
from latka_jazn.core import runtime_daemon, runtime_lifecycle as lifecycle


@pytest.mark.parametrize("stop_ok", [False, True], ids=["unresolved", "confirmed"])
def test_restart_requires_successful_stop_of_active_instance(tmp_path: Path, monkeypatch, stop_ok):
    operations = []
    port = 28777

    def stop(*args, **kwargs):
        operations.append(("stop", kwargs["port"]))
        if stop_ok:
            marker = kwargs["marker_output"]
            terminal = {"active_root": str(tmp_path.resolve()), "daemon_instance_id": "previous",
                        "daemon_pid": 42, "daemon_status": runtime_daemon.DAEMON_MARKER_STATUS_STOPPED,
                        "runtime_process_active": False, "active_state": "inactive",
                        "stopped_at_utc": "2026-01-01T00:00:00+00:00"}
            marker.write_text(json.dumps(terminal), encoding="utf-8")
        return {"ok": stop_ok, "stopped": stop_ok, "error_code": None if stop_ok else "daemon_shutdown_degraded"}

    def start(*args, **kwargs):
        operations.append(("start", kwargs["port"]))
        return {"ok": True, "started": True, "pid": 42, "daemon_instance_id": "new"}

    def legacy(args):
        endpoint = int(args[args.index("--daemon-port") + 1])
        result = stop(port=endpoint) if "--daemon-stop" in args else start(port=endpoint)
        return 0 if result["ok"] else 1

    monkeypatch.setattr(cli, "_legacy_main", legacy)
    monkeypatch.setattr(cli.diagnostics, "status_payload", Mock(return_value={"ok": True}))
    monkeypatch.setattr(lifecycle, "_target_preflight", Mock(return_value={"ok": True}))
    def status(*args, **kwargs):
        instance = "new" if ("start", port) in operations else "previous"
        return {
            "active_state": "active_trusted", "endpoint_reachable": True, "endpoint_root_matches": True,
            "endpoint_probe_performed": True, "endpoint_identity_matches": True,
            "endpoint_instance_matches": True, "endpoint_pid_matches": True, "heartbeat_fresh": True,
            "process_identity_confirmed": True, "pid_alive_os_probe": True, "pid": 42,
            "daemon_instance_id": instance, "marker_daemon_instance_id": instance,
            "endpoint_daemon_instance_id": instance, "subject_runtime_root": str(tmp_path.resolve()),
            "endpoint_reported_active_root": str(tmp_path.resolve()),
        }
    monkeypatch.setattr(lifecycle, "status_daemon", status)
    monkeypatch.setattr(lifecycle, "stop_daemon", stop)
    monkeypatch.setattr(lifecycle, "start_daemon", start)
    monkeypatch.setattr(lifecycle, "write_active_runtime_marker", Mock(return_value={}))
    rc = cli.main(["restart", "--root", str(tmp_path), "--", "--daemon-port", str(port)])
    expected = [("stop", port), ("start", port)] if stop_ok else [("stop", port)]
    assert operations == expected
    assert rc == (0 if stop_ok else 1)
