"""Jaźń desktop installer. Run py install.py from a complete SYSTEM checkout."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
FLAGS = ["-I", "-B", "-X", "utf8"]
PROBE = """
import os, platform, struct, sys
def stop(reason):
    print(reason)
    sys.exit(1)
if (sys.implementation.name != 'cpython' or not (3, 12) <= sys.version_info[:2] <= (3, 14)
    or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64')
    or sys.prefix != sys.base_prefix):
    stop('Wymagany bazowy CPython 3.12-3.14 x64.')
try:
    import ensurepip, venv, pip
except ImportError:
    stop('Brak venv, ensurepip lub pip.')
try:
    import tkinter
    tkinter.Tcl()
except Exception:
    stop('Brak dzialajacego Tcl/Tk.')
sys.path.insert(0, os.getcwd())
try:
    from tools.jazn_wizard import Wizard
except Exception as exc:
    stop('Import kreatora: ' + type(exc).__name__ + ' ' + str(getattr(exc, 'name', '') or ''))
if os.name == 'nt' and 'check' in sys.argv:
    try:
        app = Wizard()
        app.window.withdraw()
        app.window.update_idletasks()
        app.window.destroy()
    except Exception as exc:
        stop('Okno Tk: ' + type(exc).__name__)
print('%d.%d' % sys.version_info[:2])
"""
LAUNCH = """import os, sys
sys.path.insert(0, os.getcwd())
from tools.jazn_installer import main
main()
"""


def candidates() -> Iterator[Path]:
    if os.environ.get("PYTHON"):
        yield Path(os.environ["PYTHON"])
        return
    if os.environ.get("pythonLocation"):
        yield Path(os.environ["pythonLocation"]) / ("python.exe" if os.name == "nt" else "bin/python")
    yield Path(getattr(sys, "_base_executable", None) or sys.executable)
    if sys.platform == "win32":
        import winreg
        for version in ("3.14", "3.13", "3.12"):
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, rf"Software\Python\PythonCore\{version}\InstallPath",
                                        0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                        try:
                            yield Path(winreg.QueryValueEx(key, "ExecutablePath")[0])
                        except FileNotFoundError:
                            yield Path(winreg.QueryValueEx(key, "")[0]) / "python.exe"
                except (OSError, TypeError):
                    continue
            # A packaged host may redirect LOCALAPPDATA. Look next to the
            # running Python Manager runtime, still subject to the full probe.
            base = Path(getattr(sys, "_base_executable", None) or sys.executable).parent
            if base.name.lower().startswith("pythoncore-") and base.parent.name.lower() == "python":
                yield base.parent / f"pythoncore-{version}-64" / "python.exe"
            folder = "Python" + version.replace(".", "")
            if os.environ.get("LOCALAPPDATA"):
                local = Path(os.environ["LOCALAPPDATA"])
                yield local / "Programs" / "Python" / folder / "python.exe"
                yield local / "Python" / f"pythoncore-{version}-64" / "python.exe"
            if os.environ.get("ProgramFiles"):
                yield Path(os.environ["ProgramFiles"]) / folder / "python.exe"


def select(check: bool, env: dict[str, str]) -> tuple[Path | None, str]:
    seen: set[Path] = set()
    reasons: list[str] = []
    for path in candidates():
        try:
            if not path.is_absolute() or (os.name == "nt" and path.drive.startswith("\\\\")):
                continue
            exe = path.resolve(strict=True)
            if exe in seen or ROOT in exe.parents or not exe.is_file():
                continue
            if os.name == "nt" and (exe.name.lower() != "python.exe" or
                                    {"windowsapps", "pymanager"}.intersection(p.lower() for p in exe.parts)):
                continue
            seen.add(exe)
            result = subprocess.run([str(exe), *FLAGS, "-c", PROBE, "check" if check else "start"],
                                    cwd=ROOT, env=env, capture_output=True, timeout=20)
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            continue
        detail = result.stdout.decode("utf8", "replace").strip()
        if result.returncode == 0 and detail in ("3.12", "3.13", "3.14"):
            return exe, detail
        reasons.append(detail[:160] or "Błąd uruchamiania Pythona.")
    return None, " ".join(dict.fromkeys(reasons)) or "Sprawdź PYTHON i instalację CPython 3.12–3.14 x64 z Tk i pip."


def main() -> int:
    parser = argparse.ArgumentParser(description="Instalator Jaźni", allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="Sprawdź Pythona i kreator bez instalacji")
    parser.add_argument("--json", action="store_true", help="Wynik --check w JSON")
    parser.add_argument("--from-jss", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.json and not args.check:
        parser.error("--json wymaga --check")
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    required = ("tools/jazn_installer.py", "tools/jazn_wizard.py", "tools/jazn_setup.py",
                "latka_jazn/version.py", "run.py", "PACKAGE_INTEGRITY_MANIFEST.json")
    missing = [name for name in required if not (ROOT / name).is_file()]
    exe, info = (None, "Brak plików SYSTEMU: " + ", ".join(missing)) if missing else select(args.check, env)
    if exe is None or args.check:
        report = {"ok": exe is not None, "gui_checked": bool(exe and os.name == "nt"),
                  "version": info if exe else None, "reason": None if exe else info}
        print(json.dumps(report) if args.json else (f"CPython {info} · {exe} · OK" if exe else info))
        return 0 if exe else 2
    try:
        return subprocess.call([str(exe), *FLAGS, "-c", LAUNCH, *(["--from-jss"] if args.from_jss else [])],
                               cwd=ROOT, env=env)
    except OSError as exc:
        print(f"Nie można uruchomić kreatora ({type(exc).__name__}).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
