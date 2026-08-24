from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pesquisa_pdf_app.version import (
    APP_NAME,
    GITHUB_REPOSITORY,
    UPDATE_ASSET,
    UPDATE_SHA_ASSET,
    __version__,
)

def _project_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "VERSAO.txt").exists():
            return parent
    return here.parent.parent


def _updates_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "PesquisaPDF"
    else:
        base = Path.home() / ".pesquisa_pdf"
    return base / "updates"


PROJECT_DIR = _project_dir()
UPDATES_DIR = _updates_dir()
UPDATES_DIR.mkdir(parents=True, exist_ok=True)

ProgressCallback = Callable[[int, str], None]


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str
    available: bool
    can_install: bool
    download_url: str = ""
    checksum_url: str = ""
    message: str = ""
    detail: str = ""
    error: str = ""


def _version_tuple(value: str) -> tuple[int, ...]:
    value = (value or "0").strip().lower().lstrip("v")
    parts: list[int] = []
    for token in value.split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits or "0"))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def _request(url: str, timeout: int = 15) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"PesquisaPDF/{__version__}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )




def _remote_main_version() -> str:
    url = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/VERSAO.txt"
    try:
        with urllib.request.urlopen(_request(url), timeout=8) as response:
            return response.read().decode("utf-8", errors="ignore").strip().lstrip("v")
    except Exception:
        return ""

def check_update() -> UpdateInfo:
    api = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
    try:
        with urllib.request.urlopen(_request(api), timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            remote_main = _remote_main_version()
            if remote_main:
                detail = (
                    f"O c\u00f3digo v{remote_main} est\u00e1 na branch main, mas ainda n\u00e3o existe uma Release. "
                    "Execute PUBLICAR_NOVA_VERSAO.bat para publicar o instalador e o SHA-256."
                )
            else:
                detail = "Crie a primeira Release no GitHub para ativar as atualiza\u00e7\u00f5es autom\u00e1ticas."
            return UpdateInfo(
                current_version=__version__,
                latest_version=remote_main or __version__,
                available=False,
                can_install=False,
                message="Canal de atualiza\u00e7\u00e3o ainda n\u00e3o publicado.",
                detail=detail,
            )
        return UpdateInfo(
            current_version=__version__,
            latest_version=__version__,
            available=False,
            can_install=False,
            error=f"GitHub respondeu HTTP {exc.code}.",
            message="N\u00e3o foi poss\u00edvel verificar atualiza\u00e7\u00f5es.",
            detail="Verifique a conex\u00e3o ou o reposit\u00f3rio configurado.",
        )
    except Exception as exc:
        return UpdateInfo(
            current_version=__version__,
            latest_version=__version__,
            available=False,
            can_install=False,
            error=str(exc),
            message="N\u00e3o foi poss\u00edvel verificar atualiza\u00e7\u00f5es.",
            detail="A pesquisa continua funcionando normalmente sem internet.",
        )

    latest = str(payload.get("tag_name") or "").strip().lstrip("v") or __version__
    assets = {str(item.get("name")): item for item in payload.get("assets", [])}
    package = assets.get(UPDATE_ASSET)
    checksum = assets.get(UPDATE_SHA_ASSET)
    available = _version_tuple(latest) > _version_tuple(__version__)
    can_install = bool(available and package and checksum)

    if available and can_install:
        message = f"Nova vers\u00e3o v{latest} dispon\u00edvel."
        detail = "Pacote e SHA-256 publicados. A atualiza\u00e7\u00e3o est\u00e1 pronta para instalar."
    elif available:
        message = f"Vers\u00e3o v{latest} detectada, mas a Release est\u00e1 incompleta."
        detail = f"A Release precisa conter {UPDATE_ASSET} e {UPDATE_SHA_ASSET}."
    else:
        message = f"{APP_NAME} est\u00e1 atualizado."
        detail = f"Vers\u00e3o instalada: v{__version__}."

    return UpdateInfo(
        current_version=__version__,
        latest_version=latest,
        available=available,
        can_install=can_install,
        download_url=str(package.get("browser_download_url", "")) if package else "",
        checksum_url=str(checksum.get("browser_download_url", "")) if checksum else "",
        message=message,
        detail=detail,
    )


def _download(url: str, destination: Path, callback: ProgressCallback | None = None) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(_request(url), timeout=60) as response, destination.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            handle.write(chunk)
            received += len(chunk)
            if callback and total:
                callback(min(90, int(received * 90 / total)), "Baixando atualiza\u00e7\u00e3o...")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def download_update(info: UpdateInfo, callback: ProgressCallback | None = None) -> Path:
    if not info.can_install or not info.download_url or not info.checksum_url:
        raise RuntimeError("A atualiza\u00e7\u00e3o ainda n\u00e3o possui um pacote completo para instala\u00e7\u00e3o.")

    package = UPDATES_DIR / UPDATE_ASSET
    checksum_file = UPDATES_DIR / UPDATE_SHA_ASSET
    for path in (package, checksum_file):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    if callback:
        callback(2, "Preparando download...")
    _download(info.download_url, package, callback)
    if callback:
        callback(92, "Baixando valida\u00e7\u00e3o SHA-256...")
    _download(info.checksum_url, checksum_file, None)

    expected_text = checksum_file.read_text(encoding="utf-8", errors="ignore").strip()
    expected = expected_text.split()[0].strip().lower() if expected_text else ""
    actual = _sha256(package)
    if len(expected) != 64 or expected != actual:
        package.unlink(missing_ok=True)
        raise RuntimeError("Falha na valida\u00e7\u00e3o SHA-256. A atualiza\u00e7\u00e3o foi cancelada.")

    if callback:
        callback(100, "Pacote validado. Pronto para atualizar.")
    return package


def start_update(package: Path) -> None:
    if not package.exists():
        raise FileNotFoundError(str(package))

    if os.name == "nt" and package.suffix.lower() == ".exe":
        args = [
            str(package),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            "/RESTARTAPPLICATIONS",
            "/SP-",
        ]
        subprocess.Popen(
            args,
            cwd=str(package.parent),
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return

    # Fallback para execucao pelo codigo-fonte/versoes antigas em ZIP.
    args = [
        sys.executable,
        "-m",
        "pesquisa_pdf_app.apply_update",
        "--pid",
        str(os.getpid()),
        "--package",
        str(package),
        "--project",
        str(PROJECT_DIR),
    ]
    kwargs: dict = {"cwd": str(PROJECT_DIR), "close_fds": True}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        kwargs["stdin"] = subprocess.DEVNULL
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    subprocess.Popen(args, **kwargs)
