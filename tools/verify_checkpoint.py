"""Independent DEV checkpoint seal and verification (no runtime imports)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any
from urllib.parse import quote
from urllib.request import urlopen
import xml.etree.ElementTree as ET

SCHEMA = "jazn-dev-checkpoint/v1"
NOTE = "CHECKPOINT.md"
MANIFEST = "checkpoint.json"
MAX_JSON = 256 * 1024
MAX_XML = 16 * 1024 * 1024
MAX_REPORTS = 16
ORIGINS = {
    "https://github.com/SmuklyLew/jazn_latka.git",
    "https://github.com/SmuklyLew/jazn_latka",
    "git@github.com:SmuklyLew/jazn_latka.git",
    "ssh://git@github.com/SmuklyLew/jazn_latka.git",
}
METADATA = {"PACKAGE_INTEGRITY_MANIFEST.json", "SOURCE_PROVENANCE.json"}


class CheckpointError(ValueError):
    """Invalid or unverifiable checkpoint."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def full_sha(value: Any, length: int) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        "[0-9a-f]{" + str(length) + "}", value
    ):
        raise CheckpointError("invalid digest or commit identifier")
    return value


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise CheckpointError("duplicate JSON key")
        obj[key] = value
    return obj


def read_json(data: bytes) -> dict[str, Any]:
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(obj, dict):
        raise CheckpointError("expected JSON object")
    return obj


def unsafe_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & 0x400
    )


def directory(path: Path) -> Path:
    if unsafe_link(path.lstat()) or not path.is_dir():
        raise CheckpointError("directory must not be a symlink or reparse point")
    return path.resolve(strict=True)


def overlaps(a: Path, b: Path) -> bool:
    return a == b or a.is_relative_to(b) or b.is_relative_to(a)


def report_name(name: Any) -> str:
    if not isinstance(name, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.xml", name
    ):
        raise CheckpointError("JUnit filename must be a simple .xml basename")
    if name.split(".")[0].upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        raise CheckpointError("reserved filename")
    return name


def regular_identity(info: os.stat_result) -> None:
    if unsafe_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise CheckpointError("checkpoint file must be regular and unlinked")
    if not info.st_ino:
        raise CheckpointError("checkpoint file identity unavailable")


def handle_stamp(info: os.stat_result) -> tuple[int, int, int]:
    # Compare timestamps from the same API (fstat on the open descriptor).
    # Windows path metadata can differ from handle metadata; st_ctime is
    # deprecated there, and creation time is not a content-change timestamp.
    change = getattr(info, "st_birthtime_ns", 0) if os.name == "nt" else info.st_ctime_ns
    return info.st_size, info.st_mtime_ns, change


def read_regular(folder: Path, name: str, limit: int) -> bytes:
    if name not in {NOTE, MANIFEST}:
        report_name(name)
    path = folder / name
    before = path.lstat()
    regular_identity(before)
    if before.st_size > limit:
        raise CheckpointError("checkpoint file exceeds size limit")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                 | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        regular_identity(opened)
        if not os.path.samestat(before, opened) or before.st_size != opened.st_size:
            raise CheckpointError("checkpoint file changed before opening")
        data = stream.read(limit + 1)
        middle = os.fstat(stream.fileno())
        # Independent reread catches differing bytes even on filesystems
        # with coarse/deferred last-write timestamps. Not a writer lock.
        stream.seek(0)
        repeated = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        final_path = path.lstat()
        for observed in (middle, after, final_path):
            regular_identity(observed)
            if not os.path.samestat(opened, observed) or observed.st_size != opened.st_size:
                raise CheckpointError("checkpoint file changed during reading")
        if (len(data) > limit or len(data) != opened.st_size
                or data != repeated or handle_stamp(opened) != handle_stamp(middle)
                or handle_stamp(opened) != handle_stamp(after)):
            raise CheckpointError("checkpoint file changed during reading")
    return data

