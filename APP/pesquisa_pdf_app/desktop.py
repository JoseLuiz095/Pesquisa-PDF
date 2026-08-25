from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
import webbrowser
import sys
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk

from pesquisa_pdf_app import engine, updater, viewer
from pesquisa_pdf_app.version import APP_NAME, GITHUB_URL, __version__

def _resource_path(*parts: str) -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidate = Path(meipass).joinpath(*parts)
            if candidate.exists():
                return candidate
        exe_dir = Path(sys.executable).resolve().parent
        for base in (exe_dir, exe_dir / "_internal"):
            candidate = base.joinpath(*parts)
            if candidate.exists():
                return candidate
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent.joinpath(*parts)
        if candidate.exists():
            return candidate
    return Path(*parts)


class SlimScrollbar(tk.Canvas):
    def __init__(self, master, command, *, width=7, bg="#F5F7FA", thumb="#B8C4CF", active="#8796A5"):
        super().__init__(master, width=width, highlightthickness=0, bd=0, bg=bg, cursor="arrow")
        self.command = command
        self.thumb_color = thumb
        self.active_color = active
        self.first = 0.0
        self.last = 1.0
        self._drag_y = 0
        self._drag_first = 0.0
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Enter>", lambda _e: self._draw(active=True))
        self.bind("<Leave>", lambda _e: self._draw(active=False))

    def set(self, first, last):
        self.first = max(0.0, min(1.0, float(first)))
        self.last = max(self.first, min(1.0, float(last)))
        self._draw()

    def _thumb_bounds(self):
        height = max(1, self.winfo_height())
        if self.first <= 0 and self.last >= 1:
            return 0, 0
        top = int(self.first * height)
        bottom = int(self.last * height)
        if bottom - top < 30:
            bottom = min(height, top + 30)
            top = max(0, bottom - 30)
        return top, bottom

    def _draw(self, active=False):
        self.delete("all")
        top, bottom = self._thumb_bounds()
        if bottom <= top:
            return
        width = self.winfo_width()
        color = self.active_color if active else self.thumb_color
        self.create_rectangle(2, top + 2, max(3, width - 2), bottom - 2, fill=color, outline="")

    def _press(self, event):
        top, bottom = self._thumb_bounds()
        if top <= event.y <= bottom:
            self._drag_y = event.y
            self._drag_first = self.first
        else:
            height = max(1, self.winfo_height())
            fraction = max(0.0, min(1.0, event.y / height - (self.last - self.first) / 2))
            self.command("moveto", fraction)
            self._drag_y = event.y
            self._drag_first = fraction

    def _drag(self, event):
        height = max(1, self.winfo_height())
        delta = (event.y - self._drag_y) / height
        max_first = max(0.0, 1.0 - (self.last - self.first))
        self.command("moveto", max(0.0, min(max_first, self._drag_first + delta)))


