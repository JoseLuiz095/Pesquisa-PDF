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
INDEX_VERSION = 3
DEEP_OCR_VERSION = 1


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
                deep_ocr_json TEXT NOT NULL DEFAULT '[]',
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
        if "deep_ocr_json" not in page_cols:
            conn.execute("ALTER TABLE pages ADD COLUMN deep_ocr_json TEXT NOT NULL DEFAULT '[]'")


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


def _ocr_layout(page: fitz.Page, *, scale: float = 2.2, psm: int = 6) -> tuple[str, list[dict]]:
    if not TESSERACT_PATH:
        raise RuntimeError(
            "Este PDF precisa de OCR, mas o Tesseract OCR nao foi encontrado. Instale/repare o aplicativo."
        )
    matrix = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    mode = "RGB" if pix.n >= 3 else "L"
    image = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
    data = pytesseract.image_to_data(
        image,
        lang=OCR_LANGUAGE or None,
        config=f"--oem 3 --psm {int(psm)} -c preserve_interword_spaces=1",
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


def _is_numeric_query(query: str) -> bool:
    value = query.strip().replace("R$", "").replace("r$", "").strip()
    return bool(value and re.fullmatch(r"[+-]?[0-9][0-9.\s]*(?:,[0-9]+)?", value))


def _is_structured_code_query(query: str) -> bool:
    value = query.strip()
    return bool(re.search(r"\d", value) and any(ch in value for ch in "/-:") and not _is_numeric_query(value))


def _decimal_value(value: str):
    """Converte valor em formato brasileiro para Decimal-like string canonica.

    A funcao evita transformar codigos longos em correspondencias parciais. Ela
    e usada apenas para valores numericos isolados.
    """
    from decimal import Decimal, InvalidOperation

    raw = value.strip().casefold().replace("r$", "").strip()
    raw = raw.replace(" ", "")
    if not raw:
        return None
    try:
        if "," in raw:
            # pt-BR: ponto de milhar e virgula decimal.
            raw = raw.replace(".", "").replace(",", ".")
        elif raw.count(".") > 1:
            raw = raw.replace(".", "")
        elif raw.count(".") == 1:
            left, right = raw.split(".", 1)
            # 1.234 e tratado como milhar; 12.34 como decimal.
            if len(right) == 3 and left.lstrip("+-").isdigit() and right.isdigit():
                raw = left + right
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return None


_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9/\-])(?:R\$\s*)?[+-]?\d+(?:\.\d{3})*(?:,\d+)?(?![A-Za-z0-9/\-])", re.IGNORECASE)
_STRUCT_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9./:_-]*")


def _numeric_token_matches(query: str, token: str) -> bool:
    q = query.strip().replace("R$", "").replace("r$", "").strip()
    t = token.strip().replace("R$", "").replace("r$", "").strip()
    if not q or not t:
        return False

    q_digits_only = bool(re.fullmatch(r"[+-]?\d+", q))
    t_digits_only = bool(re.fullmatch(r"[+-]?\d+", t))
    query_has_sign = q.startswith(("+", "-"))
    if q_digits_only and t_digits_only:
        # Pesquisa 423 nao pode encontrar 343423859 nem 00423. Se o usuario
        # nao informou sinal, considera debito -423 e credito 423 como o mesmo
        # valor pesquisado; o sinal continua visivel no trecho encontrado.
        if query_has_sign:
            return q == t
        return q.lstrip("+") == t.lstrip("+-")

    qv = _decimal_value(q)
    tv = _decimal_value(t)
    if qv is None or tv is None:
        return False
    return qv == tv if query_has_sign else abs(qv) == abs(tv)


def _query_matches_text(text: str, query: str) -> bool:
    """Correspondencia especifica, evitando substring dentro de numeros/palavras."""
    cleaned = " ".join((text or "").split())
    q = " ".join((query or "").split())
    if not cleaned or not q:
        return False

    if _is_numeric_query(q):
        return any(_numeric_token_matches(q, m.group(0)) for m in _NUM_TOKEN_RE.finditer(cleaned))

    if _is_structured_code_query(q):
        qc = compact_text(q)
        if not qc:
            return False
        return any(compact_text(tok) == qc for tok in _STRUCT_TOKEN_RE.findall(cleaned))

    tn = normalize_text(cleaned)
    qn = normalize_text(q)
    if not qn:
        return False
    # Frase/palavra exata em limites alfanumericos. Assim "pix" nao encontra
    # "pixel" e "423" nao encontra um codigo maior.
    pattern = r"(?<![\w])" + re.escape(qn).replace(r"\ ", r"\s+") + r"(?![\w])"
    return re.search(pattern, tn, flags=re.UNICODE) is not None


