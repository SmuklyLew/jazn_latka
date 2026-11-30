from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from typing import TypedDict
import hashlib
import os
import uuid

import pytest

from latka_jazn.memory import memory_cloud_gateway as gateway
from latka_jazn.memory.memory_cloud_gateway import (
    InMemoryMemoryCloudRepository, MemoryCloudRepositoryError, PostgresMemoryCloudRepository,
)
from latka_jazn.memory.memory_sync_backend import HttpMemorySyncBackend, MemorySyncBackendError
from latka_jazn.memory.memory_sync_contracts import MemorySyncBatch, MemorySyncReceiptStatus, canonical_json_bytes
from test_memory_cloud_gateway import TOKEN, running_gateway, wire_event


class _RepositoryLeaseOwner(TypedDict):
    stream_id: str
    device_id: str
    lease_token_sha256: str


class _HttpLeaseOwner(TypedDict):
    stream_id: str
    device_id: str
    lease_token: str


def test_strict_generation_is_sticky_and_stale_mutations_fail() -> None:
    repo = InMemoryMemoryCloudRepository()
    event = wire_event()
    batch = MemorySyncBatch((event,))
    owner = _RepositoryLeaseOwner(stream_id=event.stream_id, device_id=event.device_id, lease_token_sha256="a"*64)
    legacy = repo.acquire_writer_lease(**owner, ttl_seconds=60)
    assert legacy.generation == 1 and not legacy.generation_required
    assert repo.ingest(batch, writer_lease_token_sha256="a"*64)[0].status is MemorySyncReceiptStatus.ACCEPTED
    first = repo.acquire_writer_lease(**owner, ttl_seconds=60, generation_fencing=True)
    assert first.generation == 2 and first.generation_required
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        repo.acquire_writer_lease(**owner, ttl_seconds=60)
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        repo.ingest(batch, writer_lease_token_sha256="a"*64)
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        repo.ingest(batch)
    assert not repo.release_writer_lease(**owner, expected_generation=legacy.generation)
    assert repo.renew_writer_lease(**owner, ttl_seconds=60, expected_generation=first.generation).generation == first.generation
    assert repo.release_writer_lease(**owner, expected_generation=first.generation)
    second = repo.acquire_writer_lease(**owner, ttl_seconds=60, generation_fencing=True)
    assert second.generation == first.generation + 1
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        repo.renew_writer_lease(**owner, ttl_seconds=60, expected_generation=first.generation)
    assert not repo.release_writer_lease(**owner, expected_generation=first.generation)
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        repo.ingest(batch, writer_lease_token_sha256="a"*64, writer_lease_generation=first.generation)
    assert repo.ingest(batch, writer_lease_token_sha256="a"*64, writer_lease_generation=second.generation)[0].status is MemorySyncReceiptStatus.ALREADY_EXISTS
    assert repo.status(event.stream_id).remote_seq == 1


