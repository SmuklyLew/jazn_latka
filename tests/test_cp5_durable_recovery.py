"""Synthetic-only CP5 recovery checks; no private MEMORY or real daemon."""
from __future__ import annotations

import json
from pathlib import Path
import time

import pytest

from tools.jazn_run_studio import tpa_reports
from tools.jazn_run_studio.core import Redactor
from tools.jazn_run_studio.tpa_reports import RunStore, write_result_artifact
from tools.jazn_run_studio.tpa_result_io import finish_test
from tests.test_jazn_tpa_evidence import store  # noqa: F401


def test_artifact_fsync_failure_preserves_previous_bytes(store: RunStore, monkeypatch: pytest.MonkeyPatch) -> None:
    report = store.create(("config-persistence",), "synthetic", {})
    folder = store.folder(report["run_id"])
    path = folder / "result.log"
    write_result_artifact(folder, path.name, b"old complete evidence")
    def fail(_fd):
        raise OSError("synthetic flush failure")
    with monkeypatch.context() as fault:
        fault.setattr(tpa_reports.os, "fsync", fail)
        with pytest.raises(OSError, match="synthetic flush failure"):
            write_result_artifact(folder, path.name, b"new result")
    assert path.read_bytes() == b"old complete evidence"
    assert not list(folder.glob("artifact-*.tmp"))


def test_result_artifact_failure_cannot_publish_pass(store: RunStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.jazn_run_studio import tpa_result_io
    report = store.create(("config-persistence",), "synthetic", {})
    junit = tmp_path / "synthetic.xml"
    junit.write_text('<testsuites><testsuite><testcase name="ok"/></testsuite></testsuites>', encoding="utf-8")
    original = tpa_result_io.write_result_artifact
    def fail_xml(folder, name, payload):
        if name.endswith(".xml"):
            raise OSError("synthetic write failure")
        return original(folder, name, payload)
    monkeypatch.setattr(tpa_result_io, "write_result_artifact", fail_xml)
    finish_test(store, report, 0, {
        "code": 0, "reason": "", "normal": True, "junit": junit,
        "started": time.monotonic(), "log_name": "config-persistence.log", "buffer": "synthetic",
    }, Redactor({}))
    loaded = store.load(report["run_id"])
    assert loaded["results"][0]["status"] == "BLOCKED"
    assert loaded["results"][0]["full_gate"] == "NOT_RUN"
    assert "config-persistence.xml" not in loaded["artifacts"]


@pytest.mark.parametrize("pid", [None, 0, -1, True, "123", 2**40])
def test_unknown_owner_is_not_proof_of_interruption(store: RunStore, monkeypatch: pytest.MonkeyPatch, pid) -> None:
    report = store.create(("config-persistence",), "synthetic", {})
    report["owner_pid"] = pid
    report["results"][0]["status"] = "RUNNING"
    store.save(report)
    monkeypatch.setattr(tpa_reports, "process_alive", lambda _: pytest.fail("invalid owner must not be probed"))
    store.recover_interrupted()
    loaded = store.load(report["run_id"])
    assert loaded["results"][0]["status"] == "RUNNING"
    assert loaded["finished_utc"] is None
    assert store.history_errors


def test_dead_owner_cannot_overwrite_newer_committed_revision(store: RunStore, monkeypatch: pytest.MonkeyPatch) -> None:
    report = store.create(("config-persistence",), "synthetic", {})
    report["results"][0]["status"] = "RUNNING"
    store.save(report)
    folder = store.folder(report["run_id"])
    old = (folder / "report.json").read_bytes()
    report["results"][0].update(status="FAIL", reason="new durable failure")
    report["finished_utc"] = tpa_reports.utc()
    with monkeypatch.context() as fault:
        def fail(*_args):
            raise OSError("synthetic crash before compatibility publication")
        fault.setattr(tpa_reports.os, "replace", fail)
        with pytest.raises(OSError):
            store.save(report)
    revisions = len(store.revisions(report["run_id"]))
    monkeypatch.setattr(tpa_reports, "process_alive", lambda _: False)
    store.recover_interrupted()
    assert len(store.revisions(report["run_id"])) == revisions
    assert (folder / "report.json").read_bytes() == old
    assert store.history_errors
    assert store.recover_report(report["run_id"])["results"][0]["status"] == "FAIL"


@pytest.mark.parametrize("damage", ["snapshot", "revision"])
def test_explicit_recovery_refuses_unverified_revision_binding(store: RunStore, damage: str) -> None:
    report = store.create(("config-persistence",), "synthetic", {})
    folder = store.folder(report["run_id"])
    if damage == "snapshot":
        path = folder / report["evidence_snapshot"] / "results" / "config-persistence.json"
        path.write_text("{}", encoding="utf-8")
    else:
        path = next(folder.glob("revision-*.json"))
        revision = json.loads(path.read_text(encoding="utf-8"))
        revision["report"]["results"][0]["status"] = "PASS"
        path.write_text(json.dumps(revision), encoding="utf-8")
    old = (folder / "report.json").read_bytes()
    with pytest.raises(ValueError, match="snapshotu rewizji"):
        store.recover_report(report["run_id"])
    assert (folder / "report.json").read_bytes() == old
    assert not list(folder.glob("recovered-*"))
