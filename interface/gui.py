"""StegoSense main window: clean sidebar navigation, header, workspace and status bar."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from ai_detection.analysis import load_evaluation
from ai_detection.detection import MODEL_FILES, MODELS_DIR

from . import theme as T
from .pages import (BitPlanePage, DetectPage, ExtractPage, HidePage, HomePage, ResultsPage)
from .state import State
from .theme import (ACCENT, BAD, BG, BORDER, CARD_ALT, DIM, GOOD, KIND_COLOR, MUTED, SIDEBAR,
                    TEXT, WARN)

APP_NAME = "StegoSense"
NAV = [
    ("home", "Home", "0", HomePage),
    ("hide", "Hide", "1", HidePage),
    ("extract", "Extract", "2", ExtractPage),
    ("detect", "Detect", "3", DetectPage),
    ("bits", "Bit Planes", "4", BitPlanePage),
    ("results", "Results", "5", ResultsPage),
]


def draw_logo(parent, size=36, bg=SIDEBAR) -> tk.Canvas:
    """Minimal shield-with-eye vector mark."""
    c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0)
    s = size
    c.create_polygon(
        s * .5, 2, s - 4, s * .17, s - 4, s * .56, s * .5, s - 2, 4, s * .56, 4, s * .17,
        outline=ACCENT, fill=T.blend(bg, ACCENT, 0.14), width=2,
    )
    c.create_oval(s * .21, s * .36, s * .79, s * .64, outline=T.BLUE, width=2)
    c.create_oval(s * .40, s * .40, s * .60, s * .60, fill=ACCENT, outline="")
    return c


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=BG)
        self.root.geometry("1220x780")
        self.root.minsize(1060, 680)
        T.init(self.root)
        self.state = State(self.root)

        self._build_sidebar()
        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self._build_header(main)
        self._build_statusbar(main)
        self.host = tk.Frame(main, bg=BG)
        self.host.pack(fill="both", expand=True, padx=24, pady=(0, 14))
        self.pages = {key: cls(self.host, self.state, navigate=self.show) for key, _, _, cls in NAV}
        self.active = None
        self.state.subscribe(self.on_event)
        self.root.bind("<Control-o>", lambda e: self._open())
        for key, _, shortcut, _ in NAV:
            self.root.bind(f"<Control-Key-{shortcut}>", lambda e, k=key: self.show(k))
        self.show("home")
        self.refresh_engine()

    # ---- layout
    def _build_sidebar(self):
        side = tk.Frame(self.root, bg=SIDEBAR, width=216)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self.root, bg=BORDER, width=1).pack(side="left", fill="y")

        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill="x", padx=18, pady=(22, 18))
        draw_logo(brand, 34, SIDEBAR).pack(side="left")
        tk.Label(brand, text=APP_NAME, bg=SIDEBAR, fg=TEXT,
                 font=T.FONT["brand"]).pack(side="left", padx=10)

        T.divider(side, BORDER, padx=16, pady=(0, 12))
        self.nav = {}
        for key, text, shortcut, _ in NAV:
            row = tk.Frame(side, bg=SIDEBAR, cursor="hand2")
            row.pack(fill="x", padx=10, pady=2)
            bar = tk.Frame(row, bg=SIDEBAR, width=3)
            bar.pack(side="left", fill="y")
            lab = tk.Label(row, text=f"  {text}", bg=SIDEBAR, fg=MUTED,
                           font=T.FONT["body"], anchor="w", pady=9)
            lab.pack(side="left", fill="x", expand=True)
            hint = tk.Label(row, text=f"^{shortcut}", bg=SIDEBAR, fg=DIM,
                            font=T.FONT["tiny"], padx=8)
            hint.pack(side="right")
            for w in (row, lab, hint):
                w.bind("<Button-1>", lambda e, k=key: self.show(k))
                w.bind("<Enter>", lambda e, k=key: self._hover(k, True))
                w.bind("<Leave>", lambda e, k=key: self._hover(k, False))
            self.nav[key] = (row, bar, lab, hint)

        foot = tk.Frame(side, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=16, pady=16)
        T.divider(foot, BORDER, pady=(0, 12))
        line = tk.Frame(foot, bg=SIDEBAR)
        line.pack(fill="x", pady=(0, 10))
        self.dot = tk.Canvas(line, width=10, height=10, bg=SIDEBAR, highlightthickness=0)
        self.dot.pack(side="left")
        self.engine = tk.Label(line, text="", bg=SIDEBAR, fg=MUTED, font=T.FONT["small"])
        self.engine.pack(side="left", padx=6)
        T.Btn(foot, "Exit", self.root.destroy, kind="secondary", pady=6).pack(fill="x")

    def _build_header(self, parent):
        head = tk.Frame(parent, bg=BG)
        head.pack(fill="x", padx=24, pady=(20, 12))
        self.title = tk.Label(head, text="", bg=BG, fg=TEXT, font=T.FONT["title"], anchor="w")
        self.title.pack(fill="x")
        self.subtitle = tk.Label(head, text="", bg=BG, fg=MUTED, font=T.FONT["small"], anchor="w")
        self.subtitle.pack(fill="x", pady=(2, 0))

    def _build_statusbar(self, parent):
        T.divider(parent, BORDER)
        bar = tk.Frame(parent, bg=SIDEBAR, height=32)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        self.status = tk.Label(bar, text="Ready", bg=SIDEBAR, fg=MUTED, font=T.FONT["small"], anchor="w")
        self.status.pack(side="left", padx=24)
        self.progress = ttk.Progressbar(bar, style="accent.Horizontal.TProgressbar",
                                        mode="indeterminate", length=140)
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
            row, _bar, lab, hint = self.nav[key]
            bg = CARD_ALT if on else SIDEBAR
            for w in (row, lab, hint):
                w.configure(bg=bg)
            lab.configure(fg=TEXT if on else MUTED)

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
            text, col = "Models missing", BAD
        elif self.state.busy:
            text, col = "Working...", WARN
        else:
            ev = load_evaluation()
            acc = ev["metrics"]["Random Forest"]["accuracy"] if ev else None
            text, col = (f"AI ready · {acc:.0%}" if acc else "AI ready"), GOOD
        self.dot.delete("all")
        self.dot.create_oval(1, 1, 9, 9, fill=col, outline="")
        self.engine.configure(text=text)

    def show(self, key):
        for p in self.pages.values():
            p.pack_forget()
        page = self.pages[key]
        page.pack(fill="both", expand=True)
        self.title.configure(text=page.title)
        self.subtitle.configure(text=page.subtitle)
        for k, (row, bar, lab, hint) in self.nav.items():
            on = k == key
            bg = T.blend(SIDEBAR, ACCENT, 0.11) if on else SIDEBAR
            for w in (row, lab, hint):
                w.configure(bg=bg)
            bar.configure(bg=ACCENT if on else SIDEBAR)
            lab.configure(fg=ACCENT if on else MUTED, font=T.FONT["bold"] if on else T.FONT["body"])
            hint.configure(fg=T.blend(ACCENT, MUTED, 0.4) if on else DIM)
        self.active = key
        page.on_show()


def run():
    App().root.mainloop()
