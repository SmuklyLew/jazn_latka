"""Local installer checkpoints. Trust the source manifest, never the saved file count."""
from __future__ import annotations

import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path
from typing import Callable

from tools import jazn_installation as layout
from tools.jazn_setup import SetupError
from latka_jazn.tools.safe_paths import validate_safe_relative_path

JOURNAL = "local_resources/python/installer-copy-v1.json"
REPAIR = "Odtwórz"
Log = Callable[[str], None]


def atomic(path: Path, data: bytes, *, replace: bool = False) -> None:
    layout._local(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            if replace:
                os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temp, path)
        elif os.name == "nt":
            temp.rename(path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def checkpoint(folder: Path, raw: bytes, count: int) -> None:
    info = dict(layout._identity(folder, raw), copied=count, stage="copy")
    atomic(folder / JOURNAL, json.dumps(info).encode(), replace=count != 0)


def pending(source: Path, folder: Path) -> bool:
    layout._local(folder)
    path = folder / JOURNAL
    layout._local(path)
    if not path.exists():
        return False
    if folder.is_relative_to(source.resolve()) or source.resolve().is_relative_to(folder):
        raise SetupError("Wznawiana kopia musi być osobna.")
    if not path.is_file() or path.stat().st_size > 8192:
        raise SetupError("Nieprawidłowy dziennik kopiowania.")
    data = json.loads(path.read_bytes())
    expected = layout._identity(folder, (source / layout.MANIFEST).read_bytes())
    if not isinstance(data, dict) or data.get("stage") != "copy" or any(
            data.get(k) != v for k, v in expected.items()):
        raise SetupError("Dziennik dotyczy innego folderu lub wydania.")
    return True


def verified_bytes(source: Path, name: str, digest: str) -> bytes:
    src = source / name
    layout._local(src)
    if not src.resolve().is_relative_to(source.resolve()):
        raise SetupError("Nieprawidłowa ścieżka w wydaniu.")
    data = src.read_bytes()
    if sha256(data).hexdigest() != digest and src.suffix.lower() in {".cmd", ".ps1", ".bat", ".psm1", ".psd1"}:
        data = data.replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != digest:
        raise SetupError("Niezgodny plik: " + name)
    return data


def matches(path: Path, digest: str) -> bool:
    layout._local(path)
    return path.is_file() and sha256(path.read_bytes()).hexdigest() == digest


def damaged(source: Path, folder: Path) -> list[str]:
    layout.check_owned(source, folder)
    rows = json.loads((source / layout.MANIFEST).read_bytes())["files"]
    return [name for row in rows if not matches(folder / (name := validate_safe_relative_path(row["path"])),
                                                row["sha256"])]


def repair(source: Path, folder: Path, approved: tuple[str, ...],
           verify: Callable[[Path], None], log: Log) -> None:
    changes = damaged(source, folder)
    if tuple(changes) != approved:
        raise SetupError("Stan plików zmienił się. Sprawdź ponownie listę napraw.")
    if not changes:
        verify(folder)
        return
    hashes = {r["path"]: r["sha256"] for r in json.loads((source / layout.MANIFEST).read_bytes())["files"]}
    backup = Path(tempfile.mkdtemp(prefix="Jazn-recovery-", dir=folder.parent))
    saved: list[tuple[Path, Path | None, str]] = []
    log("Kopia przed naprawą · " + str(backup))
    try:
        for index, name in enumerate(changes, 1):
            target = folder / name
            layout._local(target)
            original = None
            if target.exists():
                if not target.is_file() or target.stat().st_nlink != 1:
                    raise SetupError("Nie można bezpiecznie zastąpić pliku " + name)
                original = backup / name
                atomic(original, target.read_bytes())
            digest = hashes[name]
            atomic(target, verified_bytes(source, name, digest), replace=original is not None)
            saved.append((target, original, digest))
            log(f"Naprawa · {index} / {len(changes)} · {name}")
        verify(folder)
    except BaseException:
        log("Cofam zmiany plików programu.")
        for target, original, digest in reversed(saved):
            if not matches(target, digest):
                raise SetupError("Plik zmienił się w czasie naprawy. Zachowano kopię: " + str(backup))
            if original is None:
                target.unlink()
            else:
                atomic(target, original.read_bytes(), replace=True)
        raise