def _window_matches_candidate(candidate: str, query: str) -> bool:
    candidate = " ".join(candidate.split()).strip(" ;|\t")
    query = " ".join(query.split()).strip()
    if not candidate or not query:
        return False
    if _is_numeric_query(query):
        # A janela deve representar somente um numero/valor.
        tokens = [m.group(0) for m in _NUM_TOKEN_RE.finditer(candidate)]
        stripped = candidate.strip().casefold().replace("r$", "").strip()
        if len(tokens) != 1:
            return False
        token_stripped = tokens[0].strip().casefold().replace("r$", "").strip()
        if stripped != token_stripped:
            return False
        return _numeric_token_matches(query, tokens[0])
    if _is_structured_code_query(query):
        return compact_text(candidate) == compact_text(query)
    cn = normalize_text(candidate).strip(" .,:;|()[]{}")
    qn = normalize_text(query).strip(" .,:;|()[]{}")
    return cn == qn


def _line_matches(content: str, query: str) -> list[tuple[int, str]]:
    lines = content.splitlines() or [content]
    matches: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        cleaned = line.strip()
        if cleaned and _query_matches_text(cleaned, query):
            matches.append((number, cleaned))
    return matches


def _match_word_boxes(line: dict, query: str) -> tuple[tuple[float, float, float, float], ...]:
    words = list(line.get("words") or [])
    if not words:
        bbox = line.get("bbox") or []
        return (tuple(map(float, bbox)),) if len(bbox) == 4 else ()

    found: list[tuple[float, float, float, float]] = []
    seen: set[tuple[float, float, float, float]] = set()

    # Valores/codigos e palavras isoladas normalmente estao em uma unica palavra.
    # Preferir esta caixa evita destacar a linha inteira ou a coluna vizinha.
    for word in words:
        text = str(word.get("text") or "")
        single_match = _window_matches_candidate(text, query)
        if not single_match and not _is_numeric_query(query) and not _is_structured_code_query(query):
            single_match = _query_matches_text(text, query)
        if single_match:
            bbox = word.get("bbox") or []
            if len(bbox) == 4:
                box = tuple(map(float, bbox))
                if box not in seen:
                    seen.add(box)
                    found.append(box)
    if found:
        return tuple(found)

    # Procura o menor intervalo de palavras que corresponda exatamente ao termo.
    # Isso cobre OCR que separa, por exemplo, "7.043," e "51".
    max_span = min(10, len(words))
    for start in range(len(words)):
        boxes: list[tuple[float, float, float, float]] = []
        parts: list[str] = []
        for end in range(start, min(len(words), start + max_span)):
            parts.append(str(words[end].get("text") or ""))
            bbox = words[end].get("bbox") or []
            if len(bbox) == 4:
                boxes.append(tuple(map(float, bbox)))
            candidates = [" ".join(parts)]
            if len(parts) > 1:
                candidates.append("".join(parts))
            if any(_window_matches_candidate(candidate, query) for candidate in candidates):
                union = _bbox_union(boxes)
                if union not in seen and any(union):
                    seen.add(union)
                    found.append(union)
                break

    if found:
        return tuple(found)

    bbox = line.get("bbox") or []
    return (tuple(map(float, bbox)),) if len(bbox) == 4 and _query_matches_text(str(line.get("text") or ""), query) else ()


def _layout_matches(layout_json: str, content: str, query: str) -> list[tuple[int, str, tuple[tuple[float, float, float, float], ...]]]:
    try:
        layout = json.loads(layout_json or "[]")
    except Exception:
        layout = []
    if not isinstance(layout, list) or not layout:
        return [(line, snippet, ()) for line, snippet in _line_matches(content, query)]

    matches = []
    for idx, line in enumerate(layout, start=1):
        text = str(line.get("text") or "").strip()
        if text and _query_matches_text(text, query):
            line_no = int(line.get("line") or idx)
            boxes = _match_word_boxes(line, query)
            matches.append((line_no, text, boxes))
    return matches


def _coarse_query_parts(query: str) -> tuple[str, str, int]:
    qn = normalize_text(query)
    qc = compact_text(query)
    return qn, qc, 1 if len(qc) >= 3 else 0


