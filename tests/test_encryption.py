import pytest

from security.encryption import (DecryptionError, PayloadFormatError, StegoSenseError,
                                 decrypt_payload, encrypt_message)

FAST = 100_000  # PBKDF2 iterations, kept low so tests run quickly


def test_roundtrip_unicode():
    p = encrypt_message("héllo wörld ✓", "pw", FAST)
    assert decrypt_payload(p, "pw") == "héllo wörld ✓"


def test_fresh_salt_and_nonce():
    assert encrypt_message("a", "pw", FAST) != encrypt_message("a", "pw", FAST)


def test_wrong_password():
    with pytest.raises(DecryptionError):
        decrypt_payload(encrypt_message("secret", "right", FAST), "wrong")


@pytest.mark.parametrize("pos", [0, 4, 10, 30, 60, -1])
def test_tampering_detected(pos):
    p = bytearray(encrypt_message("secret message", "pw", FAST))
    p[pos] ^= 0x01
    with pytest.raises(StegoSenseError):
        decrypt_payload(bytes(p), "pw")


def test_truncated_and_garbage():
    with pytest.raises(PayloadFormatError):
        decrypt_payload(b"short", "pw")
    with pytest.raises(PayloadFormatError):
        decrypt_payload(b"X" * 100, "pw")


def test_empty_inputs():
    with pytest.raises(StegoSenseError):
        encrypt_message("", "pw", FAST)
    with pytest.raises(StegoSenseError):
        encrypt_message("x", "", FAST)


def test_password_not_in_payload():
    assert b"my-password" not in encrypt_message("x", "my-password", FAST)
