"""Verify historical CP10 evidence without testing a later checkout as .85.

All runtime evidence is bound to the exact original run, commit and archive
digest. The verifier checkout is separately recorded. Original ZIPs are
retained, never extracted. This is a bounded .86 gate, not CP10 acceptance.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

from verify_integrated_owner_death import BLOBS, TREE, BASE, INFRASTRUCTURE, ARTIFACTS
from verify_owner_death_artifacts import curl, index_blobs, EXPECTED
from verify_86_handoff import PRIOR

ROOT = Path(__file__).resolve().parents[5]
AUDIT = Path(__file__).resolve().parent.relative_to(ROOT).as_posix()
SOURCE = "1827cea8a430d5908ab6cb7fc2f865fa7359913d"
SOURCE_TREE = "1305be15627e12a0a07247ea994e300fc69527a3"
INTEGRATED = "64878691d51bba49072748bade191454bc4032a8"
GREEN = 47860176949
RED = 47692414169
OSES = ("ubuntu-24.04", "windows-latest")
RUNS = json.loads(r'''[
  [
    47860176949,
    "1827cea8a430d5908ab6cb7fc2f865fa7359913d",
    "success",
    [
      [
        "cp10-86-candidate-ubuntu-24.04",
        16079180423,
        92113,
        "765d02cf7fd3435ca12f5df184256d01ccf8509e3cd10586b4e283dd601be770"
      ],
      [
        "cp10-86-candidate-windows-latest",
        16078283567,
        91161,
        "e875d31e1597e05e43a5f9312f8e83712813c7b738d75306c60a17e2eacdc482"
      ],
      [
        "cp10-86-prior-ubuntu-24.04",
        16076318771,
        7858,
        "8316772812d0d6f8ae163f89a8af1dbc6dea329fb93d720554cab51219da56ea"
      ],
      [
        "cp10-86-prior-windows-latest",
        16078601523,
        7991,
        "dbc57b0325fdd287a29a559965d1090137572f8d1a4a0dccbd91df6aa5b0953a"
      ],
      [
        "cp10-86-pyright-ubuntu-24.04",
        16078931280,
        319,
        "69842ae3fd76837ea7f877310c7533d8ffbd4cc6119ff4c2959a8c6104885544"
      ],
      [
        "cp10-86-pyright-windows-latest",
        16078970280,
        320,
        "ab86a4258bfeeaa91cfb9ae1780821b08f9594a162ea2cdfc0a6f1598edb8754"
      ]
    ]
  ],
  [
    47592169825,
    "df79e3ff2c8491eae977fb9e2ef36e11f27b5e35",
    "success",
    [
      [
        "cp10-owner-death-85-verified",
        15963117883,
        12352,
        "11a769184192f2c71d4eba45724a9ff675d7638e812380bc81ac49c447a24db0"
      ],
      [
        "cp10-owner-death-85-ubuntu-24.04",
        15963132457,
        21350,
        "58648552da7fadb021f7e85c1e4d89f5715f8032f642a54e73ea7e7db644803a"
      ],
      [
        "cp10-owner-death-85-windows-latest",
        15963550604,
        21585,
        "78f436dc6c5217908add2a30f0e2902b6481d9e025dad89e921fc119aaa0cc8f"
      ],
      [
        "cp10-owner-death-85-pyright",
        15963685143,
        8786,
        "427fac702b0b23e6a388561a36646fdfc96792c7512e9f1f20efed9861119fe1"
      ]
    ]
  ],
  [
    47593108800,
    "64878691d51bba49072748bade191454bc4032a8",
    "success",
    [
      [
        "cp10-integrated-85-ubuntu-24.04",
        15963293524,
        8651,
        "940eaba04f40f2d5c5030dd591d50362b15d495962260a67b2b183699f58553c"
      ],
      [
        "cp10-integrated-85-windows-latest",
        15963174020,
        8805,
        "f9abbdd75edb29574e227ef9a93942891e4e4bf9b31f5241ed0743fbf3d3fbb1"
      ],
      [
        "cp10-integrated-85-pyright",
        15963248604,
        319,
        "211e4fb749899d4293f8a5492b5ef8c54013bbe0642c3ab6dfc1c21bef28b0fc"
      ]
    ]
  ],
  [
    47594089734,
    "dbb9fdeba0a086105441dea25a96918ca7ad7b0b",
    "failure",
    [
      [
        "cp10-multiroot-85-windows-latest",
        15965250211,
        6688,
        "5ebcb53d4a3f4fa790c42ac76ef3b24cdd3b68d633ce50528ba5cb617d7cc6c4"
      ],
      [
        "cp10-multiroot-85-ubuntu-24.04",
        15964082961,
        6579,
        "ac777806437573cd943d9f13bedc0c4c34c454ea5768a7eaba3577a62aef5f8e"
      ]
    ]
  ],
  [
    47692414169,
    "f4530daa9df7b5f2798c3b9e00a82af2f215a609",
    "failure",
    [
      [
        "cp10-86-candidate-windows-latest",
        16006406724,
        92416,
        "f6380712fd084527637e2ce6bc909ea4f6e34cea2ef0c2059edb1c2abdd30db0"
      ],
      [
        "cp10-86-candidate-ubuntu-24.04",
        16005518643,
        90995,
        "348fe7e981d508250e605dc61f727d30fe746a54768490b28d71023b083e5490"
      ],
      [
        "cp10-86-prior-ubuntu-24.04",
        16005791490,
        5151,
        "9010d2dc499473e3c4bf96d32eb5a802a6f8cf1fd73fedbb18d0cc749bc15e0c"
      ],
      [
        "cp10-86-prior-windows-latest",
        16005582761,
        5250,
        "0f4d5413029636b199b439b6d7e735d5facbe7d26833eca330164f9a39982dba"
      ],
      [
        "cp10-86-pyright-ubuntu-24.04",
        16006030553,
        321,
        "fcea7a2ab3791dbcb082c026c883be565fcfcd8bfc76ca67fbd2855ee43da78a"
      ],
      [
        "cp10-86-pyright-windows-latest",
        16005377636,
        320,
        "2b78abc47b6269124a9ef6c96a3d2a5b633a01cd67dc52836d7f669f9a4ec736"
      ]
    ]
  ],
  [
    47860176215,
    "1827cea8a430d5908ab6cb7fc2f865fa7359913d",
    "failure",
    [
      [
        "cp10-85-dev-continuation-pyright",
        16079125422,
        321,
        "bc4d825df0f3d8df9d79d5a981d4c048b1614e2f80519c6dc0d1b2e61a12af8f"
      ],
      [
        "cp10-85-dev-continuation-ubuntu-24.04",
        16078126227,
        179,
        "3b0b328758c2dc8ba9a03f7b0b37def39f4db8933113aa6d97b134f7ce114669"
      ],
      [
        "cp10-85-dev-continuation-windows-latest",
        16076609662,
        182,
        "56f9cc38c57fcad7fb73c33e120e7be8aa189b7afe74141e8b1973ee85af6064"
      ]
    ]
  ]
]''')


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(archive, name):
    return json.loads(archive.read(name))


def identities(archive, name, count, failure=None):
    rows = list(ET.fromstring(archive.read(name)).iter("testcase"))
    keys = sorted((row.attrib["classname"], row.attrib["name"]) for row in rows)
    require(len(rows) == len(set(keys)) == count, "JUnit case count/uniqueness: " + name)
    failed = [row for row in rows if row.find("failure") is not None]
    require(all(row.find("error") is None and row.find("skipped") is None for row in rows),
            "JUnit error/skip: " + name)
    if failure is None:
        require(not failed, "unexpected failed JUnit: " + name)
    else:
        # The JUnit assertion and the captured diagnostic log are different
        # evidence surfaces. Require the exact failed case here and the
        # terminal_marker_missing diagnostic in its authenticated job log.
        require(len(failed) == 1 and failed[0].attrib["name"] == failure,
                "historical restart RED case: " + repr([row.attrib["name"] for row in failed]))
    return keys


def collection(archive, stage, count):
    lines = archive.read(stage + "-collection.txt").decode("utf-8").splitlines()
    nodes = sorted(line.strip() for line in lines if "::" in line)
    require(len(nodes) == len(set(nodes)) == count, "collection: " + stage)
    return nodes


def pyright(archive, count):
    report = read_json(archive, "pyright-active-tree.json")
    summary = report["summary"]
    require(report["version"] == "1.1.411" and summary["filesAnalyzed"] == count and
            not report["generalDiagnostics"] and
            all(summary[key] == 0 for key in ("errorCount", "warningCount", "informationCount")),
            "Pyright diagnostics/version")
    return summary


def preserve(api, out):
    observed = {}
    for run_id, head, conclusion, rows in RUNS:
        run = json.loads(curl(f"{api}/actions/runs/{run_id}"))
        require(run["id"] == run_id and run["head_sha"] == head and
                run["status"] == "completed" and run["conclusion"] == conclusion, "run identity")
        jobs = json.loads(curl(f"{api}/actions/runs/{run_id}/jobs?per_page=100"))["jobs"]
        if run_id == GREEN:
            require(len(jobs) == 6 and all(j["status"] == "completed" and j["conclusion"] == "success"
                    for j in jobs), "six .86 GREEN jobs")
            require({j["name"] for j in jobs} == {
                *{f".86 {suite} / {os_name}" for suite in ("prior", "candidate") for os_name in OSES},
                *{f"Pyright 1.1.411 / {os_name}" for os_name in OSES}}, "job identities")
        listed = json.loads(curl(f"{api}/actions/runs/{run_id}/artifacts?per_page=100"))
        by_name = {a["name"]: a for a in listed["artifacts"]}
        require(len(by_name) == listed["total_count"] == len(rows) and
                set(by_name) == {row[0] for row in rows}, "artifact inventory: " + str(run_id))
        target = out / str(run_id)
        target.mkdir()
        results = {}
        for name, identifier, size, digest in rows:
            meta = by_name[name]
            require(meta["id"] == identifier and meta["size_in_bytes"] == size and
                    meta["digest"] == "sha256:" + digest and meta["expired"] is False and
                    meta["workflow_run"]["id"] == run_id and
                    meta["workflow_run"]["head_sha"] == head, "artifact lineage: " + name)
            path = target / (name + ".zip")
            curl(f"{api}/actions/artifacts/{identifier}/zip", path)
            raw = path.read_bytes()
            require(len(raw) == size and sha(raw) == digest, "artifact bytes: " + name)
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                names = [entry.filename for entry in entries]
                require(0 < len(entries) <= 250 and len(set(n.casefold() for n in names)) == len(names)
                        and sum(e.file_size for e in entries) <= 20_000_000, "ZIP bounds: " + name)
                for entry in entries:
                    posix = PurePosixPath(entry.filename)
                    win = PureWindowsPath(entry.filename)
                    require(not posix.is_absolute() and not win.anchor and "\\" not in entry.filename
                            and ".." not in posix.parts and not (entry.flag_bits & 1)
                            and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR),
                            "unsafe ZIP member")
                require(archive.testzip() is None, "ZIP CRC: " + name)
                results[name] = {"id": identifier, "size": size, "sha256": digest, "members": sorted(names)}
            print("ARCHIVE_VERIFIED", run_id, name, identifier, digest, flush=True)
        observed[str(run_id)] = {"head": head, "conclusion": conclusion,
                                 "jobs": [{"id": j["id"], "name": j["name"], "conclusion": j["conclusion"]}
                                          for j in jobs], "artifacts": results}
    return observed


def verify_restart_red_logs(api, out):
    jobs = {"windows-latest": 146217673185, "ubuntu-24.04": 146217673483}
    previous = next(row[1] for row in RUNS if row[0] == RED)
    result = {}
    for os_name, identifier in jobs.items():
        job = json.loads(curl(f"{api}/actions/jobs/{identifier}"))
        require(job["id"] == identifier and job["run_id"] == RED and job["head_sha"] == previous
                and job["name"] == f".86 prior / {os_name}" and job["status"] == "completed"
                and job["conclusion"] == "failure", "RED job identity")
        path = out / str(RED) / f"prior-{os_name}-job.log"
        curl(f"{api}/actions/jobs/{identifier}/logs", path)
        raw = path.read_bytes()
        log = raw.decode("utf-8")
        require(0 < len(raw) < 10_000_000 and "terminal_marker_missing" in log
                and "FAILED tests/test_restart_terminal_evidence.py::test_restart_requires_successful_stop_of_active_instance[confirmed]" in log
                and "1 failed, 95 passed" in log, "historical restart RED diagnostic log")
        result[os_name] = {"job_id": identifier, "sha256": sha(raw), "size": len(raw)}
    return result


def historical(out):
    require(set(git("diff", "--name-only", "--no-renames", TREE, INTEGRATED).decode().splitlines()) ==
            INFRASTRUCTURE, ".85 historical integration scope")
    require({p: git("rev-parse", INTEGRATED + ":" + p).decode().strip() for p in BLOBS} == BLOBS,
            ".85 historical seven source blobs")
    require(git("rev-parse", INTEGRATED + ":tests/test_worker_physical_parent_exit.py").decode().strip() ==
            "2f68ffbde98f2821a2eb52eec7249e641a3bd19e", ".85 original physical test")
    with zipfile.ZipFile(out / "47592169825" / "cp10-owner-death-85-verified.zip") as archive:
        require(set(archive.namelist()) == {"candidate.patch", "verified-owner-death.json"},
                ".85 receipt member scope")
        receipt = read_json(archive, "verified-owner-death.json")
        require(receipt["run_id"] == 47592169825 and receipt["checkout"] == BASE and
                receipt["candidate_tree"] == TREE and receipt["blobs"] == BLOBS, ".85 receipt identity")
        require(index_blobs(BASE, [archive.read("candidate.patch")], EXPECTED) == (BLOBS, TREE),
                ".85 independent Git patch reconstruction")
        require(set(receipt["artifacts"]) == set(ARTIFACTS), ".85 receipt artifact scope")
        for name, (identifier, digest, size) in ARTIFACTS.items():
            row = receipt["artifacts"][name]
            require((row["id"], row["sha256"], row["size"]) == (identifier, digest, size) and
                    row["tree"] == TREE and row["blobs"] == BLOBS, ".85 receipt artifact binding")
    results = {}
    for os_name in OSES:
        path = out / "47593108800" / f"cp10-integrated-85-{os_name}.zip"
        with zipfile.ZipFile(path) as archive:
            results[os_name] = {stage: identities(archive, stage + ".xml", count)
                                for stage, _, count, _ in PRIOR}
        expected = receipt["artifacts"]["cp10-owner-death-85-" + os_name]["evidence"]
        require({stage: [list(x) for x in ids] for stage, ids in results[os_name].items()} == expected,
                ".85 integrated identity/receipt mismatch")
    with zipfile.ZipFile(out / "47593108800" / "cp10-integrated-85-pyright.zip") as archive:
        pyright(archive, 1820)
    require(results[OSES[0]] == results[OSES[1]], ".85 platform identity mismatch")
    return results[OSES[0]]


def current(out, prior):
    results = {}
    candidate_path = AUDIT + "/test_physical_multiroot_candidate.py"
    previous = next(row[1] for row in RUNS if row[0] == RED)
    for os_name in OSES:
        row = {}
        with zipfile.ZipFile(out / str(GREEN) / f"cp10-86-prior-{os_name}.zip") as archive:
            require(archive.read("source.txt").decode().strip() == SOURCE, "prior source")
            row["prior"] = {}
            row["collection"] = {}
            for stage, _, count, pinned in PRIOR:
                cases = identities(archive, stage + ".xml", count)
                require(cases == prior[stage] and sha(json.dumps(cases, ensure_ascii=False,
                        separators=(",", ":")).encode()) == pinned, "frozen prior identities: " + stage)
                row["prior"][stage] = cases
                row["collection"][stage] = collection(archive, stage, count)
        with zipfile.ZipFile(out / str(GREEN) / f"cp10-86-candidate-{os_name}.zip") as archive:
            require(archive.read("source.txt").decode().strip() == SOURCE, "candidate source")
            cases = identities(archive, "physical-handoff.xml", 26)
            row["candidate"] = cases
            row["collection"]["physical-handoff"] = collection(archive, "physical-handoff", 26)
            witness_names = sorted(n for n in archive.namelist() if n.endswith(".json"))
            require(len(witness_names) == 6, "six physical witnesses")
            require(set(witness_names) == {name + ".json" for _, name in cases
                    if name.startswith("test_physical_")}, "witness/JUnit identity")
            harness = git("show", SOURCE + ":" + candidate_path)
            digests = {sha(harness), sha(harness.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))}
            row["witnesses"] = {}
            for name in witness_names:
                data = read_json(archive, name)
                require(data["source_commit"] == SOURCE and data["harness_sha256"] in digests and
                        re.fullmatch(r"[a-f0-9]{40}", data["metadata_commit"]), "witness source: " + name)
                roots = data["verified_roots"]
                require(len(roots) == 2 and roots[0]["root"] != roots[1]["root"] and
                        all(root["head"] == data["metadata_commit"] and root["provenance_status"] in
                            {"clean_checkout_verified", "development_dirty_verified", "verified_export_without_git_history"}
                            and re.fullmatch(r"[a-f0-9]{64}", root["manifest_sha256"])
                            and re.fullmatch(r"[a-f0-9]{64}", root["provenance_sha256"]) for root in roots),
                        "witness verified roots: " + name)
                initial = data["events"][0]["initial_status"]
                require(data["initial_fingerprint"]["available"] is True and initial["heartbeat_fresh"] is True
                        and initial["process_identity_confirmed"] is True and
                        initial["endpoint_instance_matches"] is True, "witness initial owner: " + name)
                if name.startswith("test_physical_loss_after_publication"):
                    boundary = [event for event in data["events"] if "boundary" in event]
                    require(len(boundary) == 1 and boundary[0]["operator_exit"] != 0 and
                            boundary[0]["competing"]["state"] == "lifecycle_busy", "physical boundary: " + name)
                if name.startswith("test_physical_operator_exit_before_target_publication"):
                    evidence = [event for event in data["events"] if "physical_operator_exit" in event]
                    require(len(evidence) == 1 and evidence[0]["operator_returncode"] != 0 and
                            evidence[0]["marker_exists_after_exit"] is True and
                            evidence[0]["physical_operator_exit"]["after"]["stopped_confirmed"] is True,
                            "terminal marker survives physical exit")
                row["witnesses"][name] = sha(archive.read(name))
        with zipfile.ZipFile(out / str(GREEN) / f"cp10-86-pyright-{os_name}.zip") as archive:
            row["pyright"] = pyright(archive, 1821)
        with zipfile.ZipFile(out / str(RED) / f"cp10-86-prior-{os_name}.zip") as archive:
            require(archive.read("source.txt").decode().strip() == previous, "RED source")
            require(identities(archive, "physical.xml", 5) == row["prior"]["physical"], "RED physical identity")
            require(identities(archive, "regression.xml", 96,
                    "test_restart_requires_successful_stop_of_active_instance[confirmed]") ==
                    row["prior"]["regression"], "RED regression identity")
        with zipfile.ZipFile(out / str(RED) / f"cp10-86-candidate-{os_name}.zip") as archive:
            require(archive.read("source.txt").decode().strip() == previous and
                    identities(archive, "physical-handoff.xml", 26) == row["candidate"], "earlier candidate identity")
        results[os_name] = row
    a, b = (results[name] for name in OSES)
    require(all(a[key] == b[key] for key in ("prior", "candidate", "collection")) and
            set(a["witnesses"]) == set(b["witnesses"]), "platform test identity mismatch")
    return results


def main():
    out = Path(sys.argv[1]).resolve()
    require(not out.is_relative_to(ROOT), "evidence inside source tree")
    out.mkdir(parents=True, exist_ok=False)
    require(git("rev-parse", "HEAD").decode().strip() == os.environ["GITHUB_SHA"], "verifier checkout")
    require(git("rev-parse", SOURCE + "^{tree}").decode().strip() == SOURCE_TREE, ".86 source tree")
    git("merge-base", "--is-ancestor", SOURCE, "HEAD")
    require(git("rev-parse", "HEAD:" + AUDIT + "/history/wip-cp10-audit-validation-526563df.yml").decode().strip()
            == "32252319d9ce07db361882065ebf0f2185c2d9e3", "historical workflow archive")
    require(git("rev-parse", SOURCE + ":" + AUDIT + "/test_physical_multiroot_handoff.py").decode().strip()
            == "e8419bba2dea38018ad034ca48d66ed0874fa46e", "original physical RED unchanged")
    previous = next(row[1] for row in RUNS if row[0] == RED)
    require(git("rev-parse", SOURCE + "^").decode().strip() == previous, "restart fixture parent")
    require(git("rev-parse", SOURCE + ":latka_jazn") == git("rev-parse", previous + ":latka_jazn"),
            "runtime tree changed in fixture correction")
    require(git("rev-parse", SOURCE + ":tests/archive/v12730-10-86-before-restart-fixture/test_restart_terminal_evidence.py")
            == git("rev-parse", previous + ":tests/test_restart_terminal_evidence.py"), "restart archive identity")
    api = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"]
    observed = preserve(api, out)
    red_logs = verify_restart_red_logs(api, out)
    prior = historical(out)
    results = current(out, prior)
    receipt = {"schema": "cp10-86-acceptance-receipt/v1", "tested_commit": SOURCE,
               "tested_tree": SOURCE_TREE, "verifier_checkout": os.environ["GITHUB_SHA"],
               "historical_integrated_85": INTEGRATED, "runs": observed, "results": results,
               "restart_red_diagnostic_logs": red_logs,
               "scope": "handoff and frozen regression only; CP10 remains PENDING",
               "archive_count": sum(len(r["artifacts"]) for r in observed.values())}
    path = out / "verified-acceptance.json"
    path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("CP10_86_EVIDENCE_VERIFIED", SOURCE, receipt["archive_count"],
          "198 GREEN per OS; CP10 remains PENDING", sha(path.read_bytes()), flush=True)


if __name__ == "__main__":
    main()
