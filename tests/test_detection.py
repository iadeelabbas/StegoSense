import os

import numpy as np
import pytest
from PIL import Image

from ai_detection.detection import MODELS_DIR, ModelNotFoundError, predict_image
from ai_detection.feature_extraction import FEATURE_NAMES, extract_features
from ai_detection.preprocessing import ImageError, load_image_rgb
from security.steganography import embed_bytes

models_present = os.path.exists(os.path.join(MODELS_DIR, "random_forest.npz"))


def _smooth(seed=0, n=96):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n]
    base = 128 + 60 * np.sin(x / 11 + seed) * np.cos(y / 13)
    img = np.stack([base + c * 10 for c in range(3)], -1) + rng.normal(0, 0.2, (n, n, 3))
    return np.clip(img, 0, 255).astype(np.uint8)


def test_feature_vector_shape_and_finite():
    f = extract_features(_smooth())
    assert f.shape == (len(FEATURE_NAMES),) and np.isfinite(f).all()


def test_features_independent_of_size():
    assert extract_features(_smooth(n=96)).shape == extract_features(_smooth(n=128)).shape


def test_embedding_moves_lsb_features():
    cover = _smooth()
    payload = np.random.default_rng(1).bytes(int(cover.size / 8 * 0.5))
    stego = embed_bytes(cover, payload, "k")
    i = FEATURE_NAMES.index("lsb_h_agree_R")
    assert extract_features(stego)[i] < extract_features(cover)[i]


def test_preprocessing_errors(tmp_path):
    with pytest.raises(ImageError):
        load_image_rgb(str(tmp_path / "missing.png"))
    t = tmp_path / "a.txt"
    t.write_text("x")
    with pytest.raises(ImageError, match="Unsupported"):
        load_image_rgb(str(t))
    b = tmp_path / "b.png"
    b.write_bytes(b"junk")
    with pytest.raises(ImageError):
        load_image_rgb(str(b))
    s = tmp_path / "s.png"
    Image.fromarray(np.zeros((8, 8, 3), np.uint8)).save(s)
    with pytest.raises(ImageError, match="too small"):
        load_image_rgb(str(s))


def test_missing_models(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray(_smooth()).save(p)
    with pytest.raises(ModelNotFoundError):
        predict_image(str(p), models_dir=str(tmp_path / "nomodels"))


@pytest.mark.skipif(not models_present, reason="models not trained yet")
def test_prediction_output_format(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray(_smooth()).save(p)
    res = predict_image(str(p))
    assert set(res) == {"Decision Tree", "Random Forest"}
    for r in res.values():
        assert r["label"] in {"Clean", "Stego"}
        assert abs(r["stego_probability"] + r["clean_probability"] - 1) < 1e-9
