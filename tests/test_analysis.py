import os

import numpy as np
import pytest
from PIL import Image

from ai_detection import analysis
from ai_detection.detection import MODELS_DIR
from security.steganography import embed_bytes

models_present = os.path.exists(os.path.join(MODELS_DIR, "random_forest.pkl"))


def _photo(n=128, seed=3):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n]
    base = 120 + 50 * np.sin(x / 9.0) * np.cos(y / 12.0)
    img = np.stack([base + 8 * c for c in range(3)], -1) + rng.normal(0, 1.0, (n, n, 3))
    return np.clip(img, 0, 255).astype(np.uint8)


def test_bit_plane_image_shape_and_values():
    arr = _photo()
    for ch in "RGBY":
        im = analysis.bit_plane_image(arr, ch, 0)
        assert im.size == (128, 128) and set(np.unique(np.asarray(im))) <= {0, 255}


def test_psnr():
    a = _photo()
    assert analysis.psnr(a, a) == float("inf")
    b = a.copy()
    b[0, 0, 0] ^= 1
    assert analysis.psnr(a, b) > 80


def test_heatmap_rises_with_embedding():
    cover = _photo(256)
    stego = embed_bytes(cover, np.random.default_rng(0).bytes(int(cover.size / 8 * 0.5)), "k")
    assert analysis.ws_heatmap(stego).mean() > analysis.ws_heatmap(cover).mean() + 0.2


def test_metadata(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray(_photo()).save(p)
    m = analysis.file_metadata(str(p))
    assert (m["width"], m["height"], m["format"]) == (128, 128, "PNG")
    assert m["lsb_capacity_bytes"] == (128 * 128 * 3 - 32) // 8


def test_verdict_does_not_claim_ai_can_prove_payload_absence():
    result = analysis.verdict({
        "predictions": {
            "Decision Tree": {"label": "Clean"},
            "Random Forest": {"label": "Clean"},
        },
    })
    assert result[0] == "AI estimate: likely clean"
    assert result[2] == "warn"
    assert "cannot rule out hidden text" in result[1]


def test_verdict_distinguishes_password_check_from_ai_estimate():
    result = analysis.verdict({
        "predictions": {"Decision Tree": {"label": "Clean"}},
        "key_checked": True,
        "key_payload": None,
    })
    assert result[0] == "No matching StegoSense payload"
    assert result[2] == "warn"


def test_verdict_confirms_matching_stegosense_payload():
    result = analysis.verdict({
        "predictions": {"Decision Tree": {"label": "Clean"}},
        "key_checked": True,
        "key_payload": 54,
    })
    assert result[0] == "Hidden payload confirmed"
    assert result[2] == "bad"


def test_verdict_qualifies_stego_like_model_results():
    result = analysis.verdict({
        "predictions": {
            "Decision Tree": {"label": "Stego"},
            "Random Forest": {"label": "Stego"},
        },
    })
    assert result[0] == "AI estimate: stego-like"
    assert result[2] == "warn"
    assert "does not confirm" in result[1]


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_analyze_payload_estimate(tmp_path):
    cover = _photo(384)
    n = int((cover.size - 32) // 8 * 0.3)
    stego = embed_bytes(cover, np.random.default_rng(1).bytes(n), "k")
    p = tmp_path / "s.png"
    Image.fromarray(stego).save(p)
    a = analysis.analyze(str(p))
    assert 0.5 * n < a["estimated_payload_bytes"] < 1.6 * n
    assert {"heatmap", "anomaly_density", "predictions"} <= set(a)
