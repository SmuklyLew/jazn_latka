"""F01: a durable idempotency key cannot authorize another request identity."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from latka_jazn.mcp.server_legacy_v76 import JaznMcpServer
from latka_jazn.runtime.idempotency import IdempotencyStore, payload_hash


def _identity() -> dict[str, str]:
    return {
        "idempotency_key": "synthetic-explicit-key",
        "operation": "mcp:jazn_generate_visible_reply",
        "turn_id": "synthetic-turn",
        "trace_id": "synthetic-trace",
        "contract_hash": "a" * 64,
        "payload_hash_value": payload_hash({"message": "synthetic"}),
    }


@pytest.mark.parametrize("state", ["claimed", "completed", "error"])
@pytest.mark.parametrize("field", [
    "operation", "turn_id", "trace_id", "contract_hash", "payload_hash_value",
])
def test_durable_claim_conflicts_on_any_immutable_binding(
    tmp_path: Path, state: str, field: str,
) -> None:
    db = tmp_path / "synthetic-audit.sqlite"
    identity = _identity()
    store = IdempotencyStore(db)
    first = store.claim(**identity)
    assert first.state == "new" and first.execute
    result = {"synthetic_result": "CANARY_RESULT"}
    if state != "claimed":
        store.finalize(identity["idempotency_key"], result, state=state)
    before = store.get(identity["idempotency_key"])
    assert before is not None
    assert before["state"] == state

    reopened = IdempotencyStore(db)
    mismatched = {**identity, field: "different"}
    denied = reopened.claim(**mismatched)
    assert denied.state == "conflict"
    assert denied.execute is False
    assert denied.result is None
    assert reopened.get(identity["idempotency_key"]) == before

    same = reopened.claim(**identity)
    assert same.state == "replay"
    assert same.execute is False
    assert same.result == (None if state == "claimed" else result)
    assert reopened.get(identity["idempotency_key"]) == before


@pytest.mark.parametrize("request_in_metadata", [False, True])
def test_private_mcp_explicit_key_cannot_replay_another_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request_in_metadata: bool,
) -> None:
    root = tmp_path / "synthetic"
    (root / "local_resources").mkdir(parents=True)
    calls: list[str] = []

    def dispatch(name: str, args: dict[str, Any], *, request_id: str | None = None) -> dict[str, Any]:
        assert name == "jazn_generate_visible_reply"
        assert request_id is not None
        assert args == {"message": "identical synthetic input"}
        calls.append(request_id)
        return {
            "content": [{"type": "text", "text": "CANARY_RESULT"}],
            "structuredContent": {"ok": True, "action": "display_exact",
                                  "final_visible_text": "CANARY_RESULT"},
            "isError": False,
        }

    def invoke(request_id: str) -> dict[str, Any]:
        server = JaznMcpServer(root=root, token="synthetic-token")
        monkeypatch.setattr(server, "_dispatch", dispatch)
        args: dict[str, Any] = {"message": "identical synthetic input",
                                "idempotency_key": "same-explicit-key"}
        meta: dict[str, Any] = {"authorization": "synthetic-token", "subject": "subject-A"}
        (meta if request_in_metadata else args)["request_id"] = request_id
        return server.call_tool("jazn_generate_visible_reply", args, meta=meta)

    first = invoke("synthetic-request-A")
    assert first["isError"] is False
    denied = invoke("synthetic-request-B")
    assert denied["isError"] is True
    assert "idempotency_conflict" in repr(denied)
    assert "CANARY_RESULT" not in repr(denied)
    same = invoke("synthetic-request-A")
    assert same["isError"] is False
    assert same["structuredContent"]["final_visible_text"] == "CANARY_RESULT"
    assert calls == ["synthetic-request-A"]
