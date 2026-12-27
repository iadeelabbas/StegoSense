"""Load the trained models and classify an image as Clean or Stego."""
from __future__ import annotations

import json
import os

from .feature_extraction import extract_features
from .forest import TreeSet
from .preprocessing import load_image_rgb

MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
MODEL_FILES = {
    "Decision Tree": "decision_tree.npz",
    "Random Forest": "random_forest.npz",
}
LABELS = {0: "Clean", 1: "Stego"}


class ModelNotFoundError(Exception):
    """Trained model files are missing."""


_cache: dict[str, object] = {}


def load_models(models_dir: str = MODELS_DIR) -> dict[str, object]:
    models = {}
    for name, fname in MODEL_FILES.items():
        path = os.path.join(models_dir, fname)
        key = os.path.abspath(path)
        if key not in _cache:
            if os.path.isfile(path):
                _cache[key] = TreeSet.load(path)
            else:
                raise ModelNotFoundError(
                    f"Model file not found: {fname}. Run "
                    "'python -m ai_detection.train_model' first."
                )
        models[name] = _cache[key]
    return models


def predict_image(path: str, models_dir: str = MODELS_DIR) -> dict[str, dict]:
    """Return {model name: {"label", "stego_probability", "clean_probability"}}."""
    return predict_features(extract_features(load_image_rgb(path)), models_dir)


def predict_features(features, models_dir: str = MODELS_DIR) -> dict[str, dict]:
    models = load_models(models_dir)
    thresholds_path = os.path.join(models_dir, "thresholds.json")
    thresholds = {}
    if os.path.isfile(thresholds_path):
        with open(thresholds_path) as fh:
            thresholds = json.load(fh)
    feats = features.reshape(1, -1)
    results = {}
    for name, model in models.items():
        proba = model.predict_proba(feats)[0]
        classes = list(model.classes_)
        p_stego = float(proba[classes.index(1)])
        threshold = thresholds.get(name, 0.5)
        if not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
            raise ValueError(f"Invalid classification threshold for {name}.")
        results[name] = {
            "label": "Stego" if p_stego >= threshold else "Clean",
            "stego_probability": p_stego,
            "clean_probability": 1.0 - p_stego,
        }
    return results
