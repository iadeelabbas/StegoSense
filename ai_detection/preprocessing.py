"""Image loading and validation for the AI detection module."""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, UnidentifiedImageError

SUPPORTED_EXTENSIONS = {".png", ".bmp", ".tif", ".tiff", ".jpg", ".jpeg"}
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_PIXELS = 30_000_000
MIN_SIDE = 32


class ImageError(Exception):
    """The image cannot be analysed."""


def load_image_rgb_bytes(data: bytes, max_bytes: int = MAX_FILE_BYTES,
                         max_pixels: int = MAX_PIXELS) -> tuple[np.ndarray, str]:
    """Decode an in-memory image. Returns (RGB array, format name)."""
    import io
    if len(data) > max_bytes:
        raise ImageError(f"The image file is too large (limit {max_bytes / 1024 / 1024:g} MB).")
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            if fmt not in {"PNG", "BMP", "TIFF", "JPEG"}:
                raise ImageError("Unsupported file type. Use PNG, BMP, TIFF or JPEG.")
            if img.width * img.height > max_pixels:
                raise ImageError(f"The image has too many pixels (limit {max_pixels / 1e6:g} megapixels).")
            if min(img.size) < MIN_SIDE:
                raise ImageError(f"The image is too small (minimum {MIN_SIDE}x{MIN_SIDE}).")
            return np.array(img.convert("RGB"), dtype=np.uint8), fmt
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ImageError("The file is not a valid or readable image.") from None


def load_image_rgb(path: str) -> np.ndarray:
    """Load an image as an (H, W, 3) uint8 array.

    The image is deliberately NOT resized: resizing would destroy the
    pixel-level LSB statistics the detector relies on.
    """
    if not os.path.isfile(path):
        raise ImageError("The selected file does not exist.")
    if os.path.splitext(path)[1].lower() not in SUPPORTED_EXTENSIONS:
        raise ImageError("Unsupported file type. Use PNG, BMP, TIFF or JPEG.")
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ImageError("The image file is too large (limit 50 MB).")
    try:
        with Image.open(path) as img:
            if img.width * img.height > MAX_PIXELS:
                raise ImageError("The image has too many pixels (limit 30 megapixels).")
            if min(img.size) < MIN_SIDE:
                raise ImageError(f"The image is too small (minimum {MIN_SIDE}x{MIN_SIDE}).")
            return np.array(img.convert("RGB"), dtype=np.uint8)
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ImageError("The file is not a valid or readable image.") from None
