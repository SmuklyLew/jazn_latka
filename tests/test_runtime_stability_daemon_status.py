from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import os
import threading
import time
from typing import Any, Callable
from http.client import BadStatusLine, IncompleteRead
from email.message import Message
import json
import urllib.error
import subprocess
import sys
import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon


_TEST_SYNC_GUARD_SECONDS = 5.0
_TEST_EXECUTION_TIMEOUT_SECONDS = 0.25
_TEST_CLIENT_WAIT_TIMEOUT_SECONDS = 0.10
_TEST_CLIENT_POLL_INTERVAL_SECONDS = 0.02


def _await_event(event: threading.Event, *, label: str) -> None:
    """Wait on state, not scheduler timing; timeout is only a deadlock guard."""

    assert event.wait(_TEST_SYNC_GUARD_SECONDS), f"timed out waiting for {label}"


def _join_thread(thread: threading.Thread, *, label: str) -> None:
    thread.join(timeout=_TEST_SYNC_GUARD_SECONDS)
    assert not thread.is_alive(), f"{label} did not terminate"


@pytest.fixture(autouse=True)
def _verified_source_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        runtime_daemon,
        "read_source_provenance",
        lambda *_args, **_kwargs: SimpleNamespace(
            to_dict=lambda: {
                "status": "verified_export_without_git_history",
                "limitations": ["test fixture without Git history"],
            }
        ),
    )


class _FakeSession:
    execution_count = 0
    slow_started = threading.Event()
    release_slow = threading.Event()

    @classmethod
    def reset(cls) -> None:
        cls.execution_count = 0
        cls.slow_started = threading.Event()
        cls.release_slow = threading.Event()

    def __init__(self, _config, **_kwargs) -> None:
        self.state = SimpleNamespace(session_id=_kwargs.get("session_id"))

    def process_user_text(self, user_text: str, **_kwargs) -> dict:
        type(self).execution_count += 1
        if user_text == "slow":
            type(self).slow_started.set()
            if not type(self).release_slow.wait(_TEST_SYNC_GUARD_SECONDS):
                raise RuntimeError("test guard expired while fake slow session was blocked")
        return {"ok": True, "final_visible_text": user_text, "execution_ordinal": type(self).execution_count}

    def close(self) -> None:
        return


class _BlockingSession:
    instance_count = 0
    writes: list[str] = []
    slow_started = threading.Event()
    release_slow = threading.Event()
    slow_finished = threading.Event()

    def __init__(self, _config, **kwargs) -> None:
        type(self).instance_count += 1
        self.instance_id = type(self).instance_count
        self.state = SimpleNamespace(session_id=kwargs.get("session_id"))

    @staticmethod
    def _successful_result() -> dict:
        return {
            "ok": True,
            "final_visible_text": "[czas] Działam.",
            "final_visible_integrity": {"valid": True, "consensus": True},
            "final_visible_integrity_consensus": {"valid": True, "mismatch": False},
            "runtime_truth_gate": {"ok": True, "normal_response_allowed": True},
            "normal_response_blocked": False,
        }

    def process_user_text(self, user_text: str, *, _turn_context, **_kwargs) -> dict:
        result = self._successful_result()
        result["instance_id"] = self.instance_id
        if user_text == "slow":
            _turn_context.stage_semantic_write(
                data_type="truth_audit",
                stage="candidate_persistence_staging",
                commit=lambda: self.writes.append("late-write"),
            )
            self.slow_started.set()
            if not self.release_slow.wait(_TEST_SYNC_GUARD_SECONDS):
                raise RuntimeError("test guard expired while blocking session was held")
            _turn_context.commit_if_allowed(result, job_status="completed")
            self.slow_finished.set()
        return result

    def close(self) -> None:
        return


def _test_server(tmp_path: Path, *, execution_timeout: float = 1.0) -> runtime_daemon.JaznDaemonServer:
    root = tmp_path.resolve()
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    server = runtime_daemon.JaznDaemonServer(
        ("127.0.0.1", 0),
        runtime_daemon.JaznDaemonHandler,
        config=JaznConfig(root=root),
        marker_path=marker,
        session_factory=_FakeSession,
        execution_timeout_seconds=execution_timeout,
    )
    server.write_marker = lambda **_kwargs: {"manifest_current_sha256": None}  # type: ignore[method-assign]
    return server


def _iso(age_seconds: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=age_seconds)).isoformat()


def _marker(root: Path, *, pid: int = 1234, age: int = 0) -> dict:
    return {
        "pid": pid,
        "active_root": str(root.resolve()),
        "last_heartbeat_at_utc": _iso(age),
        "heartbeat_interval_seconds": 10,
        "timestamp_contract": {"trusted": False, "source": "local_machine"},
    }


def _ping(root: Path, *, pid: int = 1234, age: int = 0, trusted: bool = False) -> dict:
    return {
        "daemon_pid": pid,
        "runtime_process_active": True,
        "active_root": str(root.resolve()),
        "last_heartbeat_at_utc": _iso(age),
        "heartbeat_interval_seconds": 10,
        "timestamp_trusted": trusted,
        "timestamp_contract": {"trusted": trusted, "source": "test_network" if trusted else "local_machine"},
    }


def _install(monkeypatch, root: Path, marker: dict, ping: dict | None, *, pid_alive: bool = True) -> None:
    monkeypatch.setattr(runtime_daemon, "resolve_active_runtime_marker_path", lambda *_args, **_kwargs: root / "marker.json")
    monkeypatch.setattr(runtime_daemon, "read_json_file", lambda _path: marker)
    monkeypatch.setattr(
        runtime_daemon,
        "resolve_active_runtime_root",
        lambda *_args, **_kwargs: SimpleNamespace(
            root=root.resolve(),
            marker_found=True,
            marker_valid=True,
            source="marker",
            error=None,
        ),
    )
    monkeypatch.setattr(runtime_daemon, "pid_is_alive", lambda _pid: pid_alive)
    monkeypatch.setattr(runtime_daemon, "_probe_daemon_status", lambda *_args, **_kwargs: (ping, None if ping else "timeout", "/ready" if ping else None))
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )


def test_healthy_daemon_is_active_trusted_even_with_local_time(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), _ping(root, trusted=False))
    result = runtime_daemon.status_daemon(JaznConfig(root=root))
    assert result["active_state"] == "active_trusted"
    assert result["readiness_state"] == "ready"
    assert result["time_trust_state"] == "local_machine_unverified"


