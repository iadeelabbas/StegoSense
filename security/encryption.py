"""AES-256-GCM encryption with PBKDF2-HMAC-SHA256 key derivation.

Payload layout (all integers big-endian):

    magic      4 bytes   b"SGS1"
    version    1 byte    0x01
    iterations 4 bytes   PBKDF2 iteration count used for this payload
    salt      16 bytes   random, fresh for every encryption
    nonce     12 bytes   random, fresh for every encryption
    tag       16 bytes   GCM authentication tag
    ciphertext N bytes

The magic, version and iteration count are authenticated as associated data,
so tampering with them makes decryption fail. The password is never stored.
"""
from __future__ import annotations

import struct

from Crypto.Cipher import AES
from Crypto.Hash import SHA256
from Crypto.Protocol.KDF import PBKDF2
from Crypto.Random import get_random_bytes

MAGIC = b"SGS1"
VERSION = 1
SALT_LEN = 16
NONCE_LEN = 12
TAG_LEN = 16
KEY_LEN = 32  # 256-bit key
PBKDF2_ITERATIONS = 600_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 10_000_000
MAX_MESSAGE_BYTES = 1_000_000

_HEADER = struct.Struct(">4sBI16s12s16s")
HEADER_LEN = _HEADER.size  # 53 bytes


class StegoSenseError(Exception):
    """Base class for all user-facing errors."""


class PayloadFormatError(StegoSenseError):
    """The data is not a valid StegoSense payload."""


class DecryptionError(StegoSenseError):
    """Wrong password or modified data."""


def _derive_key(password: str, salt: bytes, iterations: int) -> bytes:
    return PBKDF2(
        password.encode("utf-8"), salt, dkLen=KEY_LEN, count=iterations,
        hmac_hash_module=SHA256,
    )


def encrypt_message(message: str, password: str,
                    iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """Encrypt ``message`` and return the complete payload bytes."""
    if not password:
        raise StegoSenseError("A password is required.")
    if not message:
        raise StegoSenseError("The message is empty.")
    plaintext = message.encode("utf-8")
    if len(plaintext) > MAX_MESSAGE_BYTES:
        raise StegoSenseError("The message is too large (limit 1,000,000 bytes).")
    if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
        raise StegoSenseError("Invalid PBKDF2 iteration count.")

    salt = get_random_bytes(SALT_LEN)
    nonce = get_random_bytes(NONCE_LEN)
    key = _derive_key(password, salt, iterations)
    aad = MAGIC + bytes([VERSION]) + struct.pack(">I", iterations)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(aad)
    ciphertext, tag = cipher.encrypt_and_digest(plaintext)
    return _HEADER.pack(MAGIC, VERSION, iterations, salt, nonce, tag) + ciphertext


def decrypt_payload(payload: bytes, password: str) -> str:
    """Verify and decrypt ``payload``. Raises on any failure."""
    if len(payload) <= HEADER_LEN:
        raise PayloadFormatError("The hidden data is too short to be valid.")
    magic, version, iterations, salt, nonce, tag = _HEADER.unpack_from(payload)
    if magic != MAGIC or version != VERSION:
        raise PayloadFormatError("No StegoSense payload found in this image.")
    if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
        raise PayloadFormatError("The payload header is corrupted.")
    if not password:
        raise StegoSenseError("A password is required.")

    key = _derive_key(password, salt, iterations)
    aad = magic + bytes([version]) + struct.pack(">I", iterations)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(aad)
    try:
        plaintext = cipher.decrypt_and_verify(payload[HEADER_LEN:], tag)
        return plaintext.decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise DecryptionError(
            "A hidden message was found but could not be verified. The image was probably "
            "modified after hiding (editing, resizing or re-compressing destroys it)."
        ) from None
