"""Physical .85 multi-root baseline; no production state or mocked daemon results.

The canonical lifecycle services are called by a test operator. Fault injection
changes a temporary source file or pauses before marker publication; the real
start, stop, process and HTTP identity gates are never replaced with fake results.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon, runtime_lifecycle as lifecycle
from latka_jazn.core.process_identity import process_fingerprint, process_fingerprint_matches
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.core.source_provenance import read_source_provenance
from latka_jazn.tools.package_integrity import verify_package_integrity_manifest
from latka_jazn.tools.release_metadata_sync import write_release_metadata

BASE = "64878691d51bba49072748bade191454bc4032a8"
REPO = Path(__file__).resolve().parents[5]
HOST = "127.0.0.1"
OUT = REPO / "ci-cp10-multiroot"


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=180, check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"git {args[0]} failed: {proc.stderr.decode('utf-8', 'replace')[-2000:]}")
    return proc.stdout.decode("utf-8").strip()


def save(path: Path, payload: Any) -> None:
    daemon.write_json_atomic(path, payload)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def compact(result: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "ok", "started", "stopped", "state", "error_code", "active_state",
        "pid", "daemon_instance_id", "marker_daemon_instance_id",
        "endpoint_daemon_instance_id", "endpoint_reachable", "endpoint_probe_performed",
        "endpoint_identity_matches", "endpoint_root_matches", "endpoint_instance_matches",
        "endpoint_pid_matches", "process_identity_confirmed", "process_fingerprint_match",
        "pid_alive_os_probe", "heartbeat_fresh", "stopped_confirmed", "subject_runtime_root",
        "endpoint_reported_active_root", "active_root", "process_spawn_attempted",
    )
    return {key: result[key] for key in keys if key in result}


def port_number() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind((HOST, 0))
        return int(listener.getsockname()[1])


def observe(root: Path, marker: Path, port: int) -> dict[str, Any]:
    return daemon.status_daemon(JaznConfig(root=root), host=HOST, port=port, marker_output=marker)


def assert_live(root: Path, status: dict[str, Any], start: dict[str, Any]) -> None:
    assert start["ok"] is True and start["started"] is True, compact(start)
    assert status["active_state"] in {"active_trusted", "active_degraded"}, compact(status)
    assert Path(status["subject_runtime_root"]).resolve() == root
    assert Path(status["endpoint_reported_active_root"]).resolve() == root
    assert status["pid"] == start["pid"]
    assert status["daemon_instance_id"] == start["daemon_instance_id"]
    assert status["daemon_instance_id"] == status["marker_daemon_instance_id"] == status["endpoint_daemon_instance_id"]
    for key in ("endpoint_reachable", "endpoint_probe_performed", "endpoint_identity_matches",
                "endpoint_root_matches", "endpoint_instance_matches", "endpoint_pid_matches",
                "process_identity_confirmed", "pid_alive_os_probe", "heartbeat_fresh"):
        assert status[key] is True, (key, compact(status))
    assert daemon.pid_is_alive(status["pid"])


def assert_stopped(stop: dict[str, Any], prior: dict[str, Any]) -> None:
    assert stop["ok"] is True and stop["stopped"] is True, compact(stop)
    after = stop["after"]
    assert after["stopped_confirmed"] is True, compact(after)
    assert after["marker_daemon_instance_id"] == prior["daemon_instance_id"]
    assert after["endpoint_reachable"] is False
    assert after["pid_alive_os_probe"] is False
    assert not daemon.pid_is_alive(prior["pid"]), "old physical daemon survived confirmed stop"


def config(root: Path) -> JaznConfig:
    return JaznConfig(root=root, memory_mode="off")


@pytest.fixture
def lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest):
    # Only GitHub-hosted CI, and only the pinned diagnostic source checkout.
    assert os.environ.get("GITHUB_ACTIONS") == "true"
    assert git(REPO, "rev-parse", "HEAD") == os.environ["GITHUB_SHA"]
    assert git(REPO, "rev-parse", BASE + ":latka_jazn/version.py") == "0fc04e61ef7a993bfdcdd09a85ba3b4150f3b188"
    OUT.mkdir(exist_ok=True)
    evidence = OUT / (request.node.name + ".json")
    # Keep private config and credentials out of synthetic runtime children.
    for name in tuple(os.environ):
        if name.startswith("JAZN_") or name in {"OPENAI_API_KEY", "TUNNEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"}:
            monkeypatch.delenv(name, raising=False)
    for name, value in {
        "JAZN_RUNTIME_WORKSPACE_DIR": "$ROOT/workspace_runtime",
        "JAZN_MEMORY_ROOT": "memory",
        "JAZN_MEMORY_MODE": "off",
        "JAZN_MEMORY_SYNC_MODE": "off",
        "JAZN_REST_CYCLE_ENABLED": "0",
        "JAZN_MODEL_ADAPTER": "null",
        "JAZN_ALLOW_NETWORK": "0",
        "JAZN_DAEMON_STATUS_NETWORK_TIME": "0",
        "JAZN_NETWORK_TIME_FIRST": "0",
    }.items():
        monkeypatch.setenv(name, value)
    a, b = (tmp_path / "a").resolve(), (tmp_path / "b").resolve()
    marker = (tmp_path / "handoff" / "JAZN_ACTIVE_RUNTIME.json").resolve()
    port = port_number()
    state = {"source_commit": BASE, "source_tree": git(REPO, "rev-parse", BASE + "^{tree}"),
             "port": port, "roots": [str(a), str(b)], "marker": str(marker), "events": []}
    created: list[Path] = []
    try:
        # Temporary local metadata commit only. Never publish release metadata.
        git(REPO, "worktree", "add", "--detach", str(a), BASE)
        created.append(a)
        meta = write_release_metadata(a, base_branch="master")
        assert meta["ok"] is True and meta["source_commit"] == BASE
        git(a, "add", "SOURCE_PROVENANCE.json", "PACKAGE_INTEGRITY_MANIFEST.json")
        git(a, "-c", "user.name=CP10 synthetic CI", "-c", "user.email=ci@example.invalid",
            "commit", "-m", "Temporary physical handoff fixture metadata")
        metadata_head = git(a, "rev-parse", "HEAD")
        assert set(git(a, "diff", "--name-only", BASE, metadata_head).splitlines()) == {
            "SOURCE_PROVENANCE.json", "PACKAGE_INTEGRITY_MANIFEST.json"
        }
        git(REPO, "worktree", "add", "--detach", str(b), metadata_head)
        created.append(b)
        state["metadata_commit"] = metadata_head
        state["verified_roots"] = []
        for root in (a, b):
            assert workspace_runtime_path(root) == root / "workspace_runtime"
            assert config(root).memory_root == root / "memory"
            report = verify_package_integrity_manifest(root)
            provenance = read_source_provenance(root, profile="system_smoke").to_dict()
            assert report["ok"] is True, report.get("errors", [])[:5]
            assert provenance["status"] in {"clean_checkout_verified", "development_dirty_verified",
                                             "verified_export_without_git_history"}, provenance["status"]
            state["verified_roots"].append({"root": str(root), "head": git(root, "rev-parse", "HEAD"),
                "manifest_sha256": digest((root / "PACKAGE_INTEGRITY_MANIFEST.json").read_bytes()),
                "provenance_sha256": digest((root / "SOURCE_PROVENANCE.json").read_bytes()),
                "provenance_status": provenance["status"]})
        assert workspace_runtime_path(a) != workspace_runtime_path(b)
        assert not marker.exists()
        assert daemon._probe_daemon_status(HOST, port)[0] is None
        save(evidence, state)
        start = daemon.start_daemon(config(a), host=HOST, port=port, marker_output=marker,
                                    heartbeat_interval=0.5, startup_timeout=75)
        status = observe(a, marker, port)
        state["events"].append({"initial_start": compact(start), "initial_status": compact(status)})
        save(evidence, state)
        assert_live(a, status, start)
        # Exact creation-time evidence, not merely a reusable numerical PID.
        fp = process_fingerprint(status["pid"], pid_is_alive=daemon.pid_is_alive)
        assert fp["available"] is True
        state["initial_fingerprint"] = fp
        yield SimpleNamespace(a=a, b=b, marker=marker, port=port, initial=status,
                              state=state, evidence=evidence, tmp=tmp_path)
    finally:
        try:
            # Only canonical stop of an identity-confirmed test-owned root.
            ping, _, _ = daemon._probe_daemon_status(HOST, port)
            if ping is not None:
                root = Path(str(ping.get("active_root") or ping.get("configured_runtime_root"))).resolve()
                assert root in created, "foreign loopback endpoint; cleanup refused"
                status = observe(root, marker, port)
                assert status.get("process_identity_confirmed") is True
                assert Path(status["subject_runtime_root"]).resolve() == root
                stop = daemon.stop_daemon(config(root), host=HOST, port=port, marker_output=marker, timeout=45)
                state["events"].append({"cleanup": compact(stop)})
                assert_stopped(stop, status)
            assert daemon._probe_daemon_status(HOST, port)[0] is None
            for root in created:
                # A fixture root is disposable only once its own PID file is gone.
                assert not daemon.daemon_pid_path(root).exists(), "unresolved owned daemon PID file"
            for root in reversed(created):
                git(REPO, "worktree", "remove", "--force", str(root))
        finally:
            save(evidence, state)


def reload(lab, target: Path) -> dict[str, Any]:
    return lifecycle.reload_daemon(config(lab.a), target_root=target, host=HOST, port=lab.port,
                                   marker_output=lab.marker, heartbeat_interval=0.5,
                                   startup_timeout=75, stop_timeout=45)


def test_physical_handoff_roundtrip(lab, monkeypatch: pytest.MonkeyPatch) -> None:
    """The old process must be gone before the next real spawn call."""
    start = lifecycle.start_daemon
    previous = lab.initial

    def observed_start(cfg, **kwargs):
        assert not daemon.pid_is_alive(previous["pid"]), "old process still live at target spawn boundary"
        lab.state["events"].append({"before_real_spawn": str(cfg.root), "previous_pid": previous["pid"],
                                    "previous_alive": False})
        save(lab.evidence, lab.state)
        return start(cfg, **kwargs)

    monkeypatch.setattr(lifecycle, "start_daemon", observed_start)
    for target in (lab.b, lab.a):
        result = reload(lab, target)
        lab.state["events"].append({"handoff": compact(result),
                                    "start": compact(result.get("start") or {}),
                                    "after": compact(result.get("after") or {})})
        save(lab.evidence, lab.state)
        assert result["ok"] is True and result["state"] == "handoff_committed", compact(result)
        assert_stopped(result["stop"], previous)
        after = observe(target, lab.marker, lab.port)
        assert_live(target, after, result["start"])
        assert after["daemon_instance_id"] != previous["daemon_instance_id"]
        assert process_fingerprint_matches(lab.state["initial_fingerprint"],
            process_fingerprint(after["pid"], pid_is_alive=daemon.pid_is_alive)) is not True
        previous = after


def test_physical_invalid_target_does_not_stop_owner(lab) -> None:
    """A real integrity failure before handoff must leave the live owner intact."""
    path = lab.b / "run.py"
    original = path.read_bytes()
    try:
        path.write_bytes(original + b"\n# CP10 synthetic preflight corruption\n")
        result = reload(lab, lab.b)
        lab.state["events"].append({"invalid_target": compact(result)})
        save(lab.evidence, lab.state)
        assert result["ok"] is False and result["state"] == "target_preflight_failed", compact(result)
        after = observe(lab.a, lab.marker, lab.port)
        assert after["daemon_instance_id"] == lab.initial["daemon_instance_id"]
        assert after["pid"] == lab.initial["pid"] and after["endpoint_identity_matches"] is True
        assert process_fingerprint_matches(lab.state["initial_fingerprint"],
            process_fingerprint(after["pid"], pid_is_alive=daemon.pid_is_alive)) is True
    finally:
        path.write_bytes(original)


def test_physical_no_spawn_failure_rolls_back(lab, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tamper after preflight; invoke real start and require a real new old-root daemon."""
    actual = lifecycle.start_daemon
    invoked: list[Path] = []

    def fail_real_target(cfg, **kwargs):
        root = Path(cfg.root).resolve()
        invoked.append(root)
        assert not daemon.pid_is_alive(lab.initial["pid"])
        if root != lab.b:
            return actual(cfg, **kwargs)
        path = root / "run.py"
        original = path.read_bytes()
        try:
            path.write_bytes(original + b"\n# CP10 synthetic pre-spawn corruption\n")
            return actual(cfg, **kwargs)
        finally:
            path.write_bytes(original)

    monkeypatch.setattr(lifecycle, "start_daemon", fail_real_target)
    result = reload(lab, lab.b)
    rollback = result.get("rollback") or {}
    lab.state["events"].append({"rollback": compact(result), "start": compact(result.get("start") or {}),
        "rollback_start": compact(rollback.get("start_previous") or {}), "invoked": list(map(str, invoked))})
    save(lab.evidence, lab.state)
    assert result["ok"] is False and result["state"] == "target_start_failed_rolled_back", compact(result)
    assert result["start"]["process_spawn_attempted"] is False
    assert rollback["ok"] is True and invoked == [lab.b, lab.a]
    assert_stopped(result["stop"], lab.initial)
    after = observe(lab.a, lab.marker, lab.port)
    assert_live(lab.a, after, rollback["start_previous"])
    assert after["daemon_instance_id"] != lab.initial["daemon_instance_id"]