def test_live_endpoint_is_not_trusted_when_current_package_hashes_fail(
    tmp_path: Path,
    monkeypatch,
) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), _ping(root, trusted=True))
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {
            "ok": False,
            "errors": [{"code": "sha256_mismatch", "path": "main.py"}],
        },
    )

    result = runtime_daemon.status_daemon(JaznConfig(root=root))

    assert result["active_state"] == "inactive"
    assert result["ok"] is False
    assert result["process_state"] == "active"
    assert result["package_integrity_verified"] is False
    assert result["active_state_reason"] == "package_integrity_verification_failed"


def test_live_endpoint_is_not_trusted_when_source_provenance_is_invalid(
    tmp_path: Path,
    monkeypatch,
) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), _ping(root, trusted=True))
    monkeypatch.setattr(
        runtime_daemon,
        "read_source_provenance",
        lambda *_args, **_kwargs: SimpleNamespace(
            to_dict=lambda: {"status": "invalid", "limitations": ["bad source"]}
        ),
    )

    result = runtime_daemon.status_daemon(JaznConfig(root=root))

    assert result["active_state"] == "inactive"
    assert result["ok"] is False
    assert result["process_state"] == "active"
    assert result["source_provenance_verified"] is False
    assert result["active_state_reason"] == "source_provenance_not_verified"


def test_snapshot_does_not_probe_or_claim_live_verification(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    marker = _marker(root)
    _install(monkeypatch, root, marker, None)
    monkeypatch.setattr(runtime_daemon, "_probe_daemon_status", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("HTTP called")))
    result = runtime_daemon.status_daemon(JaznConfig(root=root), probe_endpoint=False)
    assert result["endpoint_probe_performed"] is False
    assert result["observation_state"] == "endpoint_not_probed"
    assert result["active_state"] == "active_unverified"
    assert result["process_identity_confirmed"] is False


def test_pid_and_root_mismatches_fail_closed(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), _ping(root, pid=9999))
    assert runtime_daemon.status_daemon(JaznConfig(root=root))["active_state_reason"] == "endpoint_pid_mismatch"

    wrong = tmp_path / "other"
    wrong.mkdir()
    _install(monkeypatch, root, _marker(root), _ping(wrong))
    assert runtime_daemon.status_daemon(JaznConfig(root=root))["active_state_reason"] == "endpoint_runtime_root_mismatch"


def test_stale_heartbeat_is_degraded(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root, age=300), _ping(root, age=300))
    result = runtime_daemon.status_daemon(JaznConfig(root=root))
    assert result["active_state"] == "active_degraded"
    assert result["heartbeat_state"] == "stale"


def test_endpoint_timeout_with_fresh_marker_is_degraded(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), None)
    result = runtime_daemon.status_daemon(JaznConfig(root=root))
    assert result["active_state"] == "active_degraded"
    assert result["active_state_reason"] == "fresh_marker_and_live_pid_endpoint_unreachable"


