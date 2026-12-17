"""StegoSense main window: sidebar navigation, page header, content and status bar."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from ai_detection.analysis import load_evaluation
from ai_detection.detection import MODEL_FILES, MODELS_DIR

from . import theme as T
from .pages import (BitPlanePage, DetectPage, ExtractPage, HidePage, ResultsPage)
from .state import State
from .theme import (ACCENT, BAD, BG, BORDER, CARD, GOOD, KIND_COLOR, MUTED, SIDEBAR, TEXT, WARN)

APP_NAME = "StegoSense"
NAV = [("hide", "Hide Message", HidePage), ("extract", "Extract Message", ExtractPage),
       ("detect", "Detect Hidden Data", DetectPage), ("bits", "Bit-Plane Viewer", BitPlanePage),
       ("results", "Model Results", ResultsPage)]


def draw_logo(parent, size=40) -> tk.Canvas:
    """Shield with an eye."""
    c = tk.Canvas(parent, width=size, height=size, bg=SIDEBAR, highlightthickness=0)
    s = size
    c.create_polygon(s * .5, 2, s - 4, s * .18, s - 4, s * .55, s * .5, s - 2, 4, s * .55, 4, s * .18,
                     outline=ACCENT, fill=T.blend(SIDEBAR, ACCENT, 0.15), width=2)
    c.create_oval(s * .22, s * .36, s * .78, s * .64, outline=T.BLUE, width=2)
    c.create_oval(s * .41, s * .41, s * .59, s * .59, fill=ACCENT, outline="")
    return c


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME}: AI-Powered Steganography & Detection System")
        self.root.configure(bg=BG)
        self.root.geometry("1240x800")
        self.root.minsize(1100, 700)
        T.init(self.root)
        self.state = State(self.root)

        self._build_sidebar()
        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self._build_header(main)
        self._build_statusbar(main)
        self.host = tk.Frame(main, bg=BG)
        self.host.pack(fill="both", expand=True, padx=24, pady=(0, 12))
        self.pages = {key: cls(self.host, self.state) for key, _, cls in NAV}
        self.active = None
        self.state.subscribe(self.on_event)
        self.root.bind("<Control-o>", lambda e: self._open())
        for i, (key, _, _) in enumerate(NAV, 1):
            self.root.bind(f"<Control-Key-{i}>", lambda e, k=key: self.show(k))
        self.show("hide")
        self.refresh_engine()

    # ---- layout
    def _build_sidebar(self):
        side = tk.Frame(self.root, bg=SIDEBAR, width=240)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill="x", padx=18, pady=(22, 18))
        draw_logo(brand).pack(side="left")
        names = tk.Frame(brand, bg=SIDEBAR)
        names.pack(side="left", padx=10)
        tk.Label(names, text=APP_NAME, bg=SIDEBAR, fg=TEXT, font=T.FONT["brand"]).pack(anchor="w")
        tk.Label(names, text="Steganography + AI", bg=SIDEBAR, fg=MUTED, font=T.FONT["tiny"]).pack(anchor="w")
        tk.Frame(side, bg=BORDER, height=1).pack(fill="x", padx=18, pady=(0, 12))
        self.nav = {}
        for i, (key, text, _) in enumerate(NAV, 1):
            row = tk.Frame(side, bg=SIDEBAR, cursor="hand2")
            row.pack(fill="x", padx=10, pady=2)
            bar = tk.Frame(row, bg=SIDEBAR, width=4)
            bar.pack(side="left", fill="y")
            lab = tk.Label(row, text=f"  {text}", bg=SIDEBAR, fg=MUTED, font=T.FONT["body"], anchor="w", pady=10)
            lab.pack(side="left", fill="x", expand=True)
            for w in (row, lab):
                w.bind("<Button-1>", lambda e, k=key: self.show(k))
                w.bind("<Enter>", lambda e, k=key: self._hover(k, True))
                w.bind("<Leave>", lambda e, k=key: self._hover(k, False))
            self.nav[key] = (row, bar, lab)
        # engine status at the bottom
        foot = tk.Frame(side, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=18, pady=18)
        tk.Frame(foot, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))
        line = tk.Frame(foot, bg=SIDEBAR)
        line.pack(fill="x")
        self.dot = tk.Canvas(line, width=12, height=12, bg=SIDEBAR, highlightthickness=0)
        self.dot.pack(side="left")
        self.engine = tk.Label(line, text="", bg=SIDEBAR, fg=TEXT, font=T.FONT["small"])
        self.engine.pack(side="left", padx=6)
        self.engine_detail = tk.Label(foot, text="", bg=SIDEBAR, fg=MUTED, font=T.FONT["tiny"], anchor="w")
        self.engine_detail.pack(fill="x", pady=(2, 0))

    def _build_header(self, parent):
        head = tk.Frame(parent, bg=BG)
        head.pack(fill="x", padx=24, pady=(20, 14))
        self.title = tk.Label(head, text="", bg=BG, fg=TEXT, font=T.FONT["title"], anchor="w")
        self.title.pack(fill="x")
        self.subtitle = tk.Label(head, text="", bg=BG, fg=MUTED, font=T.FONT["body"], anchor="w")
        self.subtitle.pack(fill="x", pady=(2, 0))

    def _build_statusbar(self, parent):
        bar = tk.Frame(parent, bg=SIDEBAR, height=34)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        self.status = tk.Label(bar, text="Ready", bg=SIDEBAR, fg=MUTED, font=T.FONT["small"], anchor="w")
        self.status.pack(side="left", padx=24)
        self.progress = ttk.Progressbar(bar, style="accent.Horizontal.TProgressbar", mode="indeterminate", length=160)
        self.progress.pack(side="right", padx=24, pady=10)
        self.progress.pack_forget()

    # ---- behaviour
    def _open(self):
        from tkinter import filedialog

        from .state import IMG_TYPES
        p = filedialog.askopenfilename(title="Open image", filetypes=IMG_TYPES)
        if p:
            self.state.set_carrier(p)

    def _hover(self, key, on):
        if key != self.active:
            self.nav[key][2].configure(fg=TEXT if on else MUTED)

    def on_event(self, ev):
        s = self.state
        if ev == "status":
            self.status.configure(text=s.status_text, fg=KIND_COLOR.get(s.status_kind, MUTED))
        elif ev == "busy":
            if s.busy:
                self.progress.pack(side="right", padx=24, pady=10)
                self.progress.start(12)
            else:
                self.progress.stop()
                self.progress.pack_forget()
            self.refresh_engine()

    def refresh_engine(self):
        missing = [f for f in MODEL_FILES.values() if not os.path.isfile(os.path.join(MODELS_DIR, f))]
        if missing:
            text, col, detail = "AI engine: models missing", BAD, "Run: python -m ai_detection.train_model"
        elif self.state.busy:
            text, col, detail = "AI engine: working", WARN, ""
        else:
            ev = load_evaluation()
            acc = ev["metrics"]["Random Forest"]["accuracy"] if ev else None
            text, col = "AI engine: ready", GOOD
            detail = f"Random Forest test accuracy {acc:.1%}" if acc else "2 models loaded"
        self.dot.delete("all")
        self.dot.create_oval(2, 2, 10, 10, fill=col, outline="")
        self.engine.configure(text=text)
        self.engine_detail.configure(text=detail)

    def show(self, key):
        for p in self.pages.values():
            p.pack_forget()
        page = self.pages[key]
        page.pack(fill="both", expand=True)
        self.title.configure(text=page.title)
        self.subtitle.configure(text=page.subtitle)
        for k, (row, bar, lab) in self.nav.items():
            on = k == key
            bg = T.blend(SIDEBAR, ACCENT, 0.10) if on else SIDEBAR
            for w in (row, lab):
                w.configure(bg=bg)
            bar.configure(bg=ACCENT if on else SIDEBAR)
            lab.configure(fg=ACCENT if on else MUTED)
        self.active = key
        page.on_show()


def run():
    App().root.mainloop()
