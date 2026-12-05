"""Compare phase-2 CI artifacts with each other and the integrated WIP Git objects."""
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

BASE = "38426ff6a219c3c3b1c2362abdbbd2857c21e8ea"
TESTED = "fbd2699f5521ea1e9a590fcba4b52309e7b08c0c"
ARCHIVE = "tests/archive/v12730-10-81-before-audit-marker/"
ORIGINAL = "e3f3468be2133734f8f23dc912e9ea2cf55e7e19"
EXPECTED = {
    "deploy/chatgpt_mcp/deployment.contract.json",
    "latka_jazn/core/runtime_daemon.py",
    "latka_jazn/resources/startup_contract.json",
    "latka_jazn/version.py",
    ARCHIVE + "provenance.json",
    ARCHIVE + "test_runtime_startup_shutdown_ownership.py",
    "tests/test_runtime_startup_shutdown_ownership.py",
    "tests/test_shutdown_durable_revocation_evidence.py",
    "tools/jazn_tests_studio/test_contracts.json",
}
ARTIFACTS = {
    "15953017496": ("0bd7777f798082385ede26737d94f6996575b43e7df95ac6e247acadbae70f96", 31217),
    "15952908391": ("6349a32e5ccd4125b8276bd6ab0ca3f7e2e142b92bfe9f0de9bd6d4781b67472", 31330),
}
PHASE1 = {
    "15952782618.zip": ("7c8c75826dff8d52d46c7bb904e94d40fb8a80d5a36ac802bc0b0a5b5b1ad7dd", 9001),
    "15953036752.zip": ("eaf1f0282b9de0a27e6b46ba187ce54eaf3df4700569f1b4a3273178207152c6", 9068),
}
MEMBERS = {
    "checkout-sha.txt", "collected.txt", "red.xml", "green.xml",
    "candidate.patch", "status.txt", "verified-phase1-blobs.json",
    "revocation-collected.txt", "revocation-red.xml", "revocation-green.xml",
} | set(PHASE1)
RED1 = {"test_final_marker_write_failure_cannot_report_success"}
RED2 = {
    "test_shutdown_requires_durable_execution_settlement[persist-failed]",
    "test_shutdown_requires_durable_execution_settlement[revocation-failed]",
    "test_shutdown_requires_durable_execution_settlement[latched-recovery]",
    "test_shutdown_preserves_recovery_latch_without_running_jobs",
}


def git(*args, env=None):
    return subprocess.check_output(["git", *args], env=env)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_bytes(raw, digest, size):
    require(len(raw) == size, "artifact size")
    require(hashlib.sha256(raw).hexdigest() == digest, "artifact SHA256")


def cases(raw, count, failures=frozenset()):
    items = list(ET.fromstring(raw).iter("testcase"))
    ids = collections.Counter((t.get("classname"), t.get("name")) for t in items)
    require(len(items) == count and len(ids) == count, "test identity count")
    require(not any(t.find("error") is not None or t.find("skipped") is not None for t in items), "error/skip")
    failed = {t.get("name"): t.find("failure") for t in items if t.find("failure") is not None}
    require(set(failed) == set(failures), "unexpected test failures")
    if failures == RED1:
        require("assert 0 != 0" in (failed[next(iter(RED1))].text or ""), "marker RED")
    if failures == RED2:
        require(all("shutdown_degraded" in (f.text or "") for f in failed.values()), "revocation RED")
    return set(ids)


def verify_one(path, digest, size):
    verify_bytes(path.read_bytes(), digest, size)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(MEMBERS) and set(names) == MEMBERS, f"artifact scope: {names}")
        require(sum(x.file_size for x in z.infolist()) < 2_000_000, "artifact expansion limit")
        require(z.testzip() is None, "artifact CRC")
        require(z.read("checkout-sha.txt").decode().strip() == TESTED, "artifact checkout SHA")
        for name, pair in PHASE1.items():
            verify_bytes(z.read(name), *pair)
        red1 = cases(z.read("red.xml"), 3, RED1)
        green1 = cases(z.read("green.xml"), 32)
        red2 = cases(z.read("revocation-red.xml"), 5, RED2)
        green2 = cases(z.read("revocation-green.xml"), 37)
        require(red1 <= green1 and green1.isdisjoint(red2) and green1 | red2 == green2, "test lineage")
        patch = z.read("candidate.patch")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        git("read-tree", BASE, env=env)
        p = Path(tmp) / "candidate.patch"
        p.write_bytes(patch)
        git("apply", "--cached", "--check", str(p), env=env)
        git("apply", "--cached", str(p), env=env)
        paths = set(git("diff", "--cached", "--name-only", BASE, env=env).decode().splitlines())
        require(paths == EXPECTED, f"candidate scope: {sorted(paths)}")
        blobs = {name: git("rev-parse", ":" + name, env=env).decode().strip() for name in sorted(paths)}
        original = ARCHIVE + "test_runtime_startup_shutdown_ownership.py"
        require(blobs[original] == ORIGINAL, "archive original blob")
        prov = json.loads(git("show", ":" + ARCHIVE + "provenance.json", env=env))
        require(prov["commit"] == BASE, "archive provenance")
        require(prov["files"][0]["sha256"] == hashlib.sha256(git("show", ":" + original, env=env)).hexdigest(), "archive hash")
        tree = git("write-tree", env=env).decode().strip()
    print("VERIFIED_PHASE2_ARTIFACT", path.name, digest, tree)
    return blobs, red1, green1, red2, green2, tree


if __name__ == "__main__":
    artifact_dir = Path(sys.argv[1])
    out = Path(sys.argv[2])
    actual_scope = set(git("diff", "--name-only", BASE, "HEAD", "--", ".",
        ":(exclude)docs/project/releases/v127.30.20/chatgpt-audit/**", ":(exclude).github/workflows/wip-cp10-audit-validation.yml").decode().splitlines())
    require(actual_scope == EXPECTED, f"active source scope: {sorted(actual_scope)}")
    a, b = [verify_one(artifact_dir / (i + ".zip"), *v) for i, v in ARTIFACTS.items()]
    require(a == b, "Windows/Linux phase-2 source or test lineage mismatch")
    active = {p: git("rev-parse", "HEAD:" + p).decode().strip() for p in sorted(EXPECTED)}
    require(active == a[0], "integrated Git blobs differ from tested phase-2 artifacts")
    out.mkdir(parents=True, exist_ok=True)
    (out / "verified-phase2.json").write_text(json.dumps({
        "base": BASE, "tested": TESTED, "integrated_head": git("rev-parse", "HEAD").decode().strip(),
        "candidate_tree": a[5], "blobs": active, "green_ids": sorted(a[4]),
        "artifact_digests": ARTIFACTS,
    }, indent=2) + "\n", encoding="utf-8")
    print("PHASE2_ARTIFACTS_EXACT", len(active), "SOURCE_BLOBS", len(a[4]), "GREEN_CASES")
