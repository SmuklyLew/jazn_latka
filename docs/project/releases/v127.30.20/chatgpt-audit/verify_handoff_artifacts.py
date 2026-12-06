"""Verify the exact .84 candidate ZIPs against the committed WIP source."""
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
import zipfile

BASE = "ae5aecf947479b98a4eb959507b2d8ac65a1c79c"
TESTED = "3e86249509e3cd3ed3cb8c38287104119bb66ac7"
INTEGRATED = "d17cfbb372552d60d965125f2b20632a64f17923"
# Only enumerated infrastructure may change after the verified .84 integration.
LATER_INFRASTRUCTURE = {
    ".github/workflows/wip-cp10-owner-death-candidate.yml",
    ".github/workflows/wip-cp10-audit-validation.yml",
    "docs/project/releases/v127.30.20/chatgpt-audit/10-owner-death-native-tests.patch",
    "docs/project/releases/v127.30.20/chatgpt-audit/11-owner-death-native-runtime.patch",
    "docs/project/releases/v127.30.20/chatgpt-audit/12-owner-death-native-version.patch",
    "docs/project/releases/v127.30.20/chatgpt-audit/README.md",
    "docs/project/releases/v127.30.20/chatgpt-audit/validate_owner_death_candidate.py",
    "docs/project/releases/v127.30.20/chatgpt-audit/verify_handoff_artifacts.py",
    "docs/project/releases/v127.30.20/chatgpt-audit/verify_owner_death_artifacts.py",
}
EXPECTED = {
    "deploy/chatgpt_mcp/deployment.contract.json": "ee5b10cf6179b170a12e6748b708b0e598af7771",
    "latka_jazn/core/runtime_daemon.py": "7d414392fb4a868002587b084f06934a51c14b9c",
    "latka_jazn/core/runtime_lifecycle.py": "01554fed18dfdbe99c29032368819f7d8538a223",
    "latka_jazn/resources/startup_contract.json": "fc0d0acbe76ab2e2897b78a28ebeeb7e7384fc9b",
    "latka_jazn/version.py": "a597904615e316dce5d254be1b3fc8fb93e4fdf8",
    "tests/archive/v12730-10-83-before-handoff-audit/provenance.json": "3467e8cf7ecdad722529387b990384684d51dcd8",
    "tests/archive/v12730-10-83-before-handoff-audit/test_cli_exit_and_audit_contract.py": "b97a3d546d54caa61e73b30f7808e68e95d0b00d",
    "tests/archive/v12730-10-83-before-handoff-audit/test_restart_terminal_evidence.py": "a5800a603c00b7554d6a98a1a7bc7570d8f3682e",
    "tests/archive/v12730-10-83-before-handoff-audit/test_runtime_reload_daemon_lifecycle.py": "1ee786d471ed88aef26d5da6fdd62ed7a4473e60",
    "tests/test_cli_exit_and_audit_contract.py": "936633b894f92470dc7f75d6a4db258a1504b54e",
    "tests/test_handoff_rollback_terminal_evidence.py": "fab07ed7cff4a1f245d88b5d0b1af9ca9d194306",
    "tests/test_restart_terminal_evidence.py": "c76b40f128f449bd40740e5861937dabe1434eee",
    "tests/test_runtime_reload_daemon_lifecycle.py": "fad2786b6f7d7bec93bf38e02cb6a867a5e1fe40",
    "tools/jazn_tests_studio/test_contracts.json": "a37729e86f3fc8c9e494bd1b636b9bb8be150944"
}
ARTIFACTS = {
    "15958595584": ("9b3b0c71666a71083ce3666c54ae73a2c56ecc39d934e8ff408345cadc857079", 21151),
    "15957778924": ("a3edc4ba2d4852de727c027ac2e0b54db03044752ff1d5ca25aa16e35e138a3f", 21468),
}
MEMBERS = {
    "verified-phase2.json", "focused.xml", "lifecycle.xml", "handoff-collected.txt",
    "handoff-red.xml", "handoff-green.xml", "handoff-candidate.patch",
}
ARCHIVE = "tests/archive/v12730-10-83-before-handoff-audit/"
ORIGINALS = {
    "tests/test_cli_exit_and_audit_contract.py": "b97a3d546d54caa61e73b30f7808e68e95d0b00d",
    "tests/test_restart_terminal_evidence.py": "a5800a603c00b7554d6a98a1a7bc7570d8f3682e",
    "tests/test_runtime_reload_daemon_lifecycle.py": "1ee786d471ed88aef26d5da6fdd62ed7a4473e60",
}
RED = (
    {"test_unsafe_target_failure_must_not_rollback[" + x + "]" for x in
     ["unknown-spawn", "live-spawn", "terminated-direct-child", "endpoint-live",
      "pid-live", "probe-absent", "foreign-subject", "pid-residue"]}
    | {"test_handoff_requires_live_spawn_identity[" + x + "]" for x in
       ["root", "instance", "pid", "heartbeat", "warm-reuse"]}
    | {"test_rollback_requires_live_spawn_identity[" + x + "]" for x in
       ["root", "instance", "pid"]}
    | {"test_canonical_start_preflight_exposes_no_spawn_evidence"}
)


