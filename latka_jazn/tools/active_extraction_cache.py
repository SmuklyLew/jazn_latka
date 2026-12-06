from __future__ import annotations

"""v16 activation adapter for the single canonical runtime workspace.

The v15 implementation remains byte-for-byte available in
``_active_extraction_cache_impl``.  Public API is re-exported here, while marker
writes first migrate any historical per-version ``workspace_runtime`` into the
host-level singleton.  This keeps bootstrap, daemon startup and memory attach on
one activation contract without duplicating their callers.
"""

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from latka_jazn.core import daemon_handoff
from latka_jazn.core.runtime_root import migrate_legacy_runtime_workspace
from latka_jazn.tools import _active_extraction_cache_impl as _impl
from latka_jazn.tools._active_extraction_cache_impl import *  # noqa: F401,F403


def _durable_replace(staged: Path, destination: Path, payload: bytes) -> None:
    with staged.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staged, destination)
    if os.name == "posix":
        directory = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def publish_reload_target(
    root: Path, *, marker_output: Path, previous_marker: bytes | None, action: str,
    grant: daemon_handoff.LaunchGrant | None = None, observation: dict[str, Any] | None = None,
    expected_instance: str = "", host: str = "", port: int = 0,
) -> dict[str, Any]:
    marker_path = _impl.resolve_active_runtime_marker_path(root, marker_output)
    previous = previous_marker
    if previous is None:
        if grant is not None or marker_path.exists():
            raise ValueError("handoff_predecessor_changed")
        return write_active_runtime_marker(root, marker_output=marker_path, action=action)
    migration = migrate_legacy_runtime_workspace(root)
    # The existing marker selects the incumbent root. Prepare the replacement
    # at a private sibling location so the public path keeps naming it.
    with TemporaryDirectory(dir=marker_path.parent, prefix=".daemon-handoff-") as directory:
        stage = Path(directory)
        marker = _impl.write_active_runtime_marker(root, marker_output=stage / marker_path.name, action=action)
        if marker.get("active_root") != str(root.resolve()) or marker.get("runtime_root_valid") is not True:
            raise ValueError("handoff_target_marker_unverified")
        if marker_path.read_bytes() != previous:
            raise ValueError("handoff_predecessor_changed")
        digest = hashlib.sha256(previous).hexdigest()
        archive = marker_path.with_name(marker_path.name + ".predecessor")
        _durable_replace(stage / "previous", archive, previous)
        marker.update(marker_output=str(marker_path), predecessor_sha256=digest)
        if grant is not None:
            daemon_handoff.issue(marker_path, marker, previous, observation or {}, grant, host, port, expected_instance)
        payload = json.dumps(marker, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        if marker_path.read_bytes() != previous:
            raise ValueError("handoff_predecessor_changed")
        _durable_replace(stage / "publication", marker_path, payload)
        marker["runtime_workspace_migration"] = migration
        marker["single_canonical_runtime_workspace"] = True
        return marker


def write_active_runtime_marker(
    root: Path,
    *,
    source_zip: Path | None = None,
    marker_output: Path | None = None,
    action: str = "reuse_existing_unpacked_folder",
) -> dict[str, Any]:
    """Migrate legacy mutable state, then publish the singleton active marker."""

    migration = migrate_legacy_runtime_workspace(Path(root))
    marker = _impl.write_active_runtime_marker(
        root,
        source_zip=source_zip,
        marker_output=marker_output,
        action=action,
    )
    marker["runtime_workspace_migration"] = migration
    marker["single_canonical_runtime_workspace"] = True
    return marker