def _row_to_results(row, query: str, *, source_override: str | None = None, content_override: str | None = None, layout_override: str | None = None) -> list[SearchResult]:
    rp = row["rel_path"]
    content = content_override if content_override is not None else row["content"]
    layout_json = layout_override if layout_override is not None else row["layout_json"]
    source = source_override or row["source"]
    output: list[SearchResult] = []
    for line_no, snippet, boxes in _layout_matches(layout_json, content, query):
        output.append(SearchResult(
            file_name=Path(rp).name,
            full_path=str(safe_path(rp)),
            relative_path=rp,
            page=int(row["page_number"]),
            line=line_no,
            source=source,
            snippet=snippet or "Ocorrencia localizada nesta linha.",
            match_boxes=boxes,
        ))
    return output


def _dedupe_results(results: list[SearchResult]) -> list[SearchResult]:
    output: list[SearchResult] = []
    seen: set[tuple] = set()
    for r in results:
        boxes_key = tuple(tuple(round(v, 1) for v in b) for b in r.match_boxes)
        key = (os.path.normcase(r.full_path), r.page, r.line, normalize_text(r.snippet), boxes_key)
        if key in seen:
            continue
        seen.add(key)
        output.append(r)
    return output


def search_cached(selected_folder: Path, query: str) -> list[SearchResult]:
    root = require_search_root()
    prefix = "" if selected_folder.resolve() == root else rel_path(selected_folder).rstrip("/") + "/"
    qn, qc, allow_compact = _coarse_query_parts(query)

    sql = """
        SELECT d.rel_path, p.page_number, p.source, p.content, p.normalized, p.compact,
               p.layout_json, p.deep_ocr_json
        FROM pages p
        JOIN documents d ON d.id=p.document_id
        WHERE d.rel_path LIKE ?
          AND (instr(p.normalized, ?) > 0 OR (? = 1 AND instr(p.compact, ?) > 0))
        ORDER BY d.rel_path COLLATE NOCASE, p.page_number
    """
    results: list[SearchResult] = []
    with db_connect() as conn:
        rows = conn.execute(sql, (prefix + "%", qn, allow_compact, qc)).fetchall()
        for row in rows:
            results.extend(_row_to_results(row, query))
    return _dedupe_results(results)


def _read_deep_variants(raw: str) -> list[dict]:
    try:
        data = json.loads(raw or "[]")
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _deep_variant_matches(variant: dict, query: str) -> list[tuple[int, str, tuple[tuple[float, float, float, float], ...]]]:
    content = str(variant.get("content") or "")
    layout = json.dumps(variant.get("layout") or [], ensure_ascii=False, separators=(",", ":"))
    return _layout_matches(layout, content, query)


def _save_deep_variants(document_rel_path: str, page_number: int, variants: list[dict]) -> None:
    payload = json.dumps(variants, ensure_ascii=False, separators=(",", ":"))
    with db_connect() as conn:
        conn.execute(
            """
            UPDATE pages SET deep_ocr_json=?
            WHERE document_id=(SELECT id FROM documents WHERE rel_path=?) AND page_number=?
            """,
            (payload, document_rel_path, int(page_number)),
        )


def _deep_ocr_page(pdf_path: Path, page_number: int, existing: list[dict], query: str) -> tuple[list[dict], list[tuple[int, str, tuple[tuple[float, float, float, float], ...]]]]:
    variants = list(existing)
    # Reaproveita o OCR profundo existente primeiro.
    for variant in variants:
        matches = _deep_variant_matches(variant, query)
        if matches:
            return variants, matches

    existing_psm = {int(v.get("psm") or 0) for v in variants}
    with fitz.open(pdf_path) as doc:
        page = doc[int(page_number) - 1]
        for psm in (6, 11):
            if psm in existing_psm:
                continue
            content, layout = _ocr_layout(page, scale=2.8 if psm == 6 else 3.0, psm=psm)
            variant = {"version": DEEP_OCR_VERSION, "psm": psm, "content": content, "layout": layout}
            variants.append(variant)
            matches = _layout_matches(json.dumps(layout, ensure_ascii=False), content, query)
            if matches:
                return variants, matches
    return variants, []


