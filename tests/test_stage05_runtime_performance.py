"""Opt-in, isolated OS-process benchmark; deterministic math tests run in ordinary pytest."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from typing import Any
from unittest.mock import patch

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_daemon import start_daemon, status_daemon, stop_daemon
from latka_jazn.tools.release_readiness import _free_port, _run_chat_integrity_check
from latka_jazn.tools.release_staging import create_release_staging
from latka_jazn.version import PACKAGE_VERSION_FULL
from tools.jazn_monitor import probe
from tools.jazn_run_studio.monitor_bridge import monitor_service, validated_snapshot

PROJECT = Path(__file__).resolve().parents[1]
INTERVAL_SECONDS = 6.0
INTERVALS_PER_WINDOW = 6
REPETITIONS = 2


def _delta(before: int | float | None, after: int | float | None) -> float | None:
    if before is None or after is None or before < 0 or after < before:
        return None
    return float(after - before)


def interval_metrics(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Do not treat process turnover, unavailable counters or resets as zero load."""
    elapsed = after["monotonic_seconds"] - before["monotonic_seconds"]
    old, new = before["processes"], after["processes"]
    shared = sorted(set(old) & set(new))
    complete = bool(shared and old.keys() == new.keys() and not before["errors"] and not after["errors"])
    result: dict[str, Any] = {
        "phase": after["phase"], "elapsed_seconds": elapsed,
        "tree_membership_stable": complete, "processes": [],
        "tree_cpu_percent_one_core": None,
        "tree_read_bytes_per_second": None, "tree_write_bytes_per_second": None,
        "tree_read_operations_per_second": None, "tree_write_operations_per_second": None,
    }
    if elapsed <= 0:
        return result
    for identity in shared:
        prior, current = old[identity], new[identity]
        cpu = _delta(prior["cpu_seconds"], current["cpu_seconds"])
        reads = _delta(prior["read_bytes"], current["read_bytes"])
        writes = _delta(prior["write_bytes"], current["write_bytes"])
        read_ops = _delta(prior["read_count"], current["read_count"])
        write_ops = _delta(prior["write_count"], current["write_count"])
        result["processes"].append({
            "identity": identity, "pid": current["pid"], "role": current["role"],
            "cpu_percent_one_core": None if cpu is None else 100 * cpu / elapsed,
            "read_bytes_per_second": None if reads is None else reads / elapsed,
            "write_bytes_per_second": None if writes is None else writes / elapsed,
            "read_operations_per_second": None if read_ops is None else read_ops / elapsed,
            "write_operations_per_second": None if write_ops is None else write_ops / elapsed,
        })
    for name in ("cpu_percent_one_core", "read_bytes_per_second", "write_bytes_per_second",
                 "read_operations_per_second", "write_operations_per_second"):
        values = [row[name] for row in result["processes"]]
        if complete and values and all(value is not None for value in values):
            result["tree_" + name] = sum(values)
    return result


def _fixture_sample(seconds: float, *, identity: str = "10:1", cpu: float = 1.0,
                    read: int | None = 100, errors: list[str] | None = None) -> dict[str, Any]:
    return {"phase": "test", "monotonic_seconds": seconds, "errors": errors or [],
            "processes": {identity: {"pid": 10, "role": "daemon", "cpu_seconds": cpu,
                                     "read_bytes": read, "write_bytes": 100,
                                     "read_count": 4, "write_count": 2}}}


def test_performance_delta_uses_elapsed_wall_time_and_counter_difference() -> None:
    result = interval_metrics(_fixture_sample(10), _fixture_sample(12, cpu=2.0, read=300))
    assert result["tree_cpu_percent_one_core"] == 50.0
    assert result["tree_read_bytes_per_second"] == 100.0
    assert result["tree_write_bytes_per_second"] == 0.0
    assert result["tree_read_operations_per_second"] == 0.0


@pytest.mark.parametrize("after", [
    _fixture_sample(12, identity="10:2"),
    _fixture_sample(12, errors=["child_vanished"]),
    _fixture_sample(12, cpu=0.5),
    _fixture_sample(10),
])
def test_performance_delta_does_not_invent_complete_cpu(after: dict[str, Any]) -> None:
    assert interval_metrics(_fixture_sample(10), after)["tree_cpu_percent_one_core"] is None


