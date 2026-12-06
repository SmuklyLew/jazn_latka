"""Validate isolated .85; never commit or deploy runtime sources."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[5]
AUDIT = Path(__file__).resolve().parent
OUT = ROOT / "ci-cp10-owner-death"
PATCHES = (
    "10-owner-death-native-tests.patch",
    "11-owner-death-native-runtime.patch",
    "12-owner-death-native-version.patch",
)
BLOBS = {
    "latka_jazn/core/turn_timeout.py": "6fee94438267718b30530ff36a19980d4f78f42a",
    "latka_jazn/version.py": "a597904615e316dce5d254be1b3fc8fb93e4fdf8",
    "tests/test_worker_physical_parent_exit.py": "2f68ffbde98f2821a2eb52eec7249e641a3bd19e",
}
PHYSICAL = [
    "tests/test_worker_physical_parent_exit.py",
    "tests/test_worker_native_owner_guard.py",
]
REGRESSION = [
    "tests/test_runtime_startup_shutdown_ownership.py",
    "tests/test_start_previous_daemon_evidence.py",
    "tests/test_stop_daemon_terminal_evidence.py",
    "tests/test_restart_terminal_evidence.py",
    "tests/test_shutdown_durable_revocation_evidence.py",
    "tests/test_runtime_reload_daemon_lifecycle.py",
    "tests/test_runtime_daemon_native_lifecycle.py",
    "tests/test_daemon_shutdown_http_body.py",
    "tests/test_persistent_runtime_lifecycle_transport.py",
    "tests/test_cli_exit_and_audit_contract.py",
    "tests/test_handoff_rollback_terminal_evidence.py",
]
EXPANDED = [
    "tests/test_hard_process_isolation.py",
    "tests/test_runtime_process_automatic_recovery.py",
    "tests/test_runtime_process_child_deadline.py",
    "tests/test_runtime_process_child_invalid_deadline.py",
    "tests/test_runtime_process_ipc_disposal_safety.py",
    "tests/test_runtime_process_ipc_timeout_classification.py",
    "tests/test_runtime_process_late_startup_disposal.py",
    "tests/test_runtime_process_parent_deadline.py",
    "tests/test_runtime_process_recovery_capacity_shutdown.py",
    "tests/test_runtime_process_recovery_concurrency.py",
    "tests/test_runtime_process_resource_release.py",
    "tests/test_runtime_process_startup_disposal.py",
    "tests/test_runtime_real_worker_execution_timeout.py",
    "tests/test_runtime_real_worker_reuse_after_dispatch_timeout.py",
    "tests/test_runtime_worker_constructor_budgets.py",
    "tests/test_runtime_worker_deadline_propagation.py",
]


def run(*cmd: str, expected: int = 0, output: Path | None = None) -> str:
    print("+", *cmd, flush=True)
    p = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if output is not None:
        output.write_bytes(p.stdout)
    text = p.stdout.decode("utf-8", errors="replace")
    print(text, flush=True)
    if p.returncode != expected:
        raise RuntimeError(f"exit {p.returncode}, expected {expected}: {cmd}")
    return text


def python(*args: str) -> str:
    return run(sys.executable, "-X", "utf8", *args)


def apply(name: str) -> None:
    run("git", "apply", "--check", str(AUDIT / name))
    run("git", "apply", str(AUDIT / name))


def cases(report: Path) -> dict[tuple[str, str], ET.Element]:
    items = list(ET.parse(report).iter("testcase"))
    result = {(item.get("classname", ""), item.get("name", "")): item for item in items}
    assert len(items) == len(result), "duplicate test identities"
    return result


def success(report: Path, count: int) -> dict[tuple[str, str], ET.Element]:
    result = cases(report)
    assert len(result) == count, len(result)
    assert all(item.find(tag) is None for item in result.values() for tag in ("error", "failure", "skipped"))
    return result


def pytest(name: str, paths: list[str], expected: int = 0) -> Path:
    report = OUT / (name + ".xml")
    run(sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-ra", "--tb=short",
        *paths, "--junitxml=" + str(report), expected=expected,
        output=OUT / (name + ".log"))
    return report


def collect(name: str, paths: list[str]) -> list[str]:
    result = python("-m", "pytest", "--collect-only", "-q", *paths)
    nodes = sorted(line.strip() for line in result.splitlines() if line.startswith("tests/") and "::" in line)
    assert nodes and len(nodes) == len(set(nodes)), "incomplete collection"
    (OUT / (name + ".json")).write_text(json.dumps(nodes, indent=2), encoding="utf-8")
    return nodes


def verify_red(report: Path) -> set[tuple[str, str]]:
    result = cases(report)
    assert len(result) == 5, len(result)
    required = {
        f"test_worker_ends_when_its_owning_host_exits[{phase}]": "owned worker survived physical host exit"
        for phase in ("startup", "execution")
    } | {
        f"test_native_worker_and_descendant_end_with_owner[{phase}]": "owned native worker or descendant survived physical owner exit"
        for phase in ("startup", "execution")
    }
    observed = set()
    for (_, name), item in result.items():
        assert item.find("error") is None and item.find("skipped") is None
        failure = item.find("failure")
        if name in required:
            assert failure is not None and required[name] in (failure.get("message", "") + (failure.text or "")), name
            observed.add(name)
        else:
            assert name == "test_live_owner_keeps_worker_after_spawn_thread_exits" and failure is None, name
    assert observed == set(required)
    return set(result)


def sync() -> None:
    python("-m", "latka_jazn.tools.version_consistency_audit", "--root", ".", "--sync-contracts")
    python("-m", "latka_jazn.tools.version_consistency_audit", "--root", ".", "--check-contracts")
    python("tools/jazn_tests_studio/sync_contract_catalog.py", "--write")
    python("tools/jazn_tests_studio/sync_contract_catalog.py", "--check")


def patch_snapshot() -> bytes:
    return subprocess.check_output(
        ["git", "diff", "--full-index", "--binary", "HEAD"], cwd=ROOT,
    )


def main() -> None:
    assert ROOT.joinpath("latka_jazn", "version.py").is_file(), ROOT
    OUT.mkdir(exist_ok=True)
    mode = sys.argv[1]
    assert mode in ("tests", "pyright")
    checkout = run("git", "rev-parse", "HEAD").strip()
    for path, digest in BLOBS.items():
        assert run("git", "rev-parse", f"HEAD:{path}").strip() == digest, path
    (OUT / "input.json").write_text(json.dumps({
        "checkout": checkout, "python": sys.version, "platform": sys.platform,
        "source_blobs": BLOBS, "patch_sha256": {
            name: hashlib.sha256((AUDIT / name).read_bytes()).hexdigest() for name in PATCHES
        },
    }, indent=2), encoding="utf-8")
    apply(PATCHES[0])
    if mode == "tests":
        physical = collect("physical-before", PHYSICAL)
        previous = collect("regression-before", REGRESSION)
        expanded = collect("expanded-before", EXPANDED)
        assert len(physical) == 5 and len(previous) == 96 and len(expanded) == 71
        red = verify_red(pytest("owner-red", PHYSICAL, expected=1))
    apply(PATCHES[1])
    apply(PATCHES[2])
    sync()
    run("git", "add", "-N", "latka_jazn/core/worker_owner_guard.py",
        "tests/test_worker_native_owner_guard.py")
    run("git", "diff", "--check", "HEAD")
    assert run("git", "hash-object", PHYSICAL[0]).strip() == BLOBS[PHYSICAL[0]]
    snapshot = patch_snapshot()
    assert snapshot
    (OUT / "candidate.patch").write_bytes(snapshot)
    # Parse only stdout: Git may emit CRLF diagnostics on stderr on Windows.
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "HEAD"], cwd=ROOT,
    ).decode("utf-8").splitlines()
    expected_paths = {
        "latka_jazn/core/worker_owner_guard.py", "latka_jazn/core/turn_timeout.py",
        "latka_jazn/version.py", "tests/test_worker_native_owner_guard.py",
        "latka_jazn/resources/startup_contract.json", "deploy/chatgpt_mcp/deployment.contract.json",
        "tools/jazn_tests_studio/test_contracts.json",
    }
    assert set(changed) == expected_paths, changed
    if mode == "tests":
        assert collect("physical-after", PHYSICAL) == physical
        assert collect("regression-after", REGRESSION) == previous
        assert collect("expanded-after", EXPANDED) == expanded
        green = success(pytest("owner-green", PHYSICAL), 5)
        assert set(green) == red
        success(pytest("regression-green", REGRESSION), 96)
        report = pytest("expanded-green", EXPANDED)
        extra = success(report, 71)
        print("EXPANDED_CASES", len(extra), "SKIPS", sum(item.find("skipped") is not None for item in extra.values()))
    else:
        version = run("pyright", "--version")
        assert "1.1.411" in version
        python("tools/github_actions_node24_audit.py", "--root", ".", "--json")
        run("pyright", "--project", "pyrightconfig.json", "--outputjson",
            output=OUT / "pyright.json")
        summary = json.loads((OUT / "pyright.json").read_text(encoding="utf-8"))["summary"]
        assert all(summary[key] == 0 for key in ("errorCount", "warningCount", "informationCount"))
    assert patch_snapshot() == snapshot, "candidate source changed during validation"


if __name__ == "__main__":
    main()
