"""No active F01 regression module may be omitted from Windows release CI."""
from pathlib import Path


def test_all_active_f01_modules_are_in_windows_release_gate() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github" / "workflows" / "release-hardening.yml").read_text(encoding="utf-8")
    windows = workflow.split("\n  verify_windows:\n", 1)[1].split("\n  dependency_contract_matrix:", 1)[0]
    step = windows.split("- name: Stage 05 F01-F06 Windows deterministic regressions", 1)[1].split("- name:", 1)[0]
    expected = sorted(path.relative_to(root).as_posix()
                      for path in (root / "tests").glob("test_stage05_f01*.py"))
    assert expected
    for module in expected:
        assert step.count(module) == 1, module
