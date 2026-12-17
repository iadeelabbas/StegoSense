"""Train and compare Decision Tree and Random Forest steganalysis models.

Usage:  python -m ai_detection.train_model [--dataset dataset] [--out models]

Pairs (a clean image and its stego versions) share a group id and are kept in
the same split with GroupShuffleSplit, so the models cannot score well by
recognising the source photo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (ConfusionMatrixDisplay, accuracy_score,
                             confusion_matrix, f1_score, precision_score,
                             recall_score)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.tree import DecisionTreeClassifier

from .export_models import export
from .feature_extraction import FEATURE_NAMES, extract_features
from .preprocessing import load_image_rgb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = 42


def _features_for(path: str) -> np.ndarray:
    return extract_features(load_image_rgb(path))


def collect(dataset_dir: str) -> pd.DataFrame:
    rows = []
    for label, sub in ((0, "clean"), (1, "stego")):
        folder = os.path.join(dataset_dir, sub)
        for name in sorted(os.listdir(folder)):
            if not name.lower().endswith(".png"):
                continue
            stem = os.path.splitext(name)[0]
            m = re.search(r"_r(\d+)$", stem)
            rows.append({
                "path": os.path.join(folder, name), "label": label,
                "group": re.sub(r"_r\d+$", "", stem),
                "rate": int(m.group(1)) if m else 0,
            })
    if not rows:
        raise SystemExit("Dataset is empty. Run: python -m ai_detection.build_dataset")
    return pd.DataFrame(rows)


def build_feature_table(df: pd.DataFrame, cache: str) -> pd.DataFrame:
    """Attach a feature vector per image; cached in a portable .npz file."""
    paths = df["path"].to_numpy().astype(str)
    if os.path.exists(cache):
        try:
            z = np.load(cache, allow_pickle=False)
            if (z["X"].shape == (len(paths), len(FEATURE_NAMES))
                    and np.array_equal(z["paths"], paths)):
                out = df.copy()
                out["features"] = list(z["X"])
                return out
        except Exception:
            pass  # unreadable or stale cache: recompute
    with ProcessPoolExecutor() as ex:
        feats = list(ex.map(_features_for, df["path"], chunksize=8))
    np.savez_compressed(cache, X=np.vstack(feats), paths=paths)
    out = df.copy()
    out["features"] = feats
    return out


def _metrics(y, pred) -> dict:
    return {
        "accuracy": accuracy_score(y, pred),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0),
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    }


def train(dataset_dir: str, out_dir: str, outputs_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(outputs_dir, exist_ok=True)
    df = build_feature_table(collect(dataset_dir), os.path.join(outputs_dir, "features.npz"))
    X = np.vstack(df["features"].to_numpy())
    y = df["label"].to_numpy()
    groups = df["group"].to_numpy()

    gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=SEED)
    tr, te = next(gss.split(X, y, groups))
    assert not set(groups[tr]) & set(groups[te]), "group leakage between splits"
    print(f"train={len(tr)} test={len(te)} features={X.shape[1]}")

    models = {
        "Decision Tree": DecisionTreeClassifier(max_depth=10, min_samples_leaf=3, random_state=SEED),
        "Random Forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=2,
                                                n_jobs=-1, random_state=SEED),
    }
    files = {"Decision Tree": "decision_tree.pkl", "Random Forest": "random_forest.pkl"}
    results, per_rate = {}, {}
    test_df = df.iloc[te]
    for name, model in models.items():
        model.fit(X[tr], y[tr])
        pred = model.predict(X[te])
        results[name] = _metrics(y[te], pred)
        stego_mask = test_df["label"].to_numpy() == 1
        per_rate[name] = {}
        for r in sorted(set(test_df["rate"][stego_mask])):
            m = stego_mask & (test_df["rate"].to_numpy() == r)
            per_rate[name][f"{r}%"] = float(np.mean(pred[m] == 1))  # recall per rate
        joblib.dump(model, os.path.join(out_dir, files[name]))
        print(f"{name}: " + ", ".join(f"{k}={v:.3f}" for k, v in results[name].items() if k != "confusion_matrix"))
        print(f"  stego recall by embedding rate: {per_rate[name]}")

    export(out_dir, verify_on=X[te])            # dependency-free copies for the web API
    importances = pd.Series(models["Random Forest"].feature_importances_, index=FEATURE_NAMES)
    top = importances.sort_values(ascending=False).head(15)

    report = {"n_train": int(len(tr)), "n_test": int(len(te)), "n_features": int(X.shape[1]),
              "metrics": results, "stego_recall_by_rate": per_rate,
              "top_features": top.round(5).to_dict()}
    with open(os.path.join(outputs_dir, "evaluation.json"), "w") as fh:
        json.dump(report, fh, indent=2)

    # Plots
    fig, ax = plt.subplots(figsize=(7, 4))
    keys = ["accuracy", "precision", "recall", "f1"]
    w = 0.35
    for i, name in enumerate(models):
        ax.bar(np.arange(4) + i * w, [results[name][k] for k in keys], w, label=name)
    ax.set_xticks(np.arange(4) + w / 2, [k.capitalize() for k in keys])
    ax.set_ylim(0, 1.05); ax.set_title("Model comparison (test set)"); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(outputs_dir, "model_comparison.png"), dpi=120); plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(9, 4))
    for ax, name in zip(axes, models):
        ConfusionMatrixDisplay(np.array(results[name]["confusion_matrix"]),
                               display_labels=["Clean", "Stego"]).plot(ax=ax, colorbar=False)
        ax.set_title(name)
    fig.tight_layout(); fig.savefig(os.path.join(outputs_dir, "confusion_matrices.png"), dpi=120); plt.close(fig)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default=os.path.join(ROOT, "dataset"))
    ap.add_argument("--out", default=os.path.join(ROOT, "models"))
    ap.add_argument("--outputs", default=os.path.join(ROOT, "outputs"))
    a = ap.parse_args()
    train(a.dataset, a.out, a.outputs)
