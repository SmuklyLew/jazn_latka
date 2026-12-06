"""Synthetic file-level diagnostic of the real .85 predecessor gate.

No live runtime, no fake daemon success, and no mutation of a production marker.
This isolates the shared admission sidecars from the physical failures already
recorded in CI 47594089734; it is not acceptance of a handoff or a .86 fix.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "target"
    root.mkdir()
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(root / "workspace_runtime"))
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(root / "memory"))
    monkeypatch.setenv("JAZN_MEMORY_MODE", "off")
    return JaznConfig(root=root, memory_mode="off"), shared / "JAZN_ACTIVE_RUNTIME.json"


@pytest.mark.parametrize("marker_kind", ["missing", "target_prestart"])
@pytest.mark.parametrize("sidecar_name", [
    "daemon_chat_jobs.json", "daemon_chat_jobs.admission-established",
])
def test_prestart_marker_with_shared_admission_evidence_is_refused(
    isolated, marker_kind: str, sidecar_name: str,
):
    config, marker = isolated
    if marker_kind == "target_prestart":
        marker.write_text(json.dumps({"active_root": str(config.root)}), encoding="utf-8")
    before = marker.read_bytes() if marker.exists() else None
    # Clean control: the same marker shape without predecessor residue.
    assert daemon.previous_daemon_start_error(
        config, marker_path=marker, host="127.0.0.1", port=1,
    ) is None
    sidecar = marker.with_name(sidecar_name)
    payload = b"synthetic durable admission evidence\n"
    sidecar.write_bytes(payload)
    assert daemon.previous_daemon_start_error(
        config, marker_path=marker, host="127.0.0.1", port=1,
    ) == "daemon_stop_unverified"
    assert sidecar.read_bytes() == payload
    assert (marker.read_bytes() if marker.exists() else None) == before


@pytest.mark.parametrize("evidence", ["matching_terminal", "unconfirmed_terminal", "foreign_marker"])
def test_terminal_predecessor_requires_exact_confirmed_observation(isolated, evidence: str):
    config, marker = isolated
    payload = {"active_root": str(config.root), "daemon_status": daemon.DAEMON_MARKER_STATUS_STOPPED,
               "daemon_instance_id": "synthetic-old", "daemon_pid": 1234}
    marker.write_text(json.dumps(payload), encoding="utf-8")
    marker_bytes = marker.read_bytes()
    sidecar = marker.with_name("daemon_chat_jobs.admission-established")
    sidecar.write_bytes(b"synthetic durable admission evidence\n")
    observed_marker = daemon.read_json_file(marker)
    assert observed_marker == payload
    observation = {"marker": observed_marker, "stopped_confirmed": True}
    if evidence == "unconfirmed_terminal":
        observation["stopped_confirmed"] = False
    elif evidence == "foreign_marker":
        observation["marker"] = {**payload, "daemon_instance_id": "foreign"}
    result = daemon.previous_daemon_start_error(
        config, marker_path=marker, host="127.0.0.1", port=1, observation=observation,
    )
    assert result == (None if evidence == "matching_terminal" else "daemon_stop_unverified")
    assert marker.read_bytes() == marker_bytes
    assert sidecar.read_bytes() == b"synthetic durable admission evidence\n"
