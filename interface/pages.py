"""Application pages. Every number shown comes from the real security / AI code."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from ai_detection.analysis import bit_plane_image, load_evaluation, psnr, verdict
from ai_detection.preprocessing import ImageError, load_image_rgb
from security.encryption import HEADER_LEN, decrypt_payload, encrypt_message
from security.steganography import embed_bytes, extract_bytes, load_png

from . import theme as T
from .state import (IMG_TYPES, OUTPUTS, PNG_TYPES, State, fmt_bytes, friendly, heat_overlay)
from .theme import (ACCENT, BAD, BG, BLUE, BORDER, CARD, CARD2, GOOD, MUTED, TEXT, WARN, Btn, Card,
                    bar, check, entry, label, set_bar, textbox)


class Page(tk.Frame):
    title, subtitle = "", ""

    def __init__(self, parent, state: State):
        super().__init__(parent, bg=BG)
        self.s = state

    def on_show(self):
        pass

    def notice(self, text: str, kind: str = "err"):
        """Message next to the page's own buttons (the one place action feedback goes)."""
        self.result.configure(text=text, fg=T.KIND_COLOR[kind])


def two_columns(page: Page, left_width=380):
    page.columnconfigure(0, weight=0, minsize=left_width)
    page.columnconfigure(1, weight=1)
    page.rowconfigure(0, weight=1)


def key_row(parent, caption: str):
    """Key entry with a show/hide toggle. Returns (entry, frame)."""
    frame = tk.Frame(parent, bg=CARD)
    e = entry(frame, show="*")
    e.pack(side="left", fill="x", expand=True, ipady=6)
    shown = tk.BooleanVar(value=False)
    check(frame, "Show", shown, lambda: e.configure(show="" if shown.get() else "*")).pack(side="left", padx=(10, 0))
    return e, frame


