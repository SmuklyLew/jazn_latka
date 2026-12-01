"""CP5: actual TPA child interpreter, using synthetic state only."""
from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

pytest.importorskip("PySide6")
from tools.jazn_run_studio.tpa_engine import TPARunner
from tools.jazn_run_studio import tpa_engine, tpa_runner
from tests.test_jazn_tpa_execution_qt import system, wait_until  # noqa: F401


def _contaminate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "JAZN_MEMORY_ROOT", "JAZN_MEMORY_REBUILD_SETTINGS", "LATKA_NLP_DATA_DIR",
        "PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "PYTEST_ADDOPTS",
        "PIP_INDEX_URL", "GIT_DIR", "GIT_WORK_TREE", "TUNNEL_TOKEN",
    ):
        monkeypatch.setenv(key, str(tmp_path / "synthetic-foreign"))
    monkeypatch.setenv("JAZN_DEPENDENCY_AUTOBOOTSTRAP", "1")
    monkeypatch.setenv("PIP_NO_INDEX", "0")


@pytest.mark.parametrize("runner_module", [tpa_engine, tpa_runner])
def test_both_tpa_launchers_use_same_isolation_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner_module,
) -> None:
    root = tmp_path / "SYSTEM"
    root.mkdir()
    folder = tmp_path / "acceptance"
    folder.mkdir()
    _contaminate(tmp_path, monkeypatch)
    env = runner_module.isolated_environment(folder, root)
    for key in (
        "LATKA_NLP_DATA_DIR", "PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE",
        "PYTEST_ADDOPTS", "PIP_INDEX_URL", "GIT_DIR", "GIT_WORK_TREE",
        "TUNNEL_TOKEN", "JAZN_MEMORY_REBUILD_SETTINGS",
    ):
        assert not env.contains(key), key
    assert env.value("JAZN_MEMORY_MODE") == "off"
    assert env.value("JAZN_DEPENDENCY_AUTOBOOTSTRAP") == "0"
    assert env.value("PYTHONNOUSERSITE") == "1"
    assert env.value("PIP_NO_INDEX") == "1"
    assert env.value("PIP_CONFIG_FILE") == os.devnull
    assert Path(env.value("JAZN_MEMORY_ROOT")).is_relative_to(folder)
    assert os.environ["JAZN_DEPENDENCY_AUTOBOOTSTRAP"] == "1"


def test_real_tpa_regression_does_not_inherit_foreign_import_or_bootstrap_bindings(
    system, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _app = system
    # Use a valid synthetic source and child, with an intentionally broken
    # inherited PYTHONHOME that would prevent a normal interpreter startup.
    _contaminate(tmp_path, monkeypatch)
    (root / "tests/test_package_smoke_workspace_isolation.py").write_text(
        """import os
def test_synthetic_boundary():
    for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "LATKA_NLP_DATA_DIR",
                "PIP_INDEX_URL", "GIT_DIR", "GIT_WORK_TREE", "TUNNEL_TOKEN",
                "JAZN_OPERATOR_STATE_ROOT", "JAZN_TPA_RUN_TOKEN"):
        assert key not in os.environ, key
    assert os.environ["JAZN_MEMORY_MODE"] == "off"
    assert os.environ["JAZN_DEPENDENCY_AUTOBOOTSTRAP"] == "0"
    assert os.environ["PIP_NO_INDEX"] == "1"
    assert os.environ["PYTHONNOUSERSITE"] == "1"
""", encoding="utf-8")
    runner = TPARunner(root, sys.executable)
    runner.start_selection(("smoke-isolation",))
    wait_until(lambda: not runner.active, timeout=60)
    assert runner.report is not None
    row = runner.store.load(runner.report["run_id"])["results"][0]
    assert row["status"] == "PASS", row["reason"]
    assert row["full_gate"] == "NOT_RUN"
    assert not (tmp_path / "synthetic-foreign").exists()
