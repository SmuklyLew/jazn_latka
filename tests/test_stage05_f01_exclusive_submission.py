"""F01: one durable submitter and immutable terminal idempotency results."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from pathlib import Path
from threading import Barrier, Event
from typing import Any

import pytest

from latka_jazn.bridge.secure_host_runtime_gateway import (
    GatewayConfig, GatewayError, SecureHostRuntimeGateway,
)
from latka_jazn.runtime.idempotency import IdempotencyStore, payload_hash
from latka_jazn.runtime.operation_registry import OperationConflictError, OperationRegistry


_REQUEST = "f01-exclusive-synthetic"
_PAYLOAD = {"message": "synthetic input", "request_id": _REQUEST,
            "client": "secure_mcp_gateway"}


def _reserve(registry: OperationRegistry, payload: dict[str, Any] | None = None) -> bool:
    return registry.reserve_submission(
        operation_id=_REQUEST, operation_kind="chat_turn",
        payload=_PAYLOAD if payload is None else payload,
    )


def _reserve_process(root: Path, barrier: Any, outcomes: Any) -> None:
    registry = OperationRegistry(root)
    barrier.wait(timeout=60)
    outcomes.put(_reserve(registry))


@pytest.mark.parametrize("pre_registered", [False, True])
def test_only_one_process_gets_submission_right(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pre_registered: bool,
) -> None:
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace"))
    root = tmp_path / "runtime"
    root.mkdir()
    registry = OperationRegistry(root)
    if pre_registered:
        registry.claim(operation_id=_REQUEST, operation_kind="chat_turn", payload=_PAYLOAD)
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    outcomes = ctx.Queue()
    children = [ctx.Process(target=_reserve_process, args=(root, barrier, outcomes)) for _ in range(2)]
    started = []
    try:
        for child in children:
            child.start()
            started.append(child)
        assert sorted([outcomes.get(timeout=60), outcomes.get(timeout=60)]) == [False, True]
        for child in started:
            child.join(timeout=60)
            assert child.exitcode == 0
    finally:
        for child in started:
            if child.is_alive():
                child.terminate()
            child.join(timeout=10)
        outcomes.close()
        outcomes.join_thread()
    record = OperationRegistry(root).get(_REQUEST)
    assert record is not None
    assert record.state == "submitted"
    assert record.attempt_count == 1
    assert not _reserve(OperationRegistry(root))


def _gateway(root: Path) -> SecureHostRuntimeGateway:
    return SecureHostRuntimeGateway(GatewayConfig(runtime_root=root, daemon_token="synthetic-token"))


def test_two_gateway_instances_only_post_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace"))
    root = tmp_path / "runtime"
    root.mkdir()
    gateways = [_gateway(root), _gateway(root)]
    start = Barrier(2)
    polled = Event()
    calls: list[str] = []

    def transport(method: str, path: str, payload: dict[str, Any] | None = None,
                  *, retry_safe: bool | None = None) -> dict[str, Any]:
        calls.append(method)
        if method == "POST":
            assert path == "/chat"
            assert payload == {**_PAYLOAD, "expected_daemon_instance_id": "synthetic-instance"}
            record = OperationRegistry(root).get(_REQUEST)
            assert record is not None and record.state == "submitted" and record.attempt_count == 1
            assert polled.wait(timeout=30)
        else:
            assert method == "GET" and path.startswith("/chat-result?")
            assert payload is None
            polled.set()
        return {"accepted": True, "done": False, "status": "running", "request_id": _REQUEST,
                "daemon_instance_id": "synthetic-instance"}

    def invoke(gateway: SecureHostRuntimeGateway) -> dict[str, Any]:
        start.wait(timeout=30)
        return gateway.chat("synthetic input", request_id=_REQUEST)

    for gateway in gateways:
        monkeypatch.setattr(gateway, "_verified_submission_instance", lambda: "synthetic-instance")
        monkeypatch.setattr(gateway, "_http_json", transport)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(invoke, gateway) for gateway in gateways]
        for future in futures:
            result = future.result(timeout=60)
            assert result["chatgpt_host_presentation"]["action"] == "poll_runtime"
    assert sorted(calls) == ["GET", "POST"]
    record = OperationRegistry(root).get(_REQUEST)
    assert record is not None and record.attempt_count == 1


def test_reopen_after_reservation_without_post_never_resends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(tmp_path / "workspace"))
    root = tmp_path / "runtime"
    root.mkdir()
    assert _reserve(OperationRegistry(root))
    gateway = _gateway(root)
    calls: list[str] = []

    def transport(method: str, path: str, payload: dict[str, Any] | None = None,
                  *, retry_safe: bool | None = None) -> dict[str, Any]:
        calls.append(method)
        assert method == "GET" and payload is None
        raise GatewayError("daemon_rejected:chat_job_not_found")

    monkeypatch.setattr(gateway, "_http_json", transport)
    with pytest.raises(GatewayError, match="chat_job_not_found"):
        gateway.chat("synthetic input", request_id=_REQUEST)
    assert calls == ["GET"]
    record = gateway.operations.get(_REQUEST)
    assert record is not None and record.state == "submitted" and record.attempt_count == 1
    with pytest.raises(OperationConflictError, match="operation_id_payload_conflict"):
        _reserve(gateway.operations, {**_PAYLOAD, "message": "different"})
    with pytest.raises(OperationConflictError, match="operation_cannot_return_to_registered"):
        gateway.operations.transition(_REQUEST, "registered")
    assert gateway.operations.get(_REQUEST) == record


def _claim(store: IdempotencyStore) -> None:
    decision = store.claim(
        idempotency_key="f01-cache", operation="mcp:jazn_generate_visible_reply",
        turn_id="synthetic-turn", trace_id="synthetic-trace",
        contract_hash="a" * 64, payload_hash_value=payload_hash(_PAYLOAD),
    )
    assert decision.execute


@pytest.mark.parametrize("state", ["completed", "error"])
def test_terminal_cache_is_immutable_across_reopen(tmp_path: Path, state: str) -> None:
    db = tmp_path / "audit.sqlite3"
    store = IdempotencyStore(db)
    _claim(store)
    with pytest.raises(ValueError, match="idempotency_invalid_final_state"):
        store.finalize("f01-cache", {}, state="claimed")
    pending = store.get("f01-cache")
    assert pending is not None and pending["state"] == "claimed"
    store.finalize("f01-cache", {"answer": "original"}, state=state)
    before = store.get("f01-cache")
    assert before is not None and before["state"] == state
    reopened = IdempotencyStore(db)
    reopened.finalize("f01-cache", {"answer": "original"}, state=state)
    with pytest.raises(ValueError, match="idempotency_terminal_conflict"):
        reopened.finalize("f01-cache", {"answer": "different"}, state=state)
    with pytest.raises(ValueError, match="idempotency_terminal_conflict"):
        reopened.finalize("f01-cache", {"answer": "original"},
                          state="error" if state == "completed" else "completed")
    assert reopened.get("f01-cache") == before
    with pytest.raises(KeyError):
        reopened.finalize("unknown-key", {"answer": "unknown"})


def test_two_cache_finalizers_cannot_replace_the_winner(tmp_path: Path) -> None:
    db = tmp_path / "audit.sqlite3"
    _claim(IdempotencyStore(db))
    start = Barrier(2)

    def settle(answer: str) -> str | None:
        store = IdempotencyStore(db)
        start.wait(timeout=30)
        try:
            store.finalize("f01-cache", {"answer": answer})
        except ValueError as exc:
            assert str(exc) == "idempotency_terminal_conflict"
            return None
        return answer

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(settle, answer) for answer in ("A", "B")]
        winners = [value for future in futures if (value := future.result(timeout=60)) is not None]
    assert len(winners) == 1
    record = IdempotencyStore(db).get("f01-cache")
    assert record is not None and record["result"] == {"answer": winners[0]}
