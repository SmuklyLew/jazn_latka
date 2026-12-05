"""Stop evidence must belong to the daemon that accepted the request."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon


@pytest.mark.parametrize("final_state", ["stopped", "shutdown_degraded", "missing", "foreign", "live"])
def test_stop_requires_terminal_evidence_from_original_instance(
    final_state: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "system"
    package = root / "latka_jazn"
    package.mkdir(parents=True)
    (package / "version.py").write_text('PACKAGE_VERSION = "test"\n', encoding="utf-8")
    (root / "run.py").touch()
    marker_path = tmp_path / "marker.json"
    monkeypatch.setattr(daemon, "verify_package_integrity_manifest", lambda *_: {"ok": True})
    monkeypatch.setattr(daemon, "read_source_provenance", lambda *_, **__: SimpleNamespace(
        to_dict=lambda: {"status": "development_dirty_verified"},
    ))
    with subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import sys; sys.stdin.buffer.read()"],
        stdin=subprocess.PIPE, cwd=tmp_path,
    ) as child:
        try:
            live: dict[str, Any] = {
                "daemon_instance_id": "test-original", "daemon_pid": child.pid,
                "active_root": str(root), "runtime_process_active": True,
                "daemon_status": "running", "last_heartbeat_at_utc": daemon.utc_now_iso(),
            }
            daemon.write_json_atomic(marker_path, live)
            posts: list[str] = []

            def transport(method: str, url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
                if method == "GET":
                    if posts:
                        raise ConnectionRefusedError("isolated endpoint closed")
                    return dict(live)
                assert method == "POST" and url.endswith("/shutdown") and not posts
                posts.append(url)
                terminal = {
                    **live, "daemon_status": daemon.DAEMON_MARKER_STATUS_STOPPED, "active_state": "inactive",
                    "runtime_process_active": False, "stopped_at_utc": daemon.utc_now_iso(),
                }
                if final_state == "shutdown_degraded":
                    terminal.update(daemon_status=final_state, active_state=final_state)
                    terminal.pop("stopped_at_utc")
                if final_state == "foreign":
                    terminal["daemon_instance_id"] = "test-replacement"
                if final_state == "missing":
                    marker_path.unlink()
                else:
                    daemon.write_json_atomic(marker_path, terminal)
                if final_state != "live":
                    assert child.stdin is not None
                    child.stdin.close()
                    child.wait(timeout=5)
                return {"ok": True, "shutdown_requested": True, **live}

            monkeypatch.setattr(daemon, "http_json", transport)
            report = daemon.stop_daemon(
                JaznConfig(root=root, memory_mode="off"), marker_output=marker_path, timeout=0.1,
            )
            assert len(posts) == 1
            assert report["shutdown_response"]["shutdown_requested"] is True
            assert report["after"]["endpoint_reachable"] is False
            assert (child.poll() is None) == (final_state == "live")
            assert report["stopped"] is (final_state == "stopped"), final_state
            assert report["ok"] is report["stopped"]
            if final_state == "shutdown_degraded":
                assert report["error_code"] == "daemon_shutdown_degraded"
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=5)
