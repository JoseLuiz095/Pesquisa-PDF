from __future__ import annotations

from pathlib import Path

APP_NAME = "Pesquisa PDF"
GITHUB_REPOSITORY = "JoseLuiz095/Pesquisa-PDF"
GITHUB_URL = f"https://github.com/{GITHUB_REPOSITORY}"
UPDATE_ASSET = "PesquisaPDF-Setup.exe"
UPDATE_SHA_ASSET = "PesquisaPDF-Setup.exe.sha256"


def _read_version() -> str:
    import sys

    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([
            exe_dir / "VERSAO.txt",
            exe_dir / "_internal" / "VERSAO.txt",
        ])
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "VERSAO.txt")
    else:
        here = Path(__file__).resolve()
        candidates.extend(parent / "VERSAO.txt" for parent in here.parents)

    seen: set[str] = set()
    for version_file in candidates:
        key = str(version_file)
        if key in seen:
            continue
        seen.add(key)
        try:
            if version_file.exists():
                value = version_file.read_text(encoding="utf-8").strip()
                if value:
                    return value
        except OSError:
            continue
    return "1.6.0"


__version__ = _read_version()
