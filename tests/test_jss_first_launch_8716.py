"""First launch must separate package integrity and profile readiness."""
from threading import Event

import pytest

pytest.importorskip("PySide6")
from tests.test_jazn_run_studio_layout import window  # noqa: F401
from tools.jazn_run_studio.core import Job
from tools.jazn_run_studio.first_run import SetupWizard


@pytest.mark.parametrize("valid,ready", [(False, False), (False, True), (True, False), (True, True)])
def test_first_launch_routes(window, monkeypatch, valid, ready):
    launches = []
    monkeypatch.setattr(window.workbench, "open_installer", lambda: launches.append(True))
    wizard = SetupWizard(window.core, lambda _: None, lambda _: None, window)
    wizard.timer.stop()
    done = Event()
    done.set()
    wizard.job = Job(key="setup:requirements", done=done, state="succeeded")
    window.core.setup_observation = dict(
        required_ok=valid, profile_ready=ready,
        rows=[dict(name="Integralność SYSTEM", state="PASS" if valid else "FAIL", required=True)],
    )
    wizard.poll()
    assert wizard.requirements.isComplete() == (valid and ready)
    assert wizard.setup_action.isHidden() == (not valid or ready)
    if not valid:
        assert "Nie instaluj" in wizard.stage.text()
    if valid and not ready:
        wizard.show()
        wizard.setup_action.click()
        assert launches == [True]
    else:
        wizard.reject()
        assert not launches


def test_manager_siblings_when_localappdata_redirected(monkeypatch, tmp_path):
    import sys
    import install

    pytest.importorskip("winreg")
    monkeypatch.delenv("PYTHON", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "redirected"))
    root = tmp_path / "Python"
    monkeypatch.setattr(sys, "_base_executable", str(root / "pythoncore-3.15-64" / "python.exe"))
    assert root / "pythoncore-3.14-64" / "python.exe" in list(install.candidates())
