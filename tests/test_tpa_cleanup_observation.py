"""OR-F10/F11: bounded terminal evidence and safe failure reporting."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import sys
import time
from types import SimpleNamespace

import pytest

from latka_jazn.version import PACKAGE_VERSION_FULL
from tools.jazn_run_studio import tpa_live
from tools.jazn_run_studio import core as studio_core
from tools.jazn_run_studio.core import Controller, Settings, daemon_evidence, helper_failure_code
from tools.jazn_run_studio.tpa_reports import RunStore
from tools.jazn_run_studio.tpa_result_io import finish_live


def _negative_status(stage: Path) -> dict:
    return {
        "schema_version": "runpy_status/v1",
        "status_scope": "live_endpoint",
        "root": str(stage.resolve()),
        "runtime_version": PACKAGE_VERSION_FULL,
        "daemon": {
            "resolved_active_root": str(stage.resolve()),
            "package_integrity_verified": True,
            "source_provenance_verified": True,
            "active_state": "inactive",
            "active_state_reason": "active_runtime_marker_missing",
            "marker_found": False,
            "pid": None,
            "pid_alive": False,
            "pid_alive_os_probe": False,
            "endpoint_probe_performed": True,
            "endpoint_reachable": False,
        },
    }


@pytest.mark.parametrize("key,value", [
    ("package_integrity_verified", False),
    ("source_provenance_verified", False),
    ("pid_alive", True),
    ("pid_alive_os_probe", True),
    ("endpoint_probe_performed", False),
    ("endpoint_reachable", True),
    ("endpoint_reachable", None),
    ("marker_found", True),
    ("active_state_reason", "pid_reused_process_fingerprint_mismatch"),
    ("resolved_active_root", "foreign"),
])
def test_inactivity_does_not_follow_from_ambiguous_evidence(tmp_path, key, value):
    status = _negative_status(tmp_path)
    assert daemon_evidence(status, expected_root=tmp_path)["inactive_confirmed"] is True
    status["daemon"][key] = value
    assert daemon_evidence(status, expected_root=tmp_path)["inactive_confirmed"] is False


@pytest.mark.parametrize("valid", [True, False])
def test_cleanup_consumes_status_after_large_log_backlog(tmp_path, monkeypatch, valid):
    stage = tmp_path / "SYSTEM"
    stage.mkdir()
    (tmp_path / "owner.json").write_text(json.dumps({
        "root": str(stage.resolve()), "url": "http://127.0.0.1:43123", "instance_id": None,
    }), encoding="utf-8")
    status = _negative_status(stage)
    if not valid:
        status["daemon"]["endpoint_reachable"] = True
    evidence = daemon_evidence(status, expected_root=stage)
    events = queue.Queue()
    for _ in range(200):
        events.put(("status", "log", "synthetic diagnostic"))
    events.put(("status", "evidence", evidence))
    actions = []

    def action(key):
        actions.append(key)
        return SimpleNamespace(done=SimpleNamespace(wait=lambda _: True), state="failed",
                               error="process_exit:1", returncode=1)

    monkeypatch.setattr(tpa_live, "_set_staged_environment", lambda _: None)
    monkeypatch.setattr(tpa_live, "Controller", lambda *args: SimpleNamespace(
        start_action=action, critical_events=queue.Queue(), events=events, close=lambda: None,
    ))
    result = tpa_live.cleanup(tmp_path, sys.executable)
    assert result["ok"] is valid
    assert actions == ["status"]


def test_cleanup_ignores_foreign_event_and_conflicting_status(tmp_path, monkeypatch):
    # This test exercises the real event registry, not ROOT verification.
    monkeypatch.setattr(studio_core, "verified_root", lambda root: root)
    core = Controller(tmp_path, Settings(python=sys.executable))
    try:
        core.events.put(("other", "evidence", {"inactive_confirmed": True}))
        assert tpa_live.cleanup_status_evidence(core) == {}
        core.events.put(("status", "evidence", {"inactive_confirmed": True}))
        core.events.put(("status", "evidence", {"inactive_confirmed": False}))
        assert tpa_live.cleanup_status_evidence(core) == {}
    finally:
        core.close()


def test_helper_error_does_not_retain_traceback_or_private_values():
    raw = (b"Traceback (most recent call last):\n"
           b"  File /private/example, line 1\n"
           b"latka_jazn.tools.application_shell.operator_paths.OperatorPathError: token=private\n")
    assert helper_failure_code(raw) == "operator_path_rejected"
    assert helper_failure_code(b"untrusted: private") == "helper_failure_unclassified"


def test_terminal_live_report_clears_operator_wait_without_promoting_full_gate(tmp_path):
    root = tmp_path / "SYSTEM"
    (root / "latka_jazn").mkdir(parents=True)
    (root / "latka_jazn/version.py").write_text('PACKAGE_VERSION="1.2.3"\n', encoding="utf-8")
    store = RunStore(root, evidence_base=tmp_path / "reports")
    report = store.create(("studio-configuration",), sys.executable, {}, execution="sandbox")
    report["results"][0]["waiting_for_operator"] = True
    result = finish_live(store, report, 0, {
        "result": {"status": "BLOCKED", "reason": "synthetic"},
        "reason": "", "code": 1, "cleanup": {"ok": False},
        "live_exit_code": 0, "started": time.monotonic(),
        "log_name": "synthetic.log", "buffer": "",
    })
    row = result["results"][0]
    assert row["waiting_for_operator"] is False
    assert row["status"] == "BLOCKED"
    assert row["full_gate"] == "NOT_RUN"
    persisted = store.load(report["run_id"])["results"][0]
    assert persisted["waiting_for_operator"] is False
    assert persisted["status"] == "BLOCKED"
    assert persisted["full_gate"] == "NOT_RUN"