@pytest.mark.parametrize("unavailable", [None, -1])
def test_performance_unavailable_io_does_not_hide_measured_cpu(unavailable: int | None) -> None:
    result = interval_metrics(_fixture_sample(10), _fixture_sample(12, cpu=2.0, read=unavailable))
    assert result["tree_read_bytes_per_second"] is None
    assert result["tree_cpu_percent_one_core"] == 50.0


def _process_row(process: Any, role: str, psutil: Any) -> dict[str, Any]:
    if not process.is_running():
        raise psutil.NoSuchProcess(process.pid)
    created = process.create_time()
    cpu = process.cpu_times()
    rss = process.memory_info().rss
    try:
        io = process.io_counters()
        read_bytes, write_bytes = io.read_bytes, io.write_bytes
        read_count, write_count = io.read_count, io.write_count
    except (psutil.AccessDenied, NotImplementedError, AttributeError):
        read_bytes = write_bytes = read_count = write_count = None
    threads = process.num_threads()
    if not process.is_running():
        raise psutil.NoSuchProcess(process.pid)
    return {"pid": process.pid, "create_time": created, "role": role,
            "cpu_seconds": cpu.user + cpu.system, "rss_bytes": rss,
            "read_bytes": read_bytes, "write_bytes": write_bytes,
            "read_count": read_count, "write_count": write_count, "threads": threads}


def _sample(psutil: Any, daemon: Any, marker: Path, instance: str, phase: str,
            origin: float) -> dict[str, Any]:
    started = time.perf_counter()
    parent = _process_row(daemon, "daemon", psutil)
    rows = {f"{parent['pid']}:{parent['create_time']}": parent}
    errors: list[str] = []
    for child in daemon.children(recursive=True):
        try:
            row = _process_row(child, "descendant", psutil)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            errors.append("descendant_sample_unavailable")
            continue
        rows[f"{row['pid']}:{row['create_time']}"] = row
    if not daemon.is_running():
        raise AssertionError("verified daemon identity disappeared during measurement")
    marker_data = probe._marker(marker)
    heartbeat = None
    if marker_data is not None:
        assert marker_data.get("daemon_instance_id") == instance
        assert marker_data.get("daemon_pid", marker_data.get("pid")) == daemon.pid
        value = marker_data.get("last_heartbeat_at_utc")
        heartbeat = value if isinstance(value, str) else None
    ended = time.perf_counter()
    return {"phase": phase, "monotonic_seconds": (started + ended) / 2 - origin,
            "sampling_seconds": ended - started, "heartbeat_at_utc": heartbeat,
            "errors": errors, "processes": rows,
            "observed_tree_rss_bytes": sum(row["rss_bytes"] for row in rows.values())}


def _verified_status(cfg: JaznConfig, port: int, marker: Path,
                     expected_instance: str | None = None) -> dict[str, Any]:
    status = status_daemon(cfg, port=port, marker_output=marker, probe_endpoint=True)
    assert status.get("active_state") == "active_trusted", status.get("active_state_reason")
    assert status.get("process_identity_confirmed") is True
    assert status.get("process_fingerprint_match") is True
    assert status.get("heartbeat_fresh") is True
    assert status.get("readiness_state") == "ready"
    assert status.get("resolved_active_root") == str(cfg.root.resolve())
    if expected_instance is not None:
        assert status.get("daemon_instance_id") == expected_instance
    return status


def _monitor_observation(root: Path, port: int) -> dict[str, Any]:
    started = time.perf_counter()
    # Port zero deliberately disables Ollama HTTP dispatch in this null-adapter benchmark.
    observed = probe.snapshot(root, daemon_port=port, ollama_port=0)
    elapsed = time.perf_counter() - started
    assert observed["services"]["Daemon Jaźni"]["state"] == "ready"
    started = time.perf_counter()
    validated = validated_snapshot(observed, root)
    assert validated is not None
    state, _detail = monitor_service(validated, "runtime", age_seconds=0.0)
    return {"monitor_seconds": elapsed, "jss_projection_seconds": time.perf_counter() - started,
            "jss_runtime_state": state}


