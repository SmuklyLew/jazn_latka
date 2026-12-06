"""Verify committed .85 against the accepted candidate and repeat its GREEN suite."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from validate_owner_death_candidate import PHYSICAL, REGRESSION, EXPANDED, success
from verify_owner_death_artifacts import curl, index_blobs, EXPECTED

ROOT = Path(__file__).resolve().parents[5]
BASE = "df79e3ff2c8491eae977fb9e2ef36e11f27b5e35"
TREE = "90d9ee64ac243561b81627f9ac86c8380e5dc766"
RUN = 47592169825
RECEIPT_ID = 15963117883
RECEIPT_DIGEST = "11a769184192f2c71d4eba45724a9ff675d7638e812380bc81ac49c447a24db0"
BLOBS = {
    "deploy/chatgpt_mcp/deployment.contract.json": "0af8004bdbb8b590a7ef51b35f94302e7079a648",
    "latka_jazn/core/turn_timeout.py": "c39ebbdd2ae0f9bf7c0410d28ccb781a0649cba6",
    "latka_jazn/core/worker_owner_guard.py": "a7742b940f2825d0cb1b59290208c99b6f7352e5",
    "latka_jazn/resources/startup_contract.json": "2befc7774c3dc59e96dd1a7308683f828842bd6b",
    "latka_jazn/version.py": "0fc04e61ef7a993bfdcdd09a85ba3b4150f3b188",
    "tests/test_worker_native_owner_guard.py": "5246aa7042937c01073600a09ce140cac2fb0284",
    "tools/jazn_tests_studio/test_contracts.json": "5c804a9c476371e322b92607d3f79242a3273396",
}
INFRASTRUCTURE = {
    ".github/workflows/wip-cp10-audit-validation.yml",
    "docs/project/releases/v127.30.20/chatgpt-audit/README.md",
    "docs/project/releases/v127.30.20/chatgpt-audit/verify_integrated_owner_death.py",
}
ARTIFACTS = {
    "cp10-owner-death-85-ubuntu-24.04": (15963132457, "58648552da7fadb021f7e85c1e4d89f5715f8032f642a54e73ea7e7db644803a", 21350),
    "cp10-owner-death-85-windows-latest": (15963550604, "78f436dc6c5217908add2a30f0e2902b6481d9e025dad89e921fc119aaa0cc8f", 21585),
    "cp10-owner-death-85-pyright": (15963685143, "427fac702b0b23e6a388561a36646fdfc96792c7512e9f1f20efed9861119fe1", 8786),
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def verify(out):
    require(set(BLOBS) == EXPECTED, "candidate source scope")
    require(git("rev-parse", "HEAD") == os.environ["GITHUB_SHA"], "checkout identity")
    require(set(git("diff", "--name-only", "--no-renames", TREE, "HEAD").splitlines()) == INFRASTRUCTURE,
            "integrated scope differs from candidate beyond exact infrastructure")
    require({p: git("rev-parse", "HEAD:" + p) for p in BLOBS} == BLOBS, "active source hashes")
    require(git("rev-parse", "HEAD:tests/test_worker_physical_parent_exit.py") ==
            "2f68ffbde98f2821a2eb52eec7249e641a3bd19e", "old physical test changed")
    api = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"]
    run = json.loads(curl(f"{api}/actions/runs/{RUN}"))
    require(run["head_sha"] == BASE and run["conclusion"] == "success", "accepted run identity")
    artifact = json.loads(curl(f"{api}/actions/artifacts/{RECEIPT_ID}"))
    require(artifact["id"] == RECEIPT_ID and artifact["workflow_run"]["id"] == RUN
            and artifact["workflow_run"]["head_sha"] == BASE and not artifact["expired"],
            "receipt lineage")
    require(artifact["digest"] == "sha256:" + RECEIPT_DIGEST, "receipt API digest")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "receipt.zip"
        curl(f"{api}/actions/artifacts/{RECEIPT_ID}/zip", path)
        raw = path.read_bytes()
        require(len(raw) == 12352 == artifact["size_in_bytes"], "receipt size")
        require(hashlib.sha256(raw).hexdigest() == RECEIPT_DIGEST, "receipt SHA256")
        with zipfile.ZipFile(path) as z:
            require(len(z.namelist()) == 2 and set(z.namelist()) ==
                    {"candidate.patch", "verified-owner-death.json"}, "receipt members")
            require(sum(x.file_size for x in z.infolist()) < 2_000_000, "receipt expansion")
            require(z.testzip() is None, "receipt CRC")
            receipt = json.loads(z.read("verified-owner-death.json"))
            patch = z.read("candidate.patch")
    require(receipt["run_id"] == RUN and receipt["checkout"] == BASE
            and receipt["candidate_tree"] == TREE and receipt["blobs"] == BLOBS, "receipt content")
    blobs, tree = index_blobs(BASE, [patch], EXPECTED)
    require(blobs == BLOBS and tree == TREE, "independent receipt patch reconstruction")
    require(set(receipt["artifacts"]) == set(ARTIFACTS), "accepted artifact set")
    for name, (identifier, digest, size) in ARTIFACTS.items():
        row = receipt["artifacts"][name]
        require((row["id"], row["sha256"], row["size"]) == (identifier, digest, size)
                and row["blobs"] == BLOBS and row["tree"] == TREE, "artifact receipt mismatch " + name)
    require(receipt["artifacts"]["cp10-owner-death-85-ubuntu-24.04"]["evidence"] ==
            receipt["artifacts"]["cp10-owner-death-85-windows-latest"]["evidence"], "test lineage")
    (out / "verified-owner-death.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print("INTEGRATED_85_EXACT", len(BLOBS), "SOURCE_BLOBS", TREE, flush=True)
    return receipt


def main():
    out = ROOT / "ci-cp10-integrated-85"
    out.mkdir(exist_ok=True)
    receipt = verify(out)
    expected = receipt["artifacts"]["cp10-owner-death-85-ubuntu-24.04"]["evidence"]
    for stage, paths, count in (("physical", PHYSICAL, 5), ("regression", REGRESSION, 96), ("expanded", EXPANDED, 71)):
        report = out / (stage + ".xml")
        subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-ra", "--tb=short",
                        *paths, "--junitxml=" + str(report)], cwd=ROOT, check=True)
        require(sorted(map(list, success(report, count))) == expected[stage], "integrated JUnit lineage " + stage)
    require(not git("diff", "--name-only", "HEAD", "--", "latka_jazn", "tests", "tools/jazn_tests_studio", "deploy"),
            "runtime source changed during validation")
    print("INTEGRATED_85_GREEN", 172, flush=True)


if __name__ == "__main__":
    main()
