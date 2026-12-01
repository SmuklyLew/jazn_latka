"""CP5 regressions: synthetic evidence, never private MEMORY or external services."""
from __future__ import annotations

from contextlib import nullcontext
from email.message import Message
import hashlib
import io
import os
from pathlib import Path
import time
from types import SimpleNamespace
import urllib.request

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import active_memory_evidence as evidence
from latka_jazn.memory.living_memory_gateway import LivingMemoryGateway
from latka_jazn.tools.memory_rebuild_app import p1_provenance_chain as chain
from tools.jazn_run_studio.core import Redactor
from tools.jazn_run_studio.tpa_reports import RunStore, junit_result, safe_child


def _hardlink(source: Path, destination: Path) -> None:
    try:
        os.link(source, destination)
    except (OSError, NotImplementedError):
        pytest.skip("Filesystem has no hard-link capability")


def _store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RunStore:
    root = tmp_path / "SYSTEM"
    (root / "latka_jazn").mkdir(parents=True)
    (root / "latka_jazn/version.py").write_text('PACKAGE_VERSION="1.2.3"\n', encoding="utf-8")
    monkeypatch.setenv("JAZN_OPERATOR_STATE_ROOT", str(tmp_path / "operator"))
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(tmp_path / "private"))
    return RunStore(root)


def test_tpa_refuses_hardlinked_evidence_before_export_or_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(tmp_path, monkeypatch)
    report = store.create(("config-persistence",), "synthetic", {})
    folder = store.folder(report["run_id"])
    secret = tmp_path / "private" / "synthetic.txt"
    secret.parent.mkdir()
    secret.write_text("synthetic private content", encoding="utf-8")
    _hardlink(secret, folder / "foreign.log")
    with pytest.raises(ValueError, match="Dowiązanie twarde"):
        safe_child(folder, "foreign.log")
    report["artifacts"] = ["foreign.log"]
    target = tmp_path / "blocked.zip"
    with pytest.raises(ValueError, match="Dowiązanie twarde"):
        store.export_zip(report, target)
    with pytest.raises(ValueError, match="Dowiązanie twarde"):
        store.save(report)
    assert not target.exists()
    assert secret.read_text(encoding="utf-8") == "synthetic private content"


def test_tpa_export_retains_original_memory_boundary_after_env_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store(tmp_path, monkeypatch)
    report = store.create(("config-persistence",), "synthetic", {})
    private = tmp_path / "private"
    private.mkdir()
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(tmp_path / "unrelated"))
    with pytest.raises(ValueError, match="MEMORY"):
        store.export_zip(report, private / "forbidden.zip")
    assert not (private / "forbidden.zip").exists()


def test_contradictory_junit_cannot_claim_pass(tmp_path: Path) -> None:
    path = tmp_path / "junit.xml"
    path.write_text('<testsuites><testsuite><testcase name="ok"/></testsuite></testsuites>', encoding="utf-8")
    outcome, _ = junit_result(path, 5, Redactor({}))
    assert outcome["status"] == "FAIL"
    outcome, _ = junit_result(path, 0, Redactor({}))
    assert outcome["status"] == "PASS"


def test_frozen_provenance_rechecks_sidecars_after_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = tmp_path / "synthetic.sqlite3"
    snapshot.write_bytes(b"synthetic immutable artifact")
    original = chain._same_source_stamp

    def change_sidecar(before, after):
        Path(str(snapshot) + "-wal").write_bytes(b"synthetic concurrent sidecar")
        return original(before, after)

    monkeypatch.setattr(chain, "_same_source_stamp", change_sidecar)
    with pytest.raises(ValueError, match="artifact_not_frozen"):
        chain._stable_digest(snapshot, max_bytes=1024, deadline=time.monotonic() + 10)
    assert hashlib.sha256(snapshot.read_bytes()).digest() == hashlib.sha256(b"synthetic immutable artifact").digest()


def test_frozen_provenance_rejects_dangling_sidecar(tmp_path: Path) -> None:
    snapshot = tmp_path / "synthetic.sqlite3"
    snapshot.write_bytes(b"synthetic")
    try:
        Path(str(snapshot) + "-wal").symlink_to(tmp_path / "missing")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable")
    with pytest.raises(ValueError, match="artifact_not_frozen"):
        chain._stable_digest(snapshot, max_bytes=1024, deadline=time.monotonic() + 10)


def test_disabled_memory_does_not_discover_or_open_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JAZN_MEMORY_MODE", "off")
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(tmp_path / "synthetic-memory"))
    def forbidden(*args, **kwargs):
        pytest.fail("disabled MEMORY was inspected")
    monkeypatch.setattr(LivingMemoryGateway, "_candidate_native_database", staticmethod(forbidden))
    monkeypatch.setattr(evidence, "_database_metadata", forbidden)
    payload = evidence.build_active_memory_payload(
        JaznConfig(root=tmp_path), liveness={}, nonce="a" * 32, token="synthetic",
    )
    assert payload["database_observation"] == "memory_disabled"
    assert payload["database_path"] is None
    assert payload["database_metadata"] == {}
    assert payload["recall"]["state"] == "unverified"


def test_local_attestation_never_uses_environment_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    seen = []
    headers = Message()
    headers["Content-Type"] = "application/json"

    class Response(io.BytesIO):
        status = 200

        def __init__(self):
            super().__init__(b'{"synthetic":true}')
            self.headers = headers

    def opener(*handlers):
        seen.extend(handlers)
        return SimpleNamespace(open=lambda *args, **kwargs: nullcontext(Response()))

    monkeypatch.setattr(urllib.request, "build_opener", opener)
    assert evidence._fetch_attestation("http://127.0.0.1:9/active-memory-evidence", token="synthetic") == {"synthetic": True}
    proxies = [handler for handler in seen if isinstance(handler, urllib.request.ProxyHandler)]
    assert len(proxies) == 1
    # ProxyHandler.proxies exists at runtime but is not declared in typeshed.
    # Missing or nonempty configuration must still fail this security check.
    assert getattr(proxies[0], "proxies", None) == {}
    assert any(isinstance(handler, evidence._NoRedirect) for handler in seen)
