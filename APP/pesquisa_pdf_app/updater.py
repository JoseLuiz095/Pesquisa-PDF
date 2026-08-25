from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from pesquisa_pdf_app.version import (
    APP_NAME,
    GITHUB_REPOSITORY,
    GITHUB_URL,
    UPDATE_ASSET,
    UPDATE_SHA_ASSET,
    __version__,
)

RELEASE_API_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
ProgressCallback = Callable[[int, str], None]


def _local_base() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "PesquisaPDF"
    return Path.home() / ".pesquisa_pdf"


BASE_DIR = _local_base()
UPDATES_DIR = BASE_DIR / "updates"
LOG_DIR = BASE_DIR / "logs"
UPDATE_LOG = LOG_DIR / "update.log"
UPDATES_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str = ""
    available: bool = False
    can_install: bool = False
    download_url: str = ""
    checksum_url: str = ""
    release_url: str = ""
    message: str = ""
    detail: str = ""
    error: str = ""
    state: str = ""
    diagnostic: str = ""


def _log(text: str) -> None:
    try:
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        with UPDATE_LOG.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {text}\n")
    except Exception:
        pass


def _version_tuple(value: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", value or "")
    result = tuple(int(x) for x in nums[:4]) or (0,)
    while len(result) < 3:
        result += (0,)
    return result


def _request(url: str, timeout: int = 30) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": f"PesquisaPDF/{__version__}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Cache-Control": "no-cache",
        },
    )


