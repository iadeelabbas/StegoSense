"""Colours, fonts, ttk styles and small widget helpers."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = "#0B1220"
SIDEBAR = "#080D18"
CARD = "#111B2E"
CARD2 = "#0C1527"
BORDER = "#22304D"
TEXT = "#E8EEF9"
MUTED = "#8EA0BF"
DIM = "#566684"
ACCENT = "#22D3EE"
BLUE = "#3B82F6"
GOOD = "#22C55E"
WARN = "#F59E0B"
BAD = "#EF4444"

KIND_COLOR = {"info": MUTED, "ok": GOOD, "warn": WARN, "err": BAD}
FONT: dict[str, tuple] = {}
BAR_COLORS = {"accent": ACCENT, "blue": BLUE, "good": GOOD, "warn": WARN, "bad": BAD}


def blend(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def init(root: tk.Misc) -> None:
    fams = set(tkfont.families(root))
    sans = next((n for n in ("Segoe UI", "Inter", "Roboto", "SF Pro Text", "Helvetica Neue",
                             "DejaVu Sans", "Liberation Sans") if n in fams), "TkDefaultFont")
    mono = next((n for n in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Liberation Mono")
                 if n in fams), "Courier")
    FONT.update({
        "title": (sans, 20, "bold"), "h2": (sans, 12, "bold"), "body": (sans, 10),
        "bold": (sans, 10, "bold"), "small": (sans, 9), "tiny": (sans, 8),
        "big": (sans, 22, "bold"), "num": (sans, 16, "bold"), "mono": (mono, 10),
        "brand": (sans, 15, "bold"),
    })
    style = ttk.Style(root)
    style.theme_use("clam")
    for key, color in BAR_COLORS.items():
        style.configure(f"{key}.Horizontal.TProgressbar", troughcolor=CARD2, background=color,
                        bordercolor=BORDER, lightcolor=color, darkcolor=color, thickness=10)
    style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                    rowheight=30, borderwidth=0, font=FONT["body"])
    style.configure("Treeview.Heading", background=CARD2, foreground=MUTED, relief="flat",
                    font=FONT["bold"], padding=6)
    style.map("Treeview", background=[("selected", BLUE)])
    style.map("Treeview.Heading", background=[("active", CARD2)])


class Btn(tk.Button):
    """Flat button. kind: primary (filled), secondary (outlined-style), ghost."""

    def __init__(self, parent, text, command=None, kind="primary", **kw):
        pal = {
            "primary": (ACCENT, "#04202A", blend(ACCENT, "#FFFFFF", 0.25)),
            "secondary": ("#1B2A44", TEXT, "#26395C"),
            "danger": (BAD, "#FFFFFF", blend(BAD, "#FFFFFF", 0.2)),
        }[kind if kind in ("primary", "secondary", "danger") else "secondary"]
        super().__init__(parent, text=text, command=command, bg=pal[0], fg=pal[1],
                         activebackground=pal[2], activeforeground=pal[1], relief="flat", bd=0,
                         padx=18, pady=9, cursor="hand2", font=FONT["bold"],
                         disabledforeground=DIM, highlightthickness=0, **kw)
        self._normal, self._hover = pal[0], pal[2]
        self.bind("<Enter>", lambda e: str(self["state"]) != "disabled" and self.configure(bg=self._hover))
        self.bind("<Leave>", lambda e: self.configure(bg="#17233A" if str(self["state"]) == "disabled" else self._normal))

    def set_enabled(self, on: bool):
        self.configure(state="normal" if on else "disabled", bg=self._normal if on else "#17233A",
                       cursor="hand2" if on else "arrow")


class Card(tk.Frame):
    def __init__(self, parent, **kw):
        super().__init__(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER, **kw)


def label(parent, text="", font="body", fg=TEXT, bg=CARD, **kw):
    return tk.Label(parent, text=text, font=FONT[font], fg=fg, bg=bg, **kw)


def entry(parent, show=None):
    return tk.Entry(parent, show=show, bg=CARD2, fg=TEXT, insertbackground=ACCENT, relief="flat",
                    highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                    font=FONT["body"])


def textbox(parent, height=6, fg=TEXT):
    return tk.Text(parent, height=height, bg=CARD2, fg=fg, insertbackground=ACCENT, relief="flat",
                   highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                   font=FONT["body"], wrap="word", padx=8, pady=6)


def bar(parent, color="accent", **kw):
    return ttk.Progressbar(parent, style=f"{color}.Horizontal.TProgressbar", maximum=100,
                           mode="determinate", **kw)


def set_bar(widget: ttk.Progressbar, fraction: float, color: str = "accent"):
    widget.configure(style=f"{color}.Horizontal.TProgressbar")
    widget["value"] = max(0.0, min(1.0, fraction)) * 100


def check(parent, text, variable, command=None):
    return tk.Checkbutton(parent, text=text, variable=variable, command=command, bg=CARD,
                          fg=MUTED, activebackground=CARD, activeforeground=TEXT,
                          selectcolor=CARD2, font=FONT["small"], bd=0, highlightthickness=0,
                          cursor="hand2")


def radio(parent, text, variable, value, command=None):
    return tk.Radiobutton(parent, text=text, variable=variable, value=value, command=command,
                          bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=ACCENT,
                          selectcolor=CARD2, font=FONT["body"], bd=0, highlightthickness=0,
                          cursor="hand2", indicatoron=True)