def git(*args, env=None):
    return subprocess.check_output(["git", *args], env=env)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def cases(raw, count, failures=frozenset()):
    items = list(ET.fromstring(raw).iter("testcase"))
    ids = collections.Counter((t.get("classname"), t.get("name")) for t in items)
    require(len(items) == count and len(ids) == count, "test identity count")
    require(not any(t.find("error") is not None or t.find("skipped") is not None for t in items), "error/skip")
    failed = {t.get("name"): t.find("failure") for t in items if t.find("failure") is not None}
    require(set(failed) == set(failures), "unexpected test failures")
    for name, f in failed.items():
        required = ("process_spawn_attempted" if "canonical_start" in name else
                    "target_start_failed_rollback_failed" if "rollback_requires" in name else
                    "target_start_unresolved")
        require(required in (f.text or ""), "unexpected RED: " + name)
    return set(ids)


def verify_one(path, digest, size):
    raw = path.read_bytes()
    require(len(raw) == size, "artifact size")
    require(hashlib.sha256(raw).hexdigest() == digest, "artifact SHA256")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(MEMBERS) and set(names) == MEMBERS, f"artifact scope: {names}")
        require(sum(x.file_size for x in z.infolist()) < 2_000_000, "artifact expansion limit")
        require(z.testzip() is None, "artifact CRC")
        previous = json.loads(z.read("verified-phase2.json"))
        require(previous["integrated_head"] == TESTED, "phase-4 checkout SHA")
        require(previous["base"] == "38426ff6a219c3c3b1c2362abdbbd2857c21e8ea", "phase-2 source lineage")
        require(previous["tested"] == "fbd2699f5521ea1e9a590fcba4b52309e7b08c0c", "phase-2 tested SHA")
        require(len(previous["blobs"]) == 9, "phase-2 blob scope")
        for p, sha in previous["blobs"].items():
            require(git("rev-parse", BASE + ":" + p).decode().strip() == sha, "phase-2 blob: " + p)
        first = cases(z.read("focused.xml"), 37)
        require(sorted(map(list, first)) == previous["green_ids"], "phase-2 focused identities")
        lifecycle = cases(z.read("lifecycle.xml"), 34)
        red = cases(z.read("handoff-red.xml"), 20, RED)
        green = cases(z.read("handoff-green.xml"), 96)
        require(first | lifecycle | red <= green, "test lineage")
        patch = z.read("handoff-candidate.patch")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        git("read-tree", TESTED, env=env)
        p = Path(tmp) / "candidate.patch"
        p.write_bytes(patch)
        git("apply", "--cached", "--check", str(p), env=env)
        git("apply", "--cached", str(p), env=env)
        paths = set(git("diff", "--cached", "--name-only", TESTED, env=env).decode().splitlines())
        require(paths == set(EXPECTED), f"candidate scope: {sorted(paths)}")
        blobs = {name: git("rev-parse", ":" + name, env=env).decode().strip() for name in sorted(paths)}
        require(blobs == EXPECTED, "candidate full Git blob identity")
        prov = json.loads(git("show", ":" + ARCHIVE + "provenance.json", env=env))
        require(prov["commit"] == BASE and prov["version"] == "127.30.10.83", "archive provenance")
        require(len(prov["files"]) == len(ORIGINALS), "archive provenance count")
        require({row["path"]: row["git_blob"] for row in prov["files"]} == ORIGINALS, "archive provenance scope")
        for row in prov["files"]:
            original = row["path"]
            archived = ARCHIVE + Path(original).name
            require(blobs[archived] == ORIGINALS[original], "archive original blob")
            require(git("rev-parse", BASE + ":" + original).decode().strip() == ORIGINALS[original], "original source blob")
            require(row["sha256"] == hashlib.sha256(git("show", ":" + archived, env=env)).hexdigest(), "archive hash")
        tree = git("write-tree", env=env).decode().strip()
    print("VERIFIED_HANDOFF_ARTIFACT", path.name, digest, tree)
    return blobs, first, lifecycle, red, green, tree, previous


if __name__ == "__main__":
    artifact_dir = Path(sys.argv[1])
    out = Path(sys.argv[2])
    require(subprocess.run(["git", "merge-base", "--is-ancestor", INTEGRATED, "HEAD"]).returncode == 0, ".84 integration ancestry")
    later = set(git("diff", "--name-only", "--no-renames", INTEGRATED, "HEAD").decode().splitlines())
    require(later <= LATER_INFRASTRUCTURE, f"unexpected post-.84 scope: {sorted(later - LATER_INFRASTRUCTURE)}")
    actual_scope = set(git("diff", "--name-only", BASE, INTEGRATED, "--", ".",
        ":(exclude)docs/project/releases/v127.30.20/chatgpt-audit/**", ":(exclude).github/workflows/wip-cp10-audit-validation.yml",
        ":(exclude).github/workflows/wip-cp10-owner-death-baseline.yml").decode().splitlines())
    require(actual_scope == set(EXPECTED), f"active source scope: {sorted(actual_scope)}")
    a, b = [verify_one(artifact_dir / (i + ".zip"), *v) for i, v in ARTIFACTS.items()]
    require(a == b, "Windows/Linux .84 candidate or test lineage mismatch")
    active = {p: git("rev-parse", "HEAD:" + p).decode().strip() for p in sorted(EXPECTED)}
    require(active == a[0], "integrated Git blobs differ from tested .84 artifacts")
    out.mkdir(parents=True, exist_ok=True)
    (out / "verified-handoff.json").write_text(json.dumps({
        "base": BASE, "tested": TESTED, "integrated_head": git("rev-parse", "HEAD").decode().strip(),
        "candidate_tree": a[5], "blobs": active, "green_ids": sorted(a[4]),
        "artifact_digests": ARTIFACTS,
    }, indent=2) + "\n", encoding="utf-8")
    print("HANDOFF_ARTIFACTS_EXACT", len(active), "SOURCE_BLOBS", len(a[4]), "GREEN_CASES")
