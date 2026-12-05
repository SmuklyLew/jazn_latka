"""Verify the exact phase-1 CI ZIPs and compare the resulting Git index objects.

Run only in an isolated CI checkout. No credentials, network or writes to refs.
"""
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree as ET
import zipfile

BASE = "38426ff6a219c3c3b1c2362abdbbd2857c21e8ea"
TESTED = "b1e72e799c1d73641035e89149c84869d4036b38"
ORIGINAL = "e3f3468be2133734f8f23dc912e9ea2cf55e7e19"
ARCHIVE = "tests/archive/v12730-10-81-before-audit-marker/"
EXPECTED = {
    "latka_jazn/core/runtime_daemon.py",
    "latka_jazn/version.py",
    "latka_jazn/resources/startup_contract.json",
    "deploy/chatgpt_mcp/deployment.contract.json",
    "tests/test_runtime_startup_shutdown_ownership.py",
    ARCHIVE + "test_runtime_startup_shutdown_ownership.py",
    ARCHIVE + "provenance.json",
    "tools/jazn_tests_studio/test_contracts.json",
}
ARTIFACTS = {
    "15952782618": ("7c8c75826dff8d52d46c7bb904e94d40fb8a80d5a36ac802bc0b0a5b5b1ad7dd", 9001),
    "15953036752": ("eaf1f0282b9de0a27e6b46ba187ce54eaf3df4700569f1b4a3273178207152c6", 9068),
}
MEMBERS = {"checkout-sha.txt", "collected.txt", "red.xml", "green.xml", "candidate.patch", "status.txt"}
RED_NAME = "test_final_marker_write_failure_cannot_report_success"


def git(*args, env=None):
    return subprocess.check_output(["git", *args], env=env)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def cases(data, *, red):
    items = list(ET.fromstring(data).iter("testcase"))
    ids = collections.Counter((t.get("classname"), t.get("name")) for t in items)
    require(len(items) == (3 if red else 32) and len(ids) == len(items), "test identity count")
    require(not any(t.find("error") is not None or t.find("skipped") is not None for t in items), "error/skip")
    failures = [t for t in items if t.find("failure") is not None]
    if red:
        require(len(failures) == 1 and failures[0].get("name") == RED_NAME, "unexpected RED")
        require("assert 0 != 0" in (failures[0].find("failure").text or ""), "wrong RED assertion")
    else:
        require(not failures, "unexpected GREEN failure")
    return ids


def verify_one(artifact_id, expected_digest, expected_size):
    p = Path("ci-cp10-audit") / (artifact_id + ".zip")
    raw = p.read_bytes()
    require(len(raw) == expected_size, "artifact size")
    require(hashlib.sha256(raw).hexdigest() == expected_digest, "artifact SHA256")
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        require(len(names) == len(MEMBERS) and set(names) == MEMBERS, "artifact scope")
        require(sum(x.file_size for x in z.infolist()) < 2_000_000, "artifact expansion limit")
        require(z.testzip() is None, "artifact CRC")
        require(z.read("checkout-sha.txt").decode().strip() == TESTED, "artifact checkout SHA")
        red = cases(z.read("red.xml"), red=True)
        green = cases(z.read("green.xml"), red=False)
        patch = z.read("candidate.patch")
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        env = dict(os.environ, GIT_INDEX_FILE=index)
        git("read-tree", BASE, env=env)
        patch_path = Path(tmp) / "candidate.patch"
        patch_path.write_bytes(patch)
        git("apply", "--cached", "--check", str(patch_path), env=env)
        git("apply", "--cached", str(patch_path), env=env)
        paths = set(git("diff", "--cached", "--name-only", BASE, env=env).decode().splitlines())
        require(paths == EXPECTED, f"candidate scope: {sorted(paths)}")
        blobs = {name: git("rev-parse", ":" + name, env=env).decode().strip() for name in sorted(paths)}
        require(blobs[ARCHIVE + "test_runtime_startup_shutdown_ownership.py"] == ORIGINAL, "archive blob")
        provenance = json.loads(git("show", ":" + ARCHIVE + "provenance.json", env=env))
        require(provenance["commit"] == BASE, "archive provenance")
        require(provenance["files"][0]["sha256"] == hashlib.sha256(git("show", ":" + ARCHIVE + "test_runtime_startup_shutdown_ownership.py", env=env)).hexdigest(), "archive SHA256")
        tree = git("write-tree", env=env).decode().strip()
    print("VERIFIED_ARTIFACT", artifact_id, expected_digest, tree)
    return blobs, red, green


if __name__ == "__main__":
    results = [verify_one(i, *v) for i, v in ARTIFACTS.items()]
    require(results[0] == results[1], "Windows/Linux candidate blobs or test identities differ")
    Path("ci-cp10-audit/verified-phase1-blobs.json").write_text(json.dumps(results[0][0], indent=2) + "\n", encoding="utf-8")
    print("PHASE1_ARTIFACTS_EXACT", len(results[0][0]), "SOURCE_BLOBS", len(results[0][2]), "GREEN_CASES")