def test_dead_pid_is_inactive(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path.resolve()
    _install(monkeypatch, root, _marker(root), None, pid_alive=False)
    result = runtime_daemon.status_daemon(JaznConfig(root=root))
    assert result["active_state"] == "inactive"
    assert result["process_state"] == "dead"


def test_probe_retries_and_third_attempt_can_succeed(monkeypatch) -> None:
    calls: list[str] = []

    def fake_http(_method: str, url: str, *, timeout: float) -> dict:
        calls.append(url)
        if len(calls) < 3:
            raise TimeoutError("temporary")
        return {"runtime_process_active": True}

    monkeypatch.setattr(runtime_daemon, "http_json", fake_http)
    monkeypatch.setattr(runtime_daemon.time, "sleep", lambda _seconds: None)
    payload, error, endpoint = runtime_daemon._probe_daemon_status("127.0.0.1", 8787)
    assert error is None
    assert endpoint == "/live"
    assert payload is not None
    assert payload["endpoint_probe_attempt"] == 3
    assert len(calls) == 3


def test_chat_result_retries_same_request_id_without_resubmitting(
    tmp_path: Path,
    monkeypatch,
) -> None:
    calls: list[str] = []

    def fake_http(method: str, url: str, **_kwargs) -> dict:
        calls.append(f"{method} {url}")
        if len(calls) < 3:
            raise TimeoutError("temporary result read timeout")
        return {"ok": True, "done": True, "request_id": "stable-request"}

    monkeypatch.setattr(runtime_daemon, "http_json", fake_http)
    monkeypatch.setattr(runtime_daemon.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(runtime_daemon, "read_daemon_auth_token", lambda _root: "token")

    result = runtime_daemon.chat_daemon_result(
        JaznConfig(root=tmp_path),
        "stable-request",
        host="127.0.0.1",
        port=8787,
    )

    assert result["done"] is True
    assert result["result_probe_attempt"] == 3
    assert len(calls) == 3
    assert all(call.startswith("GET ") for call in calls)
    assert all("/chat-result/stable-request" in call for call in calls)


def test_liveness_payload_does_not_touch_readiness_dependencies(
    tmp_path: Path,
    monkeypatch,
) -> None:
    server = _test_server(tmp_path)
    try:
        def readiness_dependency_called(*_args, **_kwargs):
            raise AssertionError("liveness must not touch readiness dependencies")

        monkeypatch.setattr(
            runtime_daemon,
            "build_runtime_write_access_status",
            readiness_dependency_called,
        )
        monkeypatch.setattr(server, "chat_job_summary", readiness_dependency_called)
        monkeypatch.setattr(server, "rest_cycle_status", readiness_dependency_called)
        monkeypatch.setattr(server, "memory_sync_status", readiness_dependency_called)

        payload = server.liveness_status_payload(endpoint="/live")

        assert payload["ok"] is True
        assert payload["liveness_ok"] is True
        assert payload["runtime_process_active"] is True
        assert "runtime_write_access_status" not in payload
        assert "daemon_chat_jobs" not in payload
    finally:
        server.close_sessions()


def test_windows_pid_probe_distinguishes_live_and_missing_process() -> None:
    assert runtime_daemon.pid_is_alive(os.getpid()) is True
    assert runtime_daemon.pid_is_alive(2_147_483_647) is False


def test_lazy_worker_state_is_explicit_before_first_job(tmp_path: Path) -> None:
    server = _test_server(tmp_path)
    try:
        summary = server.chat_job_summary()
        assert summary["worker_alive"] is False
        assert summary["worker_state"] == "not_started_lazy"
    finally:
        server.close_sessions()
        server.server_close()


def _timeout_job_evidence(job: runtime_daemon.DaemonChatJob | None) -> dict[str, Any] | None:
    """Observe synthetic job state on failure only; never submit or repair it."""
    if job is None:
        return None
    result = job.result or {}
    context = job.turn_context
    snapshot = context.snapshot() if context is not None else {}
    return {
        "request_id": job.request_id,
        "status": job.status,
        "error": job.error,
        "error_code": result.get("error_code"),
        "timeout_owner": result.get("timeout_owner"),
        "timeout_profile": job.timeout_profile,
        "execution_timeout_seconds": job.execution_timeout_seconds,
        "worker_generation": job.worker_generation,
        "watchdog_terminalized": job.watchdog_terminalized,
        "execution_settlement_pending": job.execution_settlement_pending,
        "durable_revocation_verified": result.get("durable_revocation_verified"),
        "recovery_disposition": job.recovery_disposition,
        "started_at_utc": job.started_at_utc,
        "completed_at_utc": job.completed_at_utc,
        "session_worker_attached": job.active_session_worker is not None,
        "cancellation": snapshot.get("cancellation"),
        "canonical_persistence": snapshot.get("canonical_persistence"),
        "stages": snapshot.get("stages"),
    }


def test_client_wait_timeout_then_poll_completes_once_with_same_request_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _FakeSession.reset()
    server = _test_server(tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    request_id = "isolated-client-timeout"
    http_observations: list[dict[str, Any]] = []
    original_http_json = runtime_daemon.http_json

    def observed_http_json(
        method: str, url: str, payload: dict[str, Any] | None = None, *,
        timeout: float = runtime_daemon.DEFAULT_HTTP_TIMEOUT_SECONDS,
        token: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        observation: dict[str, Any] = {
            "method": method, "endpoint": url.split("/", 3)[-1], "timeout": timeout,
        }
        try:
            response = original_http_json(method, url, payload, timeout=timeout, token=token)
            observation.update(
                accepted=response.get("accepted"), done=response.get("done"),
                job_status=response.get("job_status"), error_code=response.get("error_code"),
            )
            return response
        except Exception as exc:
            observation["exception_type"] = type(exc).__name__
            raise
        finally:
            observation["elapsed_ms"] = round((time.monotonic() - started) * 1000, 3)
            http_observations.append(observation)

    monkeypatch.setattr(runtime_daemon, "http_json", observed_http_json)
    try:
        pending = runtime_daemon.chat_daemon(
            server.config,
            "slow",
            host="127.0.0.1",
            port=port,
            request_id=request_id,
            timeout=_TEST_CLIENT_WAIT_TIMEOUT_SECONDS,
            poll_interval=_TEST_CLIENT_POLL_INTERVAL_SECONDS,
        )
        assert pending["error_code"] == "daemon_chat_pending", {
            "client": {
                key: pending.get(key) for key in (
                    "error_code", "error", "accepted", "request_id", "client_wait_status",
                    "execution_failed", "submit_acknowledged", "request_acceptance",
                )
            },
            "http_observations": http_observations,
            # The cache is observational here, not evidence of durable acceptance.
            "cached_job": _timeout_job_evidence(server.chat_jobs.get(request_id)),
            "server_thread_alive": thread.is_alive(),
            "slow_started": _FakeSession.slow_started.is_set(),
            "execution_count": _FakeSession.execution_count,
        }
        assert pending["client_wait_status"] == "client_wait_timeout"
        assert pending["execution_failed"] is False
        assert pending["request_id"] == request_id
        _await_event(_FakeSession.slow_started, label="slow daemon request start")

        replay = runtime_daemon.chat_daemon_submit(
            server.config,
            "slow",
            host="127.0.0.1",
            port=port,
            request_id=request_id,
        )
        assert replay["request_id"] == request_id
        assert replay["idempotent_replay"] is True

        _FakeSession.release_slow.set()
        job = server.get_chat_job(request_id)
        assert job is not None
        _await_event(job.done_event, label="slow daemon request completion")
        completed = runtime_daemon.chat_daemon_result(
            server.config, request_id, host="127.0.0.1", port=port
        )
        assert completed.get("done") is True, {
            "completed": completed,
            "server_thread_alive": thread.is_alive(),
            "job_status": job.status,
            "http_workers_available": getattr(server._http_worker_slots, "_value", None),
        }
        assert completed["job_status"] == "completed"
        assert completed["request_id"] == request_id
        assert _FakeSession.execution_count == 1
        summary = server.chat_job_summary()
        assert summary["completed"] == 1
        assert summary["failed"] == 0
    finally:
        _FakeSession.release_slow.set()
        server.shutdown()
        server.close_sessions()
        server.server_close()
        _join_thread(thread, label="daemon HTTP server thread")


def test_execution_timeout_is_terminal_and_worker_accepts_next_job(tmp_path: Path) -> None:
    _FakeSession.reset()
    server = _test_server(tmp_path, execution_timeout=_TEST_EXECUTION_TIMEOUT_SECONDS)
    try:
        slow, created, error = server.submit_chat_job(
            user_text="slow", input_field="test", session_id="slow-session",
            no_carryover=False, client="isolated-test", request_id="execution-timeout",
        )
        assert created is True and error is None and slow is not None
        _await_event(_FakeSession.slow_started, label="timed-out session start")
        _await_event(slow.done_event, label="execution timeout terminal state")
        assert slow.status == "execution_timeout"
        assert slow.result is not None
        assert slow.result["error_code"] == "execution_timeout"

        fast, created, error = server.submit_chat_job(
            user_text="fast", input_field="test", session_id="fast-session",
            no_carryover=False, client="isolated-test", request_id="after-timeout",
        )
        assert created is True and error is None and fast is not None
        _await_event(fast.done_event, label="post-timeout fast job completion")
        assert fast.status == "completed"
        assert server.chat_job_summary()["worker_state"] == "alive"
    finally:
        _FakeSession.release_slow.set()
        server.close_sessions()
        server.server_close()


def test_execution_timeout_replaces_poisoned_session_worker_for_same_session(tmp_path: Path) -> None:
    _BlockingSession.instance_count = 0
    _BlockingSession.writes = []
    _BlockingSession.slow_started = threading.Event()
    _BlockingSession.release_slow = threading.Event()
    _BlockingSession.slow_finished = threading.Event()
    root = tmp_path.resolve()
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    server = runtime_daemon.JaznDaemonServer(
        ("127.0.0.1", 0),
        runtime_daemon.JaznDaemonHandler,
        config=JaznConfig(root=root),
        marker_path=marker,
        session_factory=_BlockingSession,
        execution_timeout_seconds=_TEST_EXECUTION_TIMEOUT_SECONDS,
    )
    server.write_marker = lambda **_kwargs: {"manifest_current_sha256": None}  # type: ignore[method-assign]
    try:
        slow, created, error = server.submit_chat_job(
            user_text="slow", input_field="test", session_id="same-session",
            no_carryover=False, client="isolated-test", request_id="replace-timeout",
        )
        assert created is True and error is None and slow is not None
        _await_event(_BlockingSession.slow_started, label="blocking session start")
        _await_event(slow.done_event, label="blocking session timeout")
        assert slow.status == "execution_timeout"

        fast, created, error = server.submit_chat_job(
            user_text="fast", input_field="test", session_id="same-session",
            no_carryover=False, client="isolated-test", request_id="replace-next",
        )
        assert created is True and error is None and fast is not None
        _await_event(fast.done_event, label="replacement session completion")
        assert fast.status == "completed", {
            "slow": _timeout_job_evidence(slow),
            "fast": _timeout_job_evidence(fast),
            "instance_count": _BlockingSession.instance_count,
            "old_worker_finished": _BlockingSession.slow_finished.is_set(),
            "old_worker_write_count": len(_BlockingSession.writes),
        }
        assert fast.result is not None
        assert fast.result["instance_id"] >= 2

        _BlockingSession.release_slow.set()
        _await_event(_BlockingSession.slow_finished, label="retired blocking session completion")
        assert _BlockingSession.writes == []
        summary = server.chat_job_summary()
        assert summary["execution_timeout"] == 1
        assert summary["completed"] == 1
        assert summary["worker_state"] == "alive"
    finally:
        _BlockingSession.release_slow.set()
        server.close_sessions()
        server.server_close()


def test_cp9_durable_claim_delay_does_not_spend_turn_budget(tmp_path: Path) -> None:
    _FakeSession.reset()
    server = _test_server(tmp_path, execution_timeout=_TEST_EXECUTION_TIMEOUT_SECONDS)
    entered = threading.Event()
    release = threading.Event()
    original_persist = server._persist_chat_jobs_locked

    def delayed_persist(*, stage: str = "runtime") -> bool:
        result = original_persist(stage=stage)
        if stage == "job_started":
            entered.set()
            _await_event(release, label="release durable claim")
        return result

    server._persist_chat_jobs_locked = delayed_persist  # type: ignore[method-assign]
    try:
        job, created, error = server.submit_chat_job(
            user_text="fast", input_field="test", session_id="cp9-claim-delay",
            no_carryover=False, client="isolated-test", request_id="cp9-claim-delay",
        )
        assert created is True and error is None and job is not None
        _await_event(entered, label="durable claim persisted")
        assert _FakeSession.execution_count == 0
        # The event holds the exact claim boundary beyond the unchanged turn
        # budget, rather than assuming a scheduler ordering from a sleep.
        assert not release.wait(2 * _TEST_EXECUTION_TIMEOUT_SECONDS)
        release.set()
        _await_event(job.done_event, label="delayed claim completion")
        assert job.status == "completed", _timeout_job_evidence(job)
        assert job.execution_timeout_seconds == _TEST_EXECUTION_TIMEOUT_SECONDS
        assert job.pickup_timings_ms["durable_claim"] >= 1000 * _TEST_EXECUTION_TIMEOUT_SECONDS
        assert _FakeSession.execution_count == 1
        replay, created, error = server.submit_chat_job(
            user_text="fast", input_field="test", session_id="cp9-claim-delay",
            no_carryover=False, client="isolated-test", request_id="cp9-claim-delay",
        )
        assert created is False and error is None and replay is job
        assert _FakeSession.execution_count == 1
    finally:
        release.set()
        server.close_sessions()
        server.server_close()


@pytest.mark.parametrize("phase", ["claiming", "session_startup"])
def test_cp9_expired_phase_cannot_renew_execution_grant(tmp_path: Path, phase: str) -> None:
    _FakeSession.reset()
    server = _test_server(tmp_path, execution_timeout=_TEST_EXECUTION_TIMEOUT_SECONDS)
    request_id = "cp9-expired-phase"
    original_persist = server._persist_chat_jobs_locked
    original_session = server.get_session

    def expire_grant() -> None:
        context = server.chat_jobs[request_id].turn_context
        assert context is not None
        # Explicit fault injection; no reliance on a real scheduling delay.
        context.deadline_monotonic = time.monotonic() - 1.0

    def expiring_persist(*, stage: str = "runtime") -> bool:
        result = original_persist(stage=stage)
        if stage == "job_started" and phase == "claiming":
            expire_grant()
        return result

    def expiring_session(session_id, *, no_carryover=False, client="daemon_http"):
        result = original_session(session_id, no_carryover=no_carryover, client=client)
        if phase == "session_startup":
            expire_grant()
        return result

    server._persist_chat_jobs_locked = expiring_persist  # type: ignore[method-assign]
    server.get_session = expiring_session  # type: ignore[method-assign]
    try:
        job, created, error = server.submit_chat_job(
            user_text="fast", input_field="test", session_id=request_id,
            no_carryover=False, client="isolated-test", request_id=request_id,
        )
        assert created is True and error is None and job is not None
        _await_event(job.done_event, label="expired grant terminalization")
        assert job.status == "execution_timeout", _timeout_job_evidence(job)
        assert job.result is not None
        assert job.result["error_code"] == "execution_timeout"
        assert job.result["timeout_phase"] == phase
        assert _FakeSession.execution_count == 0
    finally:
        server.close_sessions()
        server.server_close()


def test_restart_recovers_nonterminal_job_without_double_execution(tmp_path: Path) -> None:
    _FakeSession.execution_count = 0
    first = _test_server(tmp_path)
    first.start_chat_worker = lambda: None  # type: ignore[method-assign]
    job, created, error = first.submit_chat_job(
        user_text="slow", input_field="test", session_id="restart-session",
        no_carryover=False, client="isolated-test", request_id="restart-request",
    )
    assert created is True and error is None and job is not None
    assert job.status == "queued"
    first.server_close()

    second = _test_server(tmp_path)
    try:
        recovered = second.get_chat_job("restart-request")
        assert recovered is not None
        assert recovered.status == "recovered_after_restart"
        assert recovered.recovery_disposition == "failed_without_replay"
        assert recovered.result is not None
        assert recovered.result["automatic_replay_performed"] is False

        replay, created, error = second.submit_chat_job(
            user_text="slow", input_field="test", session_id="restart-session",
            no_carryover=False, client="isolated-test", request_id="restart-request",
        )
        assert error is None
        assert created is False
        assert replay is recovered
        assert _FakeSession.execution_count == 0
    finally:
        second.close_sessions()
        second.server_close()


def test_daemon_job_snapshot_carries_transient_exact_user_text_binding() -> None:
    user_text = "Pierwsza dokładna wiadomość użytkownika."
    job = runtime_daemon.DaemonChatJob(
        request_id="binding-request",
        user_text=user_text,
        input_field="message",
        session_id="binding-session",
        no_carryover=False,
        client="isolated-test",
    )
    snapshot = job.snapshot()
    assert snapshot["user_text"] == user_text
    assert snapshot["user_text_sha256"] == runtime_daemon.hashlib.sha256(
        user_text.encode("utf-8")
    ).hexdigest()
    assert snapshot["input_field"] == "message"


def test_start_daemon_rejects_invalid_source_provenance_before_side_effects(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )
    monkeypatch.setattr(
        runtime_daemon,
        "read_source_provenance",
        lambda *_args, **_kwargs: SimpleNamespace(
            to_dict=lambda: {"status": "invalid", "limitations": ["bad source"]}
        ),
    )
    monkeypatch.setattr(
        runtime_daemon,
        "_probe_daemon_status",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("endpoint probe must not run before provenance gate")
        ),
    )

    result = runtime_daemon.start_daemon(JaznConfig(root=tmp_path), startup_timeout=0.1)

    assert result["ok"] is False
    assert result["started"] is False
    assert result["error_code"] == "source_provenance_not_verified"
    assert not (tmp_path / "memory").exists()


def test_low_level_daemon_entrypoint_cannot_bypass_provenance_gate(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )
    monkeypatch.setattr(
        runtime_daemon,
        "read_source_provenance",
        lambda *_args, **_kwargs: SimpleNamespace(
            to_dict=lambda: {"status": "invalid", "limitations": ["bad source"]}
        ),
    )
    monkeypatch.setattr(
        runtime_daemon,
        "build_runtime_write_access_status",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("memory initialization must not run before provenance gate")
        ),
    )

    exit_code = runtime_daemon.run_daemon(JaznConfig(root=tmp_path), port=0)
    diagnostic = capsys.readouterr().err

    assert exit_code == 3
    assert '"error_code": "source_provenance_not_verified"' in diagnostic
    assert not (tmp_path / "memory").exists()


def test_start_daemon_reports_unwritable_runtime_workspace_without_traceback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_text("blocked", encoding="utf-8")
    monkeypatch.setattr(
        runtime_daemon,
        "_probe_daemon_status",
        lambda *_args, **_kwargs: (None, None, None),
    )
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )
    monkeypatch.setattr(
        runtime_daemon,
        "daemon_log_dir",
        lambda _root: blocked_parent / "daemon",
    )

    result = runtime_daemon.start_daemon(JaznConfig(root=tmp_path), startup_timeout=0.1)

    assert result["ok"] is False
    assert result["started"] is False
    assert result["error_code"] == "runtime_workspace_unwritable"


def test_start_daemon_reports_log_open_permission_failure_without_traceback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    log_dir = tmp_path / "external-runtime-state" / "daemon"
    original_open = Path.open

    def blocked_log_open(path: Path, *args, **kwargs):
        if path == log_dir / "stdout.log":
            raise PermissionError(13, "host denied daemon log write", str(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(
        runtime_daemon,
        "_probe_daemon_status",
        lambda *_args, **_kwargs: (None, None, None),
    )
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )
    monkeypatch.setattr(runtime_daemon, "daemon_log_dir", lambda _root: log_dir)
    monkeypatch.setattr(
        runtime_daemon,
        "build_runtime_write_access_status",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("memory initialization must follow the workspace write preflight")
        ),
    )
    monkeypatch.setattr(Path, "open", blocked_log_open)

    result = runtime_daemon.start_daemon(JaznConfig(root=tmp_path), startup_timeout=0.1)

    assert result["ok"] is False
    assert result["started"] is False
    assert result["error_code"] == "runtime_workspace_unwritable"
    assert result["stdout_log"] == str(log_dir / "stdout.log")


def test_start_daemon_reports_unwritable_memory_root_before_spawning(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        runtime_daemon,
        "_probe_daemon_status",
        lambda *_args, **_kwargs: (None, None, None),
    )
    monkeypatch.setattr(
        runtime_daemon,
        "verify_package_integrity_manifest",
        lambda _root: {"ok": True, "errors": []},
    )
    monkeypatch.setattr(
        runtime_daemon,
        "build_runtime_write_access_status",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            PermissionError(13, "host denied memory write")
        ),
    )

    result = runtime_daemon.start_daemon(JaznConfig(root=tmp_path), startup_timeout=0.1)

    assert result["ok"] is False
    assert result["started"] is False
    assert result["error_code"] == "runtime_memory_root_unwritable"
    assert "runtime-bootstrap" in result["recovery_hint"]


