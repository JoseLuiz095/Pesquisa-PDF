from __future__ import annotations

import os
import platform
import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import fitz
from PIL import Image, ImageDraw, ImageTk

from pesquisa_pdf_app import engine


class OccurrenceViewer(tk.Toplevel):
    """Visualizador interno simples para uma ocorrencia encontrada.

    Renderiza o PDF com PyMuPDF e desenha o destaque sobre a imagem renderizada.
    O PDF original nunca e alterado e nenhum navegador e necessario.
    """

    BG = "#EEF3F6"
    SURFACE = "#FFFFFF"
    NAVY = "#123247"
    TEXT = "#172433"
    MUTED = "#6C7A89"
    BORDER = "#D8E2E8"
    PRIMARY = "#14805F"
    PRIMARY_DARK = "#0E664B"
    HIGHLIGHT = (42, 196, 103, 78)
    HIGHLIGHT_BORDER = (16, 132, 75, 235)
    FONT = "Segoe UI"

    def __init__(self, parent: tk.Misc, result: engine.SearchResult, query: str = "") -> None:
        super().__init__(parent)
        self.result = result
        self.query = query
        self.pdf_path = Path(result.full_path).resolve()
        self.page_index = max(0, int(result.page) - 1)
        self.zoom = 1.45
        self.doc: fitz.Document | None = None
        self.photo: ImageTk.PhotoImage | None = None
        self._render_after: str | None = None

        self.title(f"Ocorrencia localizada - {result.file_name}")
        self.geometry("1100x780")
        self.minsize(820, 560)
        self.configure(bg=self.BG)
        self.transient(parent)

        try:
            self.doc = fitz.open(self.pdf_path)
        except Exception as exc:
            messagebox.showerror("Abrir PDF", f"Nao foi possivel abrir o PDF.\n\n{exc}", parent=parent)
            self.destroy()
            return

        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build_ui()
        self.after(70, self._render_page)

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=self.NAVY, height=78)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="Ocorrencia localizada",
            font=(self.FONT, 17, "bold"),
            fg="white",
            bg=self.NAVY,
        ).pack(anchor="w", padx=22, pady=(14, 0))
        tk.Label(
            header,
            text=f"{self.result.file_name}  •  Pagina {self.result.page}  •  Linha {self.result.line}",
            font=(self.FONT, 10),
            fg="#D7E7F0",
            bg=self.NAVY,
        ).pack(anchor="w", padx=22, pady=(2, 0))

        toolbar = tk.Frame(self, bg=self.SURFACE, highlightthickness=1, highlightbackground=self.BORDER)
        toolbar.pack(fill="x", padx=18, pady=(14, 8))

        self.prev_btn = ttk.Button(toolbar, text="◀ Pagina anterior", command=lambda: self._change_page(-1))
        self.prev_btn.pack(side="left", padx=(12, 4), pady=9)
        self.next_btn = ttk.Button(toolbar, text="Proxima pagina ▶", command=lambda: self._change_page(1))
        self.next_btn.pack(side="left", padx=4, pady=9)

        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=10, pady=8)
        ttk.Button(toolbar, text="−", width=3, command=lambda: self._change_zoom(-0.15)).pack(side="left", padx=3, pady=9)
        self.zoom_var = tk.StringVar(value="145%")
        tk.Label(toolbar, textvariable=self.zoom_var, bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 9, "bold"), width=7).pack(side="left")
        ttk.Button(toolbar, text="+", width=3, command=lambda: self._change_zoom(0.15)).pack(side="left", padx=3, pady=9)

        ttk.Button(toolbar, text="Abrir no programa padrao", command=self._open_external).pack(side="right", padx=12, pady=9)

        info = tk.Frame(self, bg="#EAF7F2", highlightthickness=1, highlightbackground="#BFDCCF")
        info.pack(fill="x", padx=18, pady=(0, 8))
        tk.Label(
            info,
            text=f"Encontrado: {self.result.snippet}",
            font=(self.FONT, 9, "bold"),
            fg=self.PRIMARY_DARK,
            bg="#EAF7F2",
            anchor="w",
            justify="left",
            wraplength=1000,
        ).pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(
            info,
            text="A area verde indica o local encontrado. O arquivo original nao e alterado.",
            font=(self.FONT, 8),
            fg=self.MUTED,
            bg="#EAF7F2",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 8))

        viewer = tk.Frame(self, bg="#DDE5EA")
        viewer.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        viewer.grid_rowconfigure(0, weight=1)
        viewer.grid_columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(viewer, bg="#CBD5DC", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ybar = ttk.Scrollbar(viewer, orient="vertical", command=self.canvas.yview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar = ttk.Scrollbar(viewer, orient="horizontal", command=self.canvas.xview)
        xbar.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.canvas.bind("<MouseWheel>", self._mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._ctrl_mousewheel)
        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<Control-plus>", lambda _e: self._change_zoom(0.15))
        self.bind("<Control-minus>", lambda _e: self._change_zoom(-0.15))

    def _boxes_for_current_page(self) -> tuple[tuple[float, float, float, float], ...]:
        if self.page_index + 1 != self.result.page:
            return ()
        return self.result.match_boxes

    def _render_page(self) -> None:
        if not self.doc or self.page_index < 0 or self.page_index >= len(self.doc):
            return
        page = self.doc[self.page_index]
        matrix = fitz.Matrix(self.zoom, self.zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        mode = "RGB" if pix.n >= 3 else "L"
        base = Image.frombytes(mode, [pix.width, pix.height], pix.samples).convert("RGBA")

        boxes = self._boxes_for_current_page()
        if boxes:
            overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay, "RGBA")
            for x0, y0, x1, y1 in boxes:
                left = int(max(0, x0 * self.zoom - 4))
                top = int(max(0, y0 * self.zoom - 3))
                right = int(min(base.width, x1 * self.zoom + 4))
                bottom = int(min(base.height, y1 * self.zoom + 3))
                draw.rectangle((left, top, right, bottom), fill=self.HIGHLIGHT, outline=self.HIGHLIGHT_BORDER, width=max(2, int(self.zoom * 2)))
            base = Image.alpha_composite(base, overlay)

        self.photo = ImageTk.PhotoImage(base.convert("RGB"))
        self.canvas.delete("all")
        # Margem visual de pagina.
        margin = 18
        self.canvas.create_rectangle(margin - 2, margin - 2, margin + base.width + 2, margin + base.height + 2, fill="#AEB9C1", outline="")
        self.canvas.create_image(margin, margin, image=self.photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, base.width + margin * 2, base.height + margin * 2))
        self.zoom_var.set(f"{int(self.zoom * 100)}%")
        self.prev_btn.configure(state="normal" if self.page_index > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.page_index < len(self.doc) - 1 else "disabled")
        self.title(f"Ocorrencia localizada - {self.result.file_name} - Pagina {self.page_index + 1}/{len(self.doc)}")
        self.after(40, self._scroll_to_match)

    def _scroll_to_match(self) -> None:
        boxes = self._boxes_for_current_page()
        if not boxes:
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            return
        x0 = min(b[0] for b in boxes) * self.zoom
        y0 = min(b[1] for b in boxes) * self.zoom
        region = self.canvas.bbox("all")
        if not region:
            return
        total_w = max(1, region[2] - region[0])
        total_h = max(1, region[3] - region[1])
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        target_x = max(0.0, min(1.0, (x0 - view_w * 0.35) / max(1, total_w - view_w))) if total_w > view_w else 0.0
        target_y = max(0.0, min(1.0, (y0 - view_h * 0.35) / max(1, total_h - view_h))) if total_h > view_h else 0.0
        self.canvas.xview_moveto(target_x)
        self.canvas.yview_moveto(target_y)

    def _change_page(self, delta: int) -> None:
        if not self.doc:
            return
        new_index = max(0, min(len(self.doc) - 1, self.page_index + delta))
        if new_index == self.page_index:
            return
        self.page_index = new_index
        self._schedule_render()

    def _change_zoom(self, delta: float) -> None:
        self.zoom = max(0.65, min(3.0, round(self.zoom + delta, 2)))
        self._schedule_render()

    def _schedule_render(self) -> None:
        if self._render_after:
            try:
                self.after_cancel(self._render_after)
            except Exception:
                pass
        self._render_after = self.after(60, self._render_page)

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
