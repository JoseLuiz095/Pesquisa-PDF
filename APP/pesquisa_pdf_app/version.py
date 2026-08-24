from __future__ import annotations

from pathlib import Path

APP_NAME = "Pesquisa PDF"
GITHUB_REPOSITORY = "JoseLuiz095/Pesquisa-PDF"
GITHUB_URL = f"https://github.com/{GITHUB_REPOSITORY}"
UPDATE_ASSET = "PesquisaPDF-Setup.exe"
UPDATE_SHA_ASSET = "PesquisaPDF-Setup.exe.sha256"


def _read_version() -> str:
    import sys

    if getattr(sys, "frozen", False):
        candidates = [Path(sys.executable).resolve().parent / "VERSAO.txt"]
    else:
        here = Path(__file__).resolve()
        candidates = [parent / "VERSAO.txt" for parent in here.parents]

    for version_file in candidates:
        try:
            if version_file.exists():
                value = version_file.read_text(encoding="utf-8").strip()
                if value:
                    return value
        except OSError:
            continue
    return "0.0.0"


__version__ = _read_version()