def _window(report: dict[str, Any], psutil: Any, daemon: Any, marker: Path,
            instance: str, origin: float, phase: str, root: Path, port: int,
            *, monitor: bool) -> None:
    first = time.perf_counter()
    for index in range(INTERVALS_PER_WINDOW + 1):
        time.sleep(max(0.0, first + index * INTERVAL_SECONDS - time.perf_counter()))
        observation = _monitor_observation(root, port) if monitor and index else None
        sample = _sample(psutil, daemon, marker, instance, phase, origin)
        if observation is not None:
            sample["monitor_observation"] = observation
        report["samples"].append(sample)


def _turn(report: dict[str, Any], psutil: Any, daemon: Any, marker: Path,
          instance: str, origin: float, root: Path, port: int) -> None:
    report["samples"].append(_sample(psutil, daemon, marker, instance, "synthetic_turn", origin))
    def execute() -> tuple[dict[str, Any], float]:
        start = time.perf_counter()
        result = _run_chat_integrity_check(root, port=port, marker=marker)
        return result, time.perf_counter() - start

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(execute)
        while not future.done():
            time.sleep(1.0)
            report["samples"].append(_sample(psutil, daemon, marker, instance, "synthetic_turn", origin))
        result, elapsed = future.result()
        report["samples"].append(_sample(psutil, daemon, marker, instance, "synthetic_turn", origin))
        report["turn"] = {"observed_seconds": elapsed,
                          "accepted_integrity_check": result.get("ok") is True,
                          "scope": "existing package-smoke deterministic turn, null adapter"}
    assert report["turn"]["accepted_integrity_check"] is True


def phase_summary(samples: list[dict[str, Any]], intervals: list[dict[str, Any]]) -> dict[str, Any]:
    phases: dict[str, Any] = {}
    for phase in dict.fromkeys(sample["phase"] for sample in samples):
        rows = [sample for sample in samples if sample["phase"] == phase]
        rates = [row for row in intervals if row["phase"] == phase]
        valid = [row for row in rates if row["tree_cpu_percent_one_core"] is not None]
        valid_seconds = sum(row["elapsed_seconds"] for row in valid)
        rss = [row["observed_tree_rss_bytes"] for row in rows if not row["errors"]]
        observations = [row["monitor_observation"] for row in rows if "monitor_observation" in row]
        observed_heartbeats = [row["heartbeat_at_utc"] for row in rows if row["heartbeat_at_utc"] is not None]
        phases[phase] = {
            "sample_count": len(rows), "interval_count": len(rates),
            "valid_cpu_interval_count": len(valid), "valid_cpu_seconds": valid_seconds,
            "elapsed_seconds": rows[-1]["monotonic_seconds"] - rows[0]["monotonic_seconds"],
            "mean_cpu_percent_one_core_over_valid_intervals": (
                sum(row["tree_cpu_percent_one_core"] * row["elapsed_seconds"] for row in valid) / valid_seconds
                if valid_seconds > 0 else None),
            "peak_sampled_cpu_percent_one_core": max(
                (row["tree_cpu_percent_one_core"] for row in valid), default=None),
            "peak_observed_tree_rss_bytes": max(rss, default=None),
            "heartbeat_samples_missing": len(rows) - len(observed_heartbeats),
            "distinct_observed_heartbeats": len(set(observed_heartbeats)),
            "monitor_observation_count": len(observations),
            "median_monitor_seconds": statistics.median(
                row["monitor_seconds"] for row in observations) if observations else None,
            "median_jss_projection_seconds": statistics.median(
                row["jss_projection_seconds"] for row in observations) if observations else None,
        }
    return phases


def test_performance_summary_excludes_unknown_intervals_and_weights_elapsed() -> None:
    samples = [
        {**_fixture_sample(t), "observed_tree_rss_bytes": 1024, "heartbeat_at_utc": None}
        for t in (0, 1, 4, 5)
    ]
    intervals = [
        {"phase": "test", "tree_cpu_percent_one_core": value, "elapsed_seconds": seconds}
        for value, seconds in ((100.0, 1), (0.0, 3), (None, 1))
    ]
    summary = phase_summary(samples, intervals)["test"]
    assert summary["valid_cpu_interval_count"] == 2
    assert summary["mean_cpu_percent_one_core_over_valid_intervals"] == 25.0
    assert summary["heartbeat_samples_missing"] == 4