def test_expired_lease_cannot_be_renewed(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = InMemoryMemoryCloudRepository()
    owner = _RepositoryLeaseOwner(stream_id="test-stream", device_id="test-device", lease_token_sha256="a"*64)

    class Clock(datetime):
        instant = datetime(2026, 11, 30, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.instant if tz is not None else cls.instant.replace(tzinfo=None)

    monkeypatch.setattr(gateway, "datetime", Clock)
    first = repo.acquire_writer_lease(**owner, ttl_seconds=10, generation_fencing=True)
    Clock.instant += timedelta(seconds=10)
    with pytest.raises(MemoryCloudRepositoryError, match="expiry"):
        repo.renew_writer_lease(**owner, ttl_seconds=60, expected_generation=first.generation)
    second = repo.acquire_writer_lease(**owner, ttl_seconds=60, generation_fencing=True)
    assert second.generation == first.generation + 1


def test_strict_http_client_rejects_stale_epoch_even_with_same_token() -> None:
    token = "l"*48
    with running_gateway(require_writer_lease=True) as (repo, _, base):
        def client() -> HttpMemorySyncBackend:
            return HttpMemorySyncBackend(
                base.endpoint, bearer_token=TOKEN, allow_insecure_loopback=True,
                writer_lease_token=token, require_writer_lease_generation=True,
            )
        old, successor = client(), client()
        event = wire_event()
        batch = MemorySyncBatch((event,))
        owner = _HttpLeaseOwner(stream_id=event.stream_id, device_id=event.device_id, lease_token=token)
        with pytest.raises(MemorySyncBackendError, match="binding"):
            old.push_events(batch)
        first = old.acquire_writer_lease(**owner)
        assert old.push_events(batch)[0].status is MemorySyncReceiptStatus.ACCEPTED
        assert repo.release_writer_lease(
            stream_id=event.stream_id, device_id=event.device_id,
            lease_token_sha256=hashlib.sha256(token.encode()).hexdigest(),
            expected_generation=first["generation"],
        )
        second = successor.acquire_writer_lease(**owner)
        assert second["generation"] == first["generation"] + 1
        with pytest.raises(MemorySyncBackendError, match="generation"):
            old.push_events(batch)
        with pytest.raises(MemorySyncBackendError, match="generation"):
            old.renew_writer_lease(**owner)
        assert not old.release_writer_lease(**owner)["released"]
        assert successor.push_events(batch)[0].status is MemorySyncReceiptStatus.ALREADY_EXISTS


def test_strict_client_does_not_fall_back_to_legacy_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = HttpMemorySyncBackend(
        "https://example.invalid", bearer_token=TOKEN, writer_lease_token="l"*48,
        require_writer_lease_generation=True,
    )
    event = wire_event()
    monkeypatch.setattr(backend, "_request", lambda *a, **k: {
        "active": True, "stream_id": event.stream_id, "device_id": event.device_id,
    })
    with pytest.raises(MemorySyncBackendError, match="generation"):
        backend.acquire_writer_lease(stream_id=event.stream_id, device_id=event.device_id, lease_token="l"*48)
    with pytest.raises(MemorySyncBackendError, match="binding"):
        backend.push_events(MemorySyncBatch((event,)))


def test_real_postgres_generation_and_contending_writers() -> None:
    dsn = os.environ.get("JAZN_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("isolated PostgreSQL CI service not configured")
    repo = PostgresMemoryCloudRepository(dsn)
    repo.ensure_schema()
    repo.ensure_schema()  # additive migration must be repeatable
    stream = "cp7-test-" + uuid.uuid4().hex
    start = Barrier(2)

    def acquire(device: str, digest: str):
        contender = PostgresMemoryCloudRepository(dsn)
        start.wait(timeout=10)
        try:
            return contender.acquire_writer_lease(
                stream_id=stream, device_id=device, lease_token_sha256=digest, ttl_seconds=120,
                generation_fencing=True,
            )
        except MemoryCloudRepositoryError as exc:
            assert "active writer lease" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(acquire, "a", "a"*64)
        b = pool.submit(acquire, "b", "b"*64)
        winners = [state for state in (a.result(timeout=30), b.result(timeout=30)) if state is not None]
    assert len(winners) == 1
    first = winners[0]
    assert first.generation == 1 and first.generation_required
    owner = _RepositoryLeaseOwner(stream_id=stream, device_id=first.device_id, lease_token_sha256=first.device_id*64)
    prototype = wire_event(device_id=first.device_id)
    aad = prototype.aad_dict()
    aad["stream_id"] = stream
    event = replace(prototype, stream_id=stream,
                    aad_sha256=hashlib.sha256(canonical_json_bytes(aad)).hexdigest())
    batch = MemorySyncBatch((event,))
    assert repo.ingest(batch, writer_lease_token_sha256=owner["lease_token_sha256"], writer_lease_generation=first.generation)[0].status is MemorySyncReceiptStatus.ACCEPTED
    assert repo.release_writer_lease(**owner, expected_generation=first.generation)
    reopened = PostgresMemoryCloudRepository(dsn)
    second = reopened.acquire_writer_lease(**owner, ttl_seconds=120, generation_fencing=True)
    assert second.generation == 2
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        reopened.ingest(batch, writer_lease_token_sha256=owner["lease_token_sha256"], writer_lease_generation=first.generation)
    with pytest.raises(MemoryCloudRepositoryError, match="generation"):
        reopened.ingest(batch)
    assert not repo.release_writer_lease(**owner, expected_generation=first.generation)
    assert reopened.ingest(batch, writer_lease_token_sha256=owner["lease_token_sha256"], writer_lease_generation=second.generation)[0].status is MemorySyncReceiptStatus.ALREADY_EXISTS
    assert reopened.status(stream).remote_seq == 1
    assert reopened.release_writer_lease(**owner, expected_generation=second.generation)
