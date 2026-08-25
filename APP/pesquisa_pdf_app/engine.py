from __future__ import annotations

import configparser
import json
import hashlib
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import unicodedata
from urllib.parse import quote
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import fitz
import pytesseract
from PIL import Image

def _project_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "VERSAO.txt").exists():
            return parent
    return here.parent.parent


def _user_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "PesquisaPDF"
    return Path.home() / ".pesquisa_pdf"


PROJECT_DIR = _project_dir()
APP_DIR = Path(__file__).resolve().parent if not getattr(sys, "frozen", False) else PROJECT_DIR
USER_DATA_DIR = _user_data_dir()
DATA_DIR = USER_DATA_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = USER_DATA_DIR / "config.ini"
DB_PATH = DATA_DIR / "pesquisa_pdf.db"
SEARCH_ROOT: Path | None = None


def _migrate_legacy_user_data() -> None:
    legacy_config = PROJECT_DIR / "config.ini"
    legacy_data_candidates = [
        PROJECT_DIR / "pesquisa_pdf_app" / "data",
        PROJECT_DIR / "APP" / "pesquisa_pdf_app" / "data",
    ]
    try:
        if not CONFIG_PATH.exists() and legacy_config.exists():
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy_config, CONFIG_PATH)
        for legacy_data in legacy_data_candidates:
            if not legacy_data.exists():
                continue
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            for source in legacy_data.glob("pesquisa_pdf*.db*"):
                target = DATA_DIR / source.name
                if not target.exists():
                    shutil.copy2(source, target)
    except OSError:
        pass


_migrate_legacy_user_data()

IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "pesquisa_pdf_app",
}

ProgressCallback = Callable[[dict], None]
INDEX_VERSION = 2


@dataclass
class SearchResult:
    file_name: str
    full_path: str
    relative_path: str
    page: int
    line: int
    source: str
    snippet: str
    match_boxes: tuple[tuple[float, float, float, float], ...] = ()


def _db_path_for_root(root: Path) -> Path:
    root_key = os.path.normcase(str(root.resolve())).encode("utf-8", errors="ignore")
    digest = hashlib.sha256(root_key).hexdigest()[:12]
    return DATA_DIR / f"pesquisa_pdf_{digest}.db"


def load_configured_root() -> Path | None:
    if not CONFIG_PATH.exists():
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(CONFIG_PATH, encoding="utf-8")
        raw = parser.get("PESQUISA", "caminho_raiz", fallback="").strip().strip('"')
        if not raw:
            return None
        path = Path(os.path.expandvars(raw)).expanduser().resolve()
        return path if path.exists() and path.is_dir() else None
    except Exception:
        return None


def save_configured_root(root: Path) -> None:
    parser = configparser.ConfigParser()
    parser["PESQUISA"] = {"caminho_raiz": str(root.resolve())}
    with CONFIG_PATH.open("w", encoding="utf-8") as handle:
        parser.write(handle)


def configure_search_root(path: str | Path, persist: bool = True) -> Path:
    global SEARCH_ROOT, DB_PATH
    root = Path(path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"A pasta raiz nao existe ou nao e valida: {root}")
    SEARCH_ROOT = root
    DB_PATH = _db_path_for_root(root)
    if persist:
        save_configured_root(root)
    init_db()
    return root


def require_search_root() -> Path:
    if SEARCH_ROOT is None:
        raise RuntimeError("A pasta raiz da pesquisa ainda nao foi configurada.")
    return SEARCH_ROOT