def deep_search_folder(folder: Path, query: str, callback: ProgressCallback | None = None) -> list[SearchResult]:
    """Pesquisa visual complementar usada quando a busca rapida nao encontra.

    Ela nao polui a busca normal com OCR aproximado: o OCR profundo e consultado
    somente com a mesma regra exata da pesquisa principal.
    """
    root = require_search_root()
    prefix = "" if folder.resolve() == root else rel_path(folder).rstrip("/") + "/"
    with db_connect() as conn:
        rows = conn.execute(
            """
            SELECT d.rel_path, p.page_number, p.source, p.content, p.normalized, p.compact,
                   p.layout_json, p.deep_ocr_json
            FROM pages p JOIN documents d ON d.id=p.document_id
            WHERE d.rel_path LIKE ?
            ORDER BY d.rel_path COLLATE NOCASE, p.page_number
            """,
            (prefix + "%",),
        ).fetchall()

    results: list[SearchResult] = []
    total = len(rows)
    for idx, row in enumerate(rows, start=1):
        if callback:
            callback({"phase": "deep", "page_index": idx, "page_total_all": total,
                      "file": Path(row["rel_path"]).name,
                      "progress": 94 + (idx / max(1, total)) * 5})
        variants = _read_deep_variants(row["deep_ocr_json"])
        # Primeiro tenta qualquer variante ja cacheada.
        matched = []
        for variant in variants:
            matched = _deep_variant_matches(variant, query)
            if matched:
                break
        if not matched:
            pdf_path = safe_path(row["rel_path"])
            try:
                variants, matched = _deep_ocr_page(pdf_path, int(row["page_number"]), variants, query)
                _save_deep_variants(row["rel_path"], int(row["page_number"]), variants)
            except Exception:
                matched = []
        for line_no, snippet, boxes in matched:
            results.append(SearchResult(
                file_name=Path(row["rel_path"]).name,
                full_path=str(safe_path(row["rel_path"])),
                relative_path=row["rel_path"],
                page=int(row["page_number"]),
                line=int(line_no),
                source="OCR profundo",
                snippet=snippet,
                match_boxes=boxes,
            ))
    return _dedupe_results(results)


def search_document_cached(pdf_path: str | Path, query: str) -> list[SearchResult]:
    target = Path(pdf_path).resolve()
    rp = rel_path(target)
    results: list[SearchResult] = []
    with db_connect() as conn:
        rows = conn.execute(
            """
            SELECT d.rel_path, p.page_number, p.source, p.content, p.normalized, p.compact,
                   p.layout_json, p.deep_ocr_json
            FROM pages p JOIN documents d ON d.id=p.document_id
            WHERE d.rel_path=? ORDER BY p.page_number
            """,
            (rp,),
        ).fetchall()
    for row in rows:
        results.extend(_row_to_results(row, query))
        for variant in _read_deep_variants(row["deep_ocr_json"]):
            for line_no, snippet, boxes in _deep_variant_matches(variant, query):
                results.append(SearchResult(
                    file_name=target.name,
                    full_path=str(target),
                    relative_path=rp,
                    page=int(row["page_number"]),
                    line=int(line_no),
                    source="OCR profundo",
                    snippet=snippet,
                    match_boxes=boxes,
                ))
    return _dedupe_results(results)


def deep_search_document(pdf_path: str | Path, query: str, callback: ProgressCallback | None = None) -> list[SearchResult]:
    target = Path(pdf_path).resolve()
    rp = rel_path(target)
    with db_connect() as conn:
        rows = conn.execute(
            """
            SELECT d.rel_path, p.page_number, p.source, p.content, p.normalized, p.compact,
                   p.layout_json, p.deep_ocr_json
            FROM pages p JOIN documents d ON d.id=p.document_id
            WHERE d.rel_path=? ORDER BY p.page_number
            """,
            (rp,),
        ).fetchall()
    results: list[SearchResult] = []
    total = len(rows)
    for idx, row in enumerate(rows, start=1):
        if callback:
            callback({"phase": "deep", "page_index": idx, "page_total_all": total,
                      "file": target.name, "progress": (idx / max(1, total)) * 100})
        variants = _read_deep_variants(row["deep_ocr_json"])
        matched = []
        for variant in variants:
            matched = _deep_variant_matches(variant, query)
            if matched:
                break
        if not matched:
            try:
                variants, matched = _deep_ocr_page(target, int(row["page_number"]), variants, query)
                _save_deep_variants(rp, int(row["page_number"]), variants)
            except Exception:
                matched = []
        for line_no, snippet, boxes in matched:
            results.append(SearchResult(
                file_name=target.name,
                full_path=str(target),
                relative_path=rp,
                page=int(row["page_number"]),
                line=int(line_no),
                source="OCR profundo",
                snippet=snippet,
                match_boxes=boxes,
            ))
    return _dedupe_results(results)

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
    stats["deep_search"] = False
    if not results and pdfs:
        stats["deep_search"] = True
        if callback:
            callback({"phase": "deep", "progress": 94, "file_total": len(pdfs), "page_index": 0, "page_total_all": 0})
        results = deep_search_folder(folder, query, callback=callback)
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
