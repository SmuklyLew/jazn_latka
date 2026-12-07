"""Freeze and execute the isolated persistence baseline on the exact CI source."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[5]
AUDIT = Path(__file__).resolve().parent.relative_to(ROOT).as_posix()
BASE = "1827cea8a430d5908ab6cb7fc2f865fa7359913d"
STAGES = (
    ("control", ["tests/test_finalization_crash_atomicity.py",
                 "tests/test_finalization_projection_recovery.py"], 10),
    ("physical", [f"{AUDIT}/test_physical_finalization_persistence.py"], 6),
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main():
    out = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve()
    assert not out.is_relative_to(ROOT)
    out.mkdir(parents=True, exist_ok=False)
    source = git("rev-parse", "HEAD")
    assert source == os.environ["CP10_SOURCE_SHA"]
    assert git("rev-parse", "HEAD:latka_jazn") == git("rev-parse", BASE + ":latka_jazn")
    (out / "source.json").write_text(json.dumps({
        "checkout": source, "runtime_baseline": BASE, "runtime_tree": git("rev-parse", "HEAD:latka_jazn"),
        "python": sys.version, "platform": sys.platform}, indent=2), encoding="utf-8")
    summary = {}
    failed = False
    for stage, paths, count in STAGES:
        cmd = [sys.executable, "-B", "-X", "utf8", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
        collected = subprocess.run([*cmd, "--collect-only", *paths], cwd=ROOT,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (out / (stage + "-collection.txt")).write_bytes(collected.stdout)
        nodes = [line.strip() for line in collected.stdout.decode("utf-8", "replace").splitlines()
                 if "::" in line]
        if collected.returncode or len(set(nodes)) != len(nodes) or len(nodes) != count:
            summary[stage] = {"status": "collection_failed", "count": len(nodes), "expected": count}
            failed = True
            continue
        report = out / (stage + ".xml")
        proc = subprocess.run([*cmd, "-ra", "--tb=short", "--junitxml", str(report), *paths],
                              cwd=ROOT, check=False)
        cases = list(ET.parse(report).iter("testcase"))
        identities = sorted((case.attrib["classname"], case.attrib["name"]) for case in cases)
        counts = {tag: sum(case.find(tag) is not None for case in cases)
                  for tag in ("error", "failure", "skipped")}
        good = (proc.returncode == 0 and len(cases) == len(set(identities)) == count and not any(counts.values()))
        summary[stage] = {"status": "PASS" if good else "FAIL", "case_count": len(cases),
                          "expected": count, "outcomes": counts, "identities": identities,
                          "returncode": proc.returncode}
        failed |= not good
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("CP10_PHYSICAL_PERSISTENCE_BASELINE", source, json.dumps(summary), flush=True)
    assert not git("diff", "--name-only", "HEAD"), "tracked source changed during test"
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
