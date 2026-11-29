"""F01-D.4: transactional inbox, immutable envelope and leased ingest."""
from dataclasses import replace
from pathlib import Path
import hashlib

import pytest

from latka_jazn.memory.memory_cloud_gateway import (
    InMemoryMemoryCloudRepository, MemoryCloudGatewayService, MemoryCloudRepositoryError,
)
from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.memory.memory_sync_contracts import MemorySyncBatch, MemorySyncContractError
from latka_jazn.memory.memory_sync_materializer import MemorySyncEventMaterializer
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from test_memory_cloud_gateway import wire_event
from test_memory_cloud_sync import _stage_runtime_event, _worker


def test_inbox_materialization_failure_rolls_back_domain_and_cursor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = InMemoryMemorySyncBackend()
    source = tmp_path / "source.sqlite3"
    with MemoryTierStore(source) as store:
        _, short_id = _stage_runtime_event(store)
    assert _worker(source, backend).sync_once().push_accepted == 1
    seq, event = backend.pull_events(stream_id="stream-1", after_remote_seq=0)[0]
    worker = _worker(source, backend)
    payload = worker.crypto.decrypt_event(event, key_provider=worker.key_provider)
    with MemoryTierStore(tmp_path / "target.sqlite3") as store:
        store.configure_sync_identity(stream_id="stream-1", device_id="device-b")
        store.store_inbox_event(remote_seq=seq, event=event)
        materializer = MemorySyncEventMaterializer(store)
        original = MemorySyncEventMaterializer._apply_in_transaction

        def fail(self: MemorySyncEventMaterializer, **kwargs):
            result = original(self, **kwargs)
            assert result.applied
            raise RuntimeError("fault after domain write")

        with monkeypatch.context() as fault:
            fault.setattr(MemorySyncEventMaterializer, "_apply_in_transaction", fail)
            with pytest.raises(RuntimeError, match="fault after domain write"):
                materializer.apply_inbox_event(remote_seq=seq, event=event, payload=payload)
        assert store.get_record(short_id) is None
        assert store.stats()["memory_records"] == 0
        cursor = store.sync_cursor()
        assert cursor is not None and cursor.remote_seq == 0
        assert store.pending_inbox() == [(seq, event)]
        assert materializer.apply_inbox_event(remote_seq=seq, event=event, payload=payload).applied
        assert not materializer.apply_inbox_event(remote_seq=seq, event=event, payload=payload).applied
        store.mark_inbox_conflict(remote_seq=seq, event_id=event.event_id,
                                  conflict_type="late_failure", details={})
        assert store.stats()["memory_sync_conflicts"] == 0
        assert store.stats()["memory_records"] == 2
        assert store.stats()["memory_outbox"] == 0
        cursor = store.sync_cursor()
        assert cursor is not None and cursor.remote_seq == seq
        assert store.validate()["ok"] is True


def test_failed_envelope_builder_does_not_consume_sequence(tmp_path: Path) -> None:
    event = wire_event()
    with MemoryTierStore(tmp_path / "memory.sqlite3") as store:
        store.configure_sync_identity(stream_id=event.stream_id, device_id=event.device_id)

        def fail(reservation):
            assert reservation.device_seq == 1
            raise RuntimeError("encryption fault")

        with pytest.raises(RuntimeError, match="encryption fault"):
            store.prepare_sync_envelope(event_id=event.event_id, stream_id=event.stream_id,
                                        device_id=event.device_id, build=fail)
        assert store.get_sync_envelope(event.event_id) is None
        assert store.prepare_sync_envelope(
            event_id=event.event_id, stream_id=event.stream_id, device_id=event.device_id,
            build=lambda reservation: replace(event, device_seq=reservation.device_seq),
        ) == event
        assert store.prepare_sync_envelope(
            event_id=event.event_id, stream_id=event.stream_id, device_id=event.device_id, build=fail,
        ) == event
        assert store.stats()["memory_sync_envelopes"] == 1
        assert store.validate()["ok"] is True


def test_late_outbox_failure_cannot_resurrect_acknowledged_event(tmp_path: Path) -> None:
    path = tmp_path / "source.sqlite3"
    backend = InMemoryMemorySyncBackend()
    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    assert _worker(path, backend).sync_once().push_accepted == 1
    with MemoryTierStore(path) as store:
        store.fail_outbox_with_backoff(event_id, error="late_error", delay_seconds=1)
        assert store.con.execute("SELECT status FROM memory_outbox WHERE event_id=?", (event_id,)).fetchone()[0] == "processed"
        assert store.stats()["memory_sync_receipts"] == 1


def test_gateway_ingest_checks_lease_at_resource_after_revocation() -> None:
    repo = InMemoryMemoryCloudRepository()
    token = "synthetic-token"
    digest = hashlib.sha256(token.encode()).hexdigest()
    event = wire_event()
    batch = MemorySyncBatch((event,))
    repo.acquire_writer_lease(stream_id=event.stream_id, device_id=event.device_id,
                              lease_token_sha256=digest, ttl_seconds=60)
    assert repo.validate_writer_lease(stream_id=event.stream_id, device_id=event.device_id,
                                      lease_token_sha256=digest)
    assert repo.release_writer_lease(stream_id=event.stream_id, device_id=event.device_id,
                                     lease_token_sha256=digest)
    successor = "b" * 64
    repo.acquire_writer_lease(stream_id=event.stream_id, device_id="successor",
                              lease_token_sha256=successor, ttl_seconds=60)
    service = MemoryCloudGatewayService(repository=repo, require_writer_lease=True)
    with pytest.raises(MemoryCloudRepositoryError, match="writer lease"):
        service.push_events(batch.to_dict(), writer_lease_token=token)
    assert repo.status(event.stream_id).remote_seq == 0
    with pytest.raises(MemoryCloudRepositoryError, match="writer lease"):
        repo.ingest(batch, writer_lease_token_sha256=digest)
    assert repo.status(event.stream_id).remote_seq == 0
