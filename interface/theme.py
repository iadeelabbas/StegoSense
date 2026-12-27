"""Colours, fonts, ttk styles and reusable widget helpers for StegoSense."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Deep slate-obsidian dark theme with crisp cyan/blue accents
BG = "#080D17"
SIDEBAR = "#050911"
CARD = "#0F1729"
CARD2 = "#0A101E"
CARD_ALT = "#141F36"
BORDER = "#1F2E48"
BORDER_LIGHT = "#2C4064"
TEXT = "#EAF0FA"
MUTED = "#90A3C4"
DIM = "#576A8B"
ACCENT = "#22D3EE"
BLUE = "#3B82F6"
INDIGO = "#6366F1"
GOOD = "#22C55E"
WARN = "#F59E0B"
BAD = "#EF4444"

KIND_COLOR = {"info": MUTED, "ok": GOOD, "warn": WARN, "err": BAD}
STATUS_COLOR = {
    "recommended": GOOD,
    "strong": ACCENT,
    "legacy": WARN,
    "weak": BAD,
}
FONT: dict[str, tuple] = {}
BAR_COLORS = {
    "accent": ACCENT,
    "blue": BLUE,
    "indigo": INDIGO,
    "good": GOOD,
    "warn": WARN,
    "bad": BAD,
}


def blend(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def password_strength(pw: str) -> tuple[float, str, str]:
    """Return (fraction 0..1, label, bar_color_key) for password strength."""
    if not pw:
        return 0.0, "Not set", "accent"
    score = 0
    if len(pw) >= 8:
        score += 1
    if len(pw) >= 12:
        score += 1
    if any(c.islower() for c in pw) and any(c.isupper() for c in pw):
        score += 1
    if any(c.isdigit() for c in pw):
        score += 1
    if any(not c.isalnum() for c in pw):
        score += 1
    if len(pw) < 6:
        return 0.2, "Very weak", "bad"
    if score <= 2:
        return 0.4, "Weak", "warn"
    if score == 3:
        return 0.65, "Fair", "warn"
    if score == 4:
        return 0.85, "Good", "accent"
    return 1.0, "Strong", "good"


def init(root: tk.Misc) -> None:
    fams = set(tkfont.families(root))
    sans = next((n for n in ("Segoe UI", "Inter", "Roboto", "SF Pro Text", "Helvetica Neue",
                             "DejaVu Sans", "Liberation Sans") if n in fams), "TkDefaultFont")
    mono = next((n for n in ("Cascadia Mono", "JetBrains Mono", "Consolas", "DejaVu Sans Mono",
                             "Liberation Mono") if n in fams), "Courier")
    FONT.update({
        "hero": (sans, 24, "bold"),
        "title": (sans, 19, "bold"),
        "h2": (sans, 11, "bold"),
        "h3": (sans, 10, "bold"),
        "body": (sans, 10),
        "bold": (sans, 10, "bold"),
        "small": (sans, 9),
        "tiny": (sans, 8),
        "nav_sec": (sans, 8, "bold"),
        "big": (sans, 21, "bold"),
        "num": (sans, 17, "bold"),
        "mono": (mono, 9),
        "brand": (sans, 15, "bold"),
        "badge": (sans, 8, "bold"),
    })
    style = ttk.Style(root)
    style.theme_use("clam")
    for key, color in BAR_COLORS.items():
        style.configure(f"{key}.Horizontal.TProgressbar", troughcolor=CARD2, background=color,
                        bordercolor=BORDER, lightcolor=color, darkcolor=color, thickness=9)
    style.configure("TCombobox",
                    fieldbackground=CARD2,
                    background=CARD_ALT,
                    foreground=TEXT,
                    bordercolor=BORDER,
                    arrowcolor=ACCENT,
                    lightcolor=BORDER,
                    darkcolor=BORDER,
                    padding=7)
    style.map("TCombobox",
              fieldbackground=[("readonly", CARD2), ("disabled", CARD2)],
              foreground=[("readonly", TEXT), ("disabled", DIM)],
              selectbackground=[("readonly", CARD2)],
              selectforeground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT), ("hover", BORDER_LIGHT)])
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", BLUE)
    root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
    root.option_add("*TCombobox*Listbox.font", FONT["body"])


class Btn(tk.Button):
    """Flat modern button. kind: primary, secondary, ghost, danger."""

    def __init__(self, parent, text, command=None, kind="primary", **kw):
        pal = {
            "primary": (ACCENT, "#031B24", blend(ACCENT, "#FFFFFF", 0.22)),
            "secondary": ("#1A2842", TEXT, "#25385A"),
            "ghost": (CARD, MUTED, CARD_ALT),
            "danger": (BAD, "#FFFFFF", blend(BAD, "#FFFFFF", 0.18)),
        }.get(kind, ("#1A2842", TEXT, "#25385A"))
        padx = kw.pop("padx", 16)
        pady = kw.pop("pady", 8)
        super().__init__(parent, text=text, command=command, bg=pal[0], fg=pal[1],
                         activebackground=pal[2], activeforeground=pal[1], relief="flat", bd=0,
                         padx=padx, pady=pady, cursor="hand2", font=FONT["bold"],
                         disabledforeground=DIM, highlightthickness=1 if kind == "secondary" else 0,
                         highlightbackground=BORDER_LIGHT, **kw)
        self._normal, self._hover, self._kind = pal[0], pal[2], kind
        self._disabled_bg = "#131D30" if kind != "ghost" else CARD
        self.bind("<Enter>", lambda e: str(self["state"]) != "disabled" and self.configure(bg=self._hover))
        self.bind("<Leave>", lambda e: self.configure(bg=self._disabled_bg if str(self["state"]) == "disabled" else self._normal))

    def set_enabled(self, on: bool):
        self.configure(state="normal" if on else "disabled",
                       bg=self._normal if on else self._disabled_bg,
                       cursor="hand2" if on else "arrow")


class Card(tk.Frame):
    def __init__(self, parent, bg=CARD, border=BORDER, **kw):
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=border, **kw)


class Badge(tk.Label):
    """Compact pill-style status label."""

    def __init__(self, parent, text="", color=ACCENT, bg=CARD, **kw):
        pill_bg = blend(bg, color, 0.18)
        super().__init__(parent, text=text.upper(), font=FONT["badge"], fg=color, bg=pill_bg,
                         padx=8, pady=3, highlightthickness=1,
                         highlightbackground=blend(bg, color, 0.45), **kw)
        self._base_bg = bg

    def set_status(self, text: str, color: str):
        self.configure(text=text.upper(), fg=color, bg=blend(self._base_bg, color, 0.18),
                       highlightbackground=blend(self._base_bg, color, 0.45))


def step_header(parent, num: str, title: str, right_widget_text: str | None = None):
    """Numbered circular step badge + bold heading."""
    row = tk.Frame(parent, bg=CARD)
    badge = tk.Label(row, text=num, font=FONT["badge"], fg=ACCENT, bg=blend(CARD, ACCENT, 0.16),
                     width=3, pady=2, highlightthickness=1, highlightbackground=blend(CARD, ACCENT, 0.45))
    badge.pack(side="left")
    label(row, f"  {title}", "h2").pack(side="left")
    right = None
    if right_widget_text is not None:
        right = label(row, right_widget_text, "small", MUTED)
        right.pack(side="right")
    return row, right


def label(parent, text="", font="body", fg=TEXT, bg=CARD, **kw):
    return tk.Label(parent, text=text, font=FONT[font], fg=fg, bg=bg, **kw)


def entry(parent, show=None):
    return tk.Entry(parent, show=show, bg=CARD2, fg=TEXT, insertbackground=ACCENT, relief="flat",
                    highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                    font=FONT["body"])


def textbox(parent, height=6, fg=TEXT):
    return tk.Text(parent, height=height, bg=CARD2, fg=fg, insertbackground=ACCENT, relief="flat",
                   highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                   font=FONT["body"], wrap="word", padx=10, pady=8, spacing1=2, spacing3=2)


def bar(parent, color="accent", **kw):
    return ttk.Progressbar(parent, style=f"{color}.Horizontal.TProgressbar", maximum=100,
                           mode="determinate", **kw)


def set_bar(widget: ttk.Progressbar, fraction: float, color: str = "accent"):
    widget.configure(style=f"{color}.Horizontal.TProgressbar")
    widget["value"] = max(0.0, min(1.0, fraction)) * 100


def check(parent, text, variable, command=None, bg=CARD):
    return tk.Checkbutton(parent, text=text, variable=variable, command=command, bg=bg,
                          fg=MUTED, activebackground=bg, activeforeground=TEXT,
                          selectcolor=CARD2, font=FONT["small"], bd=0, highlightthickness=0,
                          cursor="hand2")


def radio(parent, text, variable, value, command=None, bg=CARD):
    return tk.Radiobutton(parent, text=text, variable=variable, value=value, command=command,
                          bg=bg, fg=TEXT, activebackground=bg, activeforeground=ACCENT,
                          selectcolor=CARD2, font=FONT["body"], bd=0, highlightthickness=0,
                          cursor="hand2", indicatoron=True)


def divider(parent, bg=BORDER, padx=0, pady=0):
    f = tk.Frame(parent, bg=bg, height=1)
    f.pack(fill="x", padx=padx, pady=pady)
    return f
