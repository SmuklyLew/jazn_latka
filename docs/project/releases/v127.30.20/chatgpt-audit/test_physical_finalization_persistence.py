"""Physical process-death baseline of the canonical finalization store.

This uses the existing synthetic phase-1 fixture and real canonical store /
finalization / recovery functions. It does NOT prove daemon-bound admission,
network transport, live model execution, power-loss durability or full CP10.
No production state is read. Fault hooks pause, then the controller kills only
the exact child process it created; they do not fake a successful operation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "tests"))

from latka_jazn.config import JaznConfig
from latka_jazn.core import chatgpt_host_pending_store as store, runtime_daemon as daemon
from latka_jazn.core.conversation_runner import ConversationRunner
from latka_jazn.core.finalization_service import FinalizationService, FinalizationState
from latka_jazn.core.process_identity import process_fingerprint, process_fingerprint_matches
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.memory.event_ledger import RuntimeEventLedger
from test_finalization_crash_atomicity import _request, _finalize

BASE = "1827cea8a430d5908ab6cb7fc2f865fa7359913d"
PHASES = ("phase1_published", "before_acceptance_rename", "after_acceptance_rename",
          "before_projection", "between_assistant_and_event", "after_projection")


def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args], text=True).strip()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def projection_records(root):
    records = []
    for path in root.rglob("*.jsonl"):
        records.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                       if line.strip())
    return ([row for row in records if row.get("role") == "assistant"],
            [row for row in records if row.get("event_type") == "final_visible_assistant_reply"])


def counts(root):
    assistant, events = projection_records(root)
    return [len(assistant), len(events)]


def child_boundary(phase, root, payload, witness):
    if phase == "phase1_published":
        original = store.persist_pending_host_request

        def publish(*args, **kwargs):
            record = original(*args, **kwargs)
            pause(record["binding"]["turn_id"], record["binding"]["trace_id"],
                  record["request_contract_hash"])
            return record

        store.persist_pending_host_request = publish
    else:
        reply = json.loads(payload.read_bytes())
        turn = reply["turn_id"]
        trace = reply["trace_id"]
        contract = reply["host_request_contract_hash"]

    def pause(turn_id, trace_id, contract_hash):
        lifecycle = store.host_request_lifecycle_state(root, turn_id=turn_id)
        write_json(witness, {"phase": phase, "pid": os.getpid(), "turn_id": turn_id,
                            "trace_id": trace_id, "contract_sha256": contract_hash,
                            "lifecycle_state": lifecycle["state"], "counts": counts(root)})
        time.sleep(180)
        raise TimeoutError("test controller failed to terminate boundary process")

    if phase == "phase1_published":
        _request(root)
    elif phase == "before_acceptance_rename":
        original_replace = store._replace_path

        def replace(source, target):
            if target.parent.name == "consumed":
                assert source.parent.name == "claimed"
                assert not target.exists()
                pause(turn, trace, contract)
            return original_replace(source, target)

        store._replace_path = replace
    elif phase == "after_acceptance_rename":
        original_sync = store._sync_settlement_directories

        def sync(source, target):
            assert not source.exists() and target.is_file()
            pause(turn, trace, contract)
            return original_sync(source, target)

        store._sync_settlement_directories = sync
    elif phase in {"before_projection", "after_projection"}:
        original_publish = FinalizationService.publish_committed_capture

        def projection(service, capture):
            assert service.state is FinalizationState.COMMIT_ACCEPTED
            if phase == "before_projection":
                pause(turn, trace, contract)
            result = original_publish(service, capture)
            assert result["projection_status"] == "published"
            pause(turn, trace, contract)
            return result

        FinalizationService.publish_committed_capture = projection
    elif phase == "between_assistant_and_event":
        original_event = RuntimeEventLedger.append_event

        def event(ledger, event_type, **kwargs):
            if event_type == "final_visible_assistant_reply":
                assert counts(root) == [1, 0]
                pause(turn, trace, contract)
            return original_event(ledger, event_type, **kwargs)

        RuntimeEventLedger.append_event = event
    else:
        raise ValueError(phase)
    if phase != "phase1_published":
        result, errors = _finalize(root, reply)
        raise AssertionError(f"boundary not reached: errors={errors!r}, accepted={result is not None}")
    raise AssertionError("phase-1 boundary not reached")


def child_recover(root, turn, output):
    result = ConversationRunner.recover_projection(
        config=JaznConfig(root=root), turn_id=turn, request_id=turn)
    capture = result["capture"]
    write_json(output, {"pid": os.getpid(), "acceptance_state": result["acceptance_state"],
                        "recovery_only": result["recovery_only"],
                        "projection_status": capture["projection_status"], "turn_id": capture["turn_id"],
                        "trace_id": capture["trace_id"],
                        "final_text_sha256": digest(capture["final_visible_text"].encode("utf-8"))})


def command(*args):
    cmd, env = daemon.managed_python_command(sys.executable, [
        "-B", "-X", "utf8", str(Path(__file__).resolve()), *map(str, args)])
    child_env = dict(env if env is not None else os.environ)
    child_env["PYTHONPATH"] = os.pathsep.join((str(REPO), str(REPO / "tests")))
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    return cmd, child_env


def crash(phase, root, payload, witness, log):
    cmd, env = command("--boundary", phase, root, payload, witness)
    with log.open("wb") as stream:
        proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                stdout=stream, stderr=subprocess.STDOUT)
        try:
            owned = process_fingerprint(proc.pid, pid_is_alive=daemon.pid_is_alive)
            assert owned["available"] is True, "owned process fingerprint unavailable"
            deadline = time.monotonic() + 90
            while not witness.is_file() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            assert witness.is_file(), ("child did not reach actual boundary",
                                       log.read_bytes()[-3000:].decode("utf-8", "replace"))
            data = json.loads(witness.read_bytes())
            assert data["pid"] == proc.pid and data["phase"] == phase and proc.poll() is None
            observed = process_fingerprint(proc.pid, pid_is_alive=daemon.pid_is_alive)
            assert process_fingerprint_matches(owned, observed) is True
            proc.kill()
            code = proc.wait(timeout=15)
            assert code != 0
            return {**data, "process_fingerprint": observed, "process_returncode": code,
                    "physical_exit_observed": True}
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=15)


def recover(root, turn, path, log):
    cmd, env = command("--recover", root, turn, path)
    with log.open("wb") as stream:
        proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                stdout=stream, stderr=subprocess.STDOUT)
        try:
            code = proc.wait(timeout=90)
            assert code == 0 and path.is_file(), log.read_bytes()[-3000:].decode("utf-8", "replace")
            data = json.loads(path.read_bytes())
            assert data["pid"] == proc.pid
            return data
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=15)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    expected = os.environ["CP10_SOURCE_SHA"]
    assert git("rev-parse", "HEAD") == expected
    assert git("rev-parse", "HEAD:latka_jazn") == git("rev-parse", BASE + ":latka_jazn")
    for path in ("tests/test_finalization_crash_atomicity.py",
                 "tests/test_finalization_projection_recovery.py",
                 "tests/test_chatgpt_host_contract_hardening.py"):
        assert git("rev-parse", "HEAD:" + path) == git("rev-parse", BASE + ":" + path)
    assert not git("status", "--porcelain", "--untracked-files=all", "--", "latka_jazn", "tests")
    for name in tuple(os.environ):
        if name.startswith("JAZN_") or name in {"OPENAI_API_KEY", "TUNNEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"}:
            monkeypatch.delenv(name, raising=False)
    for name, value in {
        "JAZN_RUNTIME_WORKSPACE_DIR": "$ROOT/workspace_runtime", "JAZN_MEMORY_ROOT": "memory",
        "JAZN_MEMORY_MODE": "off", "JAZN_MEMORY_SYNC_MODE": "off", "JAZN_REST_CYCLE_ENABLED": "0",
        "JAZN_MODEL_ADAPTER": "null", "JAZN_ALLOW_NETWORK": "0",
        "JAZN_DAEMON_STATUS_NETWORK_TIME": "0", "JAZN_NETWORK_TIME_FIRST": "0",
    }.items():
        monkeypatch.setenv(name, value)
    root = tmp_path / "synthetic-root"
    root.mkdir()
    assert workspace_runtime_path(root) == root / "workspace_runtime"
    assert JaznConfig(root=root).memory_root == root / "memory"
    assert Path(store.__file__).resolve().is_relative_to(REPO / "latka_jazn")
    evidence = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve(strict=True)
    assert evidence.is_dir() and not evidence.is_relative_to(REPO)
    return root, evidence, expected


@pytest.mark.parametrize("phase", PHASES)
def test_physical_finalization_boundary(lab, tmp_path, phase):
    root, evidence, source = lab
    payload, witness = tmp_path / "synthetic-reply.json", tmp_path / "boundary.json"
    if phase != "phase1_published":
        reply = _request(root)
        write_json(payload, reply)
    observed = crash(phase, root, payload, witness, tmp_path / "child.log")
    state = {"source_commit": source, "runtime_source_commit": BASE, "boundary": observed,
             "test_harness_sha256": digest(Path(__file__).read_bytes()),
             "scope": "physical process-death of canonical store, not daemon or power-loss acceptance"}
    output = evidence / (phase + ".json")
    write_json(output, state)
    turn = observed["turn_id"]
    trace = observed["trace_id"]
    contract = observed["contract_sha256"]
    lifecycle = store.host_request_lifecycle_state(root, turn_id=turn)
    assert lifecycle["binding"]["turn_id"] == turn and lifecycle["binding"]["trace_id"] == trace
    assert lifecycle["request_contract_hash"] == contract
    assert counts(root) == observed["counts"]
    state["state_after_exit"] = lifecycle["state"]
    if phase == "phase1_published":
        assert lifecycle["state"] == "pending" and counts(root) == [0, 0]
        token = store.issue_continuation_token(root, turn_id=turn, request_contract_hash=contract)
        resolved = store.resolve_continuation_token(root, token["continuation_token"])
        assert resolved["binding"] == lifecycle["binding"]
        assert resolved["request_contract_hash"] == contract
        assert store.host_request_store_status(root)["counts"] == {
            "pending": 1, "claimed": 0, "consumed": 0, "expired": 0}
        state["same_pending_request_resolved"] = True
    else:
        assert (turn, trace, contract) == (reply["turn_id"], reply["trace_id"],
                                           reply["host_request_contract_hash"])
        if phase == "before_acceptance_rename":
            assert lifecycle["state"] == "claimed" and counts(root) == [0, 0]
            with pytest.raises(store.HostRequestStoreError, match="committed_host_request_missing"):
                store.read_committed_host_request(root, turn_id=turn)
            path = store._path(root, "claimed", turn)
            before = path.read_bytes()
            with pytest.raises(store.HostRequestStoreError, match="host_request_in_progress"):
                store.claim_pending_host_request(root, turn_id=turn, request_contract_hash=contract)
            with pytest.raises(store.HostRequestStoreError, match="host_request_persistence_indeterminate"):
                store.release_claimed_host_request(root, turn_id=turn)
            assert path.read_bytes() == before and not store._path(root, "consumed", turn).exists()
            state["uncommitted_replay_refused"] = True
        else:
            assert lifecycle["state"] == "consumed"
            expected_counts = {"after_acceptance_rename": [0, 0], "before_projection": [0, 0],
                               "between_assistant_and_event": [1, 0], "after_projection": [1, 1]}
            assert counts(root) == expected_counts[phase]
            committed = store.read_committed_host_request(root, turn_id=turn)
            capture = committed["final_visible_capture"]
            assert committed["request_contract_hash"] == contract
            assert capture["turn_id"] == turn and capture["trace_id"] == trace
            path = store._path(root, "consumed", turn)
            before = path.read_bytes()
            expected_hash = digest(capture["final_visible_text"].encode("utf-8"))
            assert capture["final_text_sha256"] == expected_hash
            repairs = []
            for index in range(2):
                result = recover(root, turn, tmp_path / f"repair-{index}.json",
                                 tmp_path / f"repair-{index}.log")
                assert result["acceptance_state"] == "already_committed" and result["recovery_only"] is True
                assert result["projection_status"] == "published"
                assert (result["turn_id"], result["trace_id"], result["final_text_sha256"]) == (
                    turn, trace, expected_hash)
                assert path.read_bytes() == before
                assistant, events = projection_records(root)
                assert len(assistant) == len(events) == 1
                assert assistant[0]["text"] == events[0]["exact_text"] == capture["final_visible_text"]
                assert assistant[0]["metadata"]["turn_id"] == events[0]["payload"]["turn_id"] == turn
                assert assistant[0]["metadata"]["trace_id"] == events[0]["payload"]["trace_id"] == trace
                repairs.append(result)
            with pytest.raises(store.HostRequestStoreError, match="host_request_replay_detected"):
                store.claim_pending_host_request(root, turn_id=turn, request_contract_hash=contract)
            assert path.read_bytes() == before and counts(root) == [1, 1]
            state["committed_record_sha256"] = digest(before)
            state["repair_processes"] = repairs
            state["committed_replay_refused"] = True
    state["final_counts"] = counts(root)
    state["result"] = "PASS"
    write_json(output, state)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--boundary":
        child_boundary(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]))
    elif len(sys.argv) == 5 and sys.argv[1] == "--recover":
        child_recover(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        raise SystemExit(2)
