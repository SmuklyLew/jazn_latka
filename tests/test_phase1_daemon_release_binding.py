"""The daemon's durable generation request binds the exact producer release."""
from pathlib import Path

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.chat_command_contract import attach_chatgpt_host_contract
from latka_jazn.core.chatgpt_host_pending_store import host_request_lifecycle_state
from latka_jazn.version import PACKAGE_VERSION, PACKAGE_VERSION_FULL
from test_chatgpt_host_contract_hardening import _host_generation_payload


@pytest.mark.parametrize(("reported", "expected"), [
    (PACKAGE_VERSION, PACKAGE_VERSION_FULL),
    (PACKAGE_VERSION_FULL, PACKAGE_VERSION_FULL),
    (PACKAGE_VERSION + "-other-release", PACKAGE_VERSION + "-other-release"),
    ("other-version", "other-version"),
])
def test_durable_phase1_records_producer_release(tmp_path: Path, reported: str, expected: str) -> None:
    config = JaznConfig(root=tmp_path)
    result = _host_generation_payload()
    result["runtime_version"] = reported
    result["final_response_contract"]["runtime_version"] = reported
    result["daemon"] = {"request_id": "release-request", "daemon_instance_id": "release-instance"}
    attached = attach_chatgpt_host_contract(
        result, user_text="Test", chat_bridge_meta={}, config=config,
    )
    bridge = attached["chatgpt_host_bridge"]
    pending = host_request_lifecycle_state(tmp_path, turn_id=bridge["turn_id"])
    assert pending["state"] == "pending"
    assert pending["request_contract_hash"] == bridge["host_request_contract_hash"]
    assert pending["binding"]["runtime_version"] == expected