def db_connect() -> sqlite3.Connection:
    require_search_root()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    if SEARCH_ROOT is None:
        return
    with db_connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rel_path TEXT NOT NULL UNIQUE,
                size INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,
                page_count INTEGER NOT NULL DEFAULT 0,
                indexed_at REAL NOT NULL,
                last_error TEXT,
                index_version INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                page_number INTEGER NOT NULL,
                source TEXT NOT NULL,
                content TEXT NOT NULL,
                normalized TEXT NOT NULL,
                compact TEXT NOT NULL,
                layout_json TEXT NOT NULL DEFAULT '[]',
                UNIQUE(document_id, page_number),
                FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_documents_rel_path ON documents(rel_path);
            CREATE INDEX IF NOT EXISTS idx_pages_document ON pages(document_id);
            """
        )
        document_cols = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
        if "index_version" not in document_cols:
            conn.execute("ALTER TABLE documents ADD COLUMN index_version INTEGER NOT NULL DEFAULT 1")
        page_cols = {row[1] for row in conn.execute("PRAGMA table_info(pages)")}
        if "layout_json" not in page_cols:
            conn.execute("ALTER TABLE pages ADD COLUMN layout_json TEXT NOT NULL DEFAULT '[]'")


def detect_tesseract() -> str | None:
    configured = os.environ.get("TESSERACT_CMD")
    candidates = [
        configured,
        PROJECT_DIR / "runtime" / "tesseract" / "tesseract.exe",
        PROJECT_DIR / "RUNTIME" / "tesseract" / "tesseract.exe",
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            pytesseract.pytesseract.tesseract_cmd = str(candidate)
            return str(candidate)
    return None


TESSERACT_PATH = detect_tesseract()


def available_ocr_language() -> str:
    if not TESSERACT_PATH:
        return ""
    try:
        langs = set(pytesseract.get_languages(config=""))
        if "por" in langs and "eng" in langs:
            return "por+eng"
        if "por" in langs:
            return "por"
        if "eng" in langs:
            return "eng"
        return next(iter(langs), "")
    except Exception:
        return "eng"


OCR_LANGUAGE = available_ocr_language()


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.casefold()
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def compact_text(value: str) -> str:
    return "".join(ch for ch in normalize_text(value) if ch.isalnum())


def has_useful_native_text(text: str) -> bool:
    return sum(ch.isalnum() for ch in text) >= 25


def rel_path(path: Path) -> str:
    root = require_search_root()
    return str(path.resolve().relative_to(root)).replace("\\", "/")


def safe_path(relative: str) -> Path:
    root = require_search_root()
    relative = relative.strip()
    candidate = root if relative in ("", ".") else (root / relative).resolve()
    candidate.relative_to(root)
    return candidate


def is_ignored(path: Path) -> bool:
    root = require_search_root()
    try:
        parts = path.resolve().relative_to(root).parts
    except ValueError:
        return True
    return any(part.lower() in IGNORED_DIRS or part.startswith(".") for part in parts)


def list_child_dirs(folder: Path) -> list[Path]:
    try:
        items = [p for p in folder.iterdir() if p.is_dir() and not is_ignored(p)]
        return sorted(items, key=lambda p: p.name.casefold())
    except (PermissionError, OSError):
        return []


def has_child_dirs(folder: Path) -> bool:
    try:
        for p in folder.iterdir():
            if p.is_dir() and not is_ignored(p):
                return True
    except (PermissionError, OSError):
        pass
    return False


def list_pdf_files(folder: Path) -> list[Path]:
    files: list[Path] = []
    try:
        for p in folder.rglob("*.pdf"):
            if p.is_file() and not is_ignored(p):
                files.append(p)
        # Windows normally ignores extension case; keep Linux validation equivalent.
        for p in folder.rglob("*.PDF"):
            if p.is_file() and not is_ignored(p) and p not in files:
                files.append(p)
    except (PermissionError, OSError):
        pass
    return sorted(files, key=lambda p: str(p).casefold())


def _bbox_union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    if not boxes:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _native_layout(page: fitz.Page) -> tuple[str, list[dict]]:
    groups: dict[tuple[int, int], list[dict]] = {}
    order: list[tuple[int, int]] = []
    for item in page.get_text("words", sort=True) or []:
        if len(item) < 8:
            continue
        x0, y0, x1, y1, text, block_no, line_no, word_no = item[:8]
        text = str(text).strip()
        if not text:
            continue
        key = (int(block_no), int(line_no))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append({
            "text": text,
            "bbox": [float(x0), float(y0), float(x1), float(y1)],
            "word": int(word_no),
        })

    lines: list[dict] = []
    for number, key in enumerate(order, start=1):
        words = sorted(groups[key], key=lambda w: w.get("word", 0))
        text = " ".join(w["text"] for w in words).strip()
        boxes = [tuple(w["bbox"]) for w in words]
        lines.append({
            "line": number,
            "text": text,
            "bbox": list(_bbox_union(boxes)),
            "words": [{"text": w["text"], "bbox": w["bbox"]} for w in words],
        })
    content = "\n".join(line["text"] for line in lines if line["text"])
    return content, lines


def _ocr_layout(page: fitz.Page) -> tuple[str, list[dict]]:
    if not TESSERACT_PATH:
        raise RuntimeError(
            "Este PDF precisa de OCR, mas o Tesseract OCR nao foi encontrado. Instale/repare o aplicativo."
        )
    matrix = fitz.Matrix(2.2, 2.2)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    mode = "RGB" if pix.n >= 3 else "L"
    image = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
    data = pytesseract.image_to_data(
        image,
        lang=OCR_LANGUAGE or None,
        config="--oem 3 --psm 6 -c preserve_interword_spaces=1",
        output_type=pytesseract.Output.DICT,
    )

    sx = float(page.rect.width) / max(1, pix.width)
    sy = float(page.rect.height) / max(1, pix.height)
    ox = float(page.rect.x0)
    oy = float(page.rect.y0)
    groups: dict[tuple[int, int, int], list[dict]] = {}
    order: list[tuple[int, int, int]] = []
    count = len(data.get("text", []))
    for i in range(count):
        text = str(data["text"][i] or "").strip()
        if not text:
            continue
        try:
            conf = float(data.get("conf", [0] * count)[i])
        except Exception:
            conf = 0.0
        if conf < -0.5:
            continue
        key = (
            int(data.get("block_num", [0] * count)[i]),
            int(data.get("par_num", [0] * count)[i]),
            int(data.get("line_num", [0] * count)[i]),
        )
        if key not in groups:
            groups[key] = []
            order.append(key)
        left = float(data["left"][i])
        top = float(data["top"][i])
        width = float(data["width"][i])
        height = float(data["height"][i])
        groups[key].append({
            "text": text,
            "bbox": [
                ox + left * sx,
                oy + top * sy,
                ox + (left + width) * sx,
                oy + (top + height) * sy,
            ],
            "word": int(data.get("word_num", [0] * count)[i]),
        })

    lines: list[dict] = []
    for number, key in enumerate(order, start=1):
        words = sorted(groups[key], key=lambda w: w.get("word", 0))
        text = " ".join(w["text"] for w in words).strip()
        boxes = [tuple(w["bbox"]) for w in words]
        lines.append({
            "line": number,
            "text": text,
            "bbox": list(_bbox_union(boxes)),
            "words": [{"text": w["text"], "bbox": w["bbox"]} for w in words],
        })
    content = "\n".join(line["text"] for line in lines if line["text"])
    return content, lines


def _is_current(pdf_path: Path) -> bool:
    stat = pdf_path.stat()
    relative = rel_path(pdf_path)
    with db_connect() as conn:
        row = conn.execute(
            "SELECT size, mtime_ns, page_count, index_version FROM documents WHERE rel_path=?",
            (relative,),
        ).fetchone()
    return bool(
        row
        and row["size"] == stat.st_size
        and row["mtime_ns"] == stat.st_mtime_ns
        and row["page_count"] > 0
        and int(row["index_version"] or 0) == INDEX_VERSION
    )


def index_document(pdf_path: Path, page_callback: ProgressCallback | None = None) -> dict:
    stat = pdf_path.stat()
    relative = rel_path(pdf_path)
    if _is_current(pdf_path):
        return {"cached": True, "pages": 0, "native": 0, "ocr": 0}

    extracted: list[tuple[int, str, str, str, str, str]] = []
    native_count = 0
    ocr_count = 0

    try:
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                if page_callback:
                    page_callback({"page": idx, "pages": total_pages})
                native = page.get_text("text", sort=True) or ""
                if has_useful_native_text(native):
                    content, layout = _native_layout(page)
                    if not content.strip():
                        content = native
                        layout = []
                    source = "Texto"
                    native_count += 1
                else:
                    content, layout = _ocr_layout(page)
                    source = "OCR"
                    ocr_count += 1
                extracted.append((
                    idx, source, content, normalize_text(content), compact_text(content),
                    json.dumps(layout, ensure_ascii=False, separators=(",", ":")),
                ))
    except Exception as exc:
        with db_connect() as conn:
            row = conn.execute("SELECT id FROM documents WHERE rel_path=?", (relative,)).fetchone()
            if row:
                conn.execute(
                    "UPDATE documents SET size=?,mtime_ns=?,page_count=0,indexed_at=?,last_error=?,index_version=? WHERE id=?",
                    (stat.st_size, stat.st_mtime_ns, time.time(), str(exc), INDEX_VERSION, row["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO documents(rel_path,size,mtime_ns,page_count,indexed_at,last_error,index_version) VALUES(?,?,?,?,?,?,?)",
                    (relative, stat.st_size, stat.st_mtime_ns, 0, time.time(), str(exc), INDEX_VERSION),
                )
        raise

    with db_connect() as conn:
        row = conn.execute("SELECT id FROM documents WHERE rel_path=?", (relative,)).fetchone()
        if row:
            document_id = int(row["id"])
            conn.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
            conn.execute(
                "UPDATE documents SET size=?,mtime_ns=?,page_count=?,indexed_at=?,last_error=NULL,index_version=? WHERE id=?",
                (stat.st_size, stat.st_mtime_ns, len(extracted), time.time(), INDEX_VERSION, document_id),
            )
        else:
            cur = conn.execute(
                "INSERT INTO documents(rel_path,size,mtime_ns,page_count,indexed_at,last_error,index_version) VALUES(?,?,?,?,?,NULL,?)",
                (relative, stat.st_size, stat.st_mtime_ns, len(extracted), time.time(), INDEX_VERSION),
            )
            document_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO pages(document_id,page_number,source,content,normalized,compact,layout_json) VALUES(?,?,?,?,?,?,?)",
            [(document_id, *item) for item in extracted],
        )

    return {"cached": False, "pages": len(extracted), "native": native_count, "ocr": ocr_count}


def _line_matches(content: str, query: str) -> list[tuple[int, str]]:
    qn = normalize_text(query)
    qc = compact_text(query)
    allow_compact = len(qc) >= 4
    lines = content.splitlines() or [content]
    matches: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        cleaned = line.strip()
        if not cleaned:
            continue
        ln = normalize_text(cleaned)
        if (qn and qn in ln) or (allow_compact and qc in compact_text(cleaned)):
            matches.append((number, cleaned))
    if matches:
        return matches
    normalized_page = normalize_text(content)
    compact_page = compact_text(content)
    if (qn and qn in normalized_page) or (allow_compact and qc in compact_page):
        for number, line in enumerate(lines, start=1):
            if line.strip():
                return [(number, line.strip())]
    return []


def _match_word_boxes(line: dict, query: str) -> tuple[tuple[float, float, float, float], ...]:
    words = list(line.get("words") or [])
    if not words:
        bbox = line.get("bbox") or []
        return (tuple(map(float, bbox)),) if len(bbox) == 4 else ()

    qn = normalize_text(query)
    qc = compact_text(query)
    allow_compact = len(qc) >= 4

    # Primeiro tenta localizar dentro de uma unica palavra. Isso cobre valores
    # como 7043,51 -> 7.043,51 e codigos sem pontuacao.
    for word in words:
        text = str(word.get("text") or "")
        wn = normalize_text(text)
        wc = compact_text(text)
        if (qn and qn in wn) or (allow_compact and qc in wc):
            bbox = word.get("bbox") or []
            if len(bbox) == 4:
                return (tuple(map(float, bbox)),)

    # Depois tenta sequencias de palavras para pesquisas compostas.
    max_span = min(12, len(words))
    for start in range(len(words)):
        parts: list[str] = []
        boxes: list[tuple[float, float, float, float]] = []
        for end in range(start, min(len(words), start + max_span)):
            parts.append(str(words[end].get("text") or ""))
            bbox = words[end].get("bbox") or []
            if len(bbox) == 4:
                boxes.append(tuple(map(float, bbox)))
            joined = " ".join(parts)
            jn = normalize_text(joined)
            jc = compact_text(joined)
            if (qn and qn in jn) or (allow_compact and qc in jc):
                return tuple(boxes)
            # Evita crescer indefinidamente quando ja passou bastante do termo.
            if qc and len(jc) > max(len(qc) * 3, len(qc) + 30):
                break

    bbox = line.get("bbox") or []
    return (tuple(map(float, bbox)),) if len(bbox) == 4 else ()


def _layout_matches(layout_json: str, content: str, query: str) -> list[tuple[int, str, tuple[tuple[float, float, float, float], ...]]]:
    try:
        layout = json.loads(layout_json or "[]")
    except Exception:
        layout = []
    if not isinstance(layout, list) or not layout:
        return [(line, snippet, ()) for line, snippet in _line_matches(content, query)]

    qn = normalize_text(query)
    qc = compact_text(query)
    allow_compact = len(qc) >= 4
    matches = []
    for idx, line in enumerate(layout, start=1):
        text = str(line.get("text") or "").strip()
        if not text:
            continue
        ln = normalize_text(text)
        if (qn and qn in ln) or (allow_compact and qc in compact_text(text)):
            line_no = int(line.get("line") or idx)
            matches.append((line_no, text, _match_word_boxes(line, query)))
    if matches:
        return matches

    # Fallback de pagina: preserva a ocorrencia e ao menos destaca a linha mais
    # proxima, caso o OCR tenha quebrado o termo entre linhas.
    normalized_page = normalize_text(content)
    compact_page = compact_text(content)
    if (qn and qn in normalized_page) or (allow_compact and qc in compact_page):
        for idx, line in enumerate(layout, start=1):
            text = str(line.get("text") or "").strip()
            if text:
                bbox = line.get("bbox") or []
                boxes = (tuple(map(float, bbox)),) if len(bbox) == 4 else ()
                return [(int(line.get("line") or idx), text, boxes)]
    return []


def search_cached(selected_folder: Path, query: str) -> list[SearchResult]:
    root = require_search_root()
    prefix = "" if selected_folder.resolve() == root else rel_path(selected_folder).rstrip("/") + "/"
    qn = normalize_text(query)
    qc = compact_text(query)
    allow_compact = len(qc) >= 4

    sql = """
        SELECT d.rel_path, p.page_number, p.source, p.content, p.normalized, p.compact, p.layout_json
        FROM pages p
        JOIN documents d ON d.id=p.document_id
        WHERE d.rel_path LIKE ?
          AND (instr(p.normalized, ?) > 0 OR (? = 1 AND instr(p.compact, ?) > 0))
        ORDER BY d.rel_path COLLATE NOCASE, p.page_number
    """
    results: list[SearchResult] = []
    with db_connect() as conn:
        rows = conn.execute(sql, (prefix + "%", qn, 1 if allow_compact else 0, qc)).fetchall()
        for row in rows:
            rp = row["rel_path"]
            for line_no, snippet, boxes in _layout_matches(row["layout_json"], row["content"], query):
                results.append(
                    SearchResult(
                        file_name=Path(rp).name,
                        full_path=str(safe_path(rp)),
                        relative_path=rp,
                        page=int(row["page_number"]),
                        line=line_no,
                        source=row["source"],
                        snippet=snippet or "Ocorrencia localizada nesta linha.",
                        match_boxes=boxes,
                    )
                )
    return results


def search_folder(folder: Path, query: str, callback: ProgressCallback | None = None) -> tuple[list[SearchResult], dict]:
    root = require_search_root()
    folder = folder.resolve()
    folder.relative_to(root)
    pdfs = list_pdf_files(folder)
    started = time.perf_counter()
    stats = {
        "files": len(pdfs), "cached": 0, "processed": 0,
        "ocr_pages": 0, "native_pages": 0, "errors": []
    }

    for idx, pdf in enumerate(pdfs, start=1):
        if callback:
            elapsed = time.perf_counter() - started
            avg = elapsed / max(1, idx - 1) if idx > 1 else 0
            eta = avg * (len(pdfs) - idx + 1) if avg else None
            callback({
                "phase": "index",
                "file": pdf.name,
                "file_index": idx,
                "file_total": len(pdfs),
                "progress": ((idx - 1) / max(1, len(pdfs))) * 90,
                "elapsed": elapsed,
                "eta": eta,
            })

        try:
            detail = index_document(
                pdf,
                page_callback=(
                    (lambda data, p=pdf, i=idx: callback({
                        "phase": "page",
                        "file": p.name,
                        "file_index": i,
                        "file_total": len(pdfs),
                        "page": data["page"],
                        "page_total": data["pages"],
                        "progress": ((i - 1) / max(1, len(pdfs))) * 90,
                    })) if callback else None
                ),
            )
            if detail["cached"]:
                stats["cached"] += 1
            else:
                stats["processed"] += 1
                stats["ocr_pages"] += detail["ocr"]
                stats["native_pages"] += detail["native"]
        except Exception as exc:
            stats["errors"].append(f"{pdf.name}: {exc}")

    if callback:
        callback({"phase": "search", "progress": 94, "file_total": len(pdfs)})
    results = search_cached(folder, query)
    stats["elapsed"] = time.perf_counter() - started
    if callback:
        callback({"phase": "done", "progress": 100, "file_total": len(pdfs)})
    return results, stats


def open_pdf(path: str | Path) -> None:
    path = str(path)
    system = platform.system().lower()
    if system == "windows":
        os.startfile(path)  # type: ignore[attr-defined]
    elif system == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _first_existing(candidates: list[str | None]) -> str | None:
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None


def open_pdf_at_occurrence(path: str | Path, page: int = 1, query: str = "") -> str:
    """Open one result on its page when the local PDF viewer supports it.

    On Windows, Adobe Reader/Acrobat is preferred because its PDF Open Parameters
    support page and search. Edge/Chrome are the next choices using a local file
    URL with a page fragment. The original PDF is never modified.
    """
    target = Path(path).resolve()
    if not target.exists():
        raise FileNotFoundError(f"O PDF nao foi encontrado: {target}")

    page = max(1, int(page or 1))
    system = platform.system().lower()

    if system == "windows":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")

        adobe = _first_existing([
            shutil.which("AcroRd32.exe"),
            shutil.which("Acrobat.exe"),
            str(Path(program_files) / "Adobe" / "Acrobat DC" / "Acrobat" / "Acrobat.exe"),
            str(Path(program_files) / "Adobe" / "Acrobat Reader DC" / "Reader" / "AcroRd32.exe"),
            str(Path(program_files_x86) / "Adobe" / "Acrobat Reader DC" / "Reader" / "AcroRd32.exe"),
        ])
        if adobe:
            params = f"page={page}"
            cleaned_query = " ".join(query.split()).replace('"', '')
            if cleaned_query:
                params += f'&search="{cleaned_query}"'
            subprocess.Popen([adobe, "/A", params, str(target)])
            return "Adobe • ocorrência localizada"

        edge = _first_existing([
            shutil.which("msedge.exe"),
            str(Path(program_files_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
            str(Path(program_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
        ])
        chrome = _first_existing([
            shutil.which("chrome.exe"),
            str(Path(program_files) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(program_files_x86) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe") if local_app else None,
        ])
        browser = edge or chrome
        if browser:
            fragment = f"page={page}"
            cleaned_query = " ".join(query.split())
            if cleaned_query:
                fragment += f"&search={quote(cleaned_query)}"
            subprocess.Popen([browser, f"{target.as_uri()}#{fragment}"])
            return f"{'Edge' if edge and browser == edge else 'Chrome'} • página {page}"

        # Last resort: the default PDF application. Page positioning is not
        # guaranteed because Windows does not define a universal page argument.
        os.startfile(str(target))  # type: ignore[attr-defined]
        return "visualizador padrão"

    if system == "darwin":
        subprocess.Popen(["open", str(target)])
        return "visualizador padrão"

    subprocess.Popen(["xdg-open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "visualizador padrão"


def open_folder_select_file(path: str | Path) -> None:
    target = Path(path).resolve()
    if platform.system().lower() == "windows":
        subprocess.Popen(["explorer", "/select,", str(target)])
    elif platform.system().lower() == "darwin":
        subprocess.Popen(["open", "-R", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clear_cache() -> None:
    if SEARCH_ROOT is None:
        return
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(DB_PATH) + suffix)
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass
    init_db()


_configured = load_configured_root()
if _configured is not None:
    configure_search_root(_configured, persist=False)