# --------------------------------------------------------------------------- shared image card
class ImageCard(Card):
    """Preview of the loaded image, its details and the Open button."""

    def __init__(self, parent, state: State, title="Image", heat_toggle=False):
        super().__init__(parent)
        self.s = state
        self.use_heat = heat_toggle
        self.base: Image.Image | None = None
        self.heat: Image.Image | None = None
        self._photo = None
        label(self, title, "h2").pack(anchor="w", padx=16, pady=(14, 8))
        self.canvas = tk.Canvas(self, bg=CARD2, highlightthickness=1, highlightbackground=BORDER,
                                height=300, cursor="hand2")
        self.canvas.pack(fill="both", expand=True, padx=16)
        self.canvas.bind("<Configure>", lambda e: self.render())
        self.canvas.bind("<Button-1>", lambda e: self.browse() if self.base is None else None)
        self.name = label(self, "", "bold", anchor="w")
        self.name.pack(fill="x", padx=16, pady=(10, 0))
        self.details = label(self, "", "small", MUTED, anchor="w")
        self.details.pack(fill="x", padx=16)
        self.capacity = label(self, "", "small", MUTED, anchor="w")
        self.capacity.pack(fill="x", padx=16)
        self.show_heat = tk.BooleanVar(value=True)
        if heat_toggle:
            check(self, "Highlight suspicious areas", self.show_heat, self.render).pack(anchor="w", padx=14, pady=(6, 0))
        self.error = label(self, "", "small", BAD, anchor="w", justify="left", wraplength=330)
        self.error.pack(fill="x", padx=16, pady=(4, 0))
        Btn(self, "Open Image...", self.browse, "primary").pack(fill="x", padx=16, pady=14)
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
            self.name.configure(text=m["name"])
            self.details.configure(text=f"{m['width']} x {m['height']} px  |  {m['format']}  |  {fmt_bytes(m['size_bytes'])}")
            self.capacity.configure(text=f"Can hide up to {fmt_bytes(m['lsb_capacity_bytes'])}"
                                    if m["format"] == "PNG" else "Not a PNG: cannot hide data in it")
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
            c.create_text(w / 2, h / 2 - 10, text="No image selected", fill=MUTED, font=T.FONT["h2"])
            c.create_text(w / 2, h / 2 + 14, text="Click to open an image", fill=T.DIM, font=T.FONT["small"])
            return
        scale = min((w - 16) / self.base.width, (h - 16) / self.base.height)
        size = (max(1, int(self.base.width * scale)), max(1, int(self.base.height * scale)))
        view = self.base.convert("RGBA").resize(size, Image.LANCZOS if scale < 1 else Image.NEAREST)
        if self.heat is not None and self.show_heat.get():
            view = Image.alpha_composite(view, self.heat.resize(size, Image.BILINEAR))
        self._photo = ImageTk.PhotoImage(view)
        c.create_image(w // 2, h // 2, image=self._photo)


# --------------------------------------------------------------------------- hide
class HidePage(Page):
    title = "Hide Message"
    subtitle = "Encrypt a text message with AES-256 and hide it inside a PNG image."

    def __init__(self, parent, state):
        super().__init__(parent, state)
        two_columns(self)
        ImageCard(self, state, "1   Cover image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")
        head = tk.Frame(card, bg=CARD)
        head.pack(fill="x", padx=20, pady=(14, 6))
        label(head, "2   Message", "h2").pack(side="left")
        self.count = label(head, "0 characters", "small", MUTED)
        self.count.pack(side="right")
        self.text = textbox(card, height=8)
        self.text.pack(fill="both", expand=True, padx=20)
        self.text.bind("<KeyRelease>", lambda e: self.update_capacity())
        label(card, "3   Key (password)", "h2").pack(anchor="w", padx=20, pady=(14, 6))
        self.pw, row = key_row(card, "Key")
        row.pack(fill="x", padx=20)
        self.cap_label = label(card, "", "small", MUTED, anchor="w")
        self.cap_label.pack(fill="x", padx=20, pady=(14, 4))
        self.cap = bar(card)
        self.cap.pack(fill="x", padx=20)
        self.tip = label(card, "", "small", WARN, anchor="w", justify="left", wraplength=560)
        self.tip.pack(fill="x", padx=20, pady=(4, 0))
        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill="x", padx=20, pady=16)
        self.hide_btn = Btn(btns, "Hide Message", self.embed, "primary")
        self.hide_btn.pack(side="left")
        self.save_btn = Btn(btns, "Save Stego Image...", self.save, "secondary")
        self.save_btn.pack(side="left", padx=10)
        self.save_btn.set_enabled(False)
        self.result = label(card, "", "body", MUTED, anchor="w", justify="left", wraplength=560)
        self.result.pack(fill="x", padx=20, pady=(0, 14))
        state.subscribe(self.on_event)
        self.update_capacity()

    def _message(self):
        return self.text.get("1.0", "end").rstrip("\n")

    def update_capacity(self):
        msg = self._message()
        self.count.configure(text=f"{len(msg):,} characters")
        m = self.s.meta
        if not m or m["format"] != "PNG":
            self.cap_label.configure(text="Open a PNG image to see its capacity.")
            self.tip.configure(text="")
            return set_bar(self.cap, 0)
        n = HEADER_LEN + len(msg.encode("utf-8")) if msg else 0
        cap = m["lsb_capacity_bytes"]
        frac = n / cap if cap else 1
        self.cap_label.configure(text=f"Capacity used: {fmt_bytes(n)} of {fmt_bytes(cap)}  ({frac:.1%})",
                                 fg=BAD if frac > 1 else MUTED)
        set_bar(self.cap, min(frac, 1.0), "bad" if frac > 1 else "accent")
        if frac > 1:
            self.tip.configure(text="The message is too large for this image.", fg=BAD)
        elif 0 < frac < 0.02:
            self.tip.configure(text="Short messages are very hard to detect. The AI scan will most "
                                    "likely report this image as clean.", fg=WARN)
        else:
            self.tip.configure(text="")

    def embed(self):
        msg, pw, path = self._message(), self.pw.get(), self.s.path
        self.s.say("Ready", "info")
        if not path:
            return self.notice("Open a cover image first.")
        if not msg:
            return self.notice("Type a message to hide.")
        if not pw:
            return self.notice("Enter a key. It is needed to read the message back later.")
        self.hide_btn.set_enabled(False)
        self.save_btn.set_enabled(False)
        self.notice("")

        def work():
            cover = load_png(path)
            stego = embed_bytes(cover, encrypt_message(msg, pw), pw)
            return stego, psnr(cover, stego)

        def done(res):
            stego, p = res
            self.s.stego_arr = stego
            self.hide_btn.set_enabled(True)
            self.save_btn.set_enabled(True)
            self.result.configure(text=f"Message hidden (image quality: PSNR {p:.0f} dB, changes are invisible). "
                                       "Now save the stego image.", fg=GOOD)
            self.s.say("Message hidden. Save the stego image.", "ok")

        def fail(e):
            self.hide_btn.set_enabled(True)
            self.notice(friendly(e))
            self.s.say("Could not hide the message", "err")

        self.s.run_task(work, done, fail, "Encrypting and hiding message...")

    def save(self):
        if self.s.stego_arr is None:
            return self.notice("Press Hide Message first.")
        os.makedirs(OUTPUTS, exist_ok=True)
        base = os.path.splitext(os.path.basename(self.s.path))[0] + "_stego.png"
        out = filedialog.asksaveasfilename(title="Save stego image", defaultextension=".png",
                                           initialfile=base, initialdir=OUTPUTS, filetypes=PNG_TYPES)
        if not out:
            return
        if os.path.abspath(out) == os.path.abspath(self.s.path):
            return self.notice("Choose a different file name. The original image is never overwritten.")
        try:
            Image.fromarray(self.s.stego_arr, "RGB").save(out, format="PNG")
        except OSError as e:
            return self.notice(f"Could not save the file: {e}")
        self.s.set_carrier(out)    # Extract and Detect now work on the stego image
        self.result.configure(text=f"Saved {os.path.basename(out)}. It is now the loaded image, "
                                   "so you can go straight to Extract or Detect.", fg=GOOD)
        self.s.say(f"Saved {os.path.basename(out)}", "ok")

    def on_event(self, ev):
        if ev == "carrier":
            self.save_btn.set_enabled(False)
            self.result.configure(text="")
            self.update_capacity()


