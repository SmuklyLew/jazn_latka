"""A numeric fragment must not hide a second, genuine old package reference."""
import pytest

from latka_jazn.tools import current_line_archive_audit as audit
from latka_jazn.tools import current_line_v90_migration as migration


@pytest.mark.parametrize("scanner", [audit, migration])
def test_review_range_and_unicode_are_not_package_versions(scanner, tmp_path, monkeypatch):
    folder = tmp_path / "docs/project/releases/v127.30.20"
    folder.mkdir(parents=True)
    file = folder / "EVIDENCE_MANIFEST.json"
    monkeypatch.setattr(scanner, "_tracked_paths", lambda root: [file.relative_to(root).as_posix()])
    review = "cp5_b0_review_" + "14_20_" + "20261214"
    old = ".".join(("15", "1", "0"))
    file.write_text(
        f'"unicode": "{old}", "package": "{old}",\n'
        f'"previous_chain": "{review}.chain", "ref": "v{old}",\n'
        f'"version": "{old}"\n', encoding="utf-8")
    result = scanner.scan_active_old_references(tmp_path)
    findings = result[0] if isinstance(result, tuple) else result
    assert [(row["line"], row["version"]) for row in findings] == [(1, old), (2, old), (3, old)]
