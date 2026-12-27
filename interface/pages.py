"""Application pages for StegoSense desktop GUI — clean, minimal, AES-256-GCM."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageTk

from ai_detection.analysis import bit_plane_image, load_evaluation, psnr, verdict
from ai_detection.preprocessing import ImageError, load_image_rgb
from security.encryption import HEADER_LEN, decrypt_payload, encrypt_message
from security.steganography import embed_bytes, extract_bytes, load_png

from . import theme as T
from .state import (IMG_TYPES, OUTPUTS, PNG_TYPES, State, fmt_bytes, friendly, heat_overlay)
from .theme import (ACCENT, BAD, BG, BLUE, BORDER, CARD, CARD2, DIM, GOOD, INDIGO, MUTED, TEXT,
                    WARN, Badge, Btn, Card, bar, check, entry, label, password_strength, set_bar,
                    textbox)


class Page(tk.Frame):
    title, subtitle = "", ""

    def __init__(self, parent, state: State, navigate=None):
        super().__init__(parent, bg=BG)
        self.s = state
        self.navigate = navigate or (lambda _key: None)

    def on_show(self):
        pass

    def notice(self, text: str, kind: str = "err"):
        self.result.configure(text=text, fg=T.KIND_COLOR[kind])


def two_columns(page: Page, left_width=360):
    page.columnconfigure(0, weight=0, minsize=left_width)
    page.columnconfigure(1, weight=1)
    page.rowconfigure(0, weight=1)


def key_row(parent, on_change=None):
    frame = tk.Frame(parent, bg=CARD)
    e = entry(frame, show="*")
    e.pack(side="left", fill="x", expand=True, ipady=7)
    if on_change:
        e.bind("<KeyRelease>", lambda _ev: on_change())
    shown = tk.BooleanVar(value=False)
    check(frame, "Show", shown, lambda: e.configure(show="" if shown.get() else "*")).pack(side="left", padx=(10, 0))
    return e, frame


# --------------------------------------------------------------------------- shared image card
class ImageCard(Card):
    """Minimal image preview card."""

    def __init__(self, parent, state: State, title="Image", heat_toggle=False):
        super().__init__(parent)
        self.s = state
        self.use_heat = heat_toggle
        self.base: Image.Image | None = None
        self.heat: Image.Image | None = None
        self._photo = None

        hdr = tk.Frame(self, bg=CARD)
        hdr.pack(fill="x", padx=16, pady=(14, 10))
        label(hdr, title, "h2").pack(side="left")
        self.fmt_badge = Badge(hdr, "PNG", DIM, CARD)
        self.fmt_badge.pack(side="right")

        self.canvas = tk.Canvas(self, bg=CARD2, highlightthickness=1, highlightbackground=BORDER,
                                height=290, cursor="hand2")
        self.canvas.pack(fill="both", expand=True, padx=16)
        self.canvas.bind("<Configure>", lambda e: self.render())
        self.canvas.bind("<Button-1>", lambda e: self.browse() if self.base is None else None)

        self.name = label(self, "No image", "bold", MUTED, anchor="w")
        self.name.pack(fill="x", padx=16, pady=(10, 2))
        self.details = label(self, "", "small", DIM, anchor="w")
        self.details.pack(fill="x", padx=16)

        self.show_heat = tk.BooleanVar(value=True)
        if heat_toggle:
            check(self, "Show heatmap", self.show_heat, self.render).pack(anchor="w", padx=14, pady=(8, 0))

        self.error = label(self, "", "small", BAD, anchor="w", justify="left", wraplength=320)
        self.error.pack(fill="x", padx=16, pady=(4, 0))

        Btn(self, "Open Image", self.browse, "primary").pack(fill="x", padx=16, pady=(10, 14))
        self.s.subscribe(self.on_event)
        self.render()

    def browse(self):
        p = filedialog.askopenfilename(title="Open image", filetypes=IMG_TYPES)
        if p:
            self.s.set_carrier(p)

    def on_event(self, ev):
        s = self.s
        if ev == "carrier":
            m = s.meta
            with Image.open(s.path) as im:
                self.base = im.convert("RGB")
            if max(self.base.size) > 1400:
                self.base.thumbnail((1400, 1400))
            self.heat = None
            self.name.configure(text=m["name"], fg=TEXT)
            if m["format"] == "PNG":
                self.fmt_badge.set_status("PNG", GOOD)
                self.details.configure(
                    text=f"{m['width']}×{m['height']}  ·  {fmt_bytes(m['size_bytes'])}  ·  Max {fmt_bytes(m['lsb_capacity_bytes'])}",
                    fg=MUTED,
                )
            else:
                self.fmt_badge.set_status(m["format"], WARN)
                self.details.configure(
                    text=f"{m['width']}×{m['height']}  ·  {fmt_bytes(m['size_bytes'])}  ·  Scan only",
                    fg=WARN,
                )
            self.error.configure(text="")
            self.render()
        elif ev == "analysis" and s.analysis and self.use_heat:
            a = s.analysis
            flagged = a["stego_probability"] >= 0.5 or a.get("key_payload")
            self.heat = heat_overlay(a) if flagged else None
            self.render()
        elif ev == "image_error":
            self.error.configure(text=s.image_error)

    def render(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 2), max(c.winfo_height(), 2)
        if self.base is None:
            pad = 24
            c.create_rectangle(pad, pad, w - pad, h - pad, outline=BORDER, dash=(6, 6))
            c.create_text(w / 2, h / 2, text="Click to open image", fill=DIM, font=T.FONT["body"])
            return
        scale = min((w - 16) / self.base.width, (h - 16) / self.base.height)
        size = (max(1, int(self.base.width * scale)), max(1, int(self.base.height * scale)))
        view = self.base.convert("RGBA").resize(size, Image.LANCZOS if scale < 1 else Image.NEAREST)
        if self.heat is not None and self.show_heat.get():
            view = Image.alpha_composite(view, self.heat.resize(size, Image.BILINEAR))
        self._photo = ImageTk.PhotoImage(view)
        c.create_image(w // 2, h // 2, image=self._photo)


# --------------------------------------------------------------------------- home
class HomePage(Page):
    title = "StegoSense"
    subtitle = "AES-256-GCM steganography & AI detection."

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)

        # Clean minimal hero
        hero = Card(self, bg=CARD, border=T.blend(BORDER, ACCENT, 0.3))
        hero.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        hi = tk.Frame(hero, bg=CARD)
        hi.pack(fill="x", padx=26, pady=24)
        left = tk.Frame(hi, bg=CARD)
        left.pack(side="left", fill="x", expand=True)
        label(left, "Hide. Recover. Detect.", "hero").pack(anchor="w")
        label(left, "Encrypt text with AES-256-GCM inside PNG images, or scan images for hidden LSB data.",
              "body", MUTED, anchor="w").pack(anchor="w", pady=(6, 0))
        btns = tk.Frame(hi, bg=CARD)
        btns.pack(side="right", padx=(20, 0))
        Btn(btns, "Hide Message", lambda: self.navigate("hide"), "primary", padx=22, pady=10).pack(side="left", padx=(0, 10))
        Btn(btns, "Detect Data", lambda: self.navigate("detect"), "secondary", padx=22, pady=10).pack(side="left")

        # 3 crisp metric tiles
        stats = tk.Frame(self, bg=BG)
        stats.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        ev = load_evaluation()
        rf_acc = f"{ev['metrics']['Random Forest']['accuracy']:.1%}" if ev else "-"
        for i, (title, val, col) in enumerate([
            ("ENCRYPTION", "AES-256-GCM", ACCENT),
            ("DETECTION ACCURACY", rf_acc, GOOD),
            ("PROCESSING", "100% Local", BLUE),
        ]):
            t = Card(stats)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 12, 0))
            stats.columnconfigure(i, weight=1, uniform="kpi")
            tk.Frame(t, bg=col, height=3).pack(fill="x")
            label(t, title, "tiny", MUTED, anchor="w").pack(fill="x", padx=16, pady=(12, 2))
            label(t, val, "num", TEXT, anchor="w").pack(fill="x", padx=16, pady=(0, 12))

        # Two clean module cards
        m1 = Card(self)
        m1.grid(row=2, column=0, sticky="nsew", padx=(0, 8))
        label(m1, "Stego Workspace", "title").pack(anchor="w", padx=22, pady=(22, 6))
        label(m1, "AES-256-GCM + randomized LSB embedding.", "body", MUTED, anchor="w").pack(anchor="w", padx=22)
        b1 = tk.Frame(m1, bg=CARD)
        b1.pack(fill="x", padx=22, pady=(20, 22), side="bottom")
        Btn(b1, "Hide", lambda: self.navigate("hide"), "primary", padx=22).pack(side="left")
        Btn(b1, "Extract", lambda: self.navigate("extract"), "secondary", padx=22).pack(side="left", padx=10)

        m2 = Card(self)
        m2.grid(row=2, column=1, sticky="nsew", padx=(8, 0))
        label(m2, "AI Detection", "title").pack(anchor="w", padx=22, pady=(22, 6))
        label(m2, "Decision Tree & Random Forest scanner.", "body", MUTED, anchor="w").pack(anchor="w", padx=22)
        b2 = tk.Frame(m2, bg=CARD)
        b2.pack(fill="x", padx=22, pady=(20, 22), side="bottom")
        Btn(b2, "Detect", lambda: self.navigate("detect"), "primary", padx=22).pack(side="left")
        Btn(b2, "Bit Planes", lambda: self.navigate("bits"), "secondary", padx=18).pack(side="left", padx=10)
        Btn(b2, "Results", lambda: self.navigate("results"), "secondary", padx=18).pack(side="left")


# --------------------------------------------------------------------------- hide
class HidePage(Page):
    title = "Hide Message"
    subtitle = "AES-256-GCM + LSB embedding"

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        two_columns(self)
        ImageCard(self, state, "Cover image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")

        hm = tk.Frame(card, bg=CARD)
        hm.pack(fill="x", padx=20, pady=(16, 6))
        label(hm, "Message", "h2").pack(side="left")
        self.count = label(hm, "0 chars", "small", MUTED)
        self.count.pack(side="right")

        self.text = textbox(card, height=8)
        self.text.pack(fill="both", expand=True, padx=20)
        self.text.bind("<KeyRelease>", lambda e: self.update_capacity())

        hp = tk.Frame(card, bg=CARD)
        hp.pack(fill="x", padx=20, pady=(16, 6))
        label(hp, "Password", "h2").pack(side="left")
        self.pw_label = label(hp, "", "small", MUTED)
        self.pw_label.pack(side="right")

        self.pw, row = key_row(card, on_change=self._update_strength)
        row.pack(fill="x", padx=20)
        self.pw_bar = bar(card, "accent")
        self.pw_bar.pack(fill="x", padx=20, pady=(6, 0))

        hc = tk.Frame(card, bg=CARD)
        hc.pack(fill="x", padx=20, pady=(14, 3))
        self.cap_label = label(hc, "", "small", MUTED, anchor="w")
        self.cap_label.pack(side="left")
        self.cap = bar(card)
        self.cap.pack(fill="x", padx=20)
        self.tip = label(card, "", "small", WARN, anchor="w")
        self.tip.pack(fill="x", padx=20, pady=(4, 0))

        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill="x", padx=20, pady=(14, 8))
        self.hide_btn = Btn(btns, "Hide", self.embed, "primary", padx=22)
        self.hide_btn.pack(side="left")
        self.save_btn = Btn(btns, "Save PNG", self.save, "secondary", padx=20)
        self.save_btn.pack(side="left", padx=8)
        self.save_btn.set_enabled(False)
        self.to_extract_btn = Btn(btns, "Extract →", lambda: self.navigate("extract"), "ghost")
        self.to_detect_btn = Btn(btns, "Detect →", lambda: self.navigate("detect"), "ghost")

        self.result = label(card, "", "small", MUTED, anchor="w")
        self.result.pack(fill="x", padx=20, pady=(0, 14))

        state.subscribe(self.on_event)
        self.update_capacity()

    def _update_strength(self):
        frac, text, color_key = password_strength(self.pw.get())
        set_bar(self.pw_bar, frac, color_key)
        col = {"bad": BAD, "warn": WARN, "accent": ACCENT, "good": GOOD}.get(color_key, MUTED)
        self.pw_label.configure(text=text if self.pw.get() else "", fg=col)

    def _message(self):
        return self.text.get("1.0", "end").rstrip("\n")

    def update_capacity(self):
        msg = self._message()
        n_bytes = len(msg.encode("utf-8"))
        self.count.configure(text=f"{len(msg):,} chars")
        m = self.s.meta
        if not m or m["format"] != "PNG":
            self.cap_label.configure(text="Capacity: open a PNG", fg=MUTED)
            self.tip.configure(text="")
            return set_bar(self.cap, 0)
        n = HEADER_LEN + n_bytes if msg else 0
        cap = m["lsb_capacity_bytes"]
        frac = n / cap if cap else 1
        self.cap_label.configure(text=f"Capacity: {fmt_bytes(n)} / {fmt_bytes(cap)} ({frac:.1%})",
                                 fg=BAD if frac > 1 else MUTED)
        set_bar(self.cap, min(frac, 1.0), "bad" if frac > 1 else "accent")
        if frac > 1:
            self.tip.configure(text="Message exceeds image capacity.", fg=BAD)
        elif 0 < frac < 0.02:
            self.tip.configure(text="Under 2% capacity — AI scan may report clean.", fg=WARN)
        else:
            self.tip.configure(text="")

    def embed(self):
        msg, pw, path = self._message(), self.pw.get(), self.s.path
        if not path:
            return self.notice("Open a PNG first.")
        if not msg:
            return self.notice("Enter a message.")
        if not pw:
            return self.notice("Enter a password.")
        self.hide_btn.set_enabled(False)
        self.save_btn.set_enabled(False)
        self.to_extract_btn.pack_forget()
        self.to_detect_btn.pack_forget()
        self.notice("")

        def work():
            cover = load_png(path)
            payload = encrypt_message(msg, pw)
            stego = embed_bytes(cover, payload, pw)
            return stego, psnr(cover, stego), len(payload)

        def done(res):
            stego, p, size = res
            self.s.stego_arr = stego
            self.hide_btn.set_enabled(True)
            self.save_btn.set_enabled(True)
            p_txt = "∞ dB" if p == float("inf") else f"{p:.1f} dB"
            self.result.configure(text=f"Hidden · {fmt_bytes(size)} · PSNR {p_txt}", fg=GOOD)
            self.s.say("Ready to save", "ok")

        def fail(e):
            self.hide_btn.set_enabled(True)
            self.notice(friendly(e))
            self.s.say("Failed", "err")

        self.s.run_task(work, done, fail, "Encrypting...")

    def save(self):
        if self.s.stego_arr is None:
            return self.notice("Press Hide first.")
        os.makedirs(OUTPUTS, exist_ok=True)
        base = os.path.splitext(os.path.basename(self.s.path))[0] + "_stego.png"
        out = filedialog.asksaveasfilename(title="Save stego PNG", defaultextension=".png",
                                           initialfile=base, initialdir=OUTPUTS, filetypes=PNG_TYPES)
        if not out:
            return
        if os.path.abspath(out) == os.path.abspath(self.s.path):
            return self.notice("Choose a different file name.")
        try:
            Image.fromarray(self.s.stego_arr, "RGB").save(out, format="PNG")
        except OSError as e:
            return self.notice(f"Save failed: {e}")
        self.s.set_carrier(out)
        self.to_extract_btn.pack(side="left", padx=(6, 4))
        self.to_detect_btn.pack(side="left")
        self.result.configure(text=f"Saved {os.path.basename(out)}", fg=GOOD)
        self.s.say(f"Saved {os.path.basename(out)}", "ok")

    def on_event(self, ev):
        if ev == "carrier":
            self.save_btn.set_enabled(False)
            self.result.configure(text="")
            self.update_capacity()


# --------------------------------------------------------------------------- extract
class ExtractPage(Page):
    title = "Extract Message"
    subtitle = "Decrypt hidden AES-256-GCM message"

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        two_columns(self)
        ImageCard(self, state, "Stego image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")

        label(card, "Password", "h2").pack(anchor="w", padx=20, pady=(16, 6))
        self.pw, row = key_row(card)
        row.pack(fill="x", padx=20)
        self.go = Btn(card, "Extract", self.extract, "primary", padx=22)
        self.go.pack(anchor="w", padx=20, pady=(12, 16))

        label(card, "Recovered message", "h2").pack(anchor="w", padx=20, pady=(0, 6))
        self.out = textbox(card, height=10, fg=ACCENT)
        self.out.configure(state="disabled")
        self.out.pack(fill="both", expand=True, padx=20)

        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill="x", padx=20, pady=(12, 8))
        self.copy_btn = Btn(btns, "Copy", self.copy, "secondary", padx=20)
        self.copy_btn.pack(side="left")
        self.save_btn = Btn(btns, "Save .txt", self.save, "secondary", padx=20)
        self.save_btn.pack(side="left", padx=8)
        for b in (self.copy_btn, self.save_btn):
            b.set_enabled(False)

        self.result = label(card, "", "small", MUTED, anchor="w")
        self.result.pack(fill="x", padx=20, pady=(0, 14))
        self.plain = ""
        state.subscribe(self.on_event)

    def _show(self, text):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert("1.0", text)
        self.out.configure(state="disabled")

    def extract(self):
        path, pw = self.s.path, self.pw.get()
        if not path:
            return self.notice("Open a PNG first.")
        if not pw:
            return self.notice("Enter the password.")
        self.go.set_enabled(False)
        self._show("")
        self.result.configure(text="")

        def done(text):
            self.plain = text
            self.go.set_enabled(True)
            self._show(text)
            for b in (self.copy_btn, self.save_btn):
                b.set_enabled(True)
            self.result.configure(text=f"Verified · {len(text):,} chars", fg=GOOD)
            self.s.say("Extracted", "ok")

        def fail(e):
            self.go.set_enabled(True)
            self.notice(friendly(e))
            self.s.say("Failed", "err")

        self.s.run_task(lambda: decrypt_payload(extract_bytes(load_png(path), pw), pw),
                        done, fail, "Decrypting...")

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.plain)
        self.s.say("Copied", "ok")

    def save(self):
        p = filedialog.asksaveasfilename(title="Save text", defaultextension=".txt",
                                         initialfile="message.txt", initialdir=OUTPUTS,
                                         filetypes=[("Text", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(self.plain)
            self.s.say(f"Saved {os.path.basename(p)}", "ok")

    def on_event(self, ev):
        if ev == "carrier":
            self._show("")
            self.plain = ""
            self.result.configure(text="")
            for b in (self.copy_btn, self.save_btn):
                b.set_enabled(False)


# --------------------------------------------------------------------------- detect
def verdict_for(a: dict):
    title, sentence, level = verdict(a)
    return title, sentence, {"bad": BAD, "good": GOOD, "warn": WARN}[level]


class DetectPage(Page):
    title = "Detect"
    subtitle = "Decision Tree & Random Forest"

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        two_columns(self)
        ImageCard(self, state, "Image", heat_toggle=True).grid(
            row=0, column=0, sticky="nsew", padx=(0, 12))

        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")

        label(card, "Password (optional)", "h2").pack(anchor="w", padx=20, pady=(16, 6))
        self.pw, row = key_row(card)
        row.pack(fill="x", padx=20)
        self.go = Btn(card, "Scan", self.run, "primary", padx=24)
        self.go.pack(anchor="w", padx=20, pady=(12, 16))

        self.verdict_card = tk.Frame(card, bg=CARD2, highlightthickness=1, highlightbackground=BORDER)
        self.verdict_card.pack(fill="x", padx=20)
        self.verdict_stripe = tk.Frame(self.verdict_card, bg=DIM, width=5)
        self.verdict_stripe.pack(side="left", fill="y")
        vbox = tk.Frame(self.verdict_card, bg=CARD2)
        vbox.pack(side="left", fill="both", expand=True, padx=14, pady=12)
        self.verdict = label(vbox, "No result", "big", DIM, bg=CARD2, anchor="w")
        self.verdict.pack(fill="x")
        self.sentence = label(vbox, "", "small", MUTED, bg=CARD2, anchor="w")
        self.sentence.pack(fill="x", pady=(2, 0))

        self.res = tk.Frame(card, bg=CARD)
        self.res.pack(fill="both", expand=True, padx=20, pady=14)
        prow = tk.Frame(self.res, bg=CARD)
        prow.pack(fill="x")
        label(prow, "Stego probability", "small", MUTED).pack(side="left")
        self.pct = label(prow, "", "bold")
        self.pct.pack(side="right")
        self.pbar = bar(self.res)
        self.pbar.pack(fill="x", pady=(4, 14))

        self.model_rows = {}
        for name in ("Decision Tree", "Random Forest"):
            r = tk.Frame(self.res, bg=CARD)
            r.pack(fill="x", pady=4)
            label(r, name, "small", MUTED, width=14, anchor="w").pack(side="left")
            b = bar(r)
            b.pack(side="left", fill="x", expand=True, padx=10)
            v = label(r, "", "bold", TEXT, width=14, anchor="e")
            v.pack(side="left")
            self.model_rows[name] = (b, v)

        tiles = tk.Frame(self.res, bg=CARD)
        tiles.pack(fill="x", pady=(18, 8))
        self.tiles = {}
        for i, (key, title) in enumerate((("size", "Est. size"),
                                          ("area", "Flagged area"),
                                          ("conf", "Confidence"))):
            t = Card(tiles, bg=CARD2, border=BORDER)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            tiles.columnconfigure(i, weight=1, uniform="t")
            label(t, title, "tiny", MUTED, bg=CARD2, anchor="w").pack(fill="x", padx=12, pady=(10, 0))
            v = label(t, "-", "num", TEXT, bg=CARD2, anchor="w")
            v.pack(fill="x", padx=12, pady=(0, 10))
            self.tiles[key] = v

        self.hint = label(self.res, "", "small", MUTED, anchor="w")
        self.hint.pack(fill="x", pady=(6, 0))
        self.reset()
        state.subscribe(self.on_event)

    def run(self):
        self.s.scan(self.pw.get())

    def reset(self):
        self.verdict.configure(text="No result", fg=DIM)
        self.verdict_stripe.configure(bg=DIM)
        self.verdict_card.configure(highlightbackground=BORDER)
        self.sentence.configure(text="")
        self.pct.configure(text="")
        set_bar(self.pbar, 0)
        for b, v in self.model_rows.values():
            set_bar(b, 0)
            v.configure(text="")
        for v in self.tiles.values():
            v.configure(text="-")
        self.hint.configure(text="", fg=MUTED)

    def on_event(self, ev):
        s = self.s
        if ev == "carrier":
            self.reset()
        elif ev == "busy":
            self.go.set_enabled(s.busy == 0)
        elif ev == "scan_error":
            self.reset()
            self.hint.configure(text=s.last_error, fg=BAD)
        elif ev == "analysis" and s.analysis:
            a = s.analysis
            title, sentence, color = verdict_for(a)
            p = a["stego_probability"]
            self.verdict.configure(text=title, fg=color)
            self.verdict_stripe.configure(bg=color)
            self.verdict_card.configure(highlightbackground=T.blend(BORDER, color, 0.5))
            self.sentence.configure(text=sentence)
            self.pct.configure(text=f"{p:.0%}", fg=color)
            set_bar(self.pbar, p, {BAD: "bad", GOOD: "good", WARN: "warn"}[color])
            for name, (b, v) in self.model_rows.items():
                r = a["predictions"][name]
                set_bar(b, r["stego_probability"], "bad" if r["label"] == "Stego" else "good")
                v.configure(text=f"{r['label']} {r['stego_probability']:.0%}",
                            fg=BAD if r["label"] == "Stego" else GOOD)
            flagged = p >= 0.5 or a["key_payload"]
            size = a["key_payload"] or a["estimated_payload_bytes"]
            self.tiles["size"].configure(text=f"~{fmt_bytes(size)}" if flagged else "-")
            self.tiles["area"].configure(text=f"{a['anomaly_density']:.0%}")
            self.tiles["conf"].configure(text=f"{a['confidence']:.0%}")
            if a["key_payload"]:
                self.hint.configure(text="Key matched hidden payload.", fg=GOOD)
            elif a["key_checked"]:
                self.hint.configure(text="Key did not match any payload.", fg=WARN)
            elif p < 0.5:
                self.hint.configure(text="Tip: enter password to check short messages (<2%).", fg=MUTED)
            else:
                self.hint.configure(text="")


# --------------------------------------------------------------------------- bit planes
class BitPlanePage(Page):
    title = "Bit Planes"
    subtitle = "Bit 0 (LSB) holds hidden data"

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        two_columns(self)
        ImageCard(self, state, "Image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x", padx=20, pady=(14, 8))
        label(top, "Channel", "h2").pack(side="left", padx=(0, 14))
        self.channel = tk.StringVar(value="G")
        for text, val in (("Red", "R"), ("Green", "G"), ("Blue", "B"), ("Luma", "Y")):
            T.radio(top, text, self.channel, val, self.refresh).pack(side="left", padx=8)

        grid = tk.Frame(card, bg=CARD)
        grid.pack(fill="both", expand=True, padx=14, pady=(4, 12))
        self.cells = []
        for bit in range(8):
            cell = tk.Frame(grid, bg=CARD)
            cell.grid(row=bit // 4, column=bit % 4, sticky="nsew", padx=6, pady=6)
            grid.columnconfigure(bit % 4, weight=1, uniform="b")
            grid.rowconfigure(bit // 4, weight=1, uniform="b")
            img = tk.Label(cell, bg=CARD2, highlightthickness=2 if bit == 0 else 1,
                           highlightbackground=ACCENT if bit == 0 else BORDER)
            img.pack(fill="both", expand=True)
            cap = "Bit 0 · LSB" if bit == 0 else "Bit 7 · MSB" if bit == 7 else f"Bit {bit}"
            label(cell, cap, "small", ACCENT if bit == 0 else MUTED).pack(pady=(4, 0))
            self.cells.append(img)

        self.arr, self._photos = None, []
        state.subscribe(self.on_event)

    def refresh(self):
        self._photos = []
        for bit, widget in enumerate(self.cells):
            if self.arr is None:
                widget.configure(image="", text="")
                continue
            im = bit_plane_image(self.arr, self.channel.get(), bit).convert("RGB")
            im.thumbnail((190, 190), Image.NEAREST)
            ph = ImageTk.PhotoImage(im)
            self._photos.append(ph)
            widget.configure(image=ph)

    def on_event(self, ev):
        if ev == "carrier" and self.s.path:
            try:
                self.arr = load_image_rgb(self.s.path)
            except ImageError:
                self.arr = None
            self.refresh()


# --------------------------------------------------------------------------- results
class ResultsPage(Page):
    title = "Model Results"
    subtitle = "Held-out test set evaluation"

    def __init__(self, parent, state, navigate=None):
        super().__init__(parent, state, navigate)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        kpis = tk.Frame(self, bg=BG)
        kpis.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ev = load_evaluation()
        rf = ev["metrics"]["Random Forest"] if ev else None
        dt = ev["metrics"]["Decision Tree"] if ev else None
        for i, (title, val, col) in enumerate([
            ("RF Accuracy", f"{rf['accuracy']:.1%}" if rf else "-", ACCENT),
            ("RF F1", f"{rf['f1']:.1%}" if rf else "-", GOOD),
            ("DT Accuracy", f"{dt['accuracy']:.1%}" if dt else "-", BLUE),
            ("Test Images", f"{ev['n_test']:,}" if ev else "-", INDIGO),
            ("Features", f"{ev['n_features']:,}" if ev else "-", MUTED),
        ]):
            t = Card(kpis)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            kpis.columnconfigure(i, weight=1, uniform="rkpi")
            tk.Frame(t, bg=col, height=3).pack(fill="x")
            label(t, title, "tiny", MUTED, anchor="w").pack(fill="x", padx=12, pady=(8, 0))
            label(t, val, "num", TEXT, anchor="w").pack(fill="x", padx=12, pady=(0, 8))

        card = Card(self)
        card.grid(row=1, column=0, sticky="nsew")
        self.canvas = tk.Canvas(card, bg=CARD, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=20, pady=16)
        self.canvas.bind("<Configure>", lambda e: self.draw())

    def on_show(self):
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 2), max(c.winfo_height(), 2)
        ev = load_evaluation()
        F = T.FONT
        if not ev:
            c.create_text(w / 2, h / 2, text="No evaluation data.", fill=MUTED, font=F["body"])
            return

        m = ev["metrics"]
        names = list(m)
        col = dict(zip(names, (BLUE, ACCENT)))

        lx = w - 250
        for mi, n in enumerate(names):
            c.create_rectangle(lx + mi * 125, 8, lx + mi * 125 + 11, 18, fill=col[n], outline="")
            c.create_text(lx + mi * 125 + 17, 6, anchor="nw", text=n, fill=TEXT, font=F["small"])

        split_x = int(w * 0.54)
        c.create_text(0, 6, anchor="nw", text="Metrics", fill=TEXT, font=F["h2"])
        keys = [("accuracy", "Accuracy"), ("precision", "Precision"), ("recall", "Recall"), ("f1", "F1")]
        bar_w = max(80, split_x - 165)
        top = 42
        for ki, (k, title) in enumerate(keys):
            y = top + ki * 56
            c.create_text(0, y, anchor="nw", text=title, fill=TEXT, font=F["small"])
            for mi, n in enumerate(names):
                yy = y + 18 + mi * 16
                c.create_rectangle(90, yy, 90 + bar_w, yy + 10, fill=CARD2, outline="")
                c.create_rectangle(90, yy, 90 + bar_w * m[n][k], yy + 10, fill=col[n], outline="")
                c.create_text(98 + bar_w, yy - 2, anchor="nw", text=f"{m[n][k]:.1%}", fill=TEXT, font=F["small"])

        cx = split_x + 20
        avail = max(240, w - cx)
        cell_sz = max(44, min(68, (min(190, (avail - 24) // 2) - 36) // 2))
        c.create_text(cx, 32, anchor="nw", text="Confusion matrix", fill=TEXT, font=F["h2"])
        for i, n in enumerate(names):
            cm = m[n]["confusion_matrix"]
            ox = cx + i * (cell_sz * 2 + 48)
            c.create_text(ox + cell_sz, 64, text=n, fill=col[n], font=F["small"])
            tot = max(1, sum(map(sum, cm)))
            for r in range(2):
                for q in range(2):
                    good = r == q
                    t = min(1.0, 0.22 + 0.65 * (cm[r][q] / tot) * 2)
                    fill = T.blend(CARD, GOOD if good else BAD, t)
                    x0, y0 = ox + q * (cell_sz + 4), 80 + r * (cell_sz + 4)
                    c.create_rectangle(x0, y0, x0 + cell_sz, y0 + cell_sz, fill=fill, outline=BORDER)
                    c.create_text(x0 + cell_sz / 2, y0 + cell_sz / 2 - 7, text=str(cm[r][q]), fill=TEXT, font=F["num"])
                    c.create_text(x0 + cell_sz / 2, y0 + cell_sz / 2 + 12, text=f"{cm[r][q] / tot:.0%}",
                                  fill=MUTED, font=F["tiny"])
            c.create_text(ox + cell_sz / 2, 80 + 2 * (cell_sz + 4) + 10, text="Clean", fill=MUTED, font=F["tiny"])
            c.create_text(ox + 1.5 * cell_sz + 4, 80 + 2 * (cell_sz + 4) + 10, text="Stego", fill=MUTED, font=F["tiny"])
            c.create_text(ox - 6, 80 + cell_sz / 2, text="C", fill=MUTED, font=F["tiny"], anchor="e")
            c.create_text(ox - 6, 80 + 1.5 * cell_sz + 4, text="S", fill=MUTED, font=F["tiny"], anchor="e")

        ry = top + 4 * 56 + 18
        c.create_line(0, ry - 12, w, ry - 12, fill=BORDER)
        c.create_text(0, ry, anchor="nw", fill=TEXT, font=F["h2"], text="Recall by payload size")
        rates = list(ev["stego_recall_by_rate"][names[0]])
        colw = (split_x - 10) / max(1, len(rates))
        for ri, rate in enumerate(rates):
            x = ri * colw
            c.create_text(x + colw / 2 - 8, ry + 30, text=rate, fill=MUTED, font=F["small"])
            max_bh = max(48, min(115, h - ry - 90))
            for mi, n in enumerate(names):
                v = ev["stego_recall_by_rate"][n][rate]
                bw = min(26, max(12, (colw - 24) / 2))
                bx = x + colw / 2 - bw - 10 if mi == 0 else x + colw / 2 - 6
                by = ry + 50 + max_bh * (1 - v)
                c.create_rectangle(bx, ry + 50, bx + bw, ry + 50 + max_bh, fill=CARD2, outline="")
                c.create_rectangle(bx, by, bx + bw, ry + 50 + max_bh, fill=col[n], outline="")
                c.create_text(bx + bw / 2, ry + 50 + max_bh + 10, text=f"{v:.0%}", fill=MUTED, font=F["tiny"])

        top_feats = ev.get("top_features") or {}
        if top_feats:
            fx = split_x + 20
            f_avail = max(160, w - fx - 140)
            c.create_text(fx, ry, anchor="nw", fill=TEXT, font=F["h2"], text="Top features")
            shown = list(top_feats.items())[:7]
            max_imp = max(v for _, v in shown) or 1.0
            for fi, (fname, imp) in enumerate(shown):
                yy = ry + 30 + fi * 22
                c.create_text(fx, yy, anchor="nw", text=fname, fill=MUTED, font=F["tiny"])
                bx0 = fx + 102
                bw = f_avail * (imp / max_imp)
                c.create_rectangle(bx0, yy + 3, bx0 + f_avail, yy + 11, fill=CARD2, outline="")
                c.create_rectangle(bx0, yy + 3, bx0 + bw, yy + 11, fill=ACCENT, outline="")
                c.create_text(bx0 + f_avail + 6, yy, anchor="nw", text=f"{imp:.1%}", fill=TEXT, font=F["tiny"])
