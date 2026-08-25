from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import fitz
from PIL import Image, ImageDraw, ImageTk

from pesquisa_pdf_app import engine


class OccurrenceViewer(tk.Toplevel):
    """Visualizador interno com navegacao e busca familiar (Ctrl+F/F3/setas)."""

    BG = "#EEF3F6"
    SURFACE = "#FFFFFF"
    NAVY = "#123247"
    TEXT = "#172433"
    MUTED = "#6C7A89"
    BORDER = "#D8E2E8"
    PRIMARY = "#14805F"
    PRIMARY_DARK = "#0E664B"
    CURRENT_HIGHLIGHT = (67, 211, 124, 105)
    CURRENT_BORDER = (8, 126, 73, 255)
    OTHER_HIGHLIGHT = (255, 221, 92, 95)
    OTHER_BORDER = (209, 151, 0, 235)
    FONT = "Segoe UI"

    def __init__(self, parent: tk.Misc, result: engine.SearchResult, query: str = "") -> None:
        super().__init__(parent)
        self.result = result
        self.query = query.strip()
        self.pdf_path = Path(result.full_path).resolve()
        self.page_index = max(0, int(result.page) - 1)
        self.zoom = 1.45
        self.doc: fitz.Document | None = None
        self.photo: ImageTk.PhotoImage | None = None
        self._render_after: str | None = None
        self._searching = False
        self.matches: list[engine.SearchResult] = []
        self.current_match_index = 0

        self.title(f"Ocorrencia localizada - {result.file_name}")
        self.geometry("1180x820")
        self.minsize(860, 590)
        self.configure(bg=self.BG)
        self.transient(parent)

        try:
            self.doc = fitz.open(self.pdf_path)
        except Exception as exc:
            messagebox.showerror("Abrir PDF", f"Nao foi possivel abrir o PDF.\n\n{exc}", parent=parent)
            self.destroy()
            return

        self.matches = engine.search_document_cached(self.pdf_path, self.query) if self.query else []
        if not self.matches:
            self.matches = [result]
        self.current_match_index = self._find_initial_index(result)
        self.page_index = max(0, self.matches[self.current_match_index].page - 1)

        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build_ui()
        self._bind_keys()
        self.after(70, self._render_page)

    def _find_initial_index(self, result: engine.SearchResult) -> int:
        for idx, item in enumerate(self.matches):
            if item.page == result.page and item.line == result.line and item.full_path == result.full_path:
                return idx
        return 0

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=self.NAVY, height=78)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(header, text="Ocorrencia localizada", font=(self.FONT, 17, "bold"), fg="white", bg=self.NAVY).pack(anchor="w", padx=22, pady=(14, 0))
        self.header_detail = tk.StringVar()
        tk.Label(header, textvariable=self.header_detail, font=(self.FONT, 10), fg="#D7E7F0", bg=self.NAVY).pack(anchor="w", padx=22, pady=(2, 0))

        toolbar = tk.Frame(self, bg=self.SURFACE, highlightthickness=1, highlightbackground=self.BORDER)
        toolbar.pack(fill="x", padx=18, pady=(14, 8))

        self.prev_btn = ttk.Button(toolbar, text="◀ Pagina", command=lambda: self._change_page(-1))
        self.prev_btn.pack(side="left", padx=(10, 3), pady=9)
        self.next_btn = ttk.Button(toolbar, text="Pagina ▶", command=lambda: self._change_page(1))
        self.next_btn.pack(side="left", padx=3, pady=9)

        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=8, pady=8)
        ttk.Button(toolbar, text="−", width=3, command=lambda: self._change_zoom(-0.15)).pack(side="left", padx=2, pady=9)
        self.zoom_var = tk.StringVar(value="145%")
        tk.Label(toolbar, textvariable=self.zoom_var, bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 9, "bold"), width=7).pack(side="left")
        ttk.Button(toolbar, text="+", width=3, command=lambda: self._change_zoom(0.15)).pack(side="left", padx=2, pady=9)

        self.find_wrap = tk.Frame(toolbar, bg="#F6F9FB", highlightthickness=1, highlightbackground=self.BORDER)
        self.find_wrap.pack(side="left", fill="x", expand=True, padx=(14, 6), pady=7)
        tk.Label(self.find_wrap, text="Ctrl+F", bg="#F6F9FB", fg=self.MUTED, font=(self.FONT, 8, "bold")).pack(side="left", padx=(8, 5))
        self.find_var = tk.StringVar(value=self.query)
        self.find_entry = tk.Entry(self.find_wrap, textvariable=self.find_var, bd=0, relief="flat", bg="#F6F9FB", fg=self.TEXT, insertbackground=self.TEXT, font=(self.FONT, 10))
        self.find_entry.pack(side="left", fill="x", expand=True, padx=(0, 5), pady=7)
        self.find_entry.bind("<Return>", lambda _e: self._search_from_box(next_after=True))
        self.find_entry.bind("<Shift-Return>", lambda _e: self._search_from_box(previous_after=True))
        self.find_count_var = tk.StringVar(value="")
        tk.Label(self.find_wrap, textvariable=self.find_count_var, bg="#F6F9FB", fg=self.MUTED, font=(self.FONT, 8, "bold"), width=10).pack(side="left", padx=4)
        ttk.Button(self.find_wrap, text="▲", width=3, command=lambda: self._goto_relative_match(-1)).pack(side="left", padx=1)
        ttk.Button(self.find_wrap, text="▼", width=3, command=lambda: self._goto_relative_match(1)).pack(side="left", padx=(1, 5))

        ttk.Button(toolbar, text="Abrir externo", command=self._open_external).pack(side="right", padx=(4, 10), pady=9)

        info = tk.Frame(self, bg="#EAF7F2", highlightthickness=1, highlightbackground="#BFDCCF")
        info.pack(fill="x", padx=18, pady=(0, 8))
        self.info_var = tk.StringVar()
        tk.Label(info, textvariable=self.info_var, font=(self.FONT, 9, "bold"), fg=self.PRIMARY_DARK, bg="#EAF7F2", anchor="w", justify="left", wraplength=1060).pack(fill="x", padx=12, pady=(8, 2))
        self.help_var = tk.StringVar(value="Resultados da pesquisa ficam marcados no PDF. Setas ↑/↓ rolam; Ctrl+F pesquisa; Enter/F3 vai ao proximo resultado.")
        tk.Label(info, textvariable=self.help_var, font=(self.FONT, 8), fg=self.MUTED, bg="#EAF7F2", anchor="w").pack(fill="x", padx=12, pady=(0, 8))

        viewer = tk.Frame(self, bg="#DDE5EA")
        viewer.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        viewer.grid_rowconfigure(0, weight=1)
        viewer.grid_columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(viewer, bg="#CBD5DC", highlightthickness=0, takefocus=True)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ybar = ttk.Scrollbar(viewer, orient="vertical", command=self.canvas.yview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar = ttk.Scrollbar(viewer, orient="horizontal", command=self.canvas.xview)
        xbar.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.canvas.bind("<MouseWheel>", self._mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._ctrl_mousewheel)
        self.canvas.bind("<Button-1>", lambda _e: self.canvas.focus_set())
        self._refresh_match_labels()

    def _bind_keys(self) -> None:
        self.bind("<Control-f>", self._focus_find)
        self.bind("<Control-F>", self._focus_find)
        self.bind("<F3>", lambda _e: self._goto_relative_match(1))
        self.bind("<Shift-F3>", lambda _e: self._goto_relative_match(-1))
        self.bind("<Control-plus>", lambda _e: self._change_zoom(0.15))
        self.bind("<Control-equal>", lambda _e: self._change_zoom(0.15))
        self.bind("<Control-minus>", lambda _e: self._change_zoom(-0.15))
        self.bind("<Up>", lambda _e: self._scroll_keyboard(-3, "units", vertical=True))
        self.bind("<Down>", lambda _e: self._scroll_keyboard(3, "units", vertical=True))
        self.bind("<Prior>", lambda _e: self._scroll_keyboard(-1, "pages", vertical=True))
        self.bind("<Next>", lambda _e: self._scroll_keyboard(1, "pages", vertical=True))
        self.bind("<Left>", lambda _e: self._scroll_keyboard(-3, "units", vertical=False))
        self.bind("<Right>", lambda _e: self._scroll_keyboard(3, "units", vertical=False))
        self.bind("<Home>", lambda _e: self._scroll_home_end(False))
        self.bind("<End>", lambda _e: self._scroll_home_end(True))
        self.bind("<Escape>", self._escape)

    def _focus_find(self, _event=None):
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")
        return "break"

    def _escape(self, _event=None):
        if self.focus_get() is self.find_entry:
            self.canvas.focus_set()
            return "break"
        self._close()
        return "break"

    def _search_from_box(self, next_after: bool = False, previous_after: bool = False) -> str:
        term = self.find_var.get().strip()
        if not term or self._searching:
            return "break"
        if term == self.query and self.matches:
            if previous_after:
                self._goto_relative_match(-1)
            elif next_after:
                self._goto_relative_match(1)
            return "break"

        self._searching = True
        self.find_count_var.set("buscando...")
        self.help_var.set("Pesquisando no PDF. Se necessario, o sistema verifica tambem o conteudo por OCR.")

        def worker():
            try:
                matches = engine.search_document_cached(self.pdf_path, term)
                if not matches:
                    matches = engine.deep_search_document(self.pdf_path, term)
                self.after(0, lambda: self._finish_find(term, matches))
            except Exception as exc:
                self.after(0, lambda: self._fail_find(str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        return "break"

    def _finish_find(self, term: str, matches: list[engine.SearchResult]) -> None:
        self._searching = False
        self.query = term
        self.matches = matches
        self.current_match_index = 0
        if not matches:
            self.find_count_var.set("0 resultado")
            self.help_var.set("Nenhuma ocorrencia exata encontrada neste PDF.")
            self.canvas.focus_set()
            self._render_page()
            return
        self.page_index = max(0, matches[0].page - 1)
        self.help_var.set("Resultados exatos marcados. Enter/F3 avanca; Shift+Enter/Shift+F3 volta; setas rolam o documento.")
        self._refresh_match_labels()
        self.canvas.focus_set()
        self._render_page()

    def _fail_find(self, error: str) -> None:
        self._searching = False
        self.find_count_var.set("erro")
        self.help_var.set(error)
        messagebox.showerror("Pesquisar no PDF", error, parent=self)

    def _refresh_match_labels(self) -> None:
        if self.matches:
            self.current_match_index = max(0, min(self.current_match_index, len(self.matches) - 1))
            current = self.matches[self.current_match_index]
            self.find_count_var.set(f"{self.current_match_index + 1}/{len(self.matches)}")
            self.header_detail.set(f"{self.pdf_path.name}  •  Pagina {current.page}  •  Linha {current.line}")
            self.info_var.set(f"Encontrado: {current.snippet}")
        else:
            self.find_count_var.set("0 resultado")
            self.header_detail.set(self.pdf_path.name)
            self.info_var.set(f"Pesquisa: {self.query}")

    def _matches_on_page(self, page_number: int) -> list[tuple[int, engine.SearchResult]]:
        return [(idx, item) for idx, item in enumerate(self.matches) if item.page == page_number]

    def _render_page(self) -> None:
        if not self.doc or self.page_index < 0 or self.page_index >= len(self.doc):
            return
        page = self.doc[self.page_index]
        matrix = fitz.Matrix(self.zoom, self.zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        mode = "RGB" if pix.n >= 3 else "L"
        base = Image.frombytes(mode, [pix.width, pix.height], pix.samples).convert("RGBA")

        page_matches = self._matches_on_page(self.page_index + 1)
        if page_matches:
            overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay, "RGBA")
            for idx, match in page_matches:
                current = idx == self.current_match_index
                fill = self.CURRENT_HIGHLIGHT if current else self.OTHER_HIGHLIGHT
                border = self.CURRENT_BORDER if current else self.OTHER_BORDER
                for x0, y0, x1, y1 in match.match_boxes:
                    left = int(max(0, x0 * self.zoom - 4))
                    top = int(max(0, y0 * self.zoom - 3))
                    right = int(min(base.width, x1 * self.zoom + 4))
                    bottom = int(min(base.height, y1 * self.zoom + 3))
                    draw.rectangle((left, top, right, bottom), fill=fill, outline=border, width=max(2, int(self.zoom * 2)))
            base = Image.alpha_composite(base, overlay)

        self.photo = ImageTk.PhotoImage(base.convert("RGB"))
        self.canvas.delete("all")
        margin = 18
        self.canvas.create_rectangle(margin - 2, margin - 2, margin + base.width + 2, margin + base.height + 2, fill="#AEB9C1", outline="")
        self.canvas.create_image(margin, margin, image=self.photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, base.width + margin * 2, base.height + margin * 2))
        self.zoom_var.set(f"{int(self.zoom * 100)}%")
        self.prev_btn.configure(state="normal" if self.page_index > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.page_index < len(self.doc) - 1 else "disabled")
        self.title(f"Pesquisa PDF - {self.pdf_path.name} - Pagina {self.page_index + 1}/{len(self.doc)}")
        self._refresh_match_labels()
        self.after(45, self._scroll_to_current_match)

    def _current_match(self) -> engine.SearchResult | None:
        if not self.matches:
            return None
        return self.matches[max(0, min(self.current_match_index, len(self.matches) - 1))]

    def _scroll_to_current_match(self) -> None:
        current = self._current_match()
        if not current or current.page != self.page_index + 1 or not current.match_boxes:
            if not self._matches_on_page(self.page_index + 1):
                self.canvas.xview_moveto(0)
                self.canvas.yview_moveto(0)
            self.canvas.focus_set()
            return
        x0 = min(b[0] for b in current.match_boxes) * self.zoom
        y0 = min(b[1] for b in current.match_boxes) * self.zoom
        region = self.canvas.bbox("all")
        if not region:
            return
        total_w = max(1, region[2] - region[0])
        total_h = max(1, region[3] - region[1])
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        target_x = max(0.0, min(1.0, (x0 - view_w * 0.40) / max(1, total_w - view_w))) if total_w > view_w else 0.0
        target_y = max(0.0, min(1.0, (y0 - view_h * 0.40) / max(1, total_h - view_h))) if total_h > view_h else 0.0
        self.canvas.xview_moveto(target_x)
        self.canvas.yview_moveto(target_y)
        self.canvas.focus_set()

    def _goto_relative_match(self, delta: int):
        if not self.matches:
            return "break"
        self.current_match_index = (self.current_match_index + delta) % len(self.matches)
        target_page = self.matches[self.current_match_index].page - 1
        self.page_index = max(0, target_page)
        self._render_page()
        return "break"

    def _change_page(self, delta: int) -> None:
        if not self.doc:
            return
        new_index = max(0, min(len(self.doc) - 1, self.page_index + delta))
        if new_index == self.page_index:
            return
        self.page_index = new_index
        self._schedule_render()

    def _change_zoom(self, delta: float) -> None:
        self.zoom = max(0.65, min(3.2, round(self.zoom + delta, 2)))
        self._schedule_render()

    def _schedule_render(self) -> None:
        if self._render_after:
            try:
                self.after_cancel(self._render_after)
            except Exception:
                pass
        self._render_after = self.after(60, self._render_page)

    def _scroll_keyboard(self, amount: int, what: str, *, vertical: bool) -> str:
        # Quando o campo Ctrl+F esta ativo, preservar edicao normal do texto.
        if self.focus_get() is self.find_entry:
            return ""
        if vertical:
            self.canvas.yview_scroll(amount, what)
        else:
            self.canvas.xview_scroll(amount, what)
        return "break"

    def _scroll_home_end(self, end: bool) -> str:
        if self.focus_get() is self.find_entry:
            return ""
        self.canvas.yview_moveto(1.0 if end else 0.0)
        return "break"

    def _mousewheel(self, event) -> str:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"

    def _ctrl_mousewheel(self, event) -> str:
        self._change_zoom(0.15 if event.delta > 0 else -0.15)
        return "break"

    def _open_external(self) -> None:
        try:
            engine.open_pdf_at_occurrence(self.pdf_path, page=self.page_index + 1, query=self.query)
        except Exception as exc:
            messagebox.showerror("Abrir PDF", str(exc), parent=self)

    def _close(self) -> None:
        try:
            if self.doc:
                self.doc.close()
        except Exception:
            pass
        self.destroy()


def open_occurrence(parent: tk.Misc, result: engine.SearchResult, query: str = "") -> OccurrenceViewer:
    return OccurrenceViewer(parent, result, query)
