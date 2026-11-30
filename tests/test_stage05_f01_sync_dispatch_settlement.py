"""F01-D.4 CP6: durable send intent and exact envelope replay."""
from dataclasses import replace
from pathlib import Path
from typing import Sequence
import base64

import pytest

from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied
from latka_jazn.memory.memory_cloud_gateway import InMemoryMemoryCloudRepository
from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.memory.memory_sync_contracts import MemorySyncBatch, MemorySyncContractError, MemorySyncReceipt, MemorySyncReceiptStatus
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from test_memory_cloud_gateway import wire_event
from test_memory_cloud_sync import BASE, LostAckBackend, _stage_runtime_event, _worker
from test_stage05_f01_execution_settlement_fence import _server


def test_lost_ack_keeps_dispatch_evidence_and_settles_exact_retry(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    backend = LostAckBackend()
    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    assert _worker(path, backend).sync_once().push_failed == 1
    with MemoryTierStore(path) as store:
        intent = store.sync_dispatch_state(event_id)
        assert intent is not None and intent["state"] == "delivery_indeterminate"
        assert intent["attempt_count"] == 1
        assert intent["settled_remote_seq"] is None
        original = store.get_sync_envelope(event_id)
        assert original is not None
        store.con.execute("UPDATE memory_outbox SET available_at_utc=? WHERE event_id=?",
                          (BASE.isoformat(), event_id))
    assert _worker(path, backend).sync_once().push_replayed == 1
    with MemoryTierStore(path) as store:
        settled = store.sync_dispatch_state(event_id)
        assert settled is not None and settled["state"] == "settled"
        assert settled["attempt_count"] == 2 and settled["settled_remote_seq"] == 1
        assert settled["envelope_sha256"] == intent["envelope_sha256"]
        assert settled["first_dispatch_at_utc"] == intent["first_dispatch_at_utc"]
        assert store.get_sync_envelope(event_id) == original
        assert store.validate()["ok"] is True
        assert store.stats()["memory_sync_receipts"] == 1
    assert backend.status(stream_id="stream-1").remote_seq == 1


def test_crash_before_send_keeps_intent_and_reuses_envelope(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"

    class CrashBeforeSend(InMemoryMemorySyncBackend):
        def push_events(self, batch):
            # BaseException bypasses the worker's ordinary exception settlement.
            raise SystemExit("fault before network send")

    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    with pytest.raises(SystemExit, match="fault before network send"):
        _worker(path, CrashBeforeSend()).sync_once()
    with MemoryTierStore(path) as store:
        intent = store.sync_dispatch_state(event_id)
        assert intent is not None and intent["state"] == "delivery_indeterminate"
        envelope = store.get_sync_envelope(event_id)
        assert envelope is not None
        store.con.execute("UPDATE memory_outbox SET claimed_at_utc=? WHERE event_id=?",
                          (BASE.isoformat(), event_id))
    backend = InMemoryMemorySyncBackend()
    result = _worker(path, backend).sync_once()
    assert result.stale_claims_requeued == 1
    assert result.push_accepted == 1
    assert backend.pull_events(stream_id="stream-1", after_remote_seq=0) == ((1, envelope),)
    with MemoryTierStore(path) as store:
        settled = store.sync_dispatch_state(event_id)
        assert settled is not None and settled["state"] == "settled"
        assert settled["attempt_count"] == 2


def test_duplicate_receipts_do_not_settle_dispatch(tmp_path: Path) -> None:
    class DuplicateReceipts(InMemoryMemorySyncBackend):
        def push_events(self, batch):
            receipts = tuple(super().push_events(batch))
            return receipts + receipts

    path = tmp_path / "memory.sqlite3"
    backend = DuplicateReceipts()
    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    result = _worker(path, backend).sync_once()
    assert result.push_failed == 1 and result.push_accepted == 0
    assert "delivery_indeterminate" in (result.error or "")
    with MemoryTierStore(path) as store:
        intent = store.sync_dispatch_state(event_id)
        assert intent is not None and intent["state"] == "delivery_indeterminate"
        assert store.stats()["memory_sync_receipts"] == 0
    assert backend.status(stream_id="stream-1").remote_seq == 1


@pytest.mark.parametrize("gateway", [False, True])
def test_same_ciphertext_different_nonce_is_not_idempotent_replay(gateway: bool) -> None:
    event = wire_event()
    changed = replace(event, nonce_b64=base64.b64encode(b"x" * 24).decode("ascii"))
    if gateway:
        repository = InMemoryMemoryCloudRepository()
        push = repository.ingest
    else:
        backend = InMemoryMemorySyncBackend()
        push = backend.push_events
    assert push(MemorySyncBatch((event,)))[0].status is MemorySyncReceiptStatus.ACCEPTED
    assert push(MemorySyncBatch((changed,)))[0].status is MemorySyncReceiptStatus.REJECTED
    assert push(MemorySyncBatch((event,)))[0].status is MemorySyncReceiptStatus.ALREADY_EXISTS


def test_corrupt_envelope_hash_denies_retry_before_dispatch(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    backend = LostAckBackend()
    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    assert _worker(path, backend).sync_once().push_failed == 1
    with MemoryTierStore(path) as store:
        store.con.execute("UPDATE memory_sync_envelopes SET envelope_sha256=? WHERE event_id=?",
                          ("0" * 64, event_id))
        with pytest.raises(MemorySyncContractError, match="stored sync envelope hash mismatch"):
            store.get_sync_envelope(event_id)
        store.con.execute("UPDATE memory_outbox SET available_at_utc=? WHERE event_id=?",
                          (BASE.isoformat(), event_id))
    result = _worker(path, backend).sync_once()
    assert result.push_failed == 1
    assert "delivery_indeterminate" in (result.error or "")
    with MemoryTierStore(path) as store:
        intent = store.sync_dispatch_state(event_id)
        assert intent is not None and intent["attempt_count"] == 1
        assert intent["state"] == "delivery_indeterminate"
        assert store.stats()["memory_sync_receipts"] == 0
    assert backend.status(stream_id="stream-1").remote_seq == 1

def test_revocation_after_remote_commit_preserves_dispatch_for_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        path = server.config.memory_tier_db_path
        issuer = server._background_authority

        class RevokeAfterSend(InMemoryMemorySyncBackend):
            def push_events(self, batch: MemorySyncBatch) -> Sequence[MemorySyncReceipt]:
                receipts = super().push_events(batch)
                issuer.revoke("memory_sync")
                return receipts

        backend = RevokeAfterSend()
        with MemoryTierStore(path) as store:
            event_id, _ = _stage_runtime_event(store)
        with issuer.scope("memory_sync", resources=(path,)):
            with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                _worker(path, backend).sync_once()
        with MemoryTierStore(path) as store:
            intent = store.sync_dispatch_state(event_id)
            assert intent is not None and intent["state"] == "delivery_indeterminate"
            assert intent["attempt_count"] == 1
            assert store.stats()["memory_sync_receipts"] == 0
            assert store.get_sync_envelope(event_id) == backend.pull_events(
                stream_id="stream-1", after_remote_seq=0,
            )[0][1]
            store.con.execute("UPDATE memory_outbox SET claimed_at_utc=? WHERE event_id=?",
                              (BASE.isoformat(), event_id))
    # A new current owner can reconcile with an identical idempotent retry.
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as successor:
        with successor._background_authority.scope("memory_sync", resources=(path,)):
            # Use the same durable remote effect, without the fault hook.
            monkeypatch.setattr(backend, "push_events",
                                lambda batch: InMemoryMemorySyncBackend.push_events(backend, batch))
            result = _worker(path, backend).sync_once()
            assert result.push_replayed == 1
        with MemoryTierStore(path) as store:
            settled = store.sync_dispatch_state(event_id)
            assert settled is not None and settled["state"] == "settled"
            assert settled["attempt_count"] == 2 and settled["settled_remote_seq"] == 1
            assert store.stats()["memory_sync_receipts"] == 1
            assert store.validate()["ok"] is True
    assert backend.status(stream_id="stream-1").remote_seq == 1
