"""Run the pinned prior CP10 identities and the physical .86 scenarios on this checkout."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

from validate_owner_death_candidate import PHYSICAL, REGRESSION, EXPANDED

ROOT = Path(__file__).resolve().parents[5]
AUDIT = Path(__file__).resolve().parent.relative_to(ROOT).as_posix()
# Exact sorted (classname, name) JUnit identities from both .85 platforms, run 47600856018.
PRIOR = (
    ("physical", PHYSICAL, 5, "797a019e8ca97d0120155dfacfec76e2848c47d99d8f31f045b68e125c13d6b7"),
    ("regression", REGRESSION, 96, "e69f6e0fe880e6253d16ecfd76835ff1142981d424a9ef5e205bf51b1f9037ca"),
    ("expanded", EXPANDED, 71, "dd712746960b1821f0fdb78f0ad4a2010adb1f7dc9876d98359c478d79c381dc"),
)
CANDIDATE = (
    ("physical-handoff", [f"{AUDIT}/test_physical_multiroot_candidate.py", f"{AUDIT}/test_handoff_grant.py",
                          f"{AUDIT}/test_handoff_admission_sidecar_gate.py", f"{AUDIT}/test_reload_marker_publication.py"],
     26, None),
)


def main():
    out = Path(os.environ["CP10_EVIDENCE_DIR"]).resolve()
    assert not out.is_relative_to(ROOT)
    out.mkdir(parents=True, exist_ok=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert sha == os.environ["CP10_SOURCE_SHA"]
    (out / "source.txt").write_text(sha + "\n", encoding="utf-8")
    stages = {"prior": PRIOR, "candidate": CANDIDATE}[sys.argv[1]]
    for name, paths, count, pinned in stages:
        pytest = [sys.executable, "-B", "-X", "utf8", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
        collected = subprocess.check_output([*pytest, "--collect-only", *paths], cwd=ROOT, text=True)
        (out / f"{name}-collection.txt").write_text(collected, encoding="utf-8")
        ids = [line.strip() for line in collected.splitlines() if "::" in line]
        assert len(set(ids)) == len(ids) == count, (name, ids)
        report = out / (name + ".xml")
        subprocess.run([*pytest, "-ra", "--tb=short", "--junitxml", str(report), *paths], cwd=ROOT, check=True)
        cases = list(ET.parse(report).getroot().iter("testcase"))
        assert len(cases) == count and all(c.find("failure") is None and c.find("error") is None
                                           and c.find("skipped") is None for c in cases)
        identities = sorted((c.attrib["classname"], c.attrib["name"]) for c in cases)
        encoded = json.dumps(identities, ensure_ascii=False, separators=(",", ":")).encode()
        if pinned:
            assert hashlib.sha256(encoded).hexdigest() == pinned, name
        print(name, count, "passed", sha, flush=True)


if __name__ == "__main__":
    main()
