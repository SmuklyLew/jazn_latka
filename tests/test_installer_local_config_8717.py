"""Exercise the actual post-install configuration on a non-Git SYSTEM."""
import json
from pathlib import Path

import pytest

from latka_jazn.core.system_config import read_system_config
from latka_jazn.tools.package_integrity import (
    build_package_integrity_manifest, verify_package_integrity_manifest,
)
from latka_jazn.version import PACKAGE_VERSION
from tools import jazn_installer as installer


@pytest.fixture
def exported(tmp_path, monkeypatch):
    for key in ("JAZN_MEMORY_ROOT", "JAZN_RUNTIME_WORKSPACE_DIR"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / "system"
    (root / "latka_jazn").mkdir(parents=True)
    (root / "latka_jazn/version.py").write_text(
        f'PACKAGE_VERSION = "{PACKAGE_VERSION}"\nPACKAGE_RELEASE_NAME = ""\n', encoding="utf8")
    for name in ("run.py", "main.py", "SOURCE_PROVENANCE.json"):
        (root / name).write_text("{}", encoding="utf8")
    manifest = build_package_integrity_manifest(root)
    (root / installer.MANIFEST).write_text(json.dumps(manifest), encoding="utf8")
    assert verify_package_integrity_manifest(root)["ok"]
    return root


def test_external_memory_and_backup_stay_local(exported: Path):
    memory = exported.parent / "memory"
    memory.mkdir()
    plan = installer.Plan(destination=str(exported), memory_root=str(memory))
    for _ in range(2):
        installer.configure_installation(exported, plan)
        assert read_system_config(exported).values["JAZN_MEMORY_ROOT"] == str(memory)
        assert verify_package_integrity_manifest(exported)["ok"]
    assert (exported / "jazn_system_config.previous.json").is_file()
    assert not any("jazn_system_config" in f["path"]
                   for f in build_package_integrity_manifest(exported)["files"])


@pytest.mark.parametrize("name", ["jazn_system_config.json.py", "other.json",
                                  "latka_jazn/jazn_system_config.json"])
def test_other_files_still_rejected(exported, name):
    (exported / name).write_text("{}", encoding="utf8")
    report = verify_package_integrity_manifest(exported)
    assert {"code": "unexpected_static_file", "path": name} in report["errors"]


def test_installer_rejects_malformed_local_config(exported):
    (exported / "jazn_system_config.json").write_text("{}", encoding="utf8")
    with pytest.raises(installer.Error, match="jazn_system_config"):
        installer.integrity(exported)
