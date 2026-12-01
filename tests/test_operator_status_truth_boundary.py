"""OR-F02/F03: truthful operator capability and package-integrity reporting."""
from __future__ import annotations

from pathlib import Path

import pytest

from latka_jazn.core import operator_capabilities
from latka_jazn.core.startup_contract import update_history_status


@pytest.mark.parametrize("found,probe_ok,expected_repo", [
    (True, True, "detected"),
    (True, False, "not_detected_or_probe_failed"),
    (False, False, "not_probed"),
])
def test_git_discovery_is_distinct_from_repository_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        found: bool, probe_ok: bool, expected_repo: str) -> None:
    monkeypatch.setattr(operator_capabilities.shutil, "which", lambda _: "git" if found else None)
    monkeypatch.setattr(operator_capabilities, "_bounded", lambda *args, **kwargs: {
        "ok": probe_ok, "stdout": "true" if probe_ok else "",
    })
    report = operator_capabilities.git_operator_capability(tmp_path)
    assert report["available"] is found
    assert report["status"] == ("available" if found else "unavailable")
    assert report["repository_detected"] is (found and probe_ok)
    assert report["repository_status"] == expected_repo
    assert report["live_daemon_mutation_allowed"] is False


@pytest.mark.parametrize("available", [True, False])
def test_pip_status_matches_observed_probe(monkeypatch: pytest.MonkeyPatch, available: bool) -> None:
    monkeypatch.setattr(operator_capabilities, "_bounded", lambda *args, **kwargs: {"ok": available})
    report = operator_capabilities.pip_operator_capability()
    assert report["available"] is available
    assert report["status"] == ("available" if available else "unavailable")
    assert report["runtime_network_allowed"] is False


def test_optional_history_does_not_make_package_integrity_optional(tmp_path: Path) -> None:
    report = update_history_status(tmp_path)
    assert report["required"] is False
    assert report["missing_is_error"] is False
    assert report["package_integrity_manifest"]["present"] is False
    assert report["package_integrity_manifest"]["runtime_start_blocking"] is True
    assert "odrębną obowiązkową bramkę integralności" in report["truth_boundary"]
    assert "jego brak nie blokuje" not in report["truth_boundary"]
