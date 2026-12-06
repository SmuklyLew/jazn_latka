"""Exercise the reload publication boundary without starting a daemon."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from latka_jazn.tools import active_extraction_cache as cache


@pytest.mark.parametrize("fail_publication", [False, True])
def test_predecessor_bytes_survive_target_publication(tmp_path, monkeypatch, fail_publication):
    root = tmp_path / "target"
    root.mkdir()
    path = tmp_path / "shared.json"
    previous = b'{"active_root":"source","daemon_status":"stopped_daemon_runtime"}\r\n'
    path.write_bytes(previous)
    monkeypatch.setattr(cache, "migrate_legacy_runtime_workspace", lambda root: {})

    def prepare(root, *, marker_output, action):
        assert path.read_bytes() == previous
        assert marker_output != path
        return {"active_root": str(root), "runtime_root_valid": True, "action": action}

    monkeypatch.setattr(cache._impl, "write_active_runtime_marker", prepare)
    replace = cache.os.replace

    def replace_checked(source, destination):
        if destination == path:
            assert path.read_bytes() == previous
            assert path.with_name(path.name + ".predecessor").read_bytes() == previous
            if fail_publication:
                raise OSError("injected replacement failure")
        replace(source, destination)

    monkeypatch.setattr(cache.os, "replace", replace_checked)
    options = dict(marker_output=path, previous_marker=previous, action="runtime_reload_target_prestart")
    if fail_publication:
        with pytest.raises(OSError, match="injected replacement failure"):
            cache.publish_reload_target(root, **options)
        assert path.read_bytes() == previous
    else:
        cache.publish_reload_target(root, **options)
        published = json.loads(path.read_bytes())
        assert Path(published["active_root"]) == root
        assert published["predecessor_sha256"] == hashlib.sha256(previous).hexdigest()
    assert path.with_name(path.name + ".predecessor").read_bytes() == previous
    assert not list(tmp_path.glob(".daemon-handoff-*"))