# --------------------------------------------------------------------------- extract
class ExtractPage(Page):
    title = "Extract Message"
    subtitle = "Recover and decrypt a hidden message from a stego image using its key."

    def __init__(self, parent, state):
        super().__init__(parent, state)
        two_columns(self)
        ImageCard(self, state, "1   Stego image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")
        label(card, "2   Key (password)", "h2").pack(anchor="w", padx=20, pady=(14, 6))
        self.pw, row = key_row(card, "Key")
        row.pack(fill="x", padx=20)
        self.go = Btn(card, "Extract Message", self.extract, "primary")
        self.go.pack(anchor="w", padx=20, pady=14)
        label(card, "3   Recovered message", "h2").pack(anchor="w", padx=20, pady=(0, 6))
        self.out = textbox(card, height=10, fg=ACCENT)
        self.out.configure(state="disabled")
        self.out.pack(fill="both", expand=True, padx=20)
        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill="x", padx=20, pady=14)
        self.copy_btn = Btn(btns, "Copy", self.copy, "secondary")
        self.copy_btn.pack(side="left")
        self.save_btn = Btn(btns, "Save as Text File...", self.save, "secondary")
        self.save_btn.pack(side="left", padx=10)
        for b in (self.copy_btn, self.save_btn):
            b.set_enabled(False)
        self.result = label(card, "", "body", MUTED, anchor="w", justify="left", wraplength=560)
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
        self.s.say("Ready", "info")
        if not path:
            return self.notice("Open the stego image first.")
        if not pw:
            return self.notice("Enter the key that was used to hide the message.")
        self.go.set_enabled(False)
        self._show("")
        self.result.configure(text="")

        def done(text):
            self.plain = text
            self.go.set_enabled(True)
            self._show(text)
            for b in (self.copy_btn, self.save_btn):
                b.set_enabled(True)
            self.result.configure(text="Message recovered. The authentication tag was verified.", fg=GOOD)
            self.s.say("Message extracted", "ok")

        def fail(e):
            self.go.set_enabled(True)
            self.notice(friendly(e))
            self.s.say("Could not extract a message", "err")

        self.s.run_task(lambda: decrypt_payload(extract_bytes(load_png(path), pw), pw),
                        done, fail, "Extracting and decrypting...")

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.plain)
        self.s.say("Copied to clipboard", "ok")

    def save(self):
        p = filedialog.asksaveasfilename(title="Save message", defaultextension=".txt",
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
    title = "Detect Hidden Data"
    subtitle = "Analyze any image with two trained models (Decision Tree and Random Forest)."

    def __init__(self, parent, state):
        super().__init__(parent, state)
        two_columns(self)
        ImageCard(self, state, "1   Image to analyze", heat_toggle=True).grid(
            row=0, column=0, sticky="nsew", padx=(0, 12))
        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")
        label(card, "2   Key (optional)", "h2").pack(anchor="w", padx=20, pady=(14, 2))
        label(card, "With the key, the scan also confirms very short hidden messages.",
              "small", MUTED).pack(anchor="w", padx=20, pady=(0, 6))
        self.pw, row = key_row(card, "Key")
        row.pack(fill="x", padx=20)
        self.go = Btn(card, "Analyze Image", self.run, "primary")
        self.go.pack(anchor="w", padx=20, pady=14)
        label(card, "3   Result", "h2").pack(anchor="w", padx=20)
        self.res = tk.Frame(card, bg=CARD)
        self.res.pack(fill="both", expand=True, padx=20, pady=8)
        self.verdict = label(self.res, "", "big", MUTED, anchor="w")
        self.verdict.pack(fill="x")
        self.sentence = label(self.res, "", "body", MUTED, anchor="w", justify="left", wraplength=560)
        self.sentence.pack(fill="x", pady=(0, 10))
        prow = tk.Frame(self.res, bg=CARD)
        prow.pack(fill="x")
        label(prow, "Stego probability", "small", MUTED).pack(side="left")
        self.pct = label(prow, "", "bold")
        self.pct.pack(side="right")
        self.pbar = bar(self.res)
        self.pbar.pack(fill="x", pady=(4, 12))
        self.model_rows = {}
        for name in ("Decision Tree", "Random Forest"):
            r = tk.Frame(self.res, bg=CARD)
            r.pack(fill="x", pady=3)
            label(r, name, "small", MUTED, width=14, anchor="w").pack(side="left")
            b = bar(r)
            b.pack(side="left", fill="x", expand=True, padx=8)
            v = label(r, "", "small", TEXT, width=16, anchor="e")
            v.pack(side="left")
            self.model_rows[name] = (b, v)
        tiles = tk.Frame(self.res, bg=CARD)
        tiles.pack(fill="x", pady=(14, 6))
        self.tiles = {}
        for i, (key, title) in enumerate((("size", "Estimated hidden size"), ("area", "Suspicious area"),
                                          ("conf", "AI confidence"))):
            t = tk.Frame(tiles, bg=CARD2, highlightthickness=1, highlightbackground=BORDER)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            tiles.columnconfigure(i, weight=1, uniform="t")
            label(t, title, "tiny", MUTED, bg=CARD2, anchor="w").pack(fill="x", padx=10, pady=(8, 0))
            v = label(t, "-", "num", TEXT, bg=CARD2, anchor="w")
            v.pack(fill="x", padx=10, pady=(0, 8))
            self.tiles[key] = v
        self.hint = label(self.res, "", "small", MUTED, anchor="w", justify="left", wraplength=560)
        self.hint.pack(fill="x", pady=(6, 0))
        self.reset()
        state.subscribe(self.on_event)

    def run(self):
        self.s.scan(self.pw.get())

    def reset(self):
        self.verdict.configure(text="No result yet", fg=T.DIM)
        self.sentence.configure(text="Open an image and press Analyze Image.")
        self.pct.configure(text="")
        set_bar(self.pbar, 0)
        for b, v in self.model_rows.values():
            set_bar(b, 0)
            v.configure(text="")
        for v in self.tiles.values():
            v.configure(text="-")
        self.hint.configure(text="")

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
            self.sentence.configure(text=sentence)
            self.pct.configure(text=f"{p:.0%}")
            set_bar(self.pbar, p, {BAD: "bad", GOOD: "good", WARN: "warn"}[color])
            for name, (b, v) in self.model_rows.items():
                r = a["predictions"][name]
                set_bar(b, r["stego_probability"], "bad" if r["label"] == "Stego" else "good")
                v.configure(text=f"{r['label']}  {r['stego_probability']:.0%}")
            flagged = p >= 0.5 or a["key_payload"]
            size = a["key_payload"] or a["estimated_payload_bytes"]
            self.tiles["size"].configure(text=f"~{fmt_bytes(size)}" if flagged else "-")
            self.tiles["area"].configure(text=f"{a['anomaly_density']:.0%}")
            self.tiles["conf"].configure(text=f"{a['confidence']:.0%}")
            if a["key_payload"]:
                self.hint.configure(text="Confirmed by the key. The message itself is not decrypted here; use Extract Message.",
                                    fg=GOOD)
            elif a["key_checked"]:
                self.hint.configure(text="This key does not match any StegoSense payload in the image.", fg=WARN)
            elif p < 0.5:
                self.hint.configure(text="The AI cannot see short messages (under about 2% of the image). "
                                         "Enter the key and analyze again to check for certain.", fg=MUTED)
            else:
                self.hint.configure(text="")


# --------------------------------------------------------------------------- bit planes
class BitPlanePage(Page):
    title = "Bit-Plane Viewer"
    subtitle = "Each image is 8 layers of bits. Hidden data lives in Bit 0, the least significant."

    def __init__(self, parent, state):
        super().__init__(parent, state)
        two_columns(self)
        ImageCard(self, state, "Image").grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew")
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x", padx=20, pady=(14, 8))
        label(top, "Channel", "h2").pack(side="left", padx=(0, 16))
        self.channel = tk.StringVar(value="G")
        for text, val in (("Red", "R"), ("Green", "G"), ("Blue", "B"), ("Brightness", "Y")):
            T.radio(top, text, self.channel, val, self.refresh).pack(side="left", padx=8)
        grid = tk.Frame(card, bg=CARD)
        grid.pack(fill="both", expand=True, padx=14, pady=4)
        self.cells = []
        for bit in range(8):
            cell = tk.Frame(grid, bg=CARD)
            cell.grid(row=bit // 4, column=bit % 4, sticky="nsew", padx=6, pady=6)
            grid.columnconfigure(bit % 4, weight=1, uniform="b")
            grid.rowconfigure(bit // 4, weight=1, uniform="b")
            img = tk.Label(cell, bg=CARD2, highlightthickness=1, highlightbackground=BORDER)
            img.pack(fill="both", expand=True)
            cap = "Bit 0  (least significant)" if bit == 0 else "Bit 7  (most significant)" if bit == 7 else f"Bit {bit}"
            label(cell, cap, "small", ACCENT if bit == 0 else MUTED).pack(pady=(4, 0))
            self.cells.append(img)
        label(card, "Natural photos show clear shapes in the high bits and random-looking noise in Bit 0. "
                    "Hiding data replaces Bit 0.", "small", MUTED, anchor="w", justify="left",
              wraplength=560).pack(fill="x", padx=20, pady=(4, 14))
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
    subtitle = "How the two detection models performed on images they were never trained on."

    def __init__(self, parent, state):
        super().__init__(parent, state)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        card = Card(self)
        card.grid(row=0, column=0, sticky="nsew")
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
            c.create_text(w / 2, h / 2, text="No results yet. Run: python -m ai_detection.train_model",
                          fill=MUTED, font=F["body"])
            return
        m = ev["metrics"]
        names = list(m)
        col = dict(zip(names, (BLUE, ACCENT)))
        c.create_text(0, 4, anchor="nw", fill=MUTED, font=F["small"],
                      text=f"{ev['n_train']:,} training images  |  {ev['n_test']:,} test images  |  {ev['n_features']} features")
        # metrics bars
        c.create_text(0, 34, anchor="nw", text="Overall performance", fill=TEXT, font=F["h2"])
        keys = [("accuracy", "Accuracy"), ("precision", "Precision"), ("recall", "Recall"), ("f1", "F1-score")]
        left_w = int(w * 0.58)
        top, bh = 80, 20
        for ki, (k, title) in enumerate(keys):
            y = top + ki * 62
            c.create_text(0, y, anchor="nw", text=title, fill=MUTED, font=F["small"])
            for mi, n in enumerate(names):
                yy = y + 18 + mi * 18
                bw = left_w - 150
                c.create_rectangle(110, yy, 110 + bw, yy + 12, fill=CARD2, outline="")
                c.create_rectangle(110, yy, 110 + bw * m[n][k], yy + 12, fill=col[n], outline="")
                c.create_text(118 + bw, yy - 1, anchor="nw", text=f"{m[n][k]:.1%}", fill=TEXT, font=F["small"])
                if ki == 0:
                    c.create_text(0, yy - 1, anchor="nw", text=n, fill=col[n], font=F["small"])
        # confusion matrices
        cx = left_w + 40
        c.create_text(cx, 34, anchor="nw", text="Confusion matrices (test images)", fill=TEXT, font=F["h2"])
        for i, n in enumerate(names):
            cm = m[n]["confusion_matrix"]
            ox = cx + i * 200
            c.create_text(ox + 70, 70, text=n, fill=col[n], font=F["bold"])
            tot = max(1, sum(map(sum, cm)))
            for r in range(2):
                for q in range(2):
                    good = r == q
                    fill = T.blend(CARD, GOOD if good else BAD, 0.25 + 0.6 * cm[r][q] / tot * 2)
                    x0, y0 = ox + q * 70, 86 + r * 70
                    c.create_rectangle(x0, y0, x0 + 66, y0 + 66, fill=fill, outline="")
                    c.create_text(x0 + 33, y0 + 33, text=str(cm[r][q]), fill=TEXT, font=F["num"])
            c.create_text(ox + 33, 232, text="Pred. clean", fill=MUTED, font=F["tiny"])
            c.create_text(ox + 103, 232, text="Pred. stego", fill=MUTED, font=F["tiny"])
            c.create_text(ox - 6, 119, text="Clean", fill=MUTED, font=F["tiny"], anchor="e")
            c.create_text(ox - 6, 189, text="Stego", fill=MUTED, font=F["tiny"], anchor="e")
        # detection by size
        ry = top + 4 * 62 + 24
        c.create_text(0, ry, anchor="nw", fill=TEXT, font=F["h2"],
                      text="Stego images caught, by hidden message size (% of image capacity)")
        rates = list(ev["stego_recall_by_rate"][names[0]])
        colw = (w - 10) / max(1, len(rates))
        for ri, rate in enumerate(rates):
            x = ri * colw
            c.create_text(x, ry + 32, anchor="nw", text=f"{rate} of capacity", fill=MUTED, font=F["small"])
            for mi, n in enumerate(names):
                v = ev["stego_recall_by_rate"][n][rate]
                yy = ry + 56 + mi * 20
                bw = colw - 90
                c.create_rectangle(x, yy, x + bw, yy + 12, fill=CARD2, outline="")
                c.create_rectangle(x, yy, x + bw * v, yy + 12, fill=col[n], outline="")
                c.create_text(x + bw + 6, yy - 1, anchor="nw", text=f"{v:.0%}", fill=TEXT, font=F["small"])