def junit_counts(data: bytes) -> dict[str, int]:
    content = data.decode("utf-8-sig")
    if "\x00" in content or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", content, re.I):
        raise CheckpointError("unsafe or unsupported JUnit XML")
    root = ET.fromstring(content)
    mapping = {"failure": "failed", "error": "errors", "skipped": "skipped"}

    def empty_counts() -> dict[str, int]:
        return dict(tests=0, passed=0, failed=0, errors=0, skipped=0)

    def auxiliary(node: ET.Element) -> None:
        # Pytest output/properties are data, never containers for test outcomes.
        if node.tag == "properties":
            if any(child.tag != "property" or len(child) for child in node):
                raise CheckpointError("invalid JUnit properties")
        elif len(node):
            raise CheckpointError("unexpected nested JUnit data")

    def testcase(node: ET.Element) -> dict[str, int]:
        if not node.get("name"):
            raise CheckpointError("JUnit testcase missing name")
        result = empty_counts()
        outcomes: list[str] = []
        for child in node:
            if child.tag in mapping:
                auxiliary(child)
                outcomes.append(mapping[child.tag])
            elif child.tag in {"properties", "system-out", "system-err"}:
                auxiliary(child)
            else:
                raise CheckpointError("unexpected JUnit testcase child")
        if len(outcomes) > 1:
            raise CheckpointError("ambiguous JUnit testcase outcome")
        result["tests"] = 1
        result[outcomes[0] if outcomes else "passed"] = 1
        return result

    def suite(node: ET.Element, depth: int) -> dict[str, int]:
        if depth > 16 or node.tag not in {"testsuite", "testsuites"}:
            raise CheckpointError("invalid JUnit suite structure")
        result = empty_counts()
        for child in node:
            if child.tag == "testsuite":
                child_counts = suite(child, depth + 1)
            elif child.tag == "testcase" and node.tag == "testsuite":
                child_counts = testcase(child)
            elif child.tag in {"properties", "system-out", "system-err"}:
                auxiliary(child)
                continue
            else:
                raise CheckpointError("unexpected JUnit suite child")
            for key, count in child_counts.items():
                result[key] += count
        for attribute, key in (("tests", "tests"), ("failures", "failed"),
                               ("errors", "errors"), ("skipped", "skipped")):
            if attribute in node.attrib and node.attrib[attribute] != str(result[key]):
                raise CheckpointError("JUnit declared counts do not match testcases")
        return result

    counts = suite(root, 0)
    if not counts["tests"]:
        raise CheckpointError("empty JUnit report")
    return counts

def git(root: Path, *args: str) -> str:
    # Disable inherited Git redirection/replace variables and optional index writes.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        env=env, stdin=subprocess.DEVNULL, capture_output=True,
        timeout=30, check=False,
    )
    if result.returncode:
        # Never echo Git stderr (may contain URLs or secrets).
        raise CheckpointError(f"Git inspection failed: {args[0]}")
    return result.stdout.decode("utf-8", errors="strict").rstrip("\r\n")


def inspect_repo(root: Path, branch: str, forbid: Path | None) -> dict[str, Any]:
    if branch not in (
        "wip/v12730-10-81-cp10-lifecycle-audit",
        "wip/127.30.20-hardfixes-memory-generation-retrieval-20261212",
    ) and not re.fullmatch(
        r"(fix|update|hotfix|upgrade|tools)/[A-Za-z0-9._/-]+", branch
    ):
        raise CheckpointError("explicit non-production DEV branch required")
    if git(root, "check-ref-format", "--branch", branch) != branch:
        raise CheckpointError("invalid branch")
    top = Path(git(root, "rev-parse", "--show-toplevel")).resolve(strict=True)
    if top != root:
        raise CheckpointError("explicit root is not the Git worktree root")
    if git(root, "symbolic-ref", "--short", "HEAD") != branch:
        raise CheckpointError("wrong branch or detached HEAD")
    if git(root, "remote", "get-url", "origin") not in ORIGINS:
        raise CheckpointError("origin is not the expected Jazn repository")
    if git(root, "rev-parse", "--symbolic-full-name", "@{upstream}") != (
        "refs/remotes/origin/" + branch
    ):
        raise CheckpointError("wrong upstream")
    if forbid is not None:
        if overlaps(root, forbid):
            raise CheckpointError("DEV and protected root overlap")
        common = Path(git(root, "rev-parse", "--path-format=absolute",
                          "--git-common-dir")).resolve(strict=True)
        other = Path(git(forbid, "rev-parse", "--path-format=absolute",
                         "--git-common-dir")).resolve(strict=True)
        if overlaps(common, other):
            raise CheckpointError("DEV shares Git metadata with protected root")
    head = full_sha(git(root, "rev-parse", "--verify", "HEAD"), 40)
    upstream = full_sha(git(root, "rev-parse", "--verify", "@{upstream}"), 40)
    ahead, behind = map(int, git(root, "rev-list", "--left-right", "--count",
                                 f"{head}...{upstream}").split())
    dirty = bool(git(root, "status", "--porcelain=v1", "--untracked-files=all",
                     "--ignore-submodules=none", "-z"))
    # Status can hide tracked modifications behind index flags. Refuse such
    # checkouts rather than clearing flags or claiming a clean working tree.
    index_entries = git(root, "ls-files", "-v", "-z").split("\0")
    hidden_index_flags = any(entry and (entry[0].islower() or entry.startswith("S "))
                             for entry in index_entries)
    return {"branch": branch, "head": head, "cached_upstream": upstream,
            "ahead": ahead, "behind": behind, "clean": not dirty and not hidden_index_flags,
            "hidden_index_flags": hidden_index_flags,
            "protected_git_independence": "CHECKED" if forbid else "NOT_CHECKED"}