def test_watchdog_terminalizes_orchestration_stall_and_replaces_queue_worker(tmp_path: Path) -> None:
    """A stall before RuntimeSessionWorker._call must not poison the daemon queue.

    This reproduces the production failure where a job remained ``running``
    beyond its execution deadline because the normal per-session timeout owner
    was never reached.  The daemon-level watchdog must terminalize that job and
    allow a fresh queue worker to process later requests.
    """

    _FakeSession.reset()
    server = _test_server(tmp_path, execution_timeout=_TEST_EXECUTION_TIMEOUT_SECONDS)
    original_get_session = server.get_session
    stalled = threading.Event()
    release = threading.Event()
    stalled_finished = threading.Event()
    started = time.monotonic()
    persist_observations: list[dict[str, Any]] = []
    original_persist = server._persist_chat_jobs_locked

    def observed_persist(*, stage: str = "runtime") -> bool:
        began = time.monotonic()
        outcome: bool | None = None
        try:
            outcome = original_persist(stage=stage)
            return outcome
        finally:
            persist_observations.append({
                "stage": stage,
                "elapsed_ms": round((time.monotonic() - began) * 1000, 3),
                "ok": outcome,
            })

    def evidence(job: runtime_daemon.DaemonChatJob) -> dict[str, Any]:
        # Failure-only, best-effort observation of synthetic state. Do not
        # acquire daemon/turn locks, perform recovery or poll a mutating API.
        context = job.turn_context
        result = job.result or {}
        worker = server._chat_worker_thread
        watchdog = server._chat_watchdog_thread
        return {
            "request_id": job.request_id,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
            "status": job.status,
            "error": job.error,
            "error_code": result.get("error_code"),
            "timeout_owner": result.get("timeout_owner"),
            "execution_started": result.get("execution_started"),
            "durable_revocation_verified": result.get("durable_revocation_verified"),
            "recovery_disposition": job.recovery_disposition,
            "started_at_utc": job.started_at_utc,
            "completed_at_utc": job.completed_at_utc,
            "job_generation": job.worker_generation,
            "worker_generation": server._chat_worker_generation,
            "worker_alive": worker is not None and worker.is_alive(),
            "watchdog_alive": watchdog is not None and watchdog.is_alive(),
            "watchdog_terminalized": job.watchdog_terminalized,
            "execution_settlement_pending": job.execution_settlement_pending,
            "execution_recovery_required": server._chat_execution_recovery_required,
            "last_recovery_persist_error": server.state.last_recovery_persist_error,
            "deadline_remaining_seconds": (
                round(context.deadline_monotonic - time.monotonic(), 6)
                if context is not None else None
            ),
            "session_worker_attached": job.active_session_worker is not None,
            "stall_entered": stalled.is_set(),
            "stall_released": release.is_set(),
            "stall_finished": stalled_finished.is_set(),
            "done_event": job.done_event.is_set(),
            "execution_count": _FakeSession.execution_count,
            "persist_observations": list(persist_observations),
        }

    def await_observed(event: threading.Event, *, label: str, job: runtime_daemon.DaemonChatJob) -> None:
        assert event.wait(_TEST_SYNC_GUARD_SECONDS), {
            "message": f"timed out waiting for {label}",
            "evidence": evidence(job),
        }

    server._persist_chat_jobs_locked = observed_persist  # type: ignore[method-assign]

    def blocking_get_session(session_id, *, no_carryover=False, client="daemon_http"):
        if session_id == "orchestration-stall":
            stalled.set()
            if not release.wait(_TEST_SYNC_GUARD_SECONDS):
                raise RuntimeError("test guard expired while orchestration was stalled")
            stalled_finished.set()
        return original_get_session(session_id, no_carryover=no_carryover, client=client)

    server.get_session = blocking_get_session  # type: ignore[method-assign]
    try:
        slow, created, error = server.submit_chat_job(
            user_text="fast",
            input_field="test",
            session_id="orchestration-stall",
            no_carryover=False,
            client="isolated-test",
            request_id="orchestration-stall-request",
        )
        assert created is True and error is None and slow is not None
        await_observed(stalled, label="orchestration stall start", job=slow)
        await_observed(slow.done_event, label="orchestration watchdog timeout", job=slow)
        assert slow.status == "execution_timeout", evidence(slow)
        assert slow.result is not None
        assert slow.result["error_code"] == "execution_timeout"
        assert slow.recovery_disposition == "watchdog_terminalized_without_replay"

        fast, created, error = server.submit_chat_job(
            user_text="fast",
            input_field="test",
            session_id="after-orchestration-stall",
            no_carryover=False,
            client="isolated-test",
            request_id="after-orchestration-stall-request",
        )
        assert created is True and error is None and fast is not None
        await_observed(fast.done_event, label="post-watchdog fast job completion", job=fast)
        assert fast.status == "completed", {"slow": evidence(slow), "fast": evidence(fast)}

        release.set()
        await_observed(stalled_finished, label="stalled orchestration release", job=slow)
        assert slow.status == "execution_timeout", evidence(slow)
        assert slow.result is not None
        assert slow.result["error_code"] == "execution_timeout"
        summary = server.chat_job_summary()
        assert summary["execution_timeout"] == 1
        assert summary["completed"] == 1
        assert summary["watchdog_alive"] is True
        assert summary["worker_generation"] >= 2
    finally:
        release.set()
        server.close_sessions()
        server.server_close()


