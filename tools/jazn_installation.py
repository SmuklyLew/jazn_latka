"""Filesystem boundary of the desktop installer. No interpreter or service is launched here."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import sys
from typing import Callable

from latka_jazn.tools.safe_paths import validate_safe_relative_path
from tools.jazn_setup import SetupError

MANIFEST = "PACKAGE_INTEGRITY_MANIFEST.json"
RECEIPT = "local_resources/python/desktop-installation.json"


def suggested_folder() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) if os.name == "nt" else Path.home()
    return base / "Jazn"


def _local(path: Path) -> None:
    if (not path.is_absolute() or path == path.parent or ".." in path.parts
            or (os.name == "nt" and path.drive.startswith("\\\\"))):
        raise SetupError("Wybierz pełną ścieżkę do osobnego folderu na dysku lokalnym.")
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise SetupError("Ścieżka zawiera przekierowanie. Wybierz zwykły folder.")


def target_check(source: Path, folder: Path, previous: Path | None = None) -> None:
    _local(folder)
    for other in (source, previous):
        if other and (folder.is_relative_to(other.resolve()) or other.resolve().is_relative_to(folder)):
            raise SetupError("Wybierz folder oddzielny od źródła i poprzedniej instalacji.")
    if folder.exists():
        raise SetupError("Ten folder już istnieje. Wybierz nową nazwę lub wznów istniejącą instalację.")
    if not folder.parent.is_dir() or not os.access(folder.parent, os.W_OK):
        raise SetupError("Wybierz istniejący katalog nadrzędny z prawem zapisu.")
    files = json.loads((source / MANIFEST).read_bytes())["files"]
    required = sum(int(f.get("size_bytes", 0)) for f in files)
    if shutil.disk_usage(folder.parent).free < required:
        raise SetupError("Za mało miejsca na pliki SYSTEMU. Wybierz inny dysk.")


def _identity(folder: Path, manifest: bytes) -> dict[str, str]:
    return {"schema": "jazn_desktop/v1", "folder": str(folder.resolve()),
            "manifest": sha256(manifest).hexdigest()}


def register(folder: Path, manifest: bytes) -> None:
    receipt = folder / RECEIPT
    _local(receipt)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("x", encoding="utf-8") as file:
        json.dump(_identity(folder, manifest), file)


def check_owned(source: Path, folder: Path) -> None:
    """Maintenance is restricted to copies made from this exact release."""
    _local(folder)
    if folder.is_relative_to(source.resolve()) or source.resolve().is_relative_to(folder):
        raise SetupError("Ta operacja wymaga oddzielnej kopii instalatora.")
    raw = (source / MANIFEST).read_bytes()
    receipt = folder / RECEIPT
    _local(receipt)
    _local(folder / MANIFEST)
    if (not receipt.is_file() or receipt.stat().st_size > 8192
            or not (folder / MANIFEST).is_file() or (folder / MANIFEST).read_bytes() != raw
            or json.loads(receipt.read_bytes()) != _identity(folder, raw)):
        raise SetupError("Brak zgodnej instalacji. Użyj kopii instalatora z tej samej wersji.")


def remove_program(source: Path, folder: Path, log: Callable[[str], None]) -> None:
    """Remove only unmodified, explicitly listed application files. Never recursively delete."""
    check_owned(source, folder)
    files = json.loads((source / MANIFEST).read_bytes())["files"]
    paths: list[Path] = []
    for row in files:
        name = validate_safe_relative_path(row["path"])
        item = folder / name
        _local(item)
        if not item.is_file() or sha256(item.read_bytes()).hexdigest() != row["sha256"]:
            raise SetupError("Wykryto brak lub zmianę pliku. Zachowano instalację: " + name)
        paths.append(item)
    log("Usuwam zweryfikowane pliki programu. Zachowuję dane i biblioteki.")
    for item in [*paths, folder / MANIFEST, folder / RECEIPT]:
        _local(item)
        item.unlink()
    for parent in sorted({p for item in paths for p in item.parents if p.is_relative_to(folder)
                          and p != folder}, key=lambda p: len(p.parts), reverse=True):
        if not any(parent.iterdir()):
            parent.rmdir()


def computer() -> list[tuple[str, str]]:
    """Read-only hardware inventory. Missing data is unknown, never a compatibility score."""
    ram = 0
    cpu = platform.processor() or platform.machine()
    gpu = "Nie wykryto"
    if sys.platform == "win32":
        import ctypes
        import winreg
        try:
            kb = ctypes.c_ulonglong()
            if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):
                ram = kb.value * 1024
        except (AttributeError, OSError):
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                cpu = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip() or cpu
        except OSError:
            pass
        if not ram:
            status = ctypes.create_string_buffer(64)
            ctypes.c_uint.from_buffer(status).value = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(status):
                ram = ctypes.c_ulonglong.from_buffer(status, 8).value
        cards: list[str] = []
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\DirectX") as dx:
                for i in range(winreg.QueryInfoKey(dx)[0]):
                    try:
                        with winreg.OpenKey(dx, winreg.EnumKey(dx, i)) as adapter:
                            name = str(winreg.QueryValueEx(adapter, "Description")[0])
                            size = int(winreg.QueryValueEx(adapter, "DedicatedVideoMemory")[0])
                            if name and size > 0 and size < 2**50:
                                cards.append(f"{name} · {size / 2**30:.1f} GiB VRAM (DirectX)")
                    except (OSError, ValueError, TypeError):
                        continue
        except OSError:
            pass
        if cards:
            gpu = " / ".join(dict.fromkeys(cards))
    else:
        try:
            ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError, AttributeError):
            pass
    return [("System", f"{platform.system()} {platform.release()} · {platform.machine()}"),
            ("Procesor", f"{cpu} · {os.cpu_count() or '?'} wątków"),
            ("Pamięć RAM", f"{ram / 2**30:.1f} GiB" if ram > 0 else "Brak danych"),
            ("Grafika", gpu), ("Python", platform.python_version())]
