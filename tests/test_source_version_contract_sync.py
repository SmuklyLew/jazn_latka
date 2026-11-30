from __future__ import annotations

import json
from pathlib import Path

import pytest

from latka_jazn.tools.version_consistency_audit import (
    main,
    synchronize_source_contracts,
)


def _fixture(root: Path) -> tuple[Path, Path, Path]:
    version = root / "latka_jazn/version.py"
    version.parent.mkdir(parents=True)
    version.write_text(
        'PACKAGE_VERSION = "1.2.3"\n'
        'DISTRIBUTION_VERSION = PACKAGE_VERSION\n'
        'PACKAGE_RELEASE_NAME = "example"\n',
        encoding="utf-8",
    )
    startup = root / "latka_jazn/resources/startup_contract.json"
    deployment = root / "deploy/chatgpt_mcp/deployment.contract.json"
    catalog = root / "tools/jazn_tests_studio/test_contracts.json"
    for path, data in (
        (startup, {"version": "1.2.2", "schema_version": "startup_contract/v1",
                   "nested": {"version": "historical"}}),
        (deployment, {"runtime_version": "1.2.2-example",
                      "schema_version": "jazn_public_mcp_deployment/v1",
                      "transport": {"protocol_version": "2026-07-28"}}),
        (catalog, {"system_version": "1.2.2", "tests": []}),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    return startup, deployment, catalog


def test_source_contract_sync_is_explicit_scoped_and_idempotent(tmp_path: Path) -> None:
    startup, deployment, catalog = _fixture(tmp_path)
    manifest = tmp_path / "PACKAGE_INTEGRITY_MANIFEST.json"
    provenance = tmp_path / "SOURCE_PROVENANCE.json"
    marker = tmp_path / "workspace_runtime/JAZN_ACTIVE_RUNTIME.json"
    marker.parent.mkdir()
    for path in (manifest, provenance, marker):
        path.write_bytes(b"untouched")
    all_paths = (startup, deployment, catalog, manifest, provenance, marker)
    before = tuple(path.read_bytes() for path in all_paths)
    report = synchronize_source_contracts(tmp_path)
    assert not report["ok"] and not report["applied"]
    assert len(report["changes"]) == 2
    assert tuple(path.read_bytes() for path in all_paths) == before

    report = synchronize_source_contracts(tmp_path, apply=True)
    assert report["ok"] and report["applied"]
    assert json.loads(startup.read_bytes()) == {
        "version": "1.2.3", "schema_version": "startup_contract/v1",
        "nested": {"version": "historical"},
    }
    assert json.loads(deployment.read_bytes()) == {
        "runtime_version": "1.2.3-example",
        "schema_version": "jazn_public_mcp_deployment/v1",
        "transport": {"protocol_version": "2026-07-28"},
    }
    assert tuple(path.read_bytes() for path in all_paths[2:]) == before[2:]
    after = tuple(path.read_bytes() for path in all_paths)
    assert synchronize_source_contracts(tmp_path)["ok"]
    assert synchronize_source_contracts(tmp_path, apply=True)["changes"] == []
    assert tuple(path.read_bytes() for path in all_paths) == after


@pytest.mark.parametrize("damage", ["duplicate", "missing_field", "missing_file"])
def test_source_contract_sync_prevalidates_all_files(tmp_path: Path, damage: str) -> None:
    startup, deployment, _ = _fixture(tmp_path)
    before = startup.read_bytes()
    if damage == "duplicate":
        deployment.write_text('{"runtime_version":"old","runtime_version":"other"}', encoding="utf-8")
    elif damage == "missing_field":
        deployment.write_text('{"schema_version":"jazn_public_mcp_deployment/v1"}', encoding="utf-8")
    else:
        deployment.unlink()
    with pytest.raises((OSError, ValueError)):
        synchronize_source_contracts(tmp_path, apply=True)
    assert startup.read_bytes() == before


def test_source_contract_sync_cli_checks_and_repairs(tmp_path: Path) -> None:
    _fixture(tmp_path)
    args = ["--root", str(tmp_path)]
    assert main([*args, "--check-contracts"]) == 1
    assert main([*args, "--sync-contracts"]) == 0
    assert main([*args, "--check-contracts"]) == 0