def test_daemon_default_execution_budget_is_distinct_from_one_shot_runtime(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    config = JaznConfig(root=root)
    server = runtime_daemon.JaznDaemonServer(
        ("127.0.0.1", 0),
        runtime_daemon.JaznDaemonHandler,
        config=config,
        marker_path=marker,
        session_factory=_FakeSession,
    )
    try:
        assert config.runtime_turn_timeout_seconds == 45.0
        assert config.daemon_chat_execution_timeout_seconds == 180.0
        assert config.deep_recall_turn_timeout_seconds == 600.0
        assert server.execution_timeout_seconds == 180.0
    finally:
        server.close_sessions()
        server.server_close()


def test_daemon_start_command_propagates_execution_timeout(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    cmd = runtime_daemon.build_daemon_start_command(
        tmp_path,
        execution_timeout_seconds=321.0,
    )
    idx = cmd.index("--daemon-chat-timeout")
    assert cmd[idx + 1] == "321.0"

class _SqliteFailureThenSuccessSession:
    attempts = 0
    instance_count = 0

    def __init__(self, _config, **kwargs) -> None:
        import sqlite3

        type(self).instance_count += 1
        self.instance_id = type(self).instance_count
        self._sqlite3 = sqlite3
        self.state = SimpleNamespace(session_id=kwargs.get("session_id"))

    def process_user_text(self, user_text: str, **_kwargs) -> dict:
        type(self).attempts += 1
        if type(self).attempts == 1:
            raise self._sqlite3.DatabaseError("database disk image is malformed")
        return {
            "ok": True,
            "final_visible_text": user_text,
            "instance_id": self.instance_id,
        }

    def close(self) -> None:
        return


def test_sqlite_database_error_fails_only_one_job_and_worker_recovers(tmp_path: Path) -> None:
    _SqliteFailureThenSuccessSession.attempts = 0
    _SqliteFailureThenSuccessSession.instance_count = 0
    root = tmp_path.resolve()
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    server = runtime_daemon.JaznDaemonServer(
        ("127.0.0.1", 0),
        runtime_daemon.JaznDaemonHandler,
        config=JaznConfig(root=root),
        marker_path=marker,
        session_factory=_SqliteFailureThenSuccessSession,
        execution_timeout_seconds=1.0,
    )
    server.write_marker = lambda **_kwargs: {"manifest_current_sha256": None}  # type: ignore[method-assign]
    try:
        failed, created, error = server.submit_chat_job(
            user_text="first",
            input_field="test",
            session_id="sqlite-session",
            no_carryover=False,
            client="isolated-test",
            request_id="sqlite-failure",
        )
        assert created is True and error is None and failed is not None
        _await_event(failed.done_event, label="SQLite failure job completion")
        assert failed.status == "failed"
        assert failed.result is not None
        assert failed.result["error_code"] == "runtime_sqlite_error"
        assert failed.result["recovery_disposition"] == "session_retired_no_automatic_database_recovery"
        assert failed.result["sqlite"]["exception_type"] == "DatabaseError"
        assert server.chat_job_summary()["worker_state"] == "alive"

        succeeded, created, error = server.submit_chat_job(
            user_text="second",
            input_field="test",
            session_id="sqlite-session",
            no_carryover=False,
            client="isolated-test",
            request_id="sqlite-recovery",
        )
        assert created is True and error is None and succeeded is not None
        _await_event(succeeded.done_event, label="SQLite recovery job completion")
        assert succeeded.status == "completed"
        assert succeeded.result is not None
        assert succeeded.result["instance_id"] >= 2
        assert server.chat_job_summary()["worker_state"] == "alive"
    finally:
        server.close_sessions()
        server.server_close()


@pytest.mark.parametrize("fault", [
    "lost_ack", "before_submit", "result_unavailable", "replacement_instance",
    "wrong_fingerprint", "missing_request_id", "not_accepted",
    "persist_refused",
])
def test_cp9_uncertain_submit_reconciles_only_matching_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    """Inject failures at exact wire boundaries, never scheduler sleeps."""
    _FakeSession.reset()
    server = _test_server(tmp_path, execution_timeout=10.0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    request_id = "cp9-deterministic-" + fault
    calls: list[tuple[str, str]] = []
    original_http = runtime_daemon.http_json
    original_persist = server._persist_chat_jobs_locked

    if fault == "persist_refused":
        def refuse_admission(*, stage: str = "runtime") -> bool:
            if stage == "job_submitted":
                return False
            return original_persist(stage=stage)
        monkeypatch.setattr(server, "_persist_chat_jobs_locked", refuse_admission)

    def wire(
        method: str, url: str, payload: dict[str, Any] | None = None, *,
        timeout: float = runtime_daemon.DEFAULT_HTTP_TIMEOUT_SECONDS,
        token: str | None = None,
    ) -> dict[str, Any]:
        endpoint = url.split("/", 3)[-1]
        calls.append((method, endpoint))
        if method == "POST" and endpoint == "chat-submit":
            assert payload is not None
            assert payload["request_id"] == request_id
            assert payload["expected_daemon_instance_id"] == server.daemon_instance_id
            if fault == "before_submit":
                raise TimeoutError("injected before submission")
            if fault == "persist_refused":
                # Server must reject before publishing a job; lose that response.
                import urllib.error
                with pytest.raises(urllib.error.HTTPError):
                    original_http(method, url, payload, timeout=timeout, token=token)
                raise TimeoutError("injected loss of admission refusal")
            accepted = original_http(method, url, payload, timeout=timeout, token=token)
            assert accepted["accepted"] is True
            assert accepted["request_id"] == request_id
            raise TimeoutError("injected loss after admission")
        if method == "GET" and endpoint.startswith("chat-result/"):
            if fault == "result_unavailable":
                raise TimeoutError("injected result transport failure")
            result = original_http(method, url, payload, timeout=timeout, token=token)
            if fault == "replacement_instance":
                result["daemon_instance_id"] = "replacement-instance"
            elif fault == "wrong_fingerprint":
                result["request_fingerprint"] = "0" * 64
            elif fault == "missing_request_id":
                result.pop("request_id")
            elif fault == "not_accepted":
                result["accepted"] = False
            return result
        return original_http(method, url, payload, timeout=timeout, token=token)

    monkeypatch.setattr(runtime_daemon, "http_json", wire)
    # The legacy error status probe is not part of this fault injection.
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_kw: {})
    try:
        result = runtime_daemon.chat_daemon(
            server.config, "slow", host="127.0.0.1", port=port,
            request_id=request_id, expected_daemon_instance_id=server.daemon_instance_id,
            timeout=_TEST_CLIENT_WAIT_TIMEOUT_SECONDS,
            poll_interval=_TEST_CLIENT_POLL_INTERVAL_SECONDS,
        )
        assert calls == [("POST", "chat-submit"), ("GET", "chat-result/" + request_id)]
        assert result["request_id"] == request_id
        assert result["must_not_resubmit_user_message"] is True
        assert result["submit_acknowledged"] is False
        assert result["error_code"] == "daemon_chat_pending"
        if fault == "lost_ack":
            assert result["accepted"] is True
            assert result["admission_reconciled"] is True
            assert result["request_acceptance"] == "confirmed"
            assert result["submit_outcome_authoritative"] is True
        else:
            assert result["accepted"] is None
            assert result["request_acceptance"] == "unknown"
            assert result["client_wait_status"] == "submit_outcome_unknown"
            assert result["submit_outcome_authoritative"] is False
            assert "final_visible_text" not in result
        if fault in {"before_submit", "persist_refused"}:
            assert server.get_chat_job(request_id) is None
            assert _FakeSession.execution_count == 0
            return
        _await_event(_FakeSession.slow_started, label="admitted request start")
        job = server.get_chat_job(request_id)
        assert job is not None
        _FakeSession.release_slow.set()
        _await_event(job.done_event, label="admitted request completion")
        assert _FakeSession.execution_count == 1
        with server._chat_jobs_lock:
            rows = server._read_chat_admission_ledger_locked() or []
            assert sum(row.get("request_id") == request_id for row in rows) == 1
        assert server.chat_job_summary()["completed"] == 1
    finally:
        _FakeSession.release_slow.set()
        server.shutdown()
        server.close_sessions()
        server.server_close()
        _join_thread(thread, label="CP9 HTTP server thread")


def test_cp9_unknown_unpinned_submit_cannot_adopt_later_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def wire(method: str, url: str, *_a: Any, **_kw: Any) -> dict[str, Any]:
        calls.append(method)
        if method == "GET" and url.endswith("/live"):
            return {}
        if method == "POST":
            raise TimeoutError("injected lost ACK")
        pytest.fail("unbound result lookup is not authorized")

    monkeypatch.setattr(runtime_daemon, "http_json", wire)
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_kw: {})
    result = runtime_daemon.chat_daemon(
        JaznConfig(root=tmp_path), "synthetic input", request_id="cp9-no-pin",
        timeout=_TEST_CLIENT_WAIT_TIMEOUT_SECONDS,
    )
    assert calls == ["GET", "POST"]
    assert result["accepted"] is None
    assert result["request_acceptance"] == "unknown"
    assert result["must_not_resubmit_user_message"] is True


@pytest.mark.parametrize("error_factory", [
    pytest.param(lambda: TimeoutError("receipt timeout"), id="timeout"),
    pytest.param(lambda: ConnectionResetError("receipt reset"), id="reset"),
    pytest.param(lambda: urllib.error.URLError("unreachable"), id="url-error"),
    pytest.param(lambda: urllib.error.HTTPError(
        "http://127.0.0.1/chat-result/cp9", 404, "absent", Message(), None
    ), id="http-404"),
    pytest.param(lambda: IncompleteRead(b"partial", 1), id="incomplete-read"),
    pytest.param(lambda: BadStatusLine("invalid status"), id="bad-status-line"),
    pytest.param(lambda: json.JSONDecodeError("bad JSON", "{", 1), id="json"),
    pytest.param(lambda: UnicodeDecodeError("utf-8", b"\\xff", 0, 1, "invalid"), id="utf8"),
    pytest.param(lambda: RecursionError("nested JSON"), id="recursion"),
])
def test_cp9_receipt_transport_errors_preserve_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    error_factory: Callable[[], Exception],
) -> None:
    calls: list[str] = []

    def wire(method: str, url: str, *_a: Any, **_kw: Any) -> dict[str, Any]:
        calls.append(method)
        if method == "POST":
            raise TimeoutError("submit ACK lost")
        assert url.endswith("/chat-result/cp9-typed-error")
        raise error_factory()

    def status_failed(*_a: Any, **_kw: Any) -> dict[str, Any]:
        raise OSError("optional diagnostic unavailable")

    monkeypatch.setattr(runtime_daemon, "http_json", wire)
    monkeypatch.setattr(runtime_daemon, "status_daemon", status_failed)
    result = runtime_daemon.chat_daemon(
        JaznConfig(root=tmp_path), "synthetic input",
        request_id="cp9-typed-error", expected_daemon_instance_id="cp9-instance",
        timeout=_TEST_CLIENT_WAIT_TIMEOUT_SECONDS,
    )
    assert calls == ["POST", "GET"]
    assert result["request_id"] == "cp9-typed-error"
    assert result["accepted"] is None
    assert result["request_acceptance"] == "unknown"
    assert result["submit_outcome_authoritative"] is False
    assert result["must_not_resubmit_user_message"] is True
    assert result["reconciliation_error_type"] == type(error_factory()).__name__
    assert result["status_probe_error_type"] == "OSError"
    assert "final_visible_text" not in result


