import json
import os

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from ai_detection import detection
from ai_detection import train_model
from ai_detection.detection import MODELS_DIR, ModelNotFoundError, predict_features, predict_image
from ai_detection.feature_extraction import FEATURE_NAMES, extract_features
from ai_detection.preprocessing import ImageError, load_image_rgb
from ai_detection.train_model import build_feature_table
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


def test_prediction_uses_saved_model_thresholds(tmp_path, monkeypatch):
    class FixedModel:
        classes_ = np.array([0, 1])

        def predict_proba(self, _features):
            return np.array([[0.4, 0.6]])

    models = {"Decision Tree": FixedModel(), "Random Forest": FixedModel()}
    monkeypatch.setattr(detection, "load_models", lambda _models_dir: models)
    (tmp_path / "thresholds.json").write_text(
        json.dumps({"Random Forest": 0.65}), encoding="utf-8"
    )

    predictions = predict_features(np.array([0.0]), models_dir=str(tmp_path))

    assert predictions["Decision Tree"]["label"] == "Stego"
    assert predictions["Random Forest"]["label"] == "Clean"
    assert predictions["Random Forest"]["stego_probability"] == pytest.approx(0.6)


def test_feature_cache_reuses_absolute_paths_and_computes_only_new_images(tmp_path, monkeypatch):
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first_relative = os.path.relpath(first, os.getcwd())
    second_relative = os.path.relpath(second, os.getcwd())
    cache = tmp_path / "features.npz"
    np.savez_compressed(
        cache,
        X=np.full((1, len(FEATURE_NAMES)), 0.25),
        paths=np.asarray([str(first.resolve())]),
    )
    computed_paths = []

    def fake_features(path):
        computed_paths.append(path)
        return np.full(len(FEATURE_NAMES), 0.75)

    class InlineExecutor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def map(self, function, paths, chunksize):
            return map(function, paths)

    monkeypatch.setattr(train_model, "_features_for", fake_features)
    monkeypatch.setattr(train_model, "ProcessPoolExecutor", InlineExecutor)
    frame = pd.DataFrame({"path": [first_relative, second_relative], "label": [0, 0]})

    result = build_feature_table(frame, str(cache))

    assert len(computed_paths) == 1 and computed_paths[0] == second_relative
    assert result["features"].iloc[0][0] == pytest.approx(0.25)
    assert result["features"].iloc[1][0] == pytest.approx(0.75)


@pytest.mark.skipif(not models_present, reason="models not trained yet")
def test_prediction_output_format(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray(_smooth()).save(p)
    res = predict_image(str(p))
    assert set(res) == {"Decision Tree", "Random Forest"}
    for r in res.values():
        assert r["label"] in {"Clean", "Stego"}
        assert abs(r["stego_probability"] + r["clean_probability"] - 1) < 1e-9
