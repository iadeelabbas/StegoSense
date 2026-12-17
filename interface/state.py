"""Shared application state and background-task runner (no widgets here)."""
from __future__ import annotations

import os
import queue
import threading

import numpy as np
from PIL import Image

from ai_detection.analysis import analyze, file_metadata, heat_overlay  # noqa: F401
from ai_detection.detection import ModelNotFoundError
from ai_detection.preprocessing import ImageError, load_image_rgb
from security.encryption import StegoSenseError
from security.steganography import find_payload, load_png

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUTS = os.path.join(ROOT, "outputs")
IMG_TYPES = [("Images", "*.png *.bmp *.tif *.tiff *.jpg *.jpeg"), ("All files", "*.*")]
PNG_TYPES = [("PNG images", "*.png")]


def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def friendly(exc: Exception) -> str:
    if isinstance(exc, (StegoSenseError, ImageError, ModelNotFoundError)):
        return str(exc)
    return f"Unexpected error: {exc}"


class State:
    """Events: carrier, analysis, busy, status, error."""

    def __init__(self, root):
        self.root = root
        self.path: str | None = None
        self.meta: dict | None = None
        self.analysis: dict | None = None
        self.stego_arr: np.ndarray | None = None
        self.busy = 0
        self.last_error = ""          # scan failure text
        self.image_error = ""         # problem opening the image
        self.status_text, self.status_kind = "Ready", "info"
        self._subs: list = []

    def subscribe(self, fn):
        self._subs.append(fn)

    def notify(self, event: str):
        for fn in self._subs:
            fn(event)

    def say(self, text: str, kind: str = "info"):
        self.status_text, self.status_kind = text, kind
        self.notify("status")

    # ---- carrier image
    def set_carrier(self, path: str):
        try:
            meta = file_metadata(path)
            load_image_rgb(path)          # full validation (type, size, readable)
        except ImageError as e:
            return self.image_fail(str(e))
        except Exception:
            return self.image_fail("The file is not a valid or readable image.")
        self.path, self.meta, self.analysis, self.stego_arr = path, meta, None, None
        self.last_error = self.image_error = ""
        self.notify("carrier")
        self.say(f"Loaded {meta['name']}", "info")

    def image_fail(self, message: str):
        """The chosen file could not be opened: shown under the image only."""
        self.image_error = message
        self.notify("image_error")
        self.say("Could not open the image", "err")

    def scan_fail(self, message: str):
        self.last_error = message
        self.notify("scan_error")
        self.say("Analysis failed", "err")

    # ---- background work
    def run_task(self, func, on_done, on_error, label: str):
        """Run ``func`` in a thread, showing ``label`` until it finishes."""
        self.busy += 1
        self.say(label, "info")
        self.notify("busy")
        q: queue.Queue = queue.Queue()

        def target():
            try:
                q.put(("ok", func()))
            except Exception as exc:
                q.put(("err", exc))

        def poll():
            try:
                kind, val = q.get_nowait()
            except queue.Empty:
                self.root.after(40, poll)
                return
            self.busy -= 1
            self.notify("busy")
            (on_done if kind == "ok" else on_error)(val)

        threading.Thread(target=target, daemon=True).start()
        self.root.after(40, poll)

    def scan(self, key: str = ""):
        if not self.path:
            return self.scan_fail("Open an image first.")
        path = self.path

        def work():
            a = analyze(path)
            a["key_checked"], a["key_payload"] = False, None
            if key and a["meta"]["format"] == "PNG":
                a["key_checked"] = True
                a["key_payload"] = find_payload(load_png(path), key)
            return a

        def done(a):
            if path == self.path:
                self.analysis = a
            self.notify("analysis")
            self.say("Analysis complete", "ok")

        self.run_task(work, done, lambda e: self.scan_fail(friendly(e)), "Analyzing image...")
