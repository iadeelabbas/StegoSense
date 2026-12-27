"""AES-256-GCM and DES-CBC encryption with PBKDF2-HMAC-SHA256 key derivation.

Payload layout (all integers big-endian):

    magic      4 bytes   b"SGS1"
    version    1 byte    0x01 for AES, 0x02 for DES
    iterations 4 bytes   PBKDF2 iteration count used for this payload
    salt      16 bytes   random, fresh for every encryption
    nonce     12 bytes   random, fresh for every encryption
    tag       16 bytes   GCM authentication tag
    ciphertext N bytes

AES payloads authenticate their header as associated data. DES payloads use
encrypt-then-MAC with HMAC-SHA256. The password is never stored.
"""
from __future__ import annotations

import struct
import hmac

from Crypto.Cipher import AES, DES
from Crypto.Hash import SHA256
from Crypto.Protocol.KDF import PBKDF2
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad

MAGIC = b"SGS1"
VERSION = 1
DES_VERSION = 2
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
_DES_HEADER = struct.Struct(">4sBI16s8s32s")
DES_HEADER_LEN = _DES_HEADER.size  # 65 bytes
DES_KEY_LEN = 8
MAC_KEY_LEN = 32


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
                    iterations: int = PBKDF2_ITERATIONS,
                    algorithm: str = "AES") -> bytes:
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
    if algorithm == "DES":
        derived = PBKDF2(
            password.encode("utf-8"), salt, dkLen=DES_KEY_LEN + MAC_KEY_LEN,
            count=iterations, hmac_hash_module=SHA256,
        )
        key, mac_key = derived[:DES_KEY_LEN], derived[DES_KEY_LEN:]
        iv = get_random_bytes(DES.block_size)
        aad = MAGIC + bytes([DES_VERSION]) + struct.pack(">I", iterations)
        ciphertext = DES.new(key, DES.MODE_CBC, iv=iv).encrypt(pad(plaintext, DES.block_size))
        authenticated = aad + salt + iv + ciphertext
        tag = hmac.digest(mac_key, authenticated, "sha256")
        return _DES_HEADER.pack(MAGIC, DES_VERSION, iterations, salt, iv, tag) + ciphertext
    if algorithm != "AES":
        raise StegoSenseError("Choose AES or DES.")

    nonce = get_random_bytes(NONCE_LEN)
    key = _derive_key(password, salt, iterations)
    aad = MAGIC + bytes([VERSION]) + struct.pack(">I", iterations)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(aad)
    ciphertext, tag = cipher.encrypt_and_digest(plaintext)
    return _HEADER.pack(MAGIC, VERSION, iterations, salt, nonce, tag) + ciphertext


def decrypt_payload(payload: bytes, password: str) -> str:
    """Verify and decrypt ``payload``. Raises on any failure."""
    if len(payload) <= 5:
        raise PayloadFormatError("The hidden data is too short to be valid.")
    magic, version = struct.unpack_from(">4sB", payload)
    if magic != MAGIC:
        raise PayloadFormatError("No StegoSense payload found in this image.")
    if not password:
        raise StegoSenseError("A password is required.")

    if version == VERSION:
        if len(payload) <= HEADER_LEN:
            raise PayloadFormatError("The hidden data is too short to be valid.")
        _, _, iterations, salt, nonce, tag = _HEADER.unpack_from(payload)
        if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            raise PayloadFormatError("The payload header is corrupted.")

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

    if version == DES_VERSION:
        if len(payload) <= DES_HEADER_LEN:
            raise PayloadFormatError("The hidden data is too short to be valid.")
        _, _, iterations, salt, iv, tag = _DES_HEADER.unpack_from(payload)
        if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            raise PayloadFormatError("The payload header is corrupted.")
        ciphertext = payload[DES_HEADER_LEN:]
        if len(ciphertext) % DES.block_size:
            raise PayloadFormatError("The payload header is corrupted.")
        derived = PBKDF2(
            password.encode("utf-8"), salt, dkLen=DES_KEY_LEN + MAC_KEY_LEN,
            count=iterations, hmac_hash_module=SHA256,
        )
        key, mac_key = derived[:DES_KEY_LEN], derived[DES_KEY_LEN:]
        authenticated = payload[:_DES_HEADER.size - 32] + ciphertext
        expected_tag = hmac.digest(mac_key, authenticated, "sha256")
        if not hmac.compare_digest(tag, expected_tag):
            raise DecryptionError(
                "A hidden message was found but could not be verified. Check the password "
                "or use an unchanged image."
            )
        try:
            plaintext = unpad(
                DES.new(key, DES.MODE_CBC, iv=iv).decrypt(ciphertext), DES.block_size
            )
            return plaintext.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise DecryptionError("The hidden message could not be decrypted.") from None

    raise PayloadFormatError("No supported StegoSense payload found in this image.")
