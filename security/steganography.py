"""LSB steganography for PNG images.

Bits are written into the least significant bit of the R, G and B values.
The positions are a pseudo-random permutation of all RGB samples, seeded from
the password, so the payload is spread over the whole image rather than
packed into the top rows. The first 32 embedded bits hold the payload length.
Without the right password the positions (and therefore the data) cannot be
located.
"""
from __future__ import annotations

import hashlib
import os
import struct

import numpy as np
from PIL import Image, UnidentifiedImageError

from .encryption import (DES_VERSION, MAGIC, VERSION, PayloadFormatError, StegoSenseError,
                         decrypt_payload, encrypt_message)

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_PIXELS = 30_000_000
LENGTH_BITS = 32
_SUPPORTED_MODES = {"RGB", "RGBA", "L", "LA", "P", "1"}


def load_png(path: str, max_bytes: int = MAX_FILE_BYTES, max_pixels: int = MAX_PIXELS) -> np.ndarray:
    """Load a PNG file as an (H, W, 3) uint8 array, with validation."""
    if not os.path.isfile(path):
        raise StegoSenseError("The selected file does not exist.")
    if os.path.getsize(path) > max_bytes:
        raise StegoSenseError(f"The image file is too large (limit {max_bytes // (1024 * 1024)} MB).")
    return _decode_png(path, max_pixels)


def load_png_bytes(data: bytes, max_bytes: int = MAX_FILE_BYTES, max_pixels: int = MAX_PIXELS) -> np.ndarray:
    """Same as ``load_png`` for an in-memory file."""
    import io
    if len(data) > max_bytes:
        raise StegoSenseError(f"The image file is too large (limit {max_bytes // (1024 * 1024)} MB).")
    return _decode_png(io.BytesIO(data), max_pixels)


def _decode_png(source, max_pixels: int) -> np.ndarray:
    try:
        with Image.open(source) as img:
            if img.format != "PNG":
                raise StegoSenseError(
                    "Only PNG images are supported (JPEG would destroy the hidden data)."
                )
            if img.width * img.height > max_pixels:
                raise StegoSenseError(
                    f"The image has too many pixels (limit {max_pixels / 1e6:g} megapixels).")
            if img.mode not in _SUPPORTED_MODES:
                raise StegoSenseError(f"Unsupported PNG colour mode: {img.mode}.")
            return np.array(img.convert("RGB"), dtype=np.uint8)
    except StegoSenseError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise StegoSenseError("The file is not a valid or readable PNG image.") from None


def capacity_bytes(arr: np.ndarray) -> int:
    """Maximum payload size in bytes that ``arr`` can carry."""
    return max(0, (arr.size - LENGTH_BITS) // 8)


def _positions(password: str, total: int) -> np.ndarray:
    seed = np.frombuffer(
        hashlib.sha256(b"stegosense-positions|" + password.encode("utf-8")).digest(),
        dtype=np.uint32,
    )
    rng = np.random.default_rng(seed)
    return rng.permutation(np.arange(total, dtype=np.int64))


def embed_bytes(arr: np.ndarray, data: bytes, password: str) -> np.ndarray:
    """Return a copy of ``arr`` with ``data`` embedded."""
    if arr.dtype != np.uint8 or arr.ndim != 3 or arr.shape[2] != 3:
        raise StegoSenseError("Internal error: expected an RGB uint8 array.")
    if len(data) > capacity_bytes(arr):
        raise StegoSenseError(
            f"The image is too small: the payload needs {len(data)} bytes "
            f"but the image can hold {capacity_bytes(arr)} bytes."
        )
    flat = arr.reshape(-1).copy()
    bits = np.unpackbits(np.frombuffer(struct.pack(">I", len(data)) + data, dtype=np.uint8))
    idx = _positions(password, flat.size)[: bits.size]
    flat[idx] = (flat[idx] & 0xFE) | bits
    return flat.reshape(arr.shape)


def extract_bytes(arr: np.ndarray, password: str) -> bytes:
    """Read the embedded bytes back out of ``arr``."""
    flat = arr.reshape(-1)
    perm = _positions(password, flat.size)
    fail = PayloadFormatError(
        "No hidden message was found with this key. Check that the key is exactly "
        "the one used to hide it, and that you opened the saved stego image, not the "
        "original cover image."
    )
    if flat.size < LENGTH_BITS:
        raise fail
    length = struct.unpack(">I", np.packbits(flat[perm[:LENGTH_BITS]] & 1).tobytes())[0]
    if length == 0 or length > capacity_bytes(arr):
        raise fail
    bits = flat[perm[LENGTH_BITS: LENGTH_BITS + length * 8]] & 1
    return np.packbits(bits).tobytes()


def find_payload(arr: np.ndarray, password: str) -> int | None:
    """Return the payload size in bytes if ``arr`` carries a StegoSense payload
    for this password, else None. Checks the header only; nothing is decrypted."""
    flat = arr.reshape(-1)
    perm = _positions(password, flat.size)
    if flat.size < LENGTH_BITS + 40:
        return None
    length = struct.unpack(">I", np.packbits(flat[perm[:LENGTH_BITS]] & 1).tobytes())[0]
    if length <= 5 or length > capacity_bytes(arr):
        return None
    head = np.packbits(flat[perm[LENGTH_BITS: LENGTH_BITS + 40]] & 1).tobytes()
    supported_headers = {MAGIC + bytes([VERSION]), MAGIC + bytes([DES_VERSION])}
    return length if head in supported_headers else None


def hide_message(cover_path: str, message: str, password: str, out_path: str) -> int:
    """Encrypt ``message`` and write a stego PNG to ``out_path``.

    Returns the payload size in bytes. The cover image is never overwritten.
    """
    if os.path.abspath(out_path) == os.path.abspath(cover_path):
        raise StegoSenseError("Choose a different file name; the original image is never overwritten.")
    arr = load_png(cover_path)
    payload = encrypt_message(message, password)
    stego = embed_bytes(arr, payload, password)
    try:
        Image.fromarray(stego, "RGB").save(out_path, format="PNG")
    except OSError as exc:
        raise StegoSenseError(f"Could not save the image: {exc}") from None
    return len(payload)


def extract_message(stego_path: str, password: str) -> str:
    """Extract and decrypt the message hidden in ``stego_path``."""
    if not password:
        raise StegoSenseError("A password is required.")
    arr = load_png(stego_path)
    return decrypt_payload(extract_bytes(arr, password), password)
