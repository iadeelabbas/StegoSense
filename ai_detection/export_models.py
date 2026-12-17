"""Convert trained scikit-learn pickles to dependency-free .npz files.

Usage:  python -m ai_detection.export_models   (also run by train_model)
"""
from __future__ import annotations

import os

import joblib
import numpy as np

from .forest import TreeSet

MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
PAIRS = {"decision_tree.pkl": "decision_tree.npz", "random_forest.pkl": "random_forest.npz"}


def export(models_dir: str = MODELS_DIR, verify_on: np.ndarray | None = None) -> None:
    for pkl, npz in PAIRS.items():
        model = joblib.load(os.path.join(models_dir, pkl))
        ts = TreeSet.from_sklearn(model)
        ts.save(os.path.join(models_dir, npz))
        if verify_on is not None:
            assert np.allclose(model.predict_proba(verify_on), ts.predict_proba(verify_on)), pkl
        print(f"exported {npz}: {ts.n_trees} tree(s), {len(ts.feature)} nodes")


if __name__ == "__main__":
    export()