class PdfSearchApp(tk.Tk):
    BG = "#F3F6F9"
    SURFACE = "#FFFFFF"
    SURFACE_ALT = "#F8FAFC"
    NAVY = "#123247"
    NAVY_2 = "#173F57"
    TEXT = "#172433"
    MUTED = "#6C7A89"
    BORDER = "#DEE6EC"
    PRIMARY = "#14805F"
    PRIMARY_DARK = "#0E664B"
    PRIMARY_SOFT = "#EAF7F2"
    SUCCESS = "#14805F"
    WARNING = "#A66A13"
    DANGER = "#B44242"
    WARNING_BG = "#FFF7E8"
    FONT = "Segoe UI"

    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} - Localizador de Documentos")

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(1280, max(1020, screen_w - 90))
        height = min(790, max(650, screen_h - 100))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 8)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(980, 620)
        self.configure(bg=self.BG)
        self._window_icon_image = None
        self._header_icon_image = None
        self._apply_window_icon()

        self.selected_folder: Path | None = None
        self.node_paths: dict[str, Path] = {}
        self.loaded_nodes: set[str] = set()
        self.events: queue.Queue = queue.Queue()
        self.search_thread: threading.Thread | None = None
        self.last_results: list[engine.SearchResult] = []
        self.result_by_iid: dict[str, engine.SearchResult] = {}
        self.last_query = ""
        self.current_page = "pesquisa"
        self.update_info: updater.UpdateInfo | None = None

        self.scope_var = tk.StringVar(value="Selecione uma pasta na \u00e1rvore")
        self.status_var = tk.StringVar(value="Aguardando pesquisa")
        self.update_status_var = tk.StringVar(value=f"Vers\u00e3o instalada: v{__version__}")
        self.update_detail_var = tk.StringVar(value="A verifica\u00e7\u00e3o autom\u00e1tica ocorre ap\u00f3s abrir o aplicativo.")
        self.root_path_var = tk.StringVar(value="Pasta raiz ainda n\u00e3o configurada")
        self.ocr_status_var = tk.StringVar(value=self._ocr_status_text())

        self._configure_style()
        self._build()
        self._initialize_root()
        self.after(100, self._poll_events)
        self.after(2200, lambda: self._check_update(silent=True))
        self.after(300, self.search_entry.focus_set)

    def _apply_window_icon(self) -> None:
        try:
            icon_path = _resource_path("RECURSOS", "icone_pesquisa_pdf.png")
            image = Image.open(icon_path).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
            self._window_icon_image = ImageTk.PhotoImage(image)
            self.iconphoto(True, self._window_icon_image)
        except Exception:
            self._window_icon_image = None

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("Accent.TButton", font=(self.FONT, 10, "bold"), padding=(18, 10), borderwidth=0)
        style.map(
            "Accent.TButton",
            background=[("active", self.PRIMARY_DARK), ("disabled", "#ADC9BE"), ("!disabled", self.PRIMARY)],
            foreground=[("disabled", "#F7F9F8"), ("!disabled", "#FFFFFF")],
        )
        style.configure("Secondary.TButton", font=(self.FONT, 9, "bold"), padding=(12, 8))
        style.configure("Ghost.TButton", font=(self.FONT, 9), padding=(7, 5), borderwidth=0)
        style.configure(
            "Modern.Horizontal.TProgressbar",
            troughcolor="#E6EDF2",
            background=self.PRIMARY,
            bordercolor="#E6EDF2",
            lightcolor=self.PRIMARY,
            darkcolor=self.PRIMARY,
            thickness=6,
        )
        style.configure(
            "Folder.Treeview",
            background=self.SURFACE_ALT,
            fieldbackground=self.SURFACE_ALT,
            foreground=self.TEXT,
            rowheight=30,
            borderwidth=0,
            relief="flat",
            font=(self.FONT, 9),
        )
        style.map(
            "Folder.Treeview",
            background=[("selected", self.PRIMARY_SOFT)],
            foreground=[("selected", self.PRIMARY_DARK)],
        )
        style.configure(
            "Results.Treeview",
            background=self.SURFACE,
            fieldbackground=self.SURFACE,
            foreground=self.TEXT,
            rowheight=32,
            borderwidth=0,
            font=(self.FONT, 9),
        )
        style.configure(
            "Results.Treeview.Heading",
            background="#EEF3F6",
            foreground=self.TEXT,
            borderwidth=0,
            relief="flat",
            font=(self.FONT, 9, "bold"),
            padding=(7, 9),
        )
        style.map(
            "Results.Treeview",
            background=[("selected", self.PRIMARY_SOFT)],
            foreground=[("selected", self.TEXT)],
        )
        style.configure("TEntry", padding=8, fieldbackground="#FBFCFD")

    def _build(self) -> None:
        self._build_header()
        self._build_navigation()

        content = tk.Frame(self, bg=self.BG)
        content.pack(fill="both", expand=True, padx=20, pady=(12, 14))
        self.page_search = tk.Frame(content, bg=self.BG)
        self.page_config = tk.Frame(content, bg=self.BG)
        self.page_updates = tk.Frame(content, bg=self.BG)
        for frame in (self.page_search, self.page_config, self.page_updates):
            frame.place(relx=0, rely=0, relwidth=1, relheight=1)

        self._build_search_page(self.page_search)
        self._build_config_page(self.page_config)
        self._build_updates_page(self.page_updates)
        self._show_page("pesquisa")

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=self.NAVY, height=68)
        header.pack(fill="x")
        header.pack_propagate(False)
        inner = tk.Frame(header, bg=self.NAVY)
        inner.pack(fill="both", expand=True, padx=22, pady=10)

        try:
            icon_path = _resource_path("RECURSOS", "icone_pesquisa_pdf.png")
            image = Image.open(icon_path).convert("RGBA").resize((46, 46), Image.Resampling.LANCZOS)
            self._header_icon_image = ImageTk.PhotoImage(image)
            tk.Label(inner, image=self._header_icon_image, bg=self.NAVY, bd=0).pack(side="left", padx=(0, 12))
        except Exception:
            self._header_icon_image = None

        brand = tk.Frame(inner, bg=self.NAVY)
        brand.pack(side="left", fill="y")
        tk.Label(brand, text="Pesquisa PDF", bg=self.NAVY, fg="white", font=(self.FONT, 18, "bold")).pack(anchor="w")
        tk.Label(
            brand,
            text="Localizador r\u00e1pido de valores, textos e documentos",
            bg=self.NAVY,
            fg="#BFD0DB",
            font=(self.FONT, 8),
        ).pack(anchor="w")

        tk.Label(
            inner,
            text="PESQUISA LOCAL",
            bg=self.NAVY_2,
            fg="#D1EEE2",
            font=(self.FONT, 8, "bold"),
            padx=12,
            pady=6,
        ).pack(side="right", anchor="center")

    def _build_navigation(self) -> None:
        nav = tk.Frame(self, bg=self.SURFACE, height=46, highlightthickness=1, highlightbackground=self.BORDER)
        nav.pack(fill="x")
        nav.pack_propagate(False)
        inner = tk.Frame(nav, bg=self.SURFACE)
        inner.pack(fill="both", expand=True, padx=20, pady=6)
        self.nav_search = self._nav_button(inner, "Pesquisa", lambda: self._show_page("pesquisa"))
        self.nav_config = self._nav_button(inner, "Configura\u00e7\u00f5es", lambda: self._show_page("configuracoes"))
        self.nav_updates = self._nav_button(inner, "Atualiza\u00e7\u00f5es", lambda: self._show_page("atualizacoes"))
        for idx, button in enumerate((self.nav_search, self.nav_config, self.nav_updates)):
            button.pack(side="left", padx=(0 if idx == 0 else 6, 0))

    def _nav_button(self, parent, text, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            relief="flat",
            bd=0,
            bg=self.SURFACE,
            activebackground=self.PRIMARY_SOFT,
            fg=self.MUTED,
            activeforeground=self.PRIMARY_DARK,
            font=(self.FONT, 9, "bold"),
            padx=16,
            pady=7,
            cursor="hand2",
        )

    def _show_page(self, page: str) -> None:
        self.current_page = page
        pages = {
            "pesquisa": (self.page_search, self.nav_search),
            "configuracoes": (self.page_config, self.nav_config),
            "atualizacoes": (self.page_updates, self.nav_updates),
        }
        frame, active = pages.get(page, pages["pesquisa"])
        frame.lift()
        for button in (self.nav_search, self.nav_config, self.nav_updates):
            is_active = button is active
            button.configure(
                bg=self.PRIMARY_SOFT if is_active else self.SURFACE,
                fg=self.PRIMARY_DARK if is_active else self.MUTED,
            )
        if page == "pesquisa":
            self.after(120, self.search_entry.focus_set)

    def _card(self, parent, padx=18, pady=15):
        frame = tk.Frame(parent, bg=self.SURFACE, highlightthickness=1, highlightbackground=self.BORDER)
        inner = tk.Frame(frame, bg=self.SURFACE)
        inner.pack(fill="both", expand=True, padx=padx, pady=pady)
        return frame, inner

    def _build_search_page(self, parent) -> None:
        # A tela de pesquisa precisa aproveitar principalmente a ALTURA da janela.
        # Em monitores 1366x768 o bloco superior e os resultados dividem o espaco
        # de forma proporcional, evitando grandes areas vazias.
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(2, weight=1)

        intro = tk.Frame(parent, bg=self.BG)
        intro.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tk.Label(intro, text="Pesquisa de documentos", bg=self.BG, fg=self.TEXT, font=(self.FONT, 17, "bold")).pack(anchor="w")
        tk.Label(
            intro,
            text="Escolha a pasta e informe o que precisa encontrar. O sistema pesquisa somente naquele local e nas subpastas.",
            bg=self.BG,
            fg=self.MUTED,
            font=(self.FONT, 9),
        ).pack(anchor="w", pady=(2, 0))

        self.update_banner = tk.Frame(parent, bg=self.WARNING_BG, highlightthickness=1, highlightbackground="#EBCB8C")
        self.update_banner.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.update_banner.grid_columnconfigure(0, weight=1)
        self.update_banner_text = tk.Label(
            self.update_banner,
            text="",
            bg=self.WARNING_BG,
            fg="#7A4B05",
            font=(self.FONT, 9, "bold"),
            anchor="w",
        )
        self.update_banner_text.grid(row=0, column=0, sticky="ew", padx=(12, 8), pady=9)
        ttk.Button(
            self.update_banner,
            text="Ver atualiza\u00e7\u00e3o",
            style="Secondary.TButton",
            command=lambda: self._show_page("atualizacoes"),
        ).grid(row=0, column=1, padx=(0, 10), pady=6)
        self.update_banner.grid_remove()

        workflow = tk.Frame(parent, bg=self.BG)
        workflow.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        workflow.grid_rowconfigure(0, weight=1)
        # A arvore ocupa toda a altura util da tela. Em resolucoes largas,
        # mantemos cerca de 40% para pastas e 60% para pesquisa/resultados.
        workflow.grid_columnconfigure(0, weight=4, minsize=430)
        workflow.grid_columnconfigure(1, weight=6, minsize=560)

        folder_card, folder_body = self._card(workflow, padx=14, pady=13)
        folder_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        folder_body.grid_rowconfigure(3, weight=1)
        folder_body.grid_columnconfigure(0, weight=1)

        title_row = tk.Frame(folder_body, bg=self.SURFACE)
        title_row.grid(row=0, column=0, sticky="ew")
        tk.Label(title_row, text="1", bg=self.PRIMARY, fg="white", font=(self.FONT, 8, "bold"), width=3, pady=3).pack(side="left")
        tk.Label(title_row, text="Onde pesquisar", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 11, "bold")).pack(side="left", padx=(8, 0))
        tk.Label(
            folder_body,
            text="Selecione a menor pasta poss\u00edvel para ganhar velocidade.",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(self.FONT, 8),
        ).grid(row=1, column=0, sticky="w", pady=(6, 8))

        self.folder_root_badge = tk.Label(
            folder_body,
            text="Raiz n\u00e3o configurada",
            bg=self.SURFACE_ALT,
            fg=self.MUTED,
            font=(self.FONT, 8, "bold"),
            anchor="w",
            padx=8,
            pady=5,
        )
        self.folder_root_badge.grid(row=2, column=0, sticky="ew", pady=(0, 7))

        tree_wrap = tk.Frame(folder_body, bg=self.SURFACE_ALT, highlightthickness=1, highlightbackground=self.BORDER)
        tree_wrap.grid(row=3, column=0, sticky="nsew")
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(tree_wrap, show="tree", selectmode="browse", style="Folder.Treeview", height=14)
        self.tree.grid(row=0, column=0, sticky="nsew")
        # Scroll vertical maior e mais facil de usar. O caminho completo da pasta
        # selecionada aparece no card da direita, portanto nao precisamos ocupar
        # altura com uma barra horizontal cinza permanente.
        tree_scroll = SlimScrollbar(tree_wrap, self.tree.yview, width=13, bg=self.SURFACE_ALT)
        tree_scroll.grid(row=0, column=1, sticky="ns", padx=(4, 4), pady=4)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        right = tk.Frame(workflow, bg=self.BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        search_card, search_body = self._card(right, padx=18, pady=15)
        search_card.grid(row=0, column=0, sticky="ew")
        search_body.grid_columnconfigure(0, weight=1)
        title_row2 = tk.Frame(search_body, bg=self.SURFACE)
        title_row2.grid(row=0, column=0, sticky="ew", columnspan=2)
        tk.Label(title_row2, text="2", bg=self.PRIMARY, fg="white", font=(self.FONT, 8, "bold"), width=3, pady=3).pack(side="left")
        tk.Label(title_row2, text="O que deseja encontrar?", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 11, "bold")).pack(side="left", padx=(8, 0))
        tk.Label(
            search_body,
            text="Busca exata: 423 n\u00e3o encontra 343423859. Valores aceitam formata\u00e7\u00f5es como 7043,51 ou 7.043,51.",
            bg=self.SURFACE, fg=self.MUTED, font=(self.FONT, 8), anchor="w"
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(7, 0))

        entry_wrap = tk.Frame(search_body, bg="#FBFCFD", highlightthickness=1, highlightbackground=self.BORDER)
        entry_wrap.grid(row=2, column=0, sticky="ew", pady=(8, 10), padx=(0, 9))
        entry_wrap.grid_columnconfigure(0, weight=1)
        self.search_entry = tk.Entry(
            entry_wrap,
            bd=0,
            relief="flat",
            bg="#FBFCFD",
            fg=self.TEXT,
            insertbackground=self.TEXT,
            font=(self.FONT, 12),
        )
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=12, pady=11)
        self.search_entry.bind("<Return>", lambda _e: self._start_search())
        self.search_button = ttk.Button(search_body, text="Pesquisar", style="Accent.TButton", command=self._start_search)
        self.search_button.grid(row=2, column=1, pady=(8, 10))

        scope_box = tk.Frame(search_body, bg=self.PRIMARY_SOFT, highlightthickness=1, highlightbackground="#CFE8DD")
        scope_box.grid(row=3, column=0, columnspan=2, sticky="ew")
        scope_box.grid_columnconfigure(1, weight=1)
        tk.Label(scope_box, text="PASTA", bg=self.PRIMARY_SOFT, fg=self.PRIMARY_DARK, font=(self.FONT, 7, "bold"), padx=10).grid(row=0, column=0, sticky="w", pady=8)
        self.scope_label = tk.Label(
            scope_box,
            textvariable=self.scope_var,
            bg=self.PRIMARY_SOFT,
            fg=self.PRIMARY_DARK,
            font=(self.FONT, 8, "bold"),
            anchor="w",
            justify="left",
            wraplength=620,
        )
        self.scope_label.grid(row=0, column=1, sticky="ew", pady=8, padx=(0, 10))
        search_body.bind(
            "<Configure>",
            lambda e: self.scope_label.configure(wraplength=max(320, e.width - 105)),
        )

        status_card, status_body = self._card(right, padx=16, pady=11)
        status_card.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        status_body.grid_columnconfigure(0, weight=1)
        top_status = tk.Frame(status_body, bg=self.SURFACE)
        top_status.grid(row=0, column=0, sticky="ew")
        top_status.grid_columnconfigure(0, weight=1)
        tk.Label(top_status, text="STATUS", bg=self.SURFACE, fg=self.MUTED, font=(self.FONT, 7, "bold")).grid(row=0, column=0, sticky="w")
        self.status_label = tk.Label(top_status, textvariable=self.status_var, bg=self.SURFACE, fg=self.PRIMARY, font=(self.FONT, 8, "bold"))
        self.status_label.grid(row=0, column=1, sticky="e")
        self.progress = ttk.Progressbar(status_body, maximum=100, style="Modern.Horizontal.TProgressbar")
        self.progress.grid(row=1, column=0, sticky="ew", pady=(7, 2))

        results_card, results_body = self._card(right, padx=0, pady=0)
        results_card.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        results_body.grid_rowconfigure(1, weight=1)
        results_body.grid_columnconfigure(0, weight=1)

        result_header = tk.Frame(results_body, bg=self.SURFACE)
        result_header.grid(row=0, column=0, sticky="ew", padx=15, pady=(12, 8))
        result_header.grid_columnconfigure(0, weight=1)
        self.result_title = tk.Label(result_header, text="Resultados", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 11, "bold"), anchor="w")
        self.result_title.grid(row=0, column=0, sticky="ew")
        tk.Label(
            result_header,
            text="Clique em uma ocorr\u00eancia: o PDF abre marcado. No visualizador, use Ctrl+F, F3 e as setas.",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(self.FONT, 8),
        ).grid(row=0, column=1, sticky="e")

        tree_results_wrap = tk.Frame(results_body, bg=self.SURFACE_ALT, highlightthickness=1, highlightbackground=self.BORDER)
        tree_results_wrap.grid(row=1, column=0, sticky="nsew", padx=15)
        tree_results_wrap.grid_rowconfigure(0, weight=1)
        tree_results_wrap.grid_columnconfigure(0, weight=1)
        columns = ("pdf", "page", "line", "source", "snippet")
        self.results_tree = ttk.Treeview(
            tree_results_wrap,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Results.Treeview",
            cursor="hand2",
            height=8,
        )
        headings = {
            "pdf": "Arquivo",
            "page": "P\u00e1gina",
            "line": "Linha",
            "source": "Leitura",
            "snippet": "Trecho encontrado",
        }
        for key, label in headings.items():
            self.results_tree.heading(key, text=label)
        self.results_tree.column("pdf", width=180, minwidth=135, anchor="w")
        self.results_tree.column("page", width=55, minwidth=50, anchor="center", stretch=False)
        self.results_tree.column("line", width=52, minwidth=48, anchor="center", stretch=False)
        self.results_tree.column("source", width=65, minwidth=58, anchor="center", stretch=False)
        self.results_tree.column("snippet", width=390, minwidth=240, anchor="w")
        self.results_tree.grid(row=0, column=0, sticky="nsew")
        result_scroll_y = SlimScrollbar(tree_results_wrap, self.results_tree.yview, width=6, bg=self.SURFACE_ALT)
        result_scroll_y.grid(row=0, column=1, sticky="ns", padx=(2, 2), pady=2)
        self.results_tree.configure(yscrollcommand=result_scroll_y.set)
        self.results_tree.bind("<ButtonRelease-1>", self._open_clicked_result)
        self.results_tree.bind("<Return>", self._open_selected_result)
        self.results_tree.bind("<<TreeviewSelect>>", self._show_selected_detail)

        self.detail_label = tk.Label(
            results_body,
            text="",
            bg=self.SURFACE_ALT,
            fg="#405467",
            font=(self.FONT, 8),
            justify="left",
            anchor="w",
            wraplength=980,
            padx=11,
            pady=8,
        )
        self.detail_label.grid(row=2, column=0, sticky="ew", padx=15, pady=(7, 12))
        self.detail_label.grid_remove()
        results_body.bind(
            "<Configure>",
            lambda e: self.detail_label.configure(wraplength=max(500, e.width - 60)),
        )
        self.empty_label = tk.Label(
            tree_results_wrap,
            text="Selecione uma pasta, informe o que procurar e pressione Enter.",
            bg=self.SURFACE_ALT,
            fg="#98A2B3",
            font=(self.FONT, 9),
        )
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")

    def _build_config_page(self, parent) -> None:
        tk.Label(parent, text="Configura\u00e7\u00f5es", bg=self.BG, fg=self.TEXT, font=(self.FONT, 17, "bold")).pack(anchor="w")
        tk.Label(
            parent,
            text="Defina onde ficam os documentos. O aplicativo pode permanecer instalado em qualquer outro local.",
            bg=self.BG,
            fg=self.MUTED,
            font=(self.FONT, 9),
        ).pack(anchor="w", pady=(2, 10))

        root_card, root_body = self._card(parent, padx=22, pady=18)
        root_card.pack(fill="x")
        tk.Label(root_body, text="Pasta raiz dos documentos", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 12, "bold")).pack(anchor="w")
        tk.Label(
            root_body,
            textvariable=self.root_path_var,
            bg=self.SURFACE_ALT,
            fg=self.TEXT,
            font=(self.FONT, 9),
            anchor="w",
            justify="left",
            padx=12,
            pady=11,
        ).pack(fill="x", pady=(10, 10))
        actions = tk.Frame(root_body, bg=self.SURFACE)
        actions.pack(fill="x")
        ttk.Button(actions, text="Alterar pasta raiz", style="Accent.TButton", command=self._choose_root).pack(side="left")
        ttk.Button(actions, text="Abrir pasta", style="Secondary.TButton", command=self._open_root_folder).pack(side="left", padx=(8, 0))

        support_card, support_body = self._card(parent, padx=22, pady=17)
        support_card.pack(fill="x", pady=(10, 0))
        tk.Label(support_body, text="Motor de pesquisa", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 11, "bold")).pack(anchor="w")
        status_box = tk.Frame(support_body, bg=self.SURFACE_ALT, highlightthickness=1, highlightbackground=self.BORDER)
        status_box.pack(fill="x", pady=(10, 10))
        tk.Label(status_box, text="OCR", bg=self.SURFACE_ALT, fg=self.MUTED, font=(self.FONT, 8, "bold"), padx=12, pady=10).pack(side="left")
        tk.Label(status_box, textvariable=self.ocr_status_var, bg=self.SURFACE_ALT, fg=self.TEXT, font=(self.FONT, 8), padx=6).pack(side="left")
        ttk.Button(support_body, text="Limpar cache de pesquisa", style="Secondary.TButton", command=self._clear_cache).pack(anchor="w")

    def _build_updates_page(self, parent) -> None:
        tk.Label(parent, text="Atualiza\u00e7\u00f5es", bg=self.BG, fg=self.TEXT, font=(self.FONT, 17, "bold")).pack(anchor="w")
        tk.Label(
            parent,
            text="O aplicativo consulta a \u00faltima Release do GitHub e somente instala pacotes validados por SHA-256.",
            bg=self.BG,
            fg=self.MUTED,
            font=(self.FONT, 9),
        ).pack(anchor="w", pady=(2, 10))

        card, body = self._card(parent, padx=22, pady=18)
        card.pack(fill="x")
        top = tk.Frame(body, bg=self.SURFACE)
        top.pack(fill="x")
        tk.Label(top, text="Atualiza\u00e7\u00e3o do sistema", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 12, "bold")).pack(side="left")
        tk.Label(
            top,
            text=f"v{__version__}",
            bg=self.PRIMARY_SOFT,
            fg=self.PRIMARY_DARK,
            font=(self.FONT, 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right")

        status_box = tk.Frame(body, bg=self.SURFACE_ALT, highlightthickness=1, highlightbackground=self.BORDER)
        status_box.pack(fill="x", pady=(12, 9))
        self.update_dot = tk.Label(status_box, text="\u25cf", bg=self.SURFACE_ALT, fg=self.MUTED, font=(self.FONT, 12, "bold"))
        self.update_dot.pack(side="left", padx=(12, 8), pady=12, anchor="n")
        text_wrap = tk.Frame(status_box, bg=self.SURFACE_ALT)
        text_wrap.pack(side="left", fill="x", expand=True, pady=9, padx=(0, 12))
        tk.Label(
            text_wrap,
            textvariable=self.update_status_var,
            bg=self.SURFACE_ALT,
            fg=self.TEXT,
            font=(self.FONT, 9, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            text_wrap,
            textvariable=self.update_detail_var,
            bg=self.SURFACE_ALT,
            fg=self.MUTED,
            font=(self.FONT, 8),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(2, 0))

        self.update_progress = ttk.Progressbar(body, mode="determinate", maximum=100, style="Modern.Horizontal.TProgressbar")
        self.update_progress.pack(fill="x", pady=(0, 12))
        actions = tk.Frame(body, bg=self.SURFACE)
        actions.pack(fill="x")
        ttk.Button(actions, text="Abrir GitHub", style="Secondary.TButton", command=lambda: webbrowser.open(GITHUB_URL)).pack(side="left")
        self.btn_check_update = ttk.Button(actions, text="Verificar atualiza\u00e7\u00e3o", style="Secondary.TButton", command=lambda: self._check_update(False))
        self.btn_check_update.pack(side="right")
        self.btn_install_update = ttk.Button(actions, text="Atualizar agora", style="Accent.TButton", command=self._install_update)
        self.btn_install_update.pack(side="right", padx=(0, 8))
        self.btn_install_update.configure(state="disabled")

        info_card, info_body = self._card(parent, padx=18, pady=14)
        info_card.pack(fill="x", pady=(10, 0))
        tk.Label(info_body, text="Publica\u00e7\u00e3o simples", bg=self.SURFACE, fg=self.TEXT, font=(self.FONT, 10, "bold")).pack(anchor="w")
        tk.Label(
            info_body,
            text=(
                "No computador de desenvolvimento, execute PUBLICAR_NOVA_VERSAO.bat informando a nova vers\u00e3o. "
                "O script gera PesquisaPDF-Setup.exe + SHA-256, envia o c\u00f3digo ao GitHub e cria a Release completa."
            ),
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(self.FONT, 8),
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

    def _ocr_status_text(self) -> str:
        if engine.TESSERACT_PATH:
            lang = engine.OCR_LANGUAGE or "padr\u00e3o"
            return f"Ativo - Tesseract localizado - idioma {lang}"
        return "Tesseract n\u00e3o localizado - PDFs com texto continuam funcionando"

    def _initialize_root(self) -> None:
        if engine.SEARCH_ROOT is not None:
            self._load_root()
            return
        self.root_path_var.set("Pasta raiz ainda n\u00e3o configurada")
        self.status_var.set("Configure a pasta raiz")
        self.after(180, self._choose_root)

    def _choose_root(self) -> None:
        initial = str(engine.SEARCH_ROOT) if engine.SEARCH_ROOT else str(Path.home())
        selected = filedialog.askdirectory(
            parent=self,
            title="Selecione a pasta raiz onde est\u00e3o os PDFs",
            initialdir=initial,
            mustexist=True,
        )
        if not selected:
            return
        try:
            engine.configure_search_root(selected, persist=True)
            self.selected_folder = None
            self._clear_folder_tree()
            self._clear_results()
            self._load_root()
            self.scope_var.set("Selecione uma pasta na \u00e1rvore")
            self.status_var.set("Pronto para selecionar a pasta")
            self.result_title.config(text="Resultados")
        except Exception as exc:
            messagebox.showerror("Pasta raiz", str(exc))

    def _load_root(self) -> None:
        root = engine.require_search_root()
        self.root_path_var.set(str(root))
        self.folder_root_badge.config(text=f"Raiz: {root.name or root}")
        label = root.name or str(root)
        iid = self.tree.insert("", "end", text=f"  {label}", open=True)
        self.node_paths[iid] = root
        self.loaded_nodes.add(iid)
        self._insert_children(iid, root)

    def _clear_folder_tree(self) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.node_paths.clear()
        self.loaded_nodes.clear()

    def _insert_children(self, parent_iid: str, folder: Path) -> None:
        for child in engine.list_child_dirs(folder):
            iid = self.tree.insert(parent_iid, "end", text=f"  {child.name}")
            self.node_paths[iid] = child
            if engine.has_child_dirs(child):
                self.tree.insert(iid, "end", text="")

    def _on_tree_open(self, _event=None) -> None:
        iid = self.tree.focus()
        if not iid or iid in self.loaded_nodes:
            return
        folder = self.node_paths.get(iid)
        if not folder:
            return
        for child in self.tree.get_children(iid):
            if child not in self.node_paths:
                self.tree.delete(child)
        self._insert_children(iid, folder)
        self.loaded_nodes.add(iid)

    def _on_tree_select(self, _event=None) -> None:
        selected = self.tree.selection()
        if not selected:
            return
        folder = self.node_paths.get(selected[0])
        if not folder:
            return
        self.selected_folder = folder
        self.scope_var.set(str(folder))
        self.status_var.set("Pronto para pesquisar")
        self.search_entry.focus_set()

    def _start_search(self) -> None:
        if self.search_thread and self.search_thread.is_alive():
            return
        if engine.SEARCH_ROOT is None:
            self._choose_root()
            return
        if not self.selected_folder:
            messagebox.showinfo("Selecione uma pasta", "Escolha primeiro a pasta onde a pesquisa deve ser realizada.")
            return
        query = self.search_entry.get().strip()
        if not query:
            self.search_entry.focus_set()
            return

        self._clear_results()
        self.search_button.configure(state="disabled", text="Pesquisando...")
        self.search_entry.configure(state="disabled")
        self.progress["value"] = 1
        self.status_var.set("Preparando arquivos...")
        folder = self.selected_folder
        self.search_thread = threading.Thread(target=self._worker_search, args=(folder, query), daemon=True)
        self.search_thread.start()

    def _worker_search(self, folder: Path, query: str) -> None:
        try:
            results, stats = engine.search_folder(folder, query, callback=lambda data: self.events.put(("progress", data)))
            self.events.put(("done", (results, stats, query)))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "progress":
                    self._apply_progress(payload)
                elif kind == "done":
                    self._finish_search(*payload)
                elif kind == "error":
                    self._fail_search(payload)
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _apply_progress(self, data: dict) -> None:
        self.progress["value"] = float(data.get("progress", 0))
        phase = data.get("phase")
        if phase in ("index", "page"):
            idx = data.get("file_index", 0)
            total = data.get("file_total", 0)
            file = data.get("file", "")
            if phase == "page" and data.get("page_total"):
                text = f"{idx}/{total} PDFs - {file} - p\u00e1g. {data.get('page')}/{data.get('page_total')}"
            else:
                text = f"{idx}/{total} PDFs - {file}"
            self.status_var.set(text)
        elif phase == "search":
            self.status_var.set("Localizando ocorr\u00eancias exatas...")
        elif phase == "deep":
            idx = int(data.get("page_index", 0) or 0)
            total = int(data.get("page_total_all", 0) or 0)
            file = data.get("file", "")
            if total:
                self.status_var.set(f"Verificando por imagem/OCR - {idx}/{total} p\u00e1ginas - {file}")
            else:
                self.status_var.set("Verificando tamb\u00e9m o conte\u00fado por imagem/OCR...")

    def _finish_search(self, results, stats, query) -> None:
        self.last_results = results
        self.last_query = query
        self.progress["value"] = 100
        self.search_button.configure(state="normal", text="Pesquisar")
        self.search_entry.configure(state="normal")
        self.search_entry.focus_set()

        elapsed = float(stats.get("elapsed", 0))
        unique_files = len({r.full_path for r in results})
        occurrences = len(results)
        errors = len(stats.get("errors", []))
        if unique_files:
            text = f"{unique_files} PDF(s) - {occurrences} ocorr\u00eancia(s) exata(s) - {elapsed:.2f}s"
            if stats.get("deep_search"):
                text += " - OCR complementar"
            if errors:
                text += f" - {errors} erro(s)"
        else:
            text = f"Nenhuma ocorr\u00eancia - {elapsed:.2f}s"
            if errors:
                text += f" - {errors} PDF(s) com erro"
        self.status_var.set(text)
        self.result_title.config(text=f"Resultados para \u201c{query}\u201d - {unique_files} PDF(s), {occurrences} ocorr\u00eancia(s)")
        self._render_results(results)

    def _fail_search(self, error: str) -> None:
        self.progress["value"] = 0
        self.search_button.configure(state="normal", text="Pesquisar")
        self.search_entry.configure(state="normal")
        self.status_var.set("Falha na pesquisa")
        self._show_empty(error)
        messagebox.showerror("Erro na pesquisa", error)

    def _clear_results(self) -> None:
        for iid in self.results_tree.get_children():
            self.results_tree.delete(iid)
        self.result_by_iid.clear()
        self.detail_label.grid_remove()
        self.empty_label.place_forget()

    def _show_empty(self, text: str) -> None:
        self._clear_results()
        self.empty_label.config(text=text)
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")

    @staticmethod
    def _short_snippet(text: str, limit: int = 130) -> str:
        compact = " ".join(text.split())
        return compact if len(compact) <= limit else compact[: limit - 3] + "..."

    def _render_results(self, results: list[engine.SearchResult]) -> None:
        self._clear_results()
        if not results:
            self._show_empty("Nenhuma ocorr\u00eancia encontrada na pasta selecionada.")
            return
        for result in results:
            iid = self.results_tree.insert(
                "",
                "end",
                values=(
                    result.file_name,
                    result.page,
                    result.line,
                    result.source,
                    self._short_snippet(result.snippet),
                ),
            )
            self.result_by_iid[iid] = result
        first = self.results_tree.get_children()
        if first:
            self.results_tree.selection_set(first[0])
            self.results_tree.focus(first[0])
            self._show_selected_detail()

    def _show_selected_detail(self, _event=None) -> None:
        selection = self.results_tree.selection()
        if not selection:
            self.detail_label.grid_remove()
            return
        result = self.result_by_iid.get(selection[0])
        if not result:
            self.detail_label.grid_remove()
            return
        self.detail_label.config(
            text=(
                f"{result.file_name}   |   P\u00e1gina {result.page} - Linha {result.line}   |   Leitura: {result.source}\n"
                f"Trecho: {result.snippet}\n"
                f"Caminho: {result.full_path}"
            )
        )
        self.detail_label.grid()

    def _open_clicked_result(self, event) -> None:
        iid = self.results_tree.identify_row(event.y)
        if not iid:
            return
        self.results_tree.selection_set(iid)
        self.results_tree.focus(iid)
        self._show_selected_detail()
        self._open_result(self.result_by_iid.get(iid))

    def _open_selected_result(self, _event=None) -> None:
        selection = self.results_tree.selection()
        if selection:
            self._open_result(self.result_by_iid.get(selection[0]))

    def _open_result(self, result: engine.SearchResult | None) -> None:
        if not result:
            return
        try:
            viewer.open_occurrence(self, result, query=self.last_query)
            self.status_var.set(
                f"Ocorrencia aberta: {result.file_name} - pagina {result.page} - linha {result.line}"
            )
        except Exception as exc:
            messagebox.showerror("Abrir ocorrencia", str(exc))

    def _open_root_folder(self) -> None:
        if engine.SEARCH_ROOT is None:
            self._choose_root()
            return
        root = engine.require_search_root()
        try:
            if os.name == "nt":
                os.startfile(str(root))  # type: ignore[attr-defined]
            else:
                webbrowser.open(root.as_uri())
        except Exception as exc:
            messagebox.showerror("Pasta raiz", str(exc))

    def _clear_cache(self) -> None:
        if engine.SEARCH_ROOT is None:
            messagebox.showinfo("Cache", "Configure primeiro a pasta raiz.")
            return
        if not messagebox.askyesno("Limpar cache", "Recriar o cache na pr\u00f3xima pesquisa? Nenhum PDF ser\u00e1 alterado."):
            return
        engine.clear_cache()
        messagebox.showinfo("Cache", "Cache removido. Os PDFs ser\u00e3o reprocessados quando forem pesquisados novamente.")

    def _refresh_update_banner(self, info: updater.UpdateInfo | None) -> None:
        if info and info.available and info.can_install:
            self.update_banner_text.config(text=f"Nova vers\u00e3o v{info.latest_version} dispon\u00edvel. Atualiza\u00e7\u00e3o pronta para instalar.")
            self.update_banner.grid()
            self.nav_updates.configure(text=f"Atualiza\u00e7\u00f5es  -  v{info.latest_version}", bg=self.WARNING_BG, fg=self.WARNING)
        else:
            self.update_banner.grid_remove()
            if self.current_page != "atualizacoes":
                self.nav_updates.configure(text="Atualiza\u00e7\u00f5es", bg=self.SURFACE, fg=self.MUTED)

    def _check_update(self, silent: bool = False) -> None:
        if hasattr(self, "btn_check_update"):
            self.btn_check_update.configure(state="disabled")
        self.update_progress["value"] = 8
        self.update_status_var.set(f"Vers\u00e3o instalada: v{__version__} - verificando...")
        self.update_detail_var.set("Consultando a \u00faltima Release do GitHub.")
        self.update_dot.configure(fg=self.MUTED)

        def worker():
            info = updater.check_update()
            self.after(0, lambda: self._finish_update_check(info, silent))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_update_check(self, info: updater.UpdateInfo, silent: bool) -> None:
        self.update_info = info
        self.btn_check_update.configure(state="normal")
        self.update_progress["value"] = 100
        self.update_status_var.set(info.message or "Verifica\u00e7\u00e3o conclu\u00edda.")
        self.update_detail_var.set(info.detail or info.error or "")
        if info.available and info.can_install:
            self.update_dot.configure(fg=self.WARNING)
            self.btn_install_update.configure(state="normal")
        elif info.error:
            self.update_dot.configure(fg=self.MUTED)
            self.btn_install_update.configure(state="disabled")
        else:
            self.update_dot.configure(fg=self.SUCCESS)
            self.btn_install_update.configure(state="disabled")
        self._refresh_update_banner(info)
        if not silent and info.error:
            messagebox.showwarning("Atualiza\u00e7\u00f5es", info.error)

    def _install_update(self) -> None:
        info = self.update_info
        if not info or not info.can_install:
            messagebox.showinfo("Atualiza\u00e7\u00f5es", "Nenhuma atualiza\u00e7\u00e3o instal\u00e1vel est\u00e1 dispon\u00edvel.")
            return
        if not messagebox.askyesno(
            "Atualizar Pesquisa PDF",
            f"Baixar e instalar a vers\u00e3o v{info.latest_version}?\n\nO instalador ser\u00e1 validado por SHA-256 e atualizar\u00e1 o aplicativo automaticamente.",
        ):
            return
        self.btn_install_update.configure(state="disabled")
        self.btn_check_update.configure(state="disabled")

        def progress(value: int, text: str):
            self.after(0, lambda: self.update_progress.configure(value=value))
            self.after(0, lambda: self.update_status_var.set(text))

        def worker():
            try:
                package = updater.download_update(info, callback=progress)
                self.after(0, lambda: self.update_status_var.set("Instalador validado. Aplicando atualiza\u00e7\u00e3o..."))
                self.after(0, lambda: self.update_detail_var.set("O aplicativo ser\u00e1 fechado e o instalador concluir\u00e1 a atualiza\u00e7\u00e3o."))
                updater.start_update(package)
                self.after(700, self.destroy)
            except Exception as exc:
                self.after(0, lambda: self.update_status_var.set("N\u00e3o foi poss\u00edvel concluir a atualiza\u00e7\u00e3o."))
                self.after(0, lambda: self.update_detail_var.set(str(exc)))
                self.after(0, lambda: self.btn_check_update.configure(state="normal"))
                self.after(0, lambda: self.btn_install_update.configure(state="normal"))
                self.after(0, lambda: messagebox.showerror("Atualiza\u00e7\u00f5es", str(exc)))

        threading.Thread(target=worker, daemon=True).start()


def main() -> None:
    PdfSearchApp().mainloop()


if __name__ == "__main__":
    main()
