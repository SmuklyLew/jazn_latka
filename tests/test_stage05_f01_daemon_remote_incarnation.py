from __future__ import annotations

from pathlib import Path

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied
from latka_jazn.memory.memory_sync_backend import MemorySyncBackendError
from latka_jazn.memory.memory_sync_contracts import MemorySyncBatch, MemorySyncReceiptStatus
from latka_jazn.memory.memory_sync_runtime import MemorySyncRuntime
from test_memory_cloud_gateway import TOKEN, running_gateway, wire_event
from test_stage05_f01_execution_settlement_fence import _server


def _configure(config: JaznConfig, endpoint: str) -> None:
    config.memory_sync_mode = "push_pull"
    config.memory_sync_endpoint = endpoint
    config.memory_sync_stream_id = "stream-1"
    config.memory_sync_device_id = "device-1"
    config.memory_sync_bearer_token_env = "CP8_TEST_BEARER"
    config.memory_sync_writer_lease_token_env = "CP8_TEST_WRITER"
    config.memory_sync_writer_lease_enabled = True
    config.memory_sync_allow_loopback_http = True


def test_daemon_factory_binds_runtime_and_refuses_unscoped_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        controller = server.memory_sync_controller
        assert controller is not None
        runtime = controller.sync_runtime
        assert isinstance(runtime, MemorySyncRuntime)
        assert runtime.daemon_instance_id == server.daemon_instance_id
        _configure(server.config, "http://127.0.0.1:1")
        bound = MemorySyncRuntime(server.config, daemon_instance_id=server.daemon_instance_id)
        with pytest.raises(BackgroundAuthorityDenied, match="background_memory_sync_instance_required"):
            bound.sync_once()


def test_distinct_daemon_incarnations_cannot_share_live_remote_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CP8_TEST_BEARER", TOKEN)
    monkeypatch.setenv("CP8_TEST_WRITER", "s"*48)
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    with running_gateway(require_writer_lease=True) as (_, _, base):
        with _server(tmp_path / "first", monkeypatch, bootstrap_background_owner=True) as first:
            with _server(tmp_path / "second", monkeypatch, bootstrap_background_owner=True) as second:
                _configure(first.config, base.endpoint)
                _configure(second.config, base.endpoint)
                a = MemorySyncRuntime(first.config, daemon_instance_id=first.daemon_instance_id)
                b = MemorySyncRuntime(second.config, daemon_instance_id=second.daemon_instance_id)
                event = wire_event()
                batch = MemorySyncBatch((event,))
                with first._background_authority.scope("memory_sync", resources=(first.config.memory_tier_db_path,)):
                    with pytest.raises(BackgroundAuthorityDenied, match="background_memory_sync_instance_required"):
                        b.sync_once()
                    a._check_execution_authority()
                    client_a = a.build_backend()
                    token_a = client_a.writer_lease_token
                    assert token_a and token_a != "s"*48
                    assert a.build_backend().writer_lease_token == token_a
                    # A second runtime object must not regain the original credential
                    # even if it is mistakenly given the same instance identifier.
                    same_id = MemorySyncRuntime(first.config, daemon_instance_id=first.daemon_instance_id)
                    assert same_id.build_backend().writer_lease_token != token_a
                    grant_a = client_a.acquire_writer_lease(
                        stream_id=event.stream_id, device_id=event.device_id, lease_token=token_a,
                    )
                    assert client_a.push_events(batch)[0].status is MemorySyncReceiptStatus.ACCEPTED
                with second._background_authority.scope("memory_sync", resources=(second.config.memory_tier_db_path,)):
                    b._check_execution_authority()
                    client_b = b.build_backend()
                    token_b = client_b.writer_lease_token
                    assert token_b and token_b != token_a and token_b != "s"*48
                    with pytest.raises(MemorySyncBackendError, match="active writer lease"):
                        client_b.acquire_writer_lease(
                            stream_id=event.stream_id, device_id=event.device_id, lease_token=token_b,
                        )
                with first._background_authority.scope("memory_sync", resources=(first.config.memory_tier_db_path,)):
                    assert client_a.release_writer_lease(
                        stream_id=event.stream_id, device_id=event.device_id, lease_token=token_a,
                    )["released"]
                with second._background_authority.scope("memory_sync", resources=(second.config.memory_tier_db_path,)):
                    grant_b = client_b.acquire_writer_lease(
                        stream_id=event.stream_id, device_id=event.device_id, lease_token=token_b,
                    )
                    assert grant_b["generation"] == grant_a["generation"] + 1
                    with pytest.raises(MemorySyncBackendError, match="generation"):
                        client_a.push_events(batch)
                    assert client_b.push_events(batch)[0].status is MemorySyncReceiptStatus.ALREADY_EXISTS
