"""OR-B01: metadata observations must not imply installed gateway readiness."""
from __future__ import annotations

import pytest

from tools.jazn_run_studio import dependency_preflight
from tools.jazn_run_studio.problem_guidance import explain_failure


@pytest.mark.parametrize("state", ["MISSING", "INCOMPATIBLE", "IMPORT_MISSING", "UNKNOWN", "PASS"])
def test_mcp_profile_observation_is_optional_and_actionable(state, monkeypatch, capsys) -> None:
    report = {
        "interpreter": "python",
        "required_issues": [],
        "profiles": {"core": [], "run-studio": [], "mcp-http": [
            {"state": state, "version": None, "requirement": "mcp==2.2.0"}
        ]},
    }
    monkeypatch.setattr(dependency_preflight, "_pip_check", lambda: ("PASS", ""))
    monkeypatch.setattr(dependency_preflight, "_install", lambda *args, **kwargs: pytest.fail("unexpected installation"))
    dependency_preflight.show(report, full=False)
    output = capsys.readouterr().out
    assert "NIE BLOKUJĄ GUI" in output
    if state == "PASS":
        assert "gotowość bramy wymaga osobnego testu" in output
    else:
        assert "profil niekompletny" in output
        assert "bez automatycznej instalacji" in output


def test_gateway_guidance_keeps_install_and_readiness_separate() -> None:
    guidance = explain_failure("service:gateway", "connection_refused")
    assert "mcp-http" in guidance.remedy
    assert "po zgodzie operatora" in guidance.remedy
    assert "Komplet pakietów nie potwierdza gotowości" in guidance.remedy
    assert "Nie wystawiaj --loopback-dev" in guidance.remedy
