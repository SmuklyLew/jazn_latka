"""OR regressions: real helper process, Git staging and bounded diagnostics."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tools.jazn_run_studio import tpa_sources


def _isolated_worker(tmp_path: Path, mode: str, *, forbidden: bool = False):
    root = tmp_path / "SYSTEM"
    (root / "latka_jazn").mkdir(parents=True, exist_ok=True)
    (root / "latka_jazn" / "version.py").write_text("# synthetic ROOT marker\n", encoding="utf-8")
    (root / "main.py").write_text("# synthetic\n", encoding="utf-8")
    (root / "local_resources").mkdir(exist_ok=True)
    (root / ".settings").mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("JAZN_", "PYTHONPATH", "PYTEST_"))}
    env.update(
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
        JAZN_RUNTIME_WORKSPACE_DIR="$ROOT/workspace_runtime",
        JAZN_OPERATOR_STATE_ROOT=str(tmp_path / "operator"),
        JAZN_MEMORY_ROOT=str(tmp_path / "memory"),
        JAZN_MEMORY_MODE="off",
        JAZN_STUDIO_ACCEPTANCE_PROFILE="isolated",
        JAZN_DEPENDENCY_AUTOBOOTSTRAP="0",
        JAZN_MEMORY_REBUILD_PROJECTS=str(tmp_path / "projects"),
        LATKA_NLP_DATA_DIR=str(tmp_path / "nlp"),
    )
    if forbidden:
        env["JAZN_MEMORY_REBUILD_SETTINGS"] = str(root / "workspace_runtime" / "memory_rebuild_settings.json")
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", "-m", "tools.jazn_run_studio.studio_worker", mode],
        cwd=root, env=env, capture_output=True, text=True, encoding="utf-8",
        timeout=45, check=False,
    )


def test_isolated_configuration_worker_paths_are_read_only(tmp_path: Path) -> None:
    result = _isolated_worker(tmp_path, "profile-paths")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["read_only"] is True
    assert payload["runtime_ready"] is False
    rows = {item["name"]: item["path"] for item in payload["rows"]}
    assert Path(rows["STUDIO_SETTINGS"]) == tmp_path / "operator" / "memory_rebuild" / "memory_rebuild_settings.json"
    assert Path(rows["WORKSPACE"]) == tmp_path / "SYSTEM" / "workspace_runtime"
    assert not (tmp_path / "operator").exists()
    assert not (tmp_path / "memory").exists()
    assert not (tmp_path / "SYSTEM" / "workspace_runtime").exists()


def test_explicit_forbidden_settings_path_stays_rejected(tmp_path: Path) -> None:
    result = _isolated_worker(tmp_path, "profile-paths", forbidden=True)
    assert result.returncode != 0
    assert "OperatorPathError" in result.stderr
    assert not (tmp_path / "SYSTEM" / "workspace_runtime").exists()


def test_git_windows_longpaths_option_is_scoped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"ok\n", b"")

    monkeypatch.setattr(tpa_sources.sys, "platform", "win32")
    monkeypatch.setattr(tpa_sources, "run", fake_run)
    assert tpa_sources.git(tmp_path, "worktree", "list") == "ok"
    assert calls == [["git", "-c", "core.longpaths=true", "-C", str(tmp_path), "worktree", "list"]]


def test_git_failure_diagnostic_never_exposes_stderr(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 128, b"", b"fatal: Filename too long; secret-token synthetic")

    monkeypatch.setattr(tpa_sources, "run", fake_run)
    with pytest.raises(tpa_sources.GitSourceError) as caught:
        tpa_sources.git(tmp_path, "worktree", "add")
    assert caught.value.reason_code == "git_path_too_long"
    assert caught.value.returncode == 128
    assert "secret-token" not in str(caught.value)
