"""F01-C: a new MCP submission is pinned to one verified daemon."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from latka_jazn.bridge.secure_host_runtime_gateway import (
    GatewayConfig, GatewayError, SecureHostRuntimeGateway,
)
from latka_jazn.core import runtime_daemon
from latka_jazn.runtime.operation_registry import OperationConflictError, OperationRegistry
from latka_jazn.version import PACKAGE_VERSION_FULL


_REQUEST = "f01-pin-request"
_INSTANCE = "synthetic-original"
_MESSAGE = "synthetic input"


def _gateway(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SecureHostRuntimeGateway:
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace"))
    return SecureHostRuntimeGateway(GatewayConfig(runtime_root=tmp_path, daemon_token="synthetic"))


def _status(root: Path) -> dict[str, Any]:
    return {
        "active_state": "active_trusted", "daemon_instance_id": _INSTANCE,
        "endpoint_identity_matches": True, "endpoint_instance_matches": True,
        "heartbeat_fresh": True, "package_integrity_verified": True,
        "source_provenance_verified": True, "runtime_version": PACKAGE_VERSION_FULL,
        "active_root": str(root), "ping": {"runtime_version": PACKAGE_VERSION_FULL},
    }


def _ready(root: Path) -> dict[str, Any]:
    return {"daemon_instance_id": _INSTANCE, "runtime_version": PACKAGE_VERSION_FULL,
            "readiness_ok": True, "liveness_ok": True, "heartbeat_fresh": True,
            "runtime_write_ready": True, "active_root": str(root)}


@pytest.mark.parametrize("field,bad", [
    ("endpoint_identity_matches", False), ("endpoint_instance_matches", None),
    ("heartbeat_fresh", False), ("package_integrity_verified", False),
    ("source_provenance_verified", False), ("runtime_version", "other"),
    ("daemon_instance_id", None), ("active_root", ""), ("ping", {}),
])
def test_unverified_status_never_reserves_or_posts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, bad: object,
) -> None:
    gateway = _gateway(tmp_path, monkeypatch)
    status = _status(tmp_path)
    status[field] = bad
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_k: status)
    monkeypatch.setattr(gateway, "_http_json", lambda *_a, **_k: pytest.fail("unverified transport"))
    with pytest.raises(GatewayError, match="daemon_submission_identity_unverified"):
        gateway.chat(_MESSAGE, request_id=_REQUEST)
    assert gateway.operations.get(_REQUEST) is None


@pytest.mark.parametrize("field,bad", [
    ("daemon_instance_id", "replacement"), ("readiness_ok", False),
    ("runtime_write_ready", False), ("liveness_ok", False),
    ("heartbeat_fresh", False), ("runtime_version", "other"), ("active_root", ""),
])
def test_unverified_readiness_never_posts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, bad: object,
) -> None:
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_k: _status(tmp_path))
    ready = _ready(tmp_path)
    ready[field] = bad
    def transport(method: str, path: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        assert (method, path) == ("GET", "/ready")
        return ready
    monkeypatch.setattr(gateway, "_http_json", transport)
    with pytest.raises(GatewayError, match="daemon_submission_readiness_unverified"):
        gateway.chat(_MESSAGE, request_id=_REQUEST)
    assert gateway.operations.get(_REQUEST) is None


@pytest.mark.parametrize("bad_ack", ["none", "instance", "request", "missing", "replacement_rejects"])
def test_pin_persisted_before_post_and_never_rebound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_ack: str,
) -> None:
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(runtime_daemon, "status_daemon", lambda *_a, **_k: _status(tmp_path))
    calls: list[tuple[str, str]] = []
    def transport(method: str, path: str, payload: dict[str, Any] | None = None,
                  **_k: Any) -> dict[str, Any]:
        calls.append((method, path))
        if path == "/ready":
            return _ready(tmp_path)
        response: dict[str, Any] = {"accepted": True, "done": False, "status": "running",
                                    "request_id": _REQUEST, "daemon_instance_id": _INSTANCE}
        if method == "POST":
            assert payload is not None and payload["expected_daemon_instance_id"] == _INSTANCE
            record = gateway.operations.get(_REQUEST)
            assert record is not None and record.state == "submitted"
            assert record.relation == {"session_id": "", "daemon_instance_id": _INSTANCE}
            if bad_ack == "replacement_rejects":
                raise GatewayError("daemon_rejected:daemon_instance_mismatch")
            if bad_ack == "instance":
                response["daemon_instance_id"] = "replacement"
            elif bad_ack == "request":
                response["request_id"] = "another-request"
            elif bad_ack == "missing":
                response.pop("daemon_instance_id")
        else:
            assert path.startswith("/chat-result?")
            response["daemon_instance_id"] = "replacement"
        return response

    monkeypatch.setattr(gateway, "_http_json", transport)
    if bad_ack == "replacement_rejects":
        with pytest.raises(GatewayError, match="daemon_instance_mismatch"):
            gateway.chat(_MESSAGE, request_id=_REQUEST)
    else:
        response = gateway.chat(_MESSAGE, request_id=_REQUEST)
        assert response["chatgpt_host_presentation"]["action"] == "poll_runtime"
        if bad_ack != "none":
            assert response["error_code"] == "daemon_submit_authority_unverified"
            assert response["submit_outcome_authoritative"] is False
    reopened = _gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(reopened, "_http_json", transport)
    monkeypatch.setattr(reopened, "_verified_submission_instance",
                        lambda: pytest.fail("must not obtain a new pin"))
    with pytest.raises(GatewayError, match="daemon_poll_authority_unverified"):
        reopened.chat(_MESSAGE, request_id=_REQUEST)
    assert calls.count(("POST", "/chat")) == 1
    assert calls.count(("GET", "/ready")) == 1
    record = reopened.operations.get(_REQUEST)
    assert record is not None and record.relation == {"session_id": "", "daemon_instance_id": _INSTANCE}
    assert record.attempt_count == 1
    with pytest.raises(OperationConflictError, match="operation_daemon_instance_immutable"):
        reopened.operations.transition(_REQUEST, record.state,
                                       relation={"daemon_instance_id": "replacement"})


@pytest.mark.parametrize("pin", [None, "replacement"])
def test_daemon_rejects_unpinned_or_foreign_mcp_before_admission(
    monkeypatch: pytest.MonkeyPatch, pin: str | None,
) -> None:
    handler = object.__new__(runtime_daemon.JaznDaemonHandler)
    server = SimpleNamespace(daemon_instance_id=_INSTANCE,
                             submit_chat_job=lambda **_k: pytest.fail("must not admit"))
    monkeypatch.setattr(runtime_daemon.JaznDaemonHandler, "_daemon_server", lambda _self: server)
    payload = {"message": _MESSAGE, "client": "secure_mcp_gateway", "request_id": _REQUEST}
    if pin is not None:
        payload["expected_daemon_instance_id"] = pin
    job, created, error = handler._submit_chat_job_from_payload(payload)
    assert job is None and created is False and error is not None
    assert error["error_code"] == ("daemon_instance_pin_required" if pin is None else "daemon_instance_mismatch")
    assert error["must_not_resubmit_user_message"] is True


def test_preexisting_registered_record_cannot_acquire_new_pin(tmp_path: Path) -> None:
    registry = OperationRegistry(tmp_path)
    payload = {"message": _MESSAGE}
    original = registry.claim(operation_id=_REQUEST, operation_kind="chat_turn", payload=payload)
    assert not registry.reserve_submission(operation_id=_REQUEST, operation_kind="chat_turn",
                                           payload=payload, relation={"daemon_instance_id": _INSTANCE})
    assert registry.get(_REQUEST) == original
