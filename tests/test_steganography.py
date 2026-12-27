import numpy as np
import pytest
from PIL import Image

from security import steganography as st
from security.encryption import (DecryptionError, PayloadFormatError, StegoSenseError,
                                 encrypt_message)


@pytest.fixture
def cover(tmp_path):
    rng = np.random.default_rng(0)
    arr = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
    p = tmp_path / "cover.png"
    Image.fromarray(arr, "RGB").save(p)
    return str(p)


def test_full_roundtrip(cover, tmp_path):
    out = str(tmp_path / "stego.png")
    st.hide_message(cover, "top secret ✓", "pw", out)
    assert st.extract_message(out, "pw") == "top secret ✓"


def test_only_lsbs_change(cover, tmp_path):
    out = str(tmp_path / "stego.png")
    st.hide_message(cover, "hello", "pw", out)
    diff = np.abs(st.load_png(cover).astype(int) - st.load_png(out).astype(int))
    assert diff.max() <= 1


def test_original_not_overwritten(cover):
    with pytest.raises(StegoSenseError):
        st.hide_message(cover, "x", "pw", cover)


def test_wrong_password(cover, tmp_path):
    out = str(tmp_path / "stego.png")
    st.hide_message(cover, "hello", "right", out)
    with pytest.raises((PayloadFormatError, DecryptionError)):
        st.extract_message(out, "wrong")


def test_clean_image_has_no_message(cover):
    with pytest.raises((PayloadFormatError, DecryptionError)):
        st.extract_message(cover, "pw")


def test_modified_image_detected(cover, tmp_path):
    out = str(tmp_path / "stego.png")
    st.hide_message(cover, "hello world", "pw", out)
    arr = st.load_png(out)
    pos = st._positions("pw", arr.size)[32 + 8 * 58]  # inside the ciphertext
    flat = arr.reshape(-1)
    flat[pos] ^= 1
    Image.fromarray(flat.reshape(arr.shape), "RGB").save(out)
    with pytest.raises((PayloadFormatError, DecryptionError)):
        st.extract_message(out, "pw")


def test_insufficient_capacity(tmp_path):
    p = tmp_path / "tiny.png"
    Image.fromarray(np.zeros((8, 8, 3), np.uint8), "RGB").save(p)
    with pytest.raises(StegoSenseError, match="too small"):
        st.hide_message(str(p), "hello", "pw", str(tmp_path / "o.png"))


def test_unsupported_and_corrupt(tmp_path):
    jpg = tmp_path / "a.jpg"
    Image.fromarray(np.zeros((64, 64, 3), np.uint8), "RGB").save(jpg)
    with pytest.raises(StegoSenseError, match="PNG"):
        st.load_png(str(jpg))
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(StegoSenseError):
        st.load_png(str(bad))
    with pytest.raises(StegoSenseError):
        st.load_png(str(tmp_path / "missing.png"))


@pytest.mark.parametrize("mode", ["L", "RGBA", "P"])
def test_other_png_modes(tmp_path, mode):
    p = tmp_path / "m.png"
    Image.fromarray(np.random.default_rng(1).integers(0, 256, (64, 64, 3), dtype=np.uint8), "RGB").convert(mode).save(p)
    out = str(tmp_path / "o.png")
    st.hide_message(str(p), "msg", "pw", out)
    assert st.extract_message(out, "pw") == "msg"


def test_find_payload(cover, tmp_path):
    out = str(tmp_path / "stego.png")
    st.hide_message(cover, "hello", "pw", out)
    arr = st.load_png(out)
    assert st.find_payload(arr, "pw") > 53
    assert st.find_payload(arr, "wrong") is None
    assert st.find_payload(st.load_png(cover), "pw") is None


@pytest.mark.parametrize("algorithm", ["AES", "DES"])
def test_find_single_character_payload(cover, algorithm):
    arr = st.load_png(cover)
    payload = encrypt_message("x", "pw", iterations=100_000, algorithm=algorithm)
    stego = st.embed_bytes(arr, payload, "pw")
    assert st.find_payload(stego, "pw") == len(payload)
