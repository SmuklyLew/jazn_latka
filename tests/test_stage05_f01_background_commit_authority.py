"""F01-D.4 CP3: actual daemon ownership and managed SQLite commit boundaries."""
from contextlib import ExitStack
from pathlib import Path
import json
import subprocess
import sys
import sqlite3
import threading
from typing import Any, Sequence

import pytest

from latka_jazn.core.background_execution_authority import (
    BackgroundAuthorityDenied, background_commit_guard, check_background_authority,
)
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.dream_sandbox import DreamSandbox
from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.memory.memory_sync_contracts import MemorySyncBatch, MemorySyncReceipt, MemorySyncMode
from latka_jazn.memory.memory_sync_materializer import MemorySyncEventMaterializer
from test_memory_cloud_sync import _stage_runtime_event, _worker
from test_rest_cycle_controller import _seed
from test_stage05_f01_daemon_execution_generation_fence import _wait_for
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from test_stage05_f01_execution_settlement_fence import _server


@pytest.mark.parametrize("kind", ["rest", "memory_sync"])
def test_revocation_before_commit_rolls_back_real_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        issuer = server._background_authority
        path = (server.config.rest_cycle_db_path if kind == "rest"
                else server.config.memory_tier_db_path)
        store_type = RestCycleStore if kind == "rest" else MemoryTierStore
        table = "rest_meta" if kind == "rest" else "memory_store_meta"
        with store_type(path) as store:
            with issuer.scope(kind, resources=(path,)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                    with store.transaction():
                        store.con.execute(f"INSERT INTO {table}(key,value) VALUES('cp3_probe','test')")
                        issuer.revoke(kind)
                assert store.con.execute(f"SELECT value FROM {table} WHERE key='cp3_probe'").fetchone() is None
            previous = json.loads(issuer._path(kind).read_text(encoding="utf-8"))
            assert previous["state"] == "revoked"
            with issuer.scope(kind, resources=(path,)):
                with store.transaction():
                    store.con.execute(f"INSERT INTO {table}(key,value) VALUES('cp3_probe','test')")
            settled = json.loads(issuer._path(kind).read_text(encoding="utf-8"))
            assert settled["state"] == "settled"
            assert settled["generation"] > previous["generation"]
            assert settled["operation_id"] != previous["operation_id"]
            assert store.con.execute(f"SELECT value FROM {table} WHERE key='cp3_probe'").fetchone()[0] == "test"
            assert store.con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not store.con.execute("PRAGMA foreign_key_check").fetchall()


def test_rest_maintenance_scope_cannot_write_memory_tier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        rest_path = server.config.rest_cycle_db_path
        memory_path = server.config.memory_tier_db_path
        with pytest.raises(BackgroundAuthorityDenied, match="background_resource_denied"):
            with server._background_authority.scope("rest_maintenance", resources=(memory_path,)):
                pytest.fail("issued unrestricted maintenance grant")
        with MemoryTierStore(memory_path) as store:
            with server._background_authority.scope("rest_maintenance", resources=(rest_path,)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_resource_denied"):
                    with store.transaction():
                        pytest.fail("maintenance scope reached memory write")
            assert store.con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_recovery_latch_blocks_forced_background_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        server._chat_execution_recovery_required = True
        with pytest.raises(BackgroundAuthorityDenied, match="background_execution_blocked"):
            with server._background_authority.scope("memory_sync", resources=(server.config.memory_tier_db_path,)):
                pytest.fail("latched daemon issued grant")


_TAKEOVER = """
from pathlib import Path
import sys
from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_daemon import JaznDaemonServer, JaznDaemonHandler
root = Path(sys.argv[1])
config = JaznConfig(root=root, memory_mode="off")
config.rest_cycle_enabled = False
server = JaznDaemonServer(("127.0.0.1", 0), JaznDaemonHandler, config=config,
    marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
    hard_worker_process_isolation=False, bootstrap_background_owner=True)
try:
    assert server._chat_authority_claimed
finally:
    server.close_sessions()
    server.server_close()
"""


def test_real_successor_denies_background_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        path = server.config.memory_tier_db_path
        issuer = server._background_authority
        with MemoryTierStore(path) as store:
            with issuer.scope("memory_sync", resources=(path,)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_owner_unverified"):
                    with store.transaction():
                        store.con.execute("INSERT INTO memory_store_meta(key,value) VALUES('cp3_stale','test')")
                        result = subprocess.run([sys.executable, "-X", "utf8", "-c",
                                                 _TAKEOVER, str(tmp_path)], timeout=40, check=False)
                        assert result.returncode == 0
                        ledger = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
                        assert ledger["execution_daemon_instance_id"] != server.daemon_instance_id
                assert store.con.execute("SELECT value FROM memory_store_meta WHERE key='cp3_stale'").fetchone() is None
            assert store.con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not store.con.execute("PRAGMA foreign_key_check").fetchall()


def test_background_grant_denies_changed_witness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        issuer = server._background_authority
        with issuer.scope("memory_sync", resources=(server.config.memory_tier_db_path,)):
            before = server._chat_ledger_guard_path.read_bytes()
            try:
                server._chat_ledger_guard_path.write_text("{}", encoding="utf-8")
                with pytest.raises(BackgroundAuthorityDenied, match="background_owner_unverified"):
                    check_background_authority()
            finally:
                server._chat_ledger_guard_path.write_bytes(before)


def test_scoped_transaction_rejects_body_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        path = server.config.memory_tier_db_path
        with MemoryTierStore(path) as store:
            with server._background_authority.scope("memory_sync", resources=(path,)):
                with pytest.raises(sqlite3.DatabaseError):
                    with store.transaction():
                        store.con.execute("INSERT INTO memory_store_meta(key,value) VALUES('cp3_raw','test')")
                        store.con.commit()
            assert store.con.execute("SELECT value FROM memory_store_meta WHERE key='cp3_raw'").fetchone() is None

def test_rest_controller_discards_scene_after_user_activity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        controller = server.rest_cycle_controller
        assert controller is not None
        _seed(server.config)
        entered, release = threading.Event(), threading.Event()

        def slow_generator(_prompt: Any, _items: Any) -> str:
            entered.set()
            assert release.wait(20)
            return "Synthetic scene generated after user activity."

        controller.dream = DreamSandbox(server.config, generator=slow_generator)
        results: list[dict[str, Any] | None] = []
        worker = threading.Thread(target=lambda: results.append(controller.tick(force=True)))
        worker.start()
        try:
            assert entered.wait(15)
            controller.note_user_activity()
            release.set()
            worker.join(20)
            assert not worker.is_alive()
            assert len(results) == 1 and results[0] is not None
            assert results[0]["status"] == "authority_revoked"
            assert controller.store.con.execute("SELECT COUNT(*) FROM dream_scenes").fetchone()[0] == 0
            assert controller.store.con.execute("SELECT status FROM rest_cycles").fetchone()[0] == "failed"
            assert controller.store.con.execute("SELECT status FROM rest_episodes").fetchone()[0] == "interrupted"
            report = controller.wake_reports.load_latest_verified()
            assert report["rest_continuity_status"] == "rest_partial"
            assert report["dream_scene_count"] == 0
        finally:
            release.set()
            worker.join(20)


def test_sync_revocation_after_remote_commit_keeps_exact_envelope_without_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        issuer = server._background_authority
        path = server.config.memory_tier_db_path
        with MemoryTierStore(path) as store:
            event_id, _ = _stage_runtime_event(store)

        class RevokedAfterSend(InMemoryMemorySyncBackend):
            def push_events(self, batch: MemorySyncBatch) -> Sequence[MemorySyncReceipt]:
                receipts = super().push_events(batch)
                issuer.revoke("memory_sync")
                return receipts

        backend = RevokedAfterSend()
        with issuer.scope("memory_sync", resources=(path,)):
            with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                _worker(path, backend).sync_once()
        assert backend.status(stream_id="stream-1").remote_seq == 1
        remote = backend.pull_events(stream_id="stream-1", after_remote_seq=0)[0][1]
        with MemoryTierStore(path) as store:
            assert store.get_sync_envelope(event_id) == remote
            assert store.stats()["memory_sync_receipts"] == 0
            assert store.con.execute("SELECT status FROM memory_outbox WHERE event_id=?", (event_id,)).fetchone()[0] == "processing"
            assert store.validate()["ok"] is True


def test_sync_revocation_after_materialization_is_not_data_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        issuer = server._background_authority
        path = server.config.memory_tier_db_path
        source = tmp_path / "synthetic_source.sqlite3"
        backend = InMemoryMemorySyncBackend()
        with MemoryTierStore(source) as store:
            _, short_id = _stage_runtime_event(store)
        assert _worker(source, backend).sync_once().push_accepted == 1
        original = MemorySyncEventMaterializer._apply_in_transaction

        def revoke_after_domain_write(self: MemorySyncEventMaterializer, **kwargs: Any) -> Any:
            result = original(self, **kwargs)
            issuer.revoke("memory_sync")
            return result

        monkeypatch.setattr(MemorySyncEventMaterializer, "_apply_in_transaction", revoke_after_domain_write)
        with issuer.scope("memory_sync", resources=(path,)):
            with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                _worker(path, backend, mode=MemorySyncMode.PUSH_PULL, device="device-b").sync_once()
        with MemoryTierStore(path) as store:
            assert store.get_record(short_id) is None
            assert store.stats()["memory_sync_conflicts"] == 0
            cursor = store.sync_cursor()
            assert cursor is not None and cursor.remote_seq == 0
            assert len(store.pending_inbox()) == 1
            assert store.validate()["ok"] is True


_COMMIT_FIRST = """
from pathlib import Path
import sqlite3
import sys
import time
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard
root = Path(sys.argv[1])
ledger = root / "workspace_runtime" / "daemon_chat_jobs.json"
try:
    with runtime_sqlite_write_guard(ledger, timeout_ms=300):
        raise AssertionError("ledger fence not held at commit boundary")
except sqlite3.OperationalError as exc:
    if "timeout" not in str(exc).lower():
        raise
(root / "cp3-transfer-blocked").touch()
deadline = time.monotonic() + 30
while not (root / "cp3-transfer-release").exists():
    if time.monotonic() > deadline:
        raise TimeoutError("commit release")
    time.sleep(0.01)
""" + _TAKEOVER


def test_commit_first_serializes_real_owner_transfer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        issuer = server._background_authority
        path = server.config.memory_tier_db_path
        with MemoryTierStore(path) as store:
            with issuer.scope("memory_sync", resources=(path,)):
                child: subprocess.Popen[bytes] | None = None
                try:
                    with ExitStack() as fence:
                        with store.transaction():
                            store.con.execute("INSERT INTO memory_store_meta(key,value) VALUES('cp3_first','test')")
                            fence.enter_context(background_commit_guard(path, require_resource=True))
                            child = subprocess.Popen([sys.executable, "-X", "utf8", "-c",
                                                      _COMMIT_FIRST, str(tmp_path)])
                            _wait_for(tmp_path / "cp3-transfer-blocked")
                        # The managed transaction has committed while transfer
                        # remains fenced. Release the ledger before takeover.
                    (tmp_path / "cp3-transfer-release").touch()
                    assert child is not None and child.wait(timeout=40) == 0
                    assert store.con.execute("SELECT value FROM memory_store_meta WHERE key='cp3_first'").fetchone()[0] == "test"
                    with pytest.raises(BackgroundAuthorityDenied, match="background_owner_unverified"):
                        with store.transaction():
                            pytest.fail("superseded daemon began another transaction")
                finally:
                    if child is not None and child.poll() is None:
                        (tmp_path / "cp3-transfer-release").touch()
                        child.terminate()
                        child.wait(timeout=15)
