"""Independent byte-level verification of .85 evidence before any integration."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
import zipfile

from validate_owner_death_candidate import (
    BLOBS, PATCHES, verify_red, success,
)

ROOT = Path(__file__).resolve().parents[5]
AUDIT = Path(__file__).resolve().parent
NAMES = {
    "cp10-owner-death-85-ubuntu-24.04": "linux",
    "cp10-owner-death-85-windows-latest": "win32",
    "cp10-owner-death-85-pyright": "linux",
}
DIRECT = {
    "latka_jazn/core/worker_owner_guard.py",
    "latka_jazn/core/turn_timeout.py",
    "latka_jazn/version.py",
    "tests/test_worker_native_owner_guard.py",
}
EXPECTED = DIRECT | {
    "latka_jazn/resources/startup_contract.json",
    "deploy/chatgpt_mcp/deployment.contract.json",
    "tools/jazn_tests_studio/test_contracts.json",
}
TEST_NAMES = {
    "input.json", "candidate.patch",
    *{f"{stage}-{phase}.json" for stage in ("physical", "regression", "expanded")
      for phase in ("before", "after")},
    *{f"{stage}.{ext}" for stage in ("owner-red", "owner-green", "regression-green", "expanded-green")
      for ext in ("xml", "log")},
}
TYPE_NAMES = {"input.json", "candidate.patch", "pyright.json"}


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def git(*args, env=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, env=env)


def curl(url, dest=None):
    # curl does not forward Authorization to a different redirect host.
    cmd = ["curl", "--fail", "--silent", "--show-error", "--location",
           "--max-time", "120", "-H", "Authorization: Bearer " + os.environ["GH_TOKEN"],
           "-H", "Accept: application/vnd.github+json", url]
    if dest is not None:
        cmd += ["-o", str(dest)]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        # Never include the Authorization argument in exception diagnostics.
        raise RuntimeError(f"GitHub artifact request failed (curl exit {proc.returncode})")
    return proc.stdout


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def index_blobs(base, patches, expected):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        git("read-tree", base, env=env)
        for i, patch in enumerate(patches):
            path = Path(tmp) / f"{i}.patch"
            path.write_bytes(patch)
            git("apply", "--cached", "--check", str(path), env=env)
            git("apply", "--cached", str(path), env=env)
        paths = set(git("diff", "--cached", "--name-only", "--no-renames", base, env=env).decode().splitlines())
        require(paths == expected, f"candidate scope: {sorted(paths)}")
        blobs = {name: git("rev-parse", ":" + name, env=env).decode().strip() for name in sorted(paths)}
        for path, digest in BLOBS.items():
            if path not in paths:
                require(git("rev-parse", ":" + path, env=env).decode().strip() == digest,
                        "original test/source changed: " + path)
        tree = git("write-tree", env=env).decode().strip()
        return blobs, tree


def collected_ids(nodes):
    ids = set()
    for node in nodes:
        path, *parts = node.split("::")
        require(path.startswith("tests/") and path.endswith(".py") and bool(parts), "bad test node")
        module = path[:-3].replace("/", ".")
        ids.add((".".join([module, *parts[:-1]]), parts[-1]))
    require(len(ids) == len(nodes), "duplicate test nodes")
    return ids


def junit_ids(report):
    result = set()
    for cls, name in report:
        # pytest commonly omits the tests directory from classname.
        result.add((cls if cls.startswith("tests.") else "tests." + cls, name))
    require(len(result) == len(report), "duplicate normalized identities")
    return result


def verify_one(api, artifact, name, head, run_id, direct_blobs, tmp):
    artifact_id = int(artifact["id"])
    archive = tmp / f"{artifact_id}.zip"
    require(artifact["expired"] is False, "artifact expired")
    require(artifact["workflow_run"]["id"] == run_id, "artifact run lineage")
    require(artifact["workflow_run"]["head_sha"] == head, "artifact commit lineage")
    curl(f"{api}/actions/artifacts/{artifact_id}/zip", archive)
    raw = archive.read_bytes()
    digest = sha(raw)
    require(0 < len(raw) == artifact["size_in_bytes"] <= 2_000_000, "artifact size")
    require(artifact["digest"] == "sha256:" + digest, "artifact SHA256")
    is_type = name.endswith("-pyright")
    target = tmp / name
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        names = [entry.filename for entry in infos]
        require(len(names) == len(set(names)) and set(names) == (TYPE_NAMES if is_type else TEST_NAMES),
                f"artifact member scope: {names}")
        require(sum(entry.file_size for entry in infos) <= 10_000_000, "artifact expansion limit")
        for entry in infos:
            require(not entry.is_dir() and not (entry.flag_bits & 1), "unexpected ZIP entry")
            require(stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG), "nonregular ZIP entry")
        require(z.testzip() is None, "artifact CRC")
        for member in names:
            (target / member).write_bytes(z.read(member))
    data = json.loads((target / "input.json").read_bytes())
    require(data["checkout"] == head and data["platform"] == NAMES[name], "input checkout/platform")
    require(data["python"].startswith("3.12." if is_type else "3.14.4 "), "Python version")
    require(data["source_blobs"] == BLOBS, "input base blobs")
    require(data["patch_sha256"] == {p: sha((AUDIT / p).read_bytes()) for p in PATCHES}, "input patches")
    patch = (target / "candidate.patch").read_bytes()
    blobs, tree = index_blobs(head, [patch], EXPECTED)
    require({p: blobs[p] for p in DIRECT} == direct_blobs, "candidate differs from authored patches")
    evidence = {}
    if is_type:
        report = json.loads((target / "pyright.json").read_bytes())
        require(report["version"] == "1.1.411", "Pyright version")
        summary = report["summary"]
        require(summary["filesAnalyzed"] >= 1820 and
                all(summary[k] == 0 for k in ("errorCount", "warningCount", "informationCount")) and
                report["generalDiagnostics"] == [], "Pyright diagnostics")
        evidence = {"pyright": summary}
    else:
        red = verify_red(target / "owner-red.xml")
        for stage, name_xml, count in (
            ("physical", "owner-green", 5),
            ("regression", "regression-green", 96),
            ("expanded", "expanded-green", 71),
        ):
            before = json.loads((target / f"{stage}-before.json").read_bytes())
            after = json.loads((target / f"{stage}-after.json").read_bytes())
            require(before == after and len(before) == count, "collected lineage: " + stage)
            result = success(target / f"{name_xml}.xml", count)
            require(junit_ids(result) == collected_ids(before), "JUnit/collection mismatch: " + stage)
            if stage == "physical":
                require(set(result) == red, "RED/GREEN lineage")
            evidence[stage] = sorted(map(list, result))
    print("VERIFIED_ARTIFACT", artifact_id, name, digest, len(raw), tree, flush=True)
    return {
        "id": artifact_id, "name": name, "sha256": digest, "size": len(raw),
        "tree": tree, "blobs": blobs, "evidence": evidence,
    }, patch


def main():
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True, parents=True)
    api = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"]
    run_id = int(os.environ["GITHUB_RUN_ID"])
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == os.environ["GITHUB_SHA"], "verifier checkout mismatch")
    run = json.loads(curl(f"{api}/actions/runs/{run_id}"))
    require(run["head_sha"] == head and run["id"] == run_id and
            run["head_branch"] == "wip/v12730-10-81-cp10-lifecycle-audit", "run lineage")
    jobs = json.loads(curl(f"{api}/actions/runs/{run_id}/jobs?per_page=100"))["jobs"]
    required = {".85 physical RED-GREEN / ubuntu-24.04", ".85 physical RED-GREEN / windows-latest",
                ".85 candidate full Pyright 1.1.411"}
    completed = {j["name"] for j in jobs if j["status"] == "completed" and j["conclusion"] == "success"}
    require(required <= completed, "upstream jobs not successful")
    artifacts = json.loads(curl(f"{api}/actions/runs/{run_id}/artifacts?per_page=100"))["artifacts"]
    require(len(artifacts) == 3 and {a["name"] for a in artifacts} == set(NAMES), "artifact set")
    direct_blobs, _ = index_blobs(head, [(AUDIT / p).read_bytes() for p in PATCHES], DIRECT)
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for artifact in artifacts:
            name = artifact["name"]
            results[name], patch = verify_one(api, artifact, name, head, run_id, direct_blobs, Path(tmp))
            if name.endswith("-ubuntu-24.04"):
                candidate_patch = patch
    linux = results["cp10-owner-death-85-ubuntu-24.04"]
    windows = results["cp10-owner-death-85-windows-latest"]
    require(linux["evidence"] == windows["evidence"], "platform JUnit identity mismatch")
    require(all(row["blobs"] == linux["blobs"] and row["tree"] == linux["tree"]
                for row in results.values()), "candidate source divergence")
    receipt = {"run_id": run_id, "checkout": head, "candidate_tree": linux["tree"],
               "blobs": linux["blobs"], "artifacts": results}
    (out / "verified-owner-death.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    (out / "candidate.patch").write_bytes(candidate_patch)
    print("OWNER_DEATH_ARTIFACTS_EXACT", len(EXPECTED), "SOURCE_BLOBS", "172 GREEN per OS")
    print("VERIFIED_BLOBS", json.dumps(linux["blobs"], sort_keys=True))
    print("BEGIN_VERIFIED_CANDIDATE_PATCH", flush=True)
    print(candidate_patch.decode("utf-8"), end="", flush=True)
    print("END_VERIFIED_CANDIDATE_PATCH", flush=True)


if __name__ == "__main__":
    main()
