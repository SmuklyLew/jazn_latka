"""Opt-in local memory. No importing, scanning or upgrading legacy folders."""
from pathlib import Path

MARKER = "JAZN_LOCAL_MEMORY.json"
SIGNATURE = b'{"schema":"jazn_local_memory/v1"}\n'
SESSIONS = "jazn_sessions_v1"


def check_path(path: Path) -> None:
    if (not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts
            or any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                   for p in (path, *path.parents))):
        raise ValueError("MEMORY wymaga lokalnej ścieżki bez przekierowań.")


def is_profile(folder: Path, *, verify_schema: bool = False) -> bool:
    marker = folder / MARKER
    if not marker.exists() and not marker.is_symlink() and not (folder / SESSIONS).exists():
        return False
    from .runtime_memory_install import DEFAULT_TIER_DB

    db = folder / DEFAULT_TIER_DB
    for path in (marker, db, folder / SESSIONS / "conversation_state",
                 folder / SESSIONS / "runtime_sessions", folder / SESSIONS / "runtime_session_state.json"):
        check_path(path)
    if (not marker.is_file() or marker.stat().st_size != len(SIGNATURE)
            or marker.read_bytes() != SIGNATURE or not db.is_file()
            or not (folder / SESSIONS).is_dir()):
        raise ValueError("Niekompletna pamięć lokalna. Wskaż oryginalny folder MEMORY.")
    with db.open("rb") as handle:
        if handle.read(16) != b"SQLite format 3\x00":
            raise ValueError("Nieprawidłowa baza MEMORY.")
    if verify_schema:
        from .database_identity import inspect_memory_database
        identity = inspect_memory_database(db)
        if identity["kind"] != "transactional" or not identity["ready"]:
            raise ValueError("Nie można potwierdzić schematu pamięci lokalnej.")
    return True


def create_profile(folder: Path) -> None:
    from .memory_tier_store import MemoryTierStore
    from .runtime_memory_install import DEFAULT_TIER_DB

    check_path(folder)
    folder.mkdir(mode=0o700, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Nowa pamięć wymaga pustego folderu.")
    db = folder / DEFAULT_TIER_DB
    (folder / "sqlite").mkdir(mode=0o700)
    db.parent.mkdir(mode=0o700)
    with MemoryTierStore(db) as store:
        if store.validate(full=False).get("ok") is not True:
            raise ValueError("Baza MEMORY nie przeszła kontroli.")
    (folder / SESSIONS).mkdir(mode=0o700)
    with (folder / MARKER).open("xb") as handle:
        handle.write(SIGNATURE)


def session_directory(root: Path) -> Path | None:
    from .availability import build_memory_availability_status, dedicated_context_enabled

    if dedicated_context_enabled():
        return None
    status = build_memory_availability_status(root)
    folder = Path(status.memory_root)
    if status.persistent_memory_enabled and is_profile(folder):
        return folder / SESSIONS
    return None
