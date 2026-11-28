"""Read-only monitor regressions; no daemon or model is started."""
from __future__ import annotations

import json
from pathlib import Path
from tools.jazn_monitor.paths import monitor_workspace

import pytest

from tools.jazn_monitor import probe
from jazn_monitor import main


def root_with_marker(tmp_path: Path) -> Path:
    (tmp_path / "run.py").write_text("# test only\n", encoding="utf-8")
    path = monitor_workspace(tmp_path) / "JAZN_ACTIVE_RUNTIME.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "daemon_instance_id": "one", "daemon_pid": 2220,
    }), encoding="utf-8")
    return tmp_path


def live(root: Path) -> dict:
    return {
        "daemon_instance_id": "one", "daemon_pid": 2220,
        "active_root": str(root), "heartbeat_fresh": True, "liveness_ok": True,
    }


def test_unknown_without_root_and_zero_side_effects(monkeypatch):
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5: None)
    result = probe.snapshot(None)
    assert result["observation_only"] is True
    assert all(value["state"] == "unknown" for value in result["services"].values())


def test_instance_readiness_and_model_reachability_are_separate(monkeypatch, tmp_path):
    root = root_with_marker(tmp_path)
    endpoints = {
        "/live": live(root),
        "/ready": {"daemon_instance_id": "one", "readiness_ok": True,
                   "runtime_write_ready": True, "persistent_memory_enabled": False},
        "/api/tags": {"models": [{"name": "gemma3:latest"}]},
    }
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5: endpoints.get(endpoint))
    states = probe.snapshot(root)["services"]
    assert states["Daemon Jaźni"]["state"] == "ready"
    assert states["Runtime Core"]["state"] == "ready"
    assert states["Ollama"]["state"] == "reachable"
    assert states["MEMORY"]["state"] == "disabled"
    assert states["JSS"]["state"] == "unknown"
    endpoints["/live"]["heartbeat_fresh"] = False
    degraded = probe.snapshot(root)["services"]
    assert degraded["Daemon Jaźni"]["state"] == "reachable"
    assert degraded["Runtime Core"]["state"] == "unknown"


@pytest.mark.parametrize("kind", ["instance", "root", "pid"])
def test_instance_mismatch_fail_closed(monkeypatch, tmp_path, kind):
    root = root_with_marker(tmp_path)
    value = live(root)
    if kind == "instance":
        value["daemon_instance_id"] = "unexpected"
    elif kind == "root":
        value["active_root"] = str(tmp_path / "other")
    else:
        value["daemon_pid"] = 3333
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5:
                        value if endpoint == "/live" else None)
    states = probe.snapshot(root)["services"]
    assert states["Daemon Jaźni"]["state"] == "error"
    assert states["Runtime Core"]["state"] == "unknown"


def test_unavailable_daemon_is_not_false_ready(monkeypatch, tmp_path):
    root = root_with_marker(tmp_path)
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5: None)
    assert probe.snapshot(root)["services"]["Daemon Jaźni"]["state"] == "unknown"


@pytest.mark.parametrize("content", [b"{broken", b"x" * (probe.MAX_JSON + 1)], ids=["invalid-json", "oversized-json"])
def test_untrusted_marker_rejected(monkeypatch, tmp_path, content):
    root = root_with_marker(tmp_path)
    marker = monitor_workspace(root) / "JAZN_ACTIVE_RUNTIME.json"
    marker.write_bytes(content)
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5: live(root))
    assert probe.snapshot(root)["services"]["Daemon Jaźni"]["state"] == "unknown"


def test_http_allowlist_and_port_rejection():
    assert probe._http_json(0, "/live") is None
    assert probe._http_json(8787, "/private") is None
    assert probe._http_json(65536, "/ready") is None
    with pytest.raises(SystemExit) as error:
        main(["--daemon-port", "0", "--probe-json"])
    assert error.value.code == 2


def test_json_mode_does_not_require_gui(monkeypatch, capsys):
    monkeypatch.setattr(probe, "_http_json", lambda port, endpoint, timeout=1.5: None)
    assert main(["--probe-json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["schema_version"] == "jazn_monitor_snapshot/v1"
    assert data["observation_only"] is True


def test_readiness_requires_runtime_write_and_chat_worker(monkeypatch, tmp_path):
    root = root_with_marker(tmp_path)
    current = {
        "/live": live(root),
        "/ready": {"daemon_instance_id": "one", "readiness_ok": False,
                   "runtime_write_ready": True, "readiness_reasons": ["chat_worker_not_ready"]},
    }
    monkeypatch.setattr(probe, "_http_json", lambda p, e, timeout=1.5: current.get(e))
    states = probe.snapshot(root)["services"]
    assert states["Daemon Jaźni"]["state"] == "ready"
    assert states["Runtime Core"]["state"] == "reachable"
    current["/ready"]["readiness_ok"] = True
    current["/ready"]["runtime_write_ready"] = False
    assert probe.snapshot(root)["services"]["Runtime Core"]["state"] == "unknown"

# Real HTTP transport regressions: synthetic loopback only, no runtime or model.
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from collections.abc import Iterator


@contextmanager
def _probe_http_server(redirect_code: int | None = None, location: str = "/not-allowed",
                       truncated: bool = False) -> Iterator[tuple[int, list[str]]]:
    calls: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            calls.append(self.path)
            if redirect_code is not None and self.path != "/not-allowed":
                self.send_response(redirect_code)
                self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b'{"models": []}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body) + (100 if truncated else 0)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            yield int(server.server_port), calls
        finally:
            server.shutdown()
            worker.join(timeout=2)


@pytest.mark.parametrize("endpoint", ["/live", "/ready", "/api/tags", "/api/ps"])
@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_monitor_does_not_follow_redirect_to_unlisted_path(endpoint: str, code: int) -> None:
    with _probe_http_server(code) as (port, calls):
        assert probe._http_json(port, endpoint) is None
        assert calls == [endpoint]


def test_monitor_does_not_follow_redirect_to_another_port() -> None:
    with _probe_http_server() as (target_port, target_calls):
        with _probe_http_server(302, f"http://127.0.0.1:{target_port}/api/tags") as (port, calls):
            assert probe._http_json(port, "/api/tags") is None
            assert calls == ["/api/tags"]
            assert target_calls == []


def test_monitor_direct_json_still_works() -> None:
    with _probe_http_server() as (port, calls):
        assert probe._http_json(port, "/api/tags") == {"models": []}
        assert calls == ["/api/tags"]


def test_monitor_truncated_http_is_unverified() -> None:
    with _probe_http_server(truncated=True) as (port, calls):
        assert probe._http_json(port, "/ready") is None
        assert calls == ["/ready"]