def test_cp9_incomplete_live_probe_cannot_adopt_later_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def wire(method: str, url: str, *_a: Any, **_kw: Any) -> dict[str, Any]:
        calls.append(method)
        if method == "GET" and url.endswith("/live"):
            raise IncompleteRead(b"partial", 1)
        if method == "POST":
            raise TimeoutError("submit ACK lost")
        pytest.fail("unexpected unbound receipt lookup")

    monkeypatch.setattr(runtime_daemon, "http_json", wire)
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_kw: {})
    result = runtime_daemon.chat_daemon(
        JaznConfig(root=tmp_path), "synthetic input", request_id="cp9-no-live-pin",
        timeout=_TEST_CLIENT_WAIT_TIMEOUT_SECONDS,
    )
    assert calls == ["GET", "POST"]
    assert result["accepted"] is None
    assert result["request_acceptance"] == "unknown"
    assert result["must_not_resubmit_user_message"] is True


@pytest.mark.parametrize("overlay_enabled", [False, True], ids=["canonical", "overlay"])
def test_cp9_unexpected_receipt_defect_is_not_masked_or_replayed(
    tmp_path: Path, overlay_enabled: bool,
) -> None:
    # Other modules install the public overlay during collection.
    # Fresh interpreters keep both assertions independent of collection order.
    child = r"""
import sys
from pathlib import Path
from unittest.mock import patch
from latka_jazn.config import JaznConfig
from latka_jazn.core import chat_command_contract, runtime_daemon

assert not getattr(chat_command_contract, "_turn_authority_runtime_overlay_installed", False)
canonical = runtime_daemon.chat_daemon
overlay_enabled = sys.argv[2] == "overlay"
if overlay_enabled:
    from latka_jazn.core.turn_authority_runtime_overlay import install_turn_authority_runtime_overlay
    state = install_turn_authority_runtime_overlay()
    assert state["installed"] is True and state["already_installed"] is False
    assert runtime_daemon.chat_daemon is not canonical

calls = []
def wire(method, url, *_a, **_kw):
    calls.append(method)
    if method == "POST":
        raise TimeoutError("submit ACK lost")
    assert url.endswith("/chat-result/cp9-receipt-defect")
    raise AssertionError("injected programmer defect")

with patch.object(runtime_daemon, "http_json", wire), patch.object(
    runtime_daemon, "status_daemon", return_value={}
):
    kwargs = dict(
        request_id="cp9-receipt-defect", expected_daemon_instance_id="cp9-instance",
        timeout=0.10,
    )
    config = JaznConfig(root=Path(sys.argv[1]))
    if overlay_enabled:
        result = runtime_daemon.chat_daemon(config, "synthetic input", **kwargs)
        assert result["ok"] is False
        assert result["accepted"] is None and result["done"] is False
        assert result["error_code"] == "daemon_chat_pending"
        assert result["request_id"] == kwargs["request_id"]
        assert result["request_acceptance"] == "unknown"
        assert result["submit_outcome_authoritative"] is False
        assert result["must_not_resubmit_user_message"] is True
        assert result["submit_acknowledged"] is False
        assert result["safe_recovery"] == "poll_same_request_id_before_any_retry"
        assert result["recovery_error_type"] == "AssertionError"
        assert "injected programmer defect" in result["error"]
        assert "final_visible_text" not in result
    else:
        try:
            canonical(config, "synthetic input", **kwargs)
        except AssertionError as exc:
            assert str(exc) == "injected programmer defect"
        else:
            raise AssertionError("canonical receipt defect was masked")
    assert calls == ["POST", "GET"], calls
"""
    completed = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-c", child, str(tmp_path),
         "overlay" if overlay_enabled else "canonical"],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