def _request_json(url: str) -> dict:
    with urllib.request.urlopen(_request(url), timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _finish(info: UpdateInfo) -> UpdateInfo:
    _log(
        f"state={info.state}; local=v{info.current_version}; "
        f"release=v{info.latest_version or '-'}; available={info.available}; "
        f"can_install={info.can_install}; api={RELEASE_API_URL}; "
        f"diagnostic={info.diagnostic or '-'}"
    )
    return info


def check_update() -> UpdateInfo:
    """Consulta somente a ultima GitHub Release.

    A branch main e o VERSAO.txt remoto nao anunciam atualizacao. Uma versao so
    fica disponivel quando existe uma Release contendo o Setup e o SHA-256.
    """
    info = UpdateInfo(current_version=__version__)

    try:
        payload = _request_json(RELEASE_API_URL)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            info.latest_version = __version__
            info.state = "no_release"
            info.message = "Nenhuma Release de atualizacao foi publicada ainda."
            info.detail = (
                "No computador de desenvolvimento, publique a versao com "
                "PUBLICAR_NOVA_VERSAO.bat. A branch main sozinha nao anuncia atualizacao."
            )
            info.diagnostic = f"HTTP 404 em {RELEASE_API_URL}"
            return _finish(info)
        if exc.code in (401, 403, 429):
            info.latest_version = __version__
            info.state = "rate_limited"
            info.error = f"GitHub respondeu HTTP {exc.code}."
            info.message = "GitHub temporariamente indisponivel para consulta."
            info.detail = "Tente novamente em alguns minutos."
            info.diagnostic = str(exc)
            return _finish(info)
        info.latest_version = __version__
        info.state = "check_failed"
        info.error = f"GitHub respondeu HTTP {exc.code}."
        info.message = "Nao foi possivel verificar atualizacoes."
        info.detail = "Verifique a conexao com o GitHub."
        info.diagnostic = str(exc)
        return _finish(info)
    except (urllib.error.URLError, TimeoutError) as exc:
        info.latest_version = __version__
        info.state = "offline"
        info.error = str(exc)
        info.message = "Sem acesso ao GitHub neste momento."
        info.detail = "Verifique internet, proxy, VPN ou firewall e tente novamente."
        info.diagnostic = str(exc)
        return _finish(info)
    except Exception as exc:
        info.latest_version = __version__
        info.state = "check_failed"
        info.error = str(exc)
        info.message = "Nao foi possivel interpretar a Release de atualizacao."
        info.detail = f"Consulte {UPDATE_LOG}."
        info.diagnostic = str(exc)
        return _finish(info)

    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not latest or _version_tuple(latest) == (0, 0, 0):
        info.latest_version = __version__
        info.state = "check_failed"
        info.error = "A ultima Release nao possui uma versao valida."
        info.message = "Release de atualizacao invalida."
        info.detail = "A tag da Release deve usar o formato vX.Y.Z."
        return _finish(info)

    assets = {str(item.get("name") or "").lower(): item for item in payload.get("assets") or []}
    package = assets.get(UPDATE_ASSET.lower())
    checksum = assets.get(UPDATE_SHA_ASSET.lower())

    info.latest_version = latest
    info.release_url = str(payload.get("html_url") or f"{GITHUB_URL}/releases/tag/{tag}")
    info.download_url = str((package or {}).get("browser_download_url") or "")
    info.checksum_url = str((checksum or {}).get("browser_download_url") or "")

    local_v = _version_tuple(__version__)
    remote_v = _version_tuple(latest)

    if remote_v > local_v:
        if package and checksum:
            info.available = True
            info.can_install = True
            info.state = "update_available"
            info.message = f"Nova versao v{latest} disponivel."
            info.detail = "A Release possui PesquisaPDF-Setup.exe e SHA-256 e esta pronta para instalar."
        else:
            missing: list[str] = []
            if not package:
                missing.append(UPDATE_ASSET)
            if not checksum:
                missing.append(UPDATE_SHA_ASSET)
            info.state = "check_failed"
            info.error = "Release incompleta."
            info.message = f"Release v{latest} incompleta."
            info.detail = "Arquivos ausentes: " + ", ".join(missing)
    elif remote_v < local_v:
        info.state = "local_newer"
        info.message = f"Versao instalada v{__version__} e mais nova que a Release v{latest}."
        info.detail = "Nenhuma atualizacao sera aplicada."
    else:
        info.state = "updated"
        info.message = f"{APP_NAME} esta atualizado - v{__version__}."
        info.detail = "A versao instalada corresponde a ultima Release publicada."

    return _finish(info)


def _download(url: str, destination: Path, callback: ProgressCallback | None = None) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": f"PesquisaPDF/{__version__}"})
    with urllib.request.urlopen(req, timeout=120) as response, destination.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            handle.write(chunk)
            received += len(chunk)
            if callback:
                pct = int(received * 90 / total) if total else 0
                callback(min(90, pct), f"Baixando atualizacao... {pct}%" if total else "Baixando atualizacao...")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def download_update(info: UpdateInfo, callback: ProgressCallback | None = None) -> Path:
    if not info.can_install or not info.download_url or not info.checksum_url:
        raise RuntimeError("A Release nao possui Setup.exe e SHA-256 completos.")

    UPDATES_DIR.mkdir(parents=True, exist_ok=True)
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
        callback(92, "Baixando validacao SHA-256...")
    _download(info.checksum_url, checksum_file)

    if not package.exists() or package.stat().st_size < 100_000:
        raise RuntimeError("O instalador baixado parece invalido ou incompleto.")

    expected_text = checksum_file.read_text(encoding="utf-8-sig", errors="ignore")
    match = re.search(r"\b([0-9a-fA-F]{64})\b", expected_text)
    if not match:
        raise RuntimeError("O arquivo SHA-256 da Release e invalido.")
    expected = match.group(1).lower()
    actual = _sha256(package)
    if actual != expected:
        package.unlink(missing_ok=True)
        raise RuntimeError("A verificacao SHA-256 da atualizacao falhou.")

    _log(f"SHA-256 confirmado para {package.name}: {actual}")
    if callback:
        callback(100, "Instalador validado. Pronto para atualizar.")
    return package


def start_update(package: Path) -> None:
    package = Path(package).resolve()
    if not package.exists():
        raise FileNotFoundError(str(package))

    if os.name != "nt":
        subprocess.Popen([str(package)], close_fds=True)
        return

    pid = os.getpid()
    installed_exe = (
        Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
        / "Programs"
        / "PesquisaPDF"
        / "PesquisaPDF.exe"
    )
    installer_q = str(package).replace("'", "''")
    exe_q = str(installed_exe).replace("'", "''")
    ps = (
        f"$pidToWait={pid}; "
        "while (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 300 }; "
        f"$p=Start-Process -FilePath '{installer_q}' "
        "-ArgumentList '/SP-','/VERYSILENT','/NORESTART','/CLOSEAPPLICATIONS' -Wait -PassThru; "
        f"if ($p.ExitCode -eq 0 -and (Test-Path '{exe_q}')) "
        f"{{ Start-Process -FilePath '{exe_q}' }}"
    )
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-Command",
            ps,
        ],
        creationflags=0x08000000,
        close_fds=True,
    )
    _log(f"Atualizador agendado para {package}.")


if __name__ == "__main__":
    print(json.dumps(asdict(check_update()), ensure_ascii=False, indent=2))