def _paused_operator(a: Path, b: Path, marker: Path, port: int, witness: Path) -> None:
    """Pause only at the publication boundary, after a real confirmed stop."""
    actual_stop = lifecycle.stop_daemon
    actual_publish = lifecycle.write_active_runtime_marker
    stopped: dict[str, Any] = {}

    def record_stop(*args, **kwargs):
        result = actual_stop(*args, **kwargs)
        if result.get("ok") is True:
            stopped.update({"stop": compact(result), "after": compact(result["after"]),
                            "terminal_sha256": digest(marker.read_bytes())})
        return result

    def pause_publish(*args, **kwargs):
        assert stopped, "publication reached without actual stop evidence"
        save(witness, {**stopped, "operator_pid": os.getpid(),
            "marker_exists_at_publication": marker.exists(),
            "marker_sha256": digest(marker.read_bytes()) if marker.exists() else None})
        # The test terminates this precise subprocess using its owned handle.
        time.sleep(120)
        return actual_publish(*args, **kwargs)

    lifecycle.stop_daemon = record_stop
    lifecycle.write_active_runtime_marker = pause_publish
    lifecycle.reload_daemon(config(a), target_root=b, host=HOST, port=port, marker_output=marker,
                            heartbeat_interval=0.5, startup_timeout=75, stop_timeout=45)


