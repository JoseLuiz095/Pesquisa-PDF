from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

SKIP_TOP = {".venv", "config.ini", "updates", "release", ".git"}
SKIP_PARTS = {"__pycache__", "data"}


def _wait_for_pid(pid: int, timeout: int = 60) -> None:
    if os.name != "nt":
        time.sleep(1.2)
        return
    SYNCHRONIZE = 0x00100000
    handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return
    try:
        ctypes.windll.kernel32.WaitForSingleObject(handle, timeout * 1000)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _safe_extract(package: Path, destination: Path) -> None:
    root = destination.resolve()
    with zipfile.ZipFile(package, "r") as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            target.relative_to(root)
        archive.extractall(destination)


def _should_skip(relative: Path) -> bool:
    if not relative.parts:
        return True
    if relative.parts[0].lower() in {item.lower() for item in SKIP_TOP}:
        return True
    return any(part.lower() in SKIP_PARTS for part in relative.parts)


def _copy_update(staging: Path, project: Path, backup: Path) -> list[Path]:
    changed: list[Path] = []
    for source in staging.rglob("*"):
        if not source.is_file():
            continue
        relative = source.relative_to(staging)
        if _should_skip(relative):
            continue
        target = project / relative
        if target.exists():
            backup_target = backup / relative
            backup_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        changed.append(relative)
    return changed


def _restore_backup(project: Path, backup: Path) -> None:
    if not backup.exists():
        return
    for source in backup.rglob("*"):
        if source.is_file():
            relative = source.relative_to(backup)
            target = project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def _install_requirements(project: Path) -> None:
    candidates = [
        project / "requirements.txt",
        project / "REQUISITOS" / "app.txt",
    ]
    requirements = next((item for item in candidates if item.exists()), None)
    if requirements is None:
        return
    command = [sys.executable, "-m", "pip", "install", "-r", str(requirements), "--disable-pip-version-check"]
    kwargs = {"cwd": str(project)}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)


def _restart(project: Path) -> None:
    launcher = project / "INICIAR_PESQUISA.bat"
    if os.name == "nt" and launcher.exists():
        subprocess.Popen(
            ["cmd", "/c", "start", "", str(launcher)],
            cwd=str(project),
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif launcher.exists():
        subprocess.Popen([str(launcher)], cwd=str(project))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    package = Path(args.package).resolve()
    project = Path(args.project).resolve()
    backup = project / ".update_backup"

    _wait_for_pid(args.pid)
    time.sleep(0.4)

    staging_dir = Path(tempfile.mkdtemp(prefix="pesquisa_pdf_update_"))
    try:
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir(parents=True, exist_ok=True)
        _safe_extract(package, staging_dir)
        _copy_update(staging_dir, project, backup)
        _install_requirements(project)
        shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        _restore_backup(project, backup)
        _restart(project)
        return 1
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    _restart(project)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
