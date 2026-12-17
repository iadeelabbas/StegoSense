"""Web API logic. Pure functions: JSON-style dict in, dict out. Nothing is stored or logged."""
from __future__ import annotations

import base64
import binascii
import io
import os

import numpy as np
from PIL import Image

from ai_detection.analysis import analyze_array, heat_overlay, load_evaluation, psnr, verdict
from ai_detection.detection import ModelNotFoundError, load_models
from ai_detection.preprocessing import ImageError, load_image_rgb_bytes
from security.encryption import (HEADER_LEN, MAX_MESSAGE_BYTES, StegoSenseError, decrypt_payload,
                                 encrypt_message)
from security.steganography import (capacity_bytes, embed_bytes, extract_bytes, find_payload,
                                    load_png_bytes)

MAX_UPLOAD_BYTES = 2 * 1024 * 1024        # keeps requests under Vercel's 4.5 MB body limit
MAX_RESULT_BYTES = 3 * 1024 * 1024        # and responses too
MAX_PIXELS = 3_000_000
MAX_KEY_CHARS = 256


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _text(req: dict, field: str, limit: int, required=True) -> str:
    value = req.get(field, "")
    if not isinstance(value, str):
        raise ApiError(400, f"'{field}' must be text.")
    if required and not value:
        raise ApiError(400, {"key": "Enter a key.", "message": "Enter a message."}.get(field, f"'{field}' is required."))
    if len(value) > limit:
        raise ApiError(400, f"'{field}' is too long.")
    return value


def _image_bytes(req: dict) -> bytes:
    data = req.get("image")
    if not isinstance(data, str) or not data:
        raise ApiError(400, "Choose an image first.")
    try:
        raw = base64.b64decode(data.split(",")[-1], validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "The image data is not valid.") from None
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "The image is larger than 2 MB. Use a smaller image.")
    return raw


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hide(req: dict) -> dict:
    message = _text(req, "message", MAX_MESSAGE_BYTES)
    key = _text(req, "key", MAX_KEY_CHARS)
    raw = _image_bytes(req)
    cover = load_png_bytes(raw, MAX_UPLOAD_BYTES, MAX_PIXELS)
    payload = encrypt_message(message, key)
    stego = embed_bytes(cover, payload, key)
    out = io.BytesIO()
    Image.fromarray(stego, "RGB").save(out, format="PNG", optimize=False)
    if out.tell() > MAX_RESULT_BYTES:
        raise ApiError(413, "The result is too large for the web version. Use a smaller image.")
    p = psnr(cover, stego)
    return {"image": _b64(out.getvalue()), "payload_bytes": len(payload),
            "capacity_bytes": capacity_bytes(cover), "psnr": None if p == float("inf") else round(p, 1)}


def extract(req: dict) -> dict:
    key = _text(req, "key", MAX_KEY_CHARS)
    cover = load_png_bytes(_image_bytes(req), MAX_UPLOAD_BYTES, MAX_PIXELS)
    return {"message": decrypt_payload(extract_bytes(cover, key), key)}


def detect(req: dict) -> dict:
    key = _text(req, "key", MAX_KEY_CHARS, required=False)
    raw = _image_bytes(req)
    arr, fmt = load_image_rgb_bytes(raw, MAX_UPLOAD_BYTES, MAX_PIXELS)
    h, w = arr.shape[:2]
    meta = {"name": "upload", "width": w, "height": h, "format": fmt, "mode": "RGB",
            "size_bytes": len(raw), "lsb_capacity_bytes": capacity_bytes(arr) if fmt == "PNG" else 0}
    a = analyze_array(arr, meta)
    a["key_checked"], a["key_payload"] = False, None
    if key and fmt == "PNG":
        a["key_checked"] = True
        a["key_payload"] = find_payload(arr, key)
    title, sentence, level = verdict(a)
    p = a["stego_probability"]
    flagged = p >= 0.5 or bool(a["key_payload"])
    heat = None
    if flagged:
        buf = io.BytesIO()
        heat_overlay(a).save(buf, format="PNG", optimize=True)
        heat = _b64(buf.getvalue())
    return {
        "title": title, "sentence": sentence, "level": level,
        "stego_probability": p, "confidence": a["confidence"],
        "predictions": a["predictions"],
        "estimated_payload_bytes": a["key_payload"] or (a["estimated_payload_bytes"] if flagged else 0),
        "anomaly_density": a["anomaly_density"],
        "key_checked": a["key_checked"], "key_payload": a["key_payload"],
        "heat": heat, "width": w, "height": h, "format": fmt,
    }


def results(_req: dict) -> dict:
    ev = load_evaluation()
    if ev is None:
        raise ApiError(404, "No evaluation results found.")
    return ev


def health(_req: dict) -> dict:
    try:
        load_models()
        models = True
    except ModelNotFoundError:
        models = False
    return {"ok": models, "models": models}


def call(func, req: dict) -> tuple[int, dict]:
    """Run an endpoint and translate errors into (status, JSON) without leaking internals."""
    try:
        return 200, func(req)
    except ApiError as e:
        return e.status, {"error": e.message}
    except (StegoSenseError, ImageError) as e:
        return 400, {"error": str(e)}
    except ModelNotFoundError as e:
        return 503, {"error": str(e)}
    except Exception:                      # never expose stack traces or inputs
        return 500, {"error": "Something went wrong on the server. Please try again."}