def remote_head(branch: str) -> str:
    # Public GitHub API only. No token, fetch or local Git modifications.
    url = ("https://api.github.com/repos/SmuklyLew/jazn_latka/git/ref/heads/"
           + quote(branch, safe="/"))
    with urlopen(url, timeout=15) as response:
        payload = response.read(MAX_JSON + 1)
    if len(payload) > MAX_JSON:
        raise CheckpointError("oversized GitHub response")
    obj = read_json(payload)
    if obj.get("ref") != "refs/heads/" + branch:
        raise CheckpointError("unexpected GitHub ref")
    return full_sha(obj["object"]["sha"], 40)


def relation(root: Path, saved: str, head: str) -> str:
    if saved == head:
        return "EXACT"
    # One direct metadata-only child; never infer functional equivalence.
    parents = git(root, "rev-list", "--parents", "-n", "1", head).split()
    if parents != [head, saved]:
        return "STALE_OR_DIVERGED"
    changes = set(filter(None, git(root, "diff", "--name-only", "--no-renames",
                                  "-z", saved, head, "--").split("\0")))
    if changes and changes <= METADATA:
        return "METADATA_ONLY_CHILD"
    return "STALE_OR_DIVERGED"


def environment(args: argparse.Namespace) -> dict[str, Any]:
    if sys.version_info < (3, 12):
        raise CheckpointError("Python 3.12 or newer is required")
    executable = Path(sys.executable).absolute()
    if args.expected_python is not None and executable != args.expected_python.absolute():
        raise CheckpointError("wrong Python interpreter path")
    result: dict[str, Any] = {}
    for name in sorted(set(args.require_dist + args.optional_dist)):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", name):
            raise CheckpointError("invalid distribution name")
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = None
        result[name] = {"metadata_version": version, "required": name in args.require_dist,
                        "import_test": "NOT_RUN"}
    return {"python": sys.version.split()[0], "executable": str(executable),
            "expected_interpreter_checked": args.expected_python is not None,
            "distributions": result}


def files_record(folder: Path, names: list[str]) -> dict[str, Any]:
    if len(names) > MAX_REPORTS or len({n.casefold() for n in names}) != len(names):
        raise CheckpointError("too many or duplicate JUnit reports")
    note = read_regular(folder, NOTE, MAX_JSON)
    if not note.decode("utf-8-sig").strip():
        raise CheckpointError("empty checkpoint note")
    records: dict[str, Any] = {NOTE: {"sha256": digest(note), "size": len(note)}}
    for name in names:
        report_name(name)
        data = read_regular(folder, name, MAX_XML)
        records[name] = {"sha256": digest(data), "size": len(data),
                         "junit": junit_counts(data)}
    return records