def _write_evidence(output: Path, report: dict[str, Any]) -> None:
    samples = report["samples"]
    intervals = [interval_metrics(a, b) for a, b in zip(samples, samples[1:])
                 if a["phase"] == b["phase"]]
    report["intervals"] = intervals
    report["phase_summary"] = phase_summary(samples, intervals)
    # Distinct observed timestamps; this is sampled marker evidence, not an
    # assertion of the exact count or timing of all heartbeat writes.
    report["distinct_observed_heartbeats"] = len({s["heartbeat_at_utc"] for s in samples
                                                if s["heartbeat_at_utc"] is not None})
    (output / "runtime-performance.json").write_text(
        json.dumps(report, indent=2, allow_nan=False, ensure_ascii=False) + "\n", encoding="utf-8")
    fields = ("phase", "monotonic_seconds", "pid", "create_time", "role", "cpu_seconds",
              "rss_bytes", "read_bytes", "write_bytes", "read_count", "write_count", "threads")
    with (output / "process-samples.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for sample in samples:
            for row in sample["processes"].values():
                writer.writerow({"phase": sample["phase"], "monotonic_seconds": sample["monotonic_seconds"], **row})
    with (output / "intervals.csv").open("w", encoding="utf-8", newline="") as stream:
        names = ("phase", "elapsed_seconds", "tree_membership_stable", "tree_cpu_percent_one_core",
                 "tree_read_bytes_per_second", "tree_write_bytes_per_second",
                 "tree_read_operations_per_second", "tree_write_operations_per_second")
        # Explicit ordered projection: preserve the CSV schema and empty cells
        # for unavailable counters without narrowing Mapping keys to literals.
        writer = csv.writer(stream)
        writer.writerow(names)
        writer.writerows([row.get(name) for name in names] for row in intervals)



def test_performance_csv_preserves_column_order_and_unknown_counters(tmp_path: Path) -> None:
    samples = [
        {**_fixture_sample(10), "observed_tree_rss_bytes": 1024, "heartbeat_at_utc": None},
        {**_fixture_sample(12, cpu=2.0, read=None),
         "observed_tree_rss_bytes": 1024, "heartbeat_at_utc": None},
    ]
    for sample in samples:
        for process in sample["processes"].values():
            process.update({"create_time": 1.0, "rss_bytes": 1024, "threads": 1})
    report: dict[str, Any] = {"samples": samples}
    _write_evidence(tmp_path, report)
    with (tmp_path / "intervals.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows == [
        ["phase", "elapsed_seconds", "tree_membership_stable", "tree_cpu_percent_one_core",
         "tree_read_bytes_per_second", "tree_write_bytes_per_second",
         "tree_read_operations_per_second", "tree_write_operations_per_second"],
        ["test", "2", "True", "50.0", "", "0.0", "0.0", "0.0"],
    ]
    persisted = json.loads((tmp_path / "runtime-performance.json").read_text(encoding="utf-8"))
    assert persisted["intervals"][0]["tree_read_bytes_per_second"] is None
    assert persisted["intervals"][0]["tree_write_bytes_per_second"] == 0.0
    assert persisted["intervals"][0]["tree_cpu_percent_one_core"] == 50.0


@pytest.mark.skipif(os.environ.get("JAZN_RUN_PERFORMANCE") != "1",
                    reason="opt-in isolated runtime performance workflow")
def test_isolated_runtime_performance_baseline(tmp_path: Path) -> None:
    # Hosted CI only. No operator installation, private MEMORY, secret or real LLM.
    assert os.environ.get("GITHUB_ACTIONS") == "true"
    output = Path(os.environ["RUNNER_TEMP"]).resolve() / "jazn-performance"
    output.mkdir(parents=True, exist_ok=True)
    psutil = importlib.import_module("psutil")
    head = subprocess.check_output(["git", "-C", str(PROJECT), "rev-parse", "HEAD"], text=True).strip()
    assert head == os.environ["GITHUB_SHA"]
    root = tmp_path / "isolated-system"
    marker = root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json"
    port = _free_port()
    report: dict[str, Any] = {
        "schema_version": "jazn_runtime_performance/v1", "status": "failed",
        "source_commit": head, "system_version": PACKAGE_VERSION_FULL,
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(), "python": sys.version.split()[0],
        "logical_cpu_count": os.cpu_count(), "psutil": psutil.__version__,
        "run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "runner_image": os.environ.get("ImageOS"), "runner_image_version": os.environ.get("ImageVersion"),
        "interval_seconds": INTERVAL_SECONDS, "intervals_per_window": INTERVALS_PER_WINDOW,
        "repetitions": REPETITIONS, "samples": [],
        "not_measured": ["real_ollama_inference", "private_memory", "live_mcp_https",
                         "jss_gui", "restart_performance", "exact_heartbeat_write_count"],
        "performance_thresholds": None,
        "measurement_limits": ("Process membership is observed at sample boundaries; short-lived "
                               "descendants may be missed. I/O counter semantics differ across OS. "
                               "RSS sums may count shared pages more than once."),
        "scope": "isolated clean SYSTEM, null adapter, no network inference, actual daemon and descendants",
    }
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("JAZN_", "OPENAI_", "OLLAMA_", "LATKA_"))}
    env.update({"JAZN_RUNTIME_WORKSPACE_DIR": str(marker.parent), "JAZN_MEMORY_MODE": "off",
                "JAZN_MEMORY_SYNC_MODE": "off", "JAZN_MODEL_ADAPTER": "null",
                "JAZN_DAEMON_AUTOSTART": "0", "JAZN_DEPENDENCY_AUTOBOOTSTRAP": "0",
                "JAZN_NETWORK_TIME_FIRST": "0", "JAZN_NETWORK_TIME_IN_TURN": "0",
                "JAZN_ALLOW_NETWORK": "0", "JAZN_DICTIONARY_ALLOW_NETWORK": "0"})
    try:
        staging = create_release_staging(PROJECT, root)
        assert staging.get("ok") is True and staging.get("source_commit") == head
        report["staging_verified"] = True
        with patch.dict(os.environ, env, clear=True):
            cfg = JaznConfig(root=root)
            try:
                begin = time.perf_counter()
                startup = start_daemon(cfg, port=port, marker_output=marker, startup_timeout=30.0)
                report["start_seconds"] = time.perf_counter() - begin
                assert startup.get("ok") is True and startup.get("started") is True
                before_status = time.perf_counter()
                status = _verified_status(cfg, port, marker)
                origin = time.perf_counter()
                report["status_probe_seconds"] = origin - before_status
                report["start_to_verified_ready_seconds"] = origin - begin
                instance = status["daemon_instance_id"]
                assert isinstance(instance, str) and instance
                assert startup.get("daemon_instance_id") == instance
                pid = status["pid"]
                assert type(pid) is int and pid > 0 and startup.get("pid") == pid
                daemon = psutil.Process(pid)
                report["daemon_instance_id"] = instance
                report["daemon_pid"] = pid
                _window(report, psutil, daemon, marker, instance, origin, "cold_idle", root, port, monitor=False)
                _turn(report, psutil, daemon, marker, instance, origin, root, port)
                _verified_status(cfg, port, marker, instance)
                for repeat in range(REPETITIONS):
                    # Alternate order to reduce systematic warm-up/order bias.
                    for monitored in ((False, True) if repeat % 2 == 0 else (True, False)):
                        phase = ("monitor" if monitored else "idle") + f"_post_turn_{repeat + 1}"
                        _window(report, psutil, daemon, marker, instance, origin, phase, root, port,
                                monitor=monitored)
                        _verified_status(cfg, port, marker, instance)
            finally:
                stopped_at = time.perf_counter()
                stopped = stop_daemon(cfg, port=port, marker_output=marker, timeout=20.0)
                after = status_daemon(cfg, port=port, marker_output=marker, probe_endpoint=True)
                report["stop_seconds"] = time.perf_counter() - stopped_at
                report["cleanup_verified"] = (stopped.get("ok") is True
                                              and after.get("active_state") == "inactive"
                                              and after.get("endpoint_reachable") is False
                                              and after.get("pid_alive") is False)
                assert report["cleanup_verified"] is True
        report["status"] = "measured"
    finally:
        _write_evidence(output, report)
