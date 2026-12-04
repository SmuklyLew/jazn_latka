import pytest

from latka_jazn.core.turn_timeout import RuntimeWorkerProcessError, _check_ipc_lineage
from test_runtime_process_ipc_timeout_classification import ipc_worker, invoke
from test_hard_process_isolation import _worker


@pytest.mark.parametrize("kind", ["result", "error"])
@pytest.mark.parametrize("field", [
    "missing", "contract", "request_id", "session_id", "turn_id", "trace_id",
    "daemon_instance_id", "worker_generation", "worker_id", "sequence", "pid",
])
def test_parent_retires_channel_on_uncorrelated_reply(ipc_worker, kind, field):
    case = ipc_worker

    def receive():
        lineage = dict(case.sent[0].get("lineage", {}))
        reply = dict(kind=kind, pid=12345, result={"ok": True}, lineage=lineage,
                     error_type="TimeoutError", error_code="execution_timeout")
        if field == "missing":
            del reply["lineage"]
        elif field == "pid":
            pid = reply["pid"]
            assert isinstance(pid, int)
            reply["pid"] = pid + 1
        else:
            lineage[field] = "foreign-value"
        return reply

    case.worker._connection.recv = receive
    with pytest.raises(RuntimeWorkerProcessError) as error:
        invoke(case)
    assert error.value.error_code == "runtime_worker_process_lineage_mismatch"
    assert case.context.cancelled
    assert not case.worker.usable
    assert len(case.sent) == len(case.terminated) == 1


def test_real_child_rejects_duplicate_sequence(tmp_path):
    worker = _worker(tmp_path, timeout_seconds=4)
    original_send = worker._connection.send
    captured = []

    def observe(obj):
        captured.append(obj.copy())
        original_send(obj)

    worker._connection.send = observe
    try:
        assert worker.process_user_text("fast")["ok"]
        assert len(captured) == 1
        original_send(captured[0])
        worker._process.join(timeout=3)
        assert not worker._process.is_alive()
        with pytest.raises((EOFError, BrokenPipeError)):
            worker._connection.recv()
    finally:
        worker.close()


@pytest.mark.parametrize("kind", ["startup", "close"])
def test_control_message_requires_exact_incarnation_and_sequence(kind):
    expected = {"operation": kind, "worker_id": "current", "sequence": 1}
    for wrong in ({"sequence": True}, {"worker_id": "retired"}, {"operation": "process_user_text"}):
        with pytest.raises(RuntimeWorkerProcessError):
            _check_ipc_lineage({"lineage": {**expected, **wrong}, "pid": 42}, expected, pid=42)