def manifest_bytes(obj: dict[str, Any]) -> bytes:
    return (json.dumps(obj, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode()


def seal(folder: Path, obj: dict[str, Any]) -> str:
    data = manifest_bytes(obj)
    if len(data) > MAX_JSON:
        raise CheckpointError("manifest exceeds size limit")
    # Exclusive publication. A crash may leave an incomplete manifest, which
    # verification rejects. Never overwrite or silently repair an existing seal.
    with (folder / MANIFEST).open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return digest(data)


def verify(args: argparse.Namespace, *, create: bool) -> dict[str, Any]:
    root = directory(args.root)
    folder = directory(args.checkpoint)
    forbid = directory(args.forbid_root) if args.forbid_root else None
    if overlaps(root, folder) or (forbid and overlaps(folder, forbid)):
        raise CheckpointError("checkpoint must be outside DEV and protected root")
    if forbid and overlaps(root, forbid):
        raise CheckpointError("DEV and protected root overlap")
    repo = inspect_repo(root, args.branch, forbid)
    env = environment(args)
    blockers: list[str] = []
    if not repo["clean"]:
        blockers.append("DIRTY_WORKTREE")
    if repo["hidden_index_flags"]:
        blockers.append("HIDDEN_INDEX_FLAGS")
    if repo["ahead"] or repo["behind"]:
        blockers.append("CACHED_UPSTREAM_MISMATCH")
    if any(v["required"] and v["metadata_version"] is None
           for v in env["distributions"].values()):
        blockers.append("REQUIRED_DISTRIBUTION_MISSING")
    live: str | None = None
    remote_state = "NOT_CHECKED"
    if args.online:
        live = remote_head(args.branch)
        remote_state = "MATCH" if live == repo["head"] else "MISMATCH"
        if remote_state != "MATCH":
            blockers.append("LIVE_REMOTE_MISMATCH")

    if create:
        saved = full_sha(args.checkpoint_head, 40)
        if not args.next_step.strip() or len(args.next_step) > 1000:
            raise CheckpointError("next step must be nonempty and <= 1000 characters")
        if not args.evidence_source.strip() or len(args.evidence_source) > 1000:
            raise CheckpointError("evidence source must be nonempty and <= 1000 characters")
        obj = {"schema": SCHEMA, "branch": args.branch, "checkpoint_head": saved,
               "next_step": args.next_step, "files": files_record(folder, args.junit),
               "evidence_source": args.evidence_source,
               "gate_status": "NOT_EVALUATED"}
        manifest_digest = digest(manifest_bytes(obj))
        integrity = "SELF_CONSISTENCY_ONLY"
    else:
        raw = read_regular(folder, MANIFEST, MAX_JSON)
        manifest_digest = digest(raw)
        expected = args.expected_manifest_sha256
        if expected is not None and full_sha(expected, 64) != manifest_digest:
            raise CheckpointError("manifest digest mismatch")
        integrity = "MATCHES_EXTERNAL_DIGEST" if expected else "SELF_CONSISTENCY_ONLY"
        obj = read_json(raw)
        if (obj.get("schema") != SCHEMA or obj.get("branch") != args.branch
                or obj.get("gate_status") != "NOT_EVALUATED"):
            raise CheckpointError("invalid schema, branch or gate field")
        saved = full_sha(obj.get("checkpoint_head"), 40)
        for field in ("next_step", "evidence_source"):
            value = obj.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 1000:
                raise CheckpointError("invalid checkpoint text field")
        stored = obj.get("files")
        if not isinstance(stored, dict) or NOTE not in stored:
            raise CheckpointError("missing checkpoint file records")
        names = [report_name(name) for name in stored if name != NOTE]
        if files_record(folder, names) != stored:
            raise CheckpointError("checkpoint file digest, size or JUnit count mismatch")

    current_relation = relation(root, saved, repo["head"])
    if current_relation == "STALE_OR_DIVERGED":
        blockers.append("CHECKPOINT_HEAD_MISMATCH")
    # Re-observe before publishing/reporting; not a lock or adversarial TOCTOU proof.
    if inspect_repo(root, args.branch, forbid) != repo:
        blockers.append("GIT_STATE_CHANGED")
    if create and not blockers:
        if files_record(folder, args.junit) != obj["files"]:
            raise CheckpointError("checkpoint inputs changed before sealing")
        manifest_digest = seal(folder, obj)
    return {
        "schema": SCHEMA, "status": "BLOCKED" if blockers else "CHECKS_OK",
        "blockers": blockers, "repo": repo, "remote_state": remote_state,
        "live_remote_head": live, "checkpoint_head": saved,
        "head_relation": current_relation, "manifest_sha256": manifest_digest,
        "integrity": integrity, "created": create and not blockers,
        "next_step": obj["next_step"], "evidence_source": obj["evidence_source"],
        "junit_reports": {name: record["junit"] for name, record in obj["files"].items()
                          if name != NOTE},
        "test_source_binding": "OPERATOR_ASSERTION_NOT_VERIFIED",
        "full_gate_status": "NOT_EVALUATED", "environment": env,
    }


def main(argv: list[str] | None = None, *, create: bool = False) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--forbid-root", type=Path)
    parser.add_argument("--expected-python", type=Path)
    parser.add_argument("--require-dist", action="append", default=[])
    parser.add_argument("--optional-dist", action="append", default=[])
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--json", action="store_true", help="JSON is always emitted")
    if create:
        parser.add_argument("--checkpoint-head", required=True)
        parser.add_argument("--next-step", required=True)
        parser.add_argument("--junit", action="append", default=[])
        parser.add_argument("--evidence-source", default="UNKNOWN",
                            help="Human provenance assertion; not proof of test source")
    else:
        parser.add_argument("--expected-manifest-sha256")
    args = parser.parse_args(argv)
    try:
        result = verify(args, create=create)
    except (OSError, ValueError, UnicodeError, ET.ParseError, KeyError, TypeError,
            subprocess.SubprocessError, RecursionError) as exc:
        # No raw exception paths or arbitrary XML/JSON contents in diagnostics.
        result = {"schema": SCHEMA, "status": "BLOCKED",
                  "error": str(exc) if isinstance(exc, CheckpointError)
                  else type(exc).__name__, "full_gate_status": "NOT_EVALUATED"}
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 0 if result["status"] == "CHECKS_OK" else 2


if __name__ == "__main__":
    raise SystemExit(main())
