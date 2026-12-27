"""Everything the dashboard shows about one image, computed from real data.

No value here is simulated: probabilities come from the trained models, the
payload estimate and heatmap from weighted-stego (WS) residuals, and the
charts from the image's own pixel statistics.
"""
from __future__ import annotations

import json
import os

import numpy as np
from PIL import Image

from .detection import predict_features
from .feature_extraction import FEATURE_NAMES, extract_features
from .preprocessing import load_image_rgb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCK = 16
# Linear fit of the raw WS statistic against the true embedding rate
# (fraction of capacity) over the training set: ws = WS_SLOPE * rate + WS_BIAS
WS_SLOPE, WS_BIAS = 1.1312, 0.0387
ANOMALY_THRESHOLD = 0.35   # block WS score above this counts as anomalous


def file_metadata(path: str) -> dict:
    with Image.open(path) as img:
        w, h = img.size
        fmt, mode = img.format, img.mode
    size = os.path.getsize(path)
    capacity = max(0, (w * h * 3 - 32) // 8) if fmt == "PNG" else 0
    return {"name": os.path.basename(path), "width": w, "height": h, "format": fmt,
            "mode": mode, "size_bytes": size, "lsb_capacity_bytes": capacity}


def ws_heatmap(arr: np.ndarray) -> np.ndarray:
    """Blockwise weighted-stego score (about the local LSB embedding rate)."""
    num = np.zeros((arr.shape[0] - 2, arr.shape[1] - 2))
    den = np.zeros_like(num)
    for c in range(3):
        ch = arr[..., c]
        x = ch.astype(np.float64)
        centre = x[1:-1, 1:-1]
        nb = np.stack([x[:-2, 1:-1], x[2:, 1:-1], x[1:-1, :-2], x[1:-1, 2:]])
        w = 1.0 / (5.0 + nb.var(axis=0))
        sign = 2.0 * (ch[1:-1, 1:-1] & 1) - 1.0
        num += w * sign * (centre - nb.mean(axis=0))
        den += w
    h, w_ = (num.shape[0] // BLOCK) * BLOCK, (num.shape[1] // BLOCK) * BLOCK
    n = num[:h, :w_].reshape(h // BLOCK, BLOCK, w_ // BLOCK, BLOCK).sum(axis=(1, 3))
    d = den[:h, :w_].reshape(h // BLOCK, BLOCK, w_ // BLOCK, BLOCK).sum(axis=(1, 3))
    return 2.0 * n / np.maximum(d, 1e-12)


def analyze(path: str) -> dict:
    return analyze_array(load_image_rgb(path), file_metadata(path))


def analyze_array(arr: np.ndarray, meta: dict) -> dict:
    feats = extract_features(arr)
    preds = predict_features(feats)
    heat = ws_heatmap(arr)
    idx = FEATURE_NAMES.index("ws_mean")
    ws_rate = max(0.0, (float(feats[idx]) - WS_BIAS) / WS_SLOPE)
    capacity = max(0, (arr.shape[0] * arr.shape[1] * 3 - 32) // 8)
    best = max(p["stego_probability"] for p in preds.values())
    mean_p = float(np.mean([p["stego_probability"] for p in preds.values()]))
    return {
        "arr": arr,
        "meta": meta,
        "predictions": preds,
        "stego_probability": mean_p,
        "max_probability": best,
        "confidence": max(mean_p, 1 - mean_p),
        "heatmap": heat,
        "anomaly_density": float(np.mean(heat > ANOMALY_THRESHOLD)),
        "ws_rate": ws_rate,
        "estimated_payload_bytes": int(ws_rate * capacity),
    }


def bit_plane_image(arr: np.ndarray, channel: str, bit: int) -> Image.Image:
    """Black/white image of one bit plane. ``channel`` is R, G, B or Y."""
    if channel == "Y":
        plane = np.asarray(Image.fromarray(arr).convert("L"))
    else:
        plane = arr[..., "RGB".index(channel)]
    return Image.fromarray((((plane >> bit) & 1) * 255).astype(np.uint8), "L")


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return float("inf") if mse == 0 else 10 * np.log10(255.0 ** 2 / mse)


def load_evaluation(outputs_dir: str = os.path.join(ROOT, "outputs")) -> dict | None:
    path = os.path.join(outputs_dir, "evaluation.json")
    if not os.path.isfile(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def verdict(a: dict) -> tuple[str, str, str]:
    """Return a verified payload result or clearly qualified model estimate."""
    labels = {r["label"] for r in a["predictions"].values()}
    if a.get("key_payload"):
        size = a["key_payload"]
        return ("Hidden payload confirmed",
                f"Your key matches a {size:,}-byte StegoSense payload in this image.", "bad")
    if a.get("key_checked"):
        return (
            "No matching StegoSense payload",
            "The supplied password did not verify a StegoSense payload. A different password "
            "or another hiding method may still reveal hidden data.",
            "warn",
        )
    if labels == {"Stego"}:
        return (
            "AI estimate: stego-like",
            "Both models found patterns similar to their stego training examples. This does "
            "not confirm that a message is present; enter the correct password to verify a "
            "StegoSense payload.",
            "warn",
        )
    if labels == {"Clean"}:
        return (
            "AI estimate: likely clean",
            "The models did not detect familiar stego patterns. This cannot rule out hidden "
            "text, especially if it was embedded with a different method. Enter the correct "
            "password to verify a StegoSense payload.",
            "warn",
        )
    return (
        "AI estimate: inconclusive",
        "The models disagree. Their predictions are estimates, not proof that hidden data is "
        "present or absent.",
        "warn",
    )


def heat_overlay(a: dict) -> Image.Image:
    """Orange RGBA overlay (1/4 resolution) from the blockwise weighted-stego map."""
    arr, grid = a["arr"], a["heatmap"]
    inten = np.clip((grid - 0.10) / 0.40, 0, 1)
    rgba = np.zeros(grid.shape + (4,), np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = 255, 90, 0
    rgba[..., 3] = (inten * 190).astype(np.uint8)
    gh, gw = grid.shape
    small = Image.fromarray(rgba, "RGBA").resize((gw * 4, gh * 4), Image.BILINEAR)
    canvas = Image.new("RGBA", (arr.shape[1] // 4 + 1, arr.shape[0] // 4 + 1), (0, 0, 0, 0))
    canvas.paste(small, (0, 0))
    return canvas
