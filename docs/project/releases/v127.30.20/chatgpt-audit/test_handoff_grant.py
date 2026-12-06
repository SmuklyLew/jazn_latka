"""Single-use capability and physical operator boundaries for the .86 handoff."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from latka_jazn.core import daemon_handoff as handoff
import test_physical_multiroot_handoff as baseline
from test_physical_multiroot_candidate import lab, source


@pytest.mark.parametrize("fault", ["wrong-key", "wrong-instance", "wrong-root", "wrong-port",
                                   "changed-marker", "changed-predecessor", "removed-receipt",
                                   "entry-before-spawn", "repeated-spawn", "repeated-entry", "cancelled"])
def test_one_use_authorization(tmp_path, fault):
    path = tmp_path / "shared.json"
    target = tmp_path / "B"
    grant = handoff.LaunchGrant()
    old = {"active_root": str(tmp_path / "A"), "daemon_instance_id": "original"}
    previous = json.dumps(old).encode()
    archive = path.with_name(path.name + ".predecessor")
    archive.write_bytes(previous)
    marker = {"marker_output": str(path), "active_root": str(target), "action": "runtime_reload_target_prestart",
              "predecessor_sha256": hashlib.sha256(previous).hexdigest()}
    evidence = {"stopped_confirmed": True, "marker": old, "marker_daemon_instance_id": "original",
                "subject_runtime_root": old["active_root"]}
    handoff.issue(path, marker, previous, evidence, grant, baseline.HOST, 1024, "original")
    path.write_text(json.dumps(marker), encoding="utf-8")
    assert grant.key not in path.read_text(encoding="utf-8")
    port = 1024

    def check(child=False):
        return handoff.validate(path, marker, target, baseline.HOST, port, grant=grant, child=child)

    assert check() == old
    if fault == "wrong-key":
        grant = replace(grant, key="aa"*32)
    elif fault == "wrong-instance":
        grant = replace(grant, instance="other")
    elif fault == "wrong-root":
        target = tmp_path / "C"
    elif fault == "wrong-port":
        port += 1
    elif fault == "changed-marker":
        marker["action"] = "other"
    elif fault == "changed-predecessor":
        archive.write_bytes(previous + b" ")
    elif fault == "removed-receipt":
        next(tmp_path.glob("*.issued")).unlink()
    elif fault == "repeated-spawn":
        handoff.reserve_spawn(path, grant)
        assert check(child=True) == old
        with pytest.raises(FileExistsError):
            handoff.reserve_spawn(path, grant)
    elif fault == "repeated-entry":
        handoff.reserve_spawn(path, grant)
        assert check(child=True) == old
        handoff.consume_entry(path, grant)
        with pytest.raises(FileExistsError):
            handoff.consume_entry(path, grant)
    elif fault == "cancelled":
        handoff.cancel_unspawned(path, marker)
    with pytest.raises((ValueError, OSError)):
        check(child=fault in {"entry-before-spawn", "repeated-entry"})


def pause_operator(phase, a, b, marker, port, witness):
    start = baseline.lifecycle.start_daemon

    def pause():
        baseline.save(witness, {"operator_pid": os.getpid(), "phase": phase,
                                "marker_sha256": baseline.digest(marker.read_bytes())})
        time.sleep(240)
        raise TimeoutError("test operator was not terminated")

    def instrumented(config, **kwargs):
        if phase == "before_spawn":
            pause()
        response = start(config, **kwargs)
        assert response["started"] is True
        if phase == "before_confirmation":
            pause()
        return response

    baseline.lifecycle.start_daemon = instrumented
    baseline.lifecycle.reload_daemon(baseline.config(a), target_root=b, marker_output=marker,
        host=baseline.HOST, port=port, heartbeat_interval=0.5, startup_timeout=75, stop_timeout=45)


@pytest.mark.parametrize("phase", ["before_spawn", "before_confirmation"])
def test_physical_loss_after_publication(lab, phase):
    witness = lab.tmp / "operator-boundary.json"
    cmd, env = baseline.daemon.managed_python_command(sys.executable, [
        str(Path(__file__).resolve()), phase, str(lab.a), str(lab.b), str(lab.marker), str(lab.port), str(witness),
    ])
    proc = subprocess.Popen(cmd, cwd=baseline.REPO, env=env, stdin=subprocess.DEVNULL)
    try:
        owned = baseline.process_fingerprint(proc.pid, pid_is_alive=baseline.daemon.pid_is_alive)
        assert owned["available"]
        deadline = time.monotonic() + 210
        while not witness.is_file() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        data = json.loads(witness.read_bytes())
        assert data["phase"] == phase and data["operator_pid"] == proc.pid and proc.poll() is None
        observed = baseline.process_fingerprint(proc.pid, pid_is_alive=baseline.daemon.pid_is_alive)
        assert baseline.process_fingerprint_matches(owned, observed) is True
        competing = baseline.reload(lab, lab.a)
        assert competing["state"] == "lifecycle_busy"
        proc.kill()
        assert proc.wait(timeout=15) != 0
        archive = lab.marker.with_name(lab.marker.name + ".predecessor")
        assert json.loads(archive.read_bytes())["daemon_instance_id"] == lab.initial["daemon_instance_id"]
        assert lab.marker.with_name("daemon_chat_jobs.admission-established").is_file()
        if phase == "before_spawn":
            rejected = baseline.daemon.start_daemon(baseline.config(lab.b), marker_output=lab.marker,
                                                    host=baseline.HOST, port=lab.port)
            assert rejected["process_spawn_attempted"] is False and rejected["ok"] is False
            recovered = baseline.reload(lab, lab.a)
            assert recovered["state"] == "unspawned_handoff_recovered", baseline.compact(recovered)
            baseline.assert_live(lab.a, recovered["after"], recovered["start"])
        else:
            live = baseline.observe(lab.b, lab.marker, lab.port)
            assert live["active_state"] == "active_trusted" and live["heartbeat_fresh"]
            assert live["process_identity_confirmed"] and live["endpoint_instance_matches"]
            assert live["daemon_instance_id"] != lab.initial["daemon_instance_id"]
        lab.state["events"].append({"boundary": phase, "operator_fingerprint": observed,
                                    "operator_exit": proc.returncode, "competing": baseline.compact(competing)})
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=15)


if __name__ == "__main__":
    phase, a, b, marker, port, witness = sys.argv[1:]
    pause_operator(phase, Path(a), Path(b), Path(marker), int(port), Path(witness))