def test_physical_operator_exit_before_target_publication_preserves_terminal(lab) -> None:
    witness = lab.tmp / "operator-witness.json"
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--pause",
         str(lab.a), str(lab.b), str(lab.marker), str(lab.port), str(witness)],
        cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 100
        while not witness.is_file() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert witness.is_file(), "operator did not reach actual target publication boundary"
        data = json.loads(witness.read_text(encoding="utf-8"))
        assert data["operator_pid"] == proc.pid
        assert data["stop"]["ok"] is True and data["after"]["stopped_confirmed"] is True
        assert data["after"]["marker_daemon_instance_id"] == lab.initial["daemon_instance_id"]
        assert not daemon.pid_is_alive(lab.initial["pid"])
        proc.kill()
        proc.wait(timeout=10)
        assert proc.returncode not in (0, None)
        assert daemon._probe_daemon_status(HOST, lab.port)[0] is None
        lab.state["events"].append({"physical_operator_exit": data,
            "operator_returncode": proc.returncode, "marker_exists_after_exit": lab.marker.exists()})
        save(lab.evidence, lab.state)
        # Before the next root's publication, the previous exact terminal record
        # must still exist. A gap is a real crash-consistency counterexample.
        assert lab.marker.is_file(), "CP10_RED_HANDOFF_TERMINAL_MARKER_LOST_AFTER_OPERATOR_EXIT"
        assert digest(lab.marker.read_bytes()) == data["terminal_sha256"], (
            "CP10_RED_HANDOFF_TERMINAL_MARKER_CHANGED_AFTER_OPERATOR_EXIT")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


if __name__ == "__main__":
    if len(sys.argv) != 7 or sys.argv[1] != "--pause":
        raise SystemExit(2)
    _paused_operator(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]),
                     int(sys.argv[5]), Path(sys.argv[6]))
