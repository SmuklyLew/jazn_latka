"""Synthetic DEV checkout tests; no production files, network or runtime."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from tools import verify_checkpoint as cp


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE
    ).strip()


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Path, Path, str]:
    root = tmp_path / "dev"
    root.mkdir()
    folder = tmp_path / "checkpoint"
    folder.mkdir()
    git(root, "init", "-b", "fix/dev")
    git(root, "config", "user.email", "dev@example.invalid")
    git(root, "config", "user.name", "Synthetic DEV")
    git(root, "config", "commit.gpgsign", "false")
    (root / "source.txt").write_text("baseline", encoding="utf-8")
    git(root, "add", "source.txt")
    git(root, "commit", "-m", "baseline")
    git(root, "remote", "add", "origin", "https://github.com/SmuklyLew/jazn_latka.git")
    head = git(root, "rev-parse", "HEAD")
    git(root, "update-ref", "refs/remotes/origin/fix/dev", head)
    git(root, "branch", "--set-upstream-to=origin/fix/dev")
    (folder / cp.NOTE).write_text("M14: continue isolated tests", encoding="utf-8")
    (folder / "test.xml").write_text(
        '<testsuites><testsuite tests="3" failures="1" errors="0" skipped="1">'
        '<testcase name="a"/><testcase name="b"><failure/></testcase>'
        '<testcase name="c"><skipped/></testcase></testsuite></testsuites>',
        encoding="utf-8",
    )
    return root, folder, head


def args(checkout: tuple[Path, Path, str]) -> list[str]:
    root, folder, _ = checkout
    return ["--root", str(root), "--checkpoint", str(folder), "--branch", "fix/dev",
            "--expected-python", sys.executable, "--json"]


def create(checkout: tuple[Path, Path, str]) -> int:
    return cp.main(args(checkout) + ["--checkpoint-head", checkout[2],
                    "--next-step", "M14", "--junit", "test.xml"], create=True)


def test_seal_verify_and_preserve_test_outcomes(checkout, capsys):
    assert create(checkout) == 0
    created = json.loads(capsys.readouterr().out)
    assert created["created"] is True
    assert cp.main(args(checkout) + ["--expected-manifest-sha256",
                                   created["manifest_sha256"]]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["integrity"] == "MATCHES_EXTERNAL_DIGEST"
    assert result["remote_state"] == "NOT_CHECKED"
    assert result["junit_reports"]["test.xml"] == {
        "tests": 3, "passed": 1, "failed": 1, "errors": 0, "skipped": 1}
    assert result["full_gate_status"] == "NOT_EVALUATED"
    assert result["head_relation"] == "EXACT"
    assert git(checkout[0], "status", "--porcelain") == ""


def test_seal_does_not_overwrite(checkout):
    assert create(checkout) == 0
    manifest = checkout[1] / cp.MANIFEST
    original = manifest.read_bytes()
    assert create(checkout) == 2
    assert manifest.read_bytes() == original


@pytest.mark.parametrize("filename", [cp.NOTE, "test.xml", cp.MANIFEST])
def test_changed_or_partial_artifact_blocks(checkout, filename):
    assert create(checkout) == 0
    (checkout[1] / filename).write_bytes(b"damaged")
    assert cp.main(args(checkout)) == 2


def test_wrong_external_digest_blocks(checkout):
    assert create(checkout) == 0
    assert cp.main(args(checkout) + ["--expected-manifest-sha256", "0" * 64]) == 2


def test_dirty_checkout_blocks(checkout):
    assert create(checkout) == 0
    (checkout[0] / "untracked.txt").write_text("dirty", encoding="utf-8")
    assert cp.main(args(checkout)) == 2


def test_wrong_origin_blocks(checkout):
    git(checkout[0], "remote", "set-url", "origin", "https://example.invalid/repo")
    assert create(checkout) == 2
    assert not (checkout[1] / cp.MANIFEST).exists()


def test_online_mismatch_blocks(checkout, monkeypatch):
    assert create(checkout) == 0
    monkeypatch.setattr(cp, "remote_head", lambda branch: "0" * 40)
    assert cp.main(args(checkout) + ["--online"]) == 2


def test_online_match(checkout, monkeypatch, capsys):
    assert create(checkout) == 0
    capsys.readouterr()
    monkeypatch.setattr(cp, "remote_head", lambda branch: checkout[2])
    assert cp.main(args(checkout) + ["--online"]) == 0
    assert json.loads(capsys.readouterr().out)["remote_state"] == "MATCH"


def test_metadata_child_is_not_new_test_evidence(checkout, capsys):
    assert create(checkout) == 0
    capsys.readouterr()
    root = checkout[0]
    (root / "SOURCE_PROVENANCE.json").write_text("{}", encoding="utf-8")
    git(root, "add", "SOURCE_PROVENANCE.json")
    git(root, "commit", "-m", "metadata")
    git(root, "update-ref", "refs/remotes/origin/fix/dev", git(root, "rev-parse", "HEAD"))
    assert cp.main(args(checkout)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["head_relation"] == "METADATA_ONLY_CHILD"
    assert report["test_source_binding"] == "OPERATOR_ASSERTION_NOT_VERIFIED"
    (root / "source.txt").write_text("changed", encoding="utf-8")
    git(root, "add", "source.txt")
    git(root, "commit", "-m", "code change")
    git(root, "update-ref", "refs/remotes/origin/fix/dev", git(root, "rev-parse", "HEAD"))
    assert cp.main(args(checkout)) == 2


@pytest.mark.parametrize("data", [
    b'<!DOCTYPE testsuite [<!ENTITY x "x">]><testsuite/>',
    b'<testsuite tests="2"><testcase name="one"/></testsuite>',
    b'<testsuite><testcase name="a"><failure/><skipped/></testcase></testsuite>',
    b'<testsuites/>',
])
def test_malformed_or_ambiguous_junit(data):
    with pytest.raises(cp.CheckpointError):
        cp.junit_counts(data)


@pytest.mark.parametrize("name", ["../test.xml", "C:test.xml", "NUL.xml", "a\\b.xml"])
def test_invalid_report_name(name):
    with pytest.raises(cp.CheckpointError):
        cp.report_name(name)


def test_missing_required_distribution_blocks(checkout):
    assert create(checkout) == 0
    assert cp.main(args(checkout) + ["--require-dist",
                                   "jazn-nonexistent-synthetic-8f173"]) == 2


def test_protected_root_overlap_blocks(checkout):
    assert create(checkout) == 0
    assert cp.main(args(checkout) + ["--forbid-root", str(checkout[0])]) == 2


def test_duplicate_json_keys_are_rejected():
    with pytest.raises(cp.CheckpointError):
        cp.read_json(b'{"schema":"one","schema":"two"}')


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_hidden_index_flags_block(checkout, capsys, flag):
    assert create(checkout) == 0
    capsys.readouterr()
    root = checkout[0]
    git(root, "update-index", flag, "source.txt")
    (root / "source.txt").write_text("hidden modification", encoding="utf-8")
    assert cp.main(args(checkout)) == 2
    report = json.loads(capsys.readouterr().out)
    assert "HIDDEN_INDEX_FLAGS" in report["blockers"]
    assert report["repo"]["clean"] is False


@pytest.mark.parametrize("xml", [
    b'<testsuite><wrapper><testcase name="a"/></wrapper></testsuite>',
    b'<testsuite><testcase name="a"><wrapper><failure/></wrapper></testcase></testsuite>',
    b'<testsuite><testcase name="a"><x:failure xmlns:x="urn:x"/></testcase></testsuite>',
    b'<testsuite><testcase name="a"><system-out><failure/></system-out></testcase></testsuite>',
    b'<testsuites><testcase name="a"/></testsuites>',
    b'<testsuite><testcase name="a"><failure><testcase name="b"/></failure></testcase></testsuite>',
])
def test_unexpected_junit_structure_blocks(xml):
    with pytest.raises(cp.CheckpointError):
        cp.junit_counts(xml)


def test_nested_pytest_junit_counts_are_preserved():
    xml = (b'<testsuites tests="4" failures="1" errors="1" skipped="1">'
           b'<testsuite><properties><property name="env" value="DEV"/></properties>'
           b'<testcase name="pass"><system-out>output</system-out></testcase>'
           b'<testsuite><testcase name="fail"><failure>failure</failure></testcase>'
           b'<testcase name="error"><error>error</error></testcase>'
           b'<testcase name="skip"><skipped/></testcase></testsuite>'
           b'</testsuite></testsuites>')
    assert cp.junit_counts(xml) == {
        "tests": 4, "passed": 1, "failed": 1, "errors": 1, "skipped": 1}


def test_path_clock_difference_is_not_handle_mutation(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from typing import cast
    import os

    note = tmp_path / cp.NOTE
    note.write_bytes(b"stable checkpoint")
    original = Path.lstat

    def shifted(path: Path) -> os.stat_result:
        info = original(path)
        if path != note:
            return info
        # Model path stat timestamps differing from descriptor timestamps.
        fields = {name: getattr(info, name) for name in dir(info)
                  if name.startswith("st_")}
        fields["st_mtime_ns"] += 100
        fields["st_ctime_ns"] += 100
        return cast(os.stat_result, SimpleNamespace(**fields))

    monkeypatch.setattr(Path, "lstat", shifted)
    assert cp.read_regular(tmp_path, cp.NOTE, cp.MAX_JSON) == b"stable checkpoint"


def test_handle_timestamp_change_blocks(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from typing import cast
    import os

    note = tmp_path / cp.NOTE
    note.write_bytes(b"stable checkpoint")
    original = os.fstat
    calls = 0

    def changed(fd: int) -> os.stat_result:
        nonlocal calls
        info = original(fd)
        calls += 1
        if calls < 2:
            return info
        fields = {name: getattr(info, name) for name in dir(info)
                  if name.startswith("st_")}
        fields["st_mtime_ns"] += 100
        return cast(os.stat_result, SimpleNamespace(**fields))

    monkeypatch.setattr(os, "fstat", changed)
    with pytest.raises(cp.CheckpointError, match="changed during reading"):
        cp.read_regular(tmp_path, cp.NOTE, cp.MAX_JSON)


@pytest.mark.parametrize(("branch", "accepted"), [
    ("wip/v12730-10-81-cp10-lifecycle-audit", True),
    ("wip/other", False),
    ("wip/v12730-10-81-cp10-lifecycle-audi", False),
    ("wip/v12730-10-81-cp10-lifecycle-audit-extra", False),
    ("wip/v12730-10-81-cp10-lifecycle-audit/child", False),
    ("WIP/v12730-10-81-cp10-lifecycle-audit", False),
    ("master", False),
    ("main", False),
    ("production", False),
])
def test_checkpoint_branch_policy(checkout, capsys, branch, accepted):
    root, folder, head = checkout
    git(root, "branch", "-m", branch)
    git(root, "update-ref", f"refs/remotes/origin/{branch}", head)
    git(root, "branch", f"--set-upstream-to=origin/{branch}")
    options = ["--root", str(root), "--checkpoint", str(folder), "--branch", branch,
               "--expected-python", sys.executable, "--json"]
    result = cp.main(options + ["--checkpoint-head", head, "--next-step", ".86",
                                "--junit", "test.xml"], create=True)
    report = json.loads(capsys.readouterr().out)
    if not accepted:
        assert result == 2 and report["status"] == "BLOCKED"
        assert report["error"] == "explicit non-production DEV branch required"
        assert not (folder / cp.MANIFEST).exists()
        return

    assert result == 0 and report["created"] is True, report
    verify = options + ["--expected-manifest-sha256", report["manifest_sha256"]]
    assert cp.main(verify) == 0
    assert json.loads(capsys.readouterr().out)["repo"]["branch"] == branch
    git(root, "branch", "--set-upstream-to=origin/fix/dev")
    assert cp.main(verify) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "wrong upstream"
