"""Run the historical physical assertions against an explicitly selected local commit."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_physical_multiroot_handoff as baseline
from test_physical_multiroot_handoff import (
    test_physical_handoff_roundtrip,
    test_physical_invalid_target_does_not_stop_owner,
    test_physical_no_spawn_failure_rolls_back,
)


@pytest.fixture(scope="session")
def source(tmp_path_factory: pytest.TempPathFactory):
    repo = baseline.REPO
    expected = os.environ["CP10_SOURCE_SHA"]
    git = baseline.git
    assert git(repo, "rev-parse", "HEAD") == expected
    # A new harness may be under evaluation. All imported SYSTEM sources must
    # come from the selected commit, including the operator subprocess.
    assert not git(repo, "status", "--porcelain", "--untracked-files=all", "--", "latka_jazn")
    assert Path(baseline.daemon.__file__).resolve().is_relative_to(repo / "latka_jazn")
    assert git(repo, "hash-object", str(Path(baseline.__file__))) == "e8419bba2dea38018ad034ca48d66ed0874fa46e"
    seed = tmp_path_factory.mktemp("source")
    git(seed, "clone", "--no-hardlinks", "--no-checkout", str(repo), ".")
    git(seed, "checkout", "--detach", expected)
    meta = baseline.write_release_metadata(seed, base_branch="master")
    assert meta["ok"] is True and meta["source_commit"] == expected
    git(seed, "add", "SOURCE_PROVENANCE.json", "PACKAGE_INTEGRITY_MANIFEST.json")
    git(seed, "-c", "user.name=CP10 synthetic fixture", "-c", "user.email=ci@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Isolated candidate metadata")
    fixture_sha = git(seed, "rev-parse", "HEAD")
    assert set(git(seed, "diff", "--name-only", expected, fixture_sha).splitlines()) == {
        "SOURCE_PROVENANCE.json", "PACKAGE_INTEGRITY_MANIFEST.json",
    }
    return seed, expected, fixture_sha


@pytest.fixture
def lab(source, tmp_path, monkeypatch, request):
    seed, expected, fixture_sha = source
    evidence_dir = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve(strict=True)
    assert not evidence_dir.is_relative_to(baseline.REPO) and evidence_dir.is_dir()
    evidence = evidence_dir / (request.node.name + ".json")
    with evidence.open("x", encoding="utf-8") as stream:
        json.dump({"source_commit": expected, "phase": "setup"}, stream)
    for key in tuple(os.environ):
        if key.startswith("JAZN_") or key in {"OPENAI_API_KEY", "TUNNEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"}:
            monkeypatch.delenv(key)
    for key, value in {
        "JAZN_RUNTIME_WORKSPACE_DIR": "$ROOT/workspace_runtime", "JAZN_MEMORY_ROOT": "memory",
        "JAZN_MEMORY_MODE": "off", "JAZN_MEMORY_SYNC_MODE": "off", "JAZN_REST_CYCLE_ENABLED": "0",
        "JAZN_MODEL_ADAPTER": "null", "JAZN_ALLOW_NETWORK": "0",
        "JAZN_DAEMON_STATUS_NETWORK_TIME": "0", "JAZN_NETWORK_TIME_FIRST": "0",
        "PYTHONPATH": str(baseline.REPO), "PYTHONDONTWRITEBYTECODE": "1",
    }.items():
        monkeypatch.setenv(key, value)
    a, b = tmp_path / "a", tmp_path / "b"
    marker = tmp_path / "handoff" / "JAZN_ACTIVE_RUNTIME.json"
    port = baseline.port_number()
    state = {"source_commit": expected, "metadata_commit": fixture_sha, "events": [],
             "harness_sha256": baseline.digest(Path(__file__).read_bytes()), "verified_roots": []}
    for root in (a, b):
        baseline.git(seed, "worktree", "add", "--detach", str(root), fixture_sha)
        assert baseline.workspace_runtime_path(root) == root / "workspace_runtime"
        assert baseline.config(root).memory_root == root / "memory"
        assert baseline.verify_package_integrity_manifest(root)["ok"]
        provenance = baseline.read_source_provenance(root, profile="system_smoke").to_dict()
        assert provenance["status"] in {"clean_checkout_verified", "development_dirty_verified",
                                        "verified_export_without_git_history"}
        state["verified_roots"].append({"root": str(root), "head": baseline.git(root, "rev-parse", "HEAD"),
            "provenance_status": provenance["status"],
            "manifest_sha256": baseline.digest((root / "PACKAGE_INTEGRITY_MANIFEST.json").read_bytes()),
            "provenance_sha256": baseline.digest((root / "SOURCE_PROVENANCE.json").read_bytes())})
    assert not marker.exists() and baseline.daemon._probe_daemon_status(baseline.HOST, port)[0] is None
    real_reload = baseline.lifecycle.reload_daemon

    def record_reload(*args, **kwargs):
        result = real_reload(*args, **kwargs)
        state["events"].append({"reload_result": result})
        baseline.save(evidence, state)
        return result

    monkeypatch.setattr(baseline.lifecycle, "reload_daemon", record_reload)
    try:
        start = baseline.daemon.start_daemon(baseline.config(a), host=baseline.HOST, port=port,
            marker_output=marker, heartbeat_interval=0.5, startup_timeout=75)
        initial = baseline.observe(a, marker, port)
        state["events"].append({"initial_start": baseline.compact(start), "initial_status": baseline.compact(initial)})
        baseline.assert_live(a, initial, start)
        state["initial_fingerprint"] = baseline.process_fingerprint(initial["pid"], pid_is_alive=baseline.daemon.pid_is_alive)
        assert state["initial_fingerprint"]["available"] is True
        yield SimpleNamespace(a=a, b=b, marker=marker, port=port, initial=initial, state=state,
                              evidence=evidence, tmp=tmp_path)
    finally:
        baseline.save(evidence, state)
        ping, _, _ = baseline.daemon._probe_daemon_status(baseline.HOST, port)
        if ping is not None:
            owner = Path(str(ping.get("active_root") or ping.get("configured_runtime_root"))).resolve()
            assert owner in (a, b)
            status = baseline.observe(owner, marker, port)
            assert status["process_identity_confirmed"] is True and Path(status["subject_runtime_root"]).resolve() == owner
            stop = baseline.daemon.stop_daemon(baseline.config(owner), host=baseline.HOST, port=port,
                                               marker_output=marker, timeout=45)
            baseline.assert_stopped(stop, status)
        assert baseline.daemon._probe_daemon_status(baseline.HOST, port)[0] is None
        assert all(not baseline.daemon.daemon_pid_path(root).exists() for root in (a, b))


def test_physical_operator_exit_before_target_publication_preserves_terminal(lab) -> None:
    witness = lab.tmp / "operator-witness.json"
    # A Windows venv executable redirects to another process. Launch the
    # interpreter itself while preserving the selected venv in the child.
    command, env = baseline.daemon.managed_python_command(sys.executable, [
        "-X", "utf8", str(Path(baseline.__file__).resolve()), "--pause",
        str(lab.a), str(lab.b), str(lab.marker), str(lab.port), str(witness),
    ])
    proc = subprocess.Popen(
        command,
        cwd=baseline.REPO, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        owned = baseline.process_fingerprint(proc.pid, pid_is_alive=baseline.daemon.pid_is_alive)
        assert owned["available"] is True
        deadline = time.monotonic() + 100
        while not witness.is_file() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert witness.is_file(), "operator did not reach actual target publication boundary"
        data = json.loads(witness.read_text(encoding="utf-8"))
        assert data["operator_pid"] == proc.pid
        assert proc.poll() is None
        observed = baseline.process_fingerprint(data["operator_pid"], pid_is_alive=baseline.daemon.pid_is_alive)
        assert baseline.process_fingerprint_matches(owned, observed) is True
        data["operator_fingerprint"] = observed
        assert data["stop"]["ok"] is True and data["after"]["stopped_confirmed"] is True
        assert data["after"]["marker_daemon_instance_id"] == lab.initial["daemon_instance_id"]
        assert not baseline.daemon.pid_is_alive(lab.initial["pid"])
        proc.kill()
        proc.wait(timeout=10)
        assert proc.returncode not in (0, None)
        assert baseline.daemon._probe_daemon_status(baseline.HOST, lab.port)[0] is None
        lab.state["events"].append({"physical_operator_exit": data,
            "operator_returncode": proc.returncode, "marker_exists_after_exit": lab.marker.exists()})
        baseline.save(lab.evidence, lab.state)
        # Before the next root's publication, the previous exact terminal record
        # must still exist. A gap is a real crash-consistency counterexample.
        assert lab.marker.is_file(), "CP10_RED_HANDOFF_TERMINAL_MARKER_LOST_AFTER_OPERATOR_EXIT"
        assert baseline.digest(lab.marker.read_bytes()) == data["terminal_sha256"], (
            "CP10_RED_HANDOFF_TERMINAL_MARKER_CHANGED_AFTER_OPERATOR_EXIT")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
