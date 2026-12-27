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
from security.steganography import capacity_bytes, embed_bytes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = 42
LOW_RATES = (0.001, 0.0025, 0.005, 0.01)
LOW_RATE_TRAINING_IMAGES = 120
LOW_RATE_CALIBRATION_IMAGES = 60
MAX_CALIBRATION_FALSE_POSITIVE_RATE = 0.05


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
        raise SystemExit(
            "Dataset is empty. Run: python -m ai_detection.build_dataset "
            "--kaggle-dataset owner/dataset-name"
        )
    return pd.DataFrame(rows)


def build_feature_table(df: pd.DataFrame, cache: str) -> pd.DataFrame:
    """Attach a feature vector per image; cached in a portable .npz file."""
    paths = np.asarray([os.path.abspath(path) for path in df["path"]], dtype=str)
    cached_features = None
    cached_path_index = {}
    if os.path.exists(cache):
        try:
            with np.load(cache, allow_pickle=False) as z:
                cached_features = z["X"]
                cached_paths = z["paths"]
            if (cached_features.ndim == 2
                    and cached_features.shape[1] == len(FEATURE_NAMES)
                    and cached_features.shape[0] == len(cached_paths)):
                cached_path_index = {
                    os.path.abspath(path): i for i, path in enumerate(cached_paths)
                }
            else:
                cached_features = None
        except Exception:
            cached_features = None  # unreadable cache: recompute the missing features

    feature_rows = [
        cached_features[cached_path_index[path]]
        if cached_features is not None and path in cached_path_index else None
        for path in paths
    ]
    missing = [i for i, features in enumerate(feature_rows) if features is None]
    if missing:
        with ProcessPoolExecutor() as ex:
            computed = ex.map(_features_for, df.iloc[missing]["path"], chunksize=8)
            for index, features in zip(missing, computed):
                feature_rows[index] = features
    if any(features is None for features in feature_rows):
        raise RuntimeError("Could not compute features for every training image.")

    features = np.vstack([row for row in feature_rows if row is not None])
    np.savez_compressed(cache, X=features, paths=paths)
    print(f"features reused={len(paths) - len(missing)} computed={len(missing)}")
    out = df.copy()
    out["features"] = list(features)
    return out


def _metrics(y, pred) -> dict:
    return {
        "accuracy": accuracy_score(y, pred),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0),
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    }


def _low_rate_features(clean_df: pd.DataFrame, count: int, seed: int,
                       rate: float | None = None) -> np.ndarray:
    """Create reproducible LSB examples from clean sources without writing images."""
    selected = clean_df.sample(n=min(count, len(clean_df)), random_state=seed).reset_index(drop=True)
    features = []
    for i, row in selected.iterrows():
        arr = load_image_rgb(row["path"])
        embedding_rate = rate if rate is not None else LOW_RATES[i % len(LOW_RATES)]
        payload_size = max(1, int(capacity_bytes(arr) * embedding_rate))
        payload = np.random.default_rng(seed + i).integers(
            0, 256, payload_size, dtype=np.uint8
        ).tobytes()
        stego = embed_bytes(arr, payload, f"low-rate-train-{seed}-{i}")
        features.append(extract_features(stego))
    if not features:
        raise ValueError("No clean images available for low-rate augmentation.")
    return np.vstack(features)


def _positive_probability(model, features: np.ndarray) -> np.ndarray:
    classes = list(model.classes_)
    return model.predict_proba(features)[:, classes.index(1)]


def _calibrate_threshold(model, clean_features: np.ndarray,
                         stego_by_rate: dict[float, np.ndarray]) -> tuple[float, dict]:
    """Maximise mean low-rate recall while limiting held-out clean false alarms."""
    clean_scores = _positive_probability(model, clean_features)
    stego_scores = {
        rate: _positive_probability(model, features)
        for rate, features in stego_by_rate.items()
    }
    candidates = np.append(np.arange(0.1, 0.801, 0.05), 1.0)
    best: tuple[float, float, float, dict] | None = None
    for threshold in candidates:
        false_positive_rate = float(np.mean(clean_scores >= threshold))
        recall_by_rate = {
            rate: float(np.mean(scores >= threshold))
            for rate, scores in stego_scores.items()
        }
        mean_recall = float(np.mean(list(recall_by_rate.values())))
        if false_positive_rate > MAX_CALIBRATION_FALSE_POSITIVE_RATE:
            continue
        candidate = (mean_recall, -false_positive_rate, float(threshold), recall_by_rate)
        if best is None or candidate[:3] > best[:3]:
            best = candidate
    if best is None:
        return 1.0, {"clean_false_positive_rate": 0.0, "recall_by_rate": {}}
    return best[2], {
        "clean_false_positive_rate": -best[1],
        "recall_by_rate": best[3],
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

    calibration_split = GroupShuffleSplit(
        n_splits=1, test_size=0.25, random_state=SEED + 1
    )
    calibration_train_rel, calibration_test_rel = next(
        calibration_split.split(X[tr], y[tr], groups[tr])
    )
    calibration_train = tr[calibration_train_rel]
    calibration_test = tr[calibration_test_rel]
    assert not set(groups[calibration_train]) & set(groups[calibration_test])

    calibration_clean = df.iloc[calibration_test]
    calibration_clean = calibration_clean[calibration_clean["label"] == 0].sample(
        n=min(LOW_RATE_CALIBRATION_IMAGES,
              int(np.sum(df.iloc[calibration_test]["label"].to_numpy() == 0))),
        random_state=SEED,
    )
    calibration_train_clean = df.iloc[calibration_train]
    calibration_train_clean = calibration_train_clean[calibration_train_clean["label"] == 0]
    calibration_augmented = _low_rate_features(
        calibration_train_clean, 90, SEED + 1
    )
    calibration_model = RandomForestClassifier(
        n_estimators=300, min_samples_leaf=2, n_jobs=-1, random_state=SEED
    )
    calibration_model.fit(
        np.vstack([X[calibration_train], calibration_augmented]),
        np.concatenate([y[calibration_train], np.ones(len(calibration_augmented), dtype=int)]),
    )
    calibration_clean_features = np.vstack(calibration_clean["features"].to_numpy())
    calibration_stego = {
        rate: _low_rate_features(
            calibration_clean, len(calibration_clean), SEED + 20_000 + int(rate * 1_000_000),
            rate=rate,
        )
        for rate in LOW_RATES
    }
    rf_threshold, threshold_calibration = _calibrate_threshold(
        calibration_model, calibration_clean_features, calibration_stego
    )
    print(
        f"Random Forest threshold={rf_threshold:.2f} "
        f"(calibration clean false-positive rate="
        f"{threshold_calibration['clean_false_positive_rate']:.3f})"
    )

    training_clean = df.iloc[tr]
    training_clean = training_clean[training_clean["label"] == 0]
    rf_augmented = _low_rate_features(
        training_clean, LOW_RATE_TRAINING_IMAGES, SEED
    )

    models = {
        "Decision Tree": DecisionTreeClassifier(max_depth=10, min_samples_leaf=3, random_state=SEED),
        "Random Forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=2,
                                                n_jobs=-1, random_state=SEED),
    }
    thresholds = {"Decision Tree": 0.5, "Random Forest": rf_threshold}
    files = {"Decision Tree": "decision_tree.pkl", "Random Forest": "random_forest.pkl"}
    results, per_rate = {}, {}
    test_df = df.iloc[te]
    for name, model in models.items():
        if name == "Random Forest":
            model.fit(
                np.vstack([X[tr], rf_augmented]),
                np.concatenate([y[tr], np.ones(len(rf_augmented), dtype=int)]),
            )
        else:
            model.fit(X[tr], y[tr])
        pred = (_positive_probability(model, X[te]) >= thresholds[name]).astype(int)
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
    with open(os.path.join(out_dir, "thresholds.json"), "w") as fh:
        json.dump(thresholds, fh, indent=2)
    importances = pd.Series(models["Random Forest"].feature_importances_, index=FEATURE_NAMES)
    top = importances.sort_values(ascending=False).head(15)

    low_rate_clean = test_df[test_df["label"] == 0].sample(
        n=min(LOW_RATE_CALIBRATION_IMAGES,
              int(np.sum(test_df["label"].to_numpy() == 0))),
        random_state=SEED,
    )
    low_rate_clean_features = np.vstack(low_rate_clean["features"].to_numpy())
    low_rate_evaluation = {}
    for name, model in models.items():
        clean_fpr = float(np.mean(
            _positive_probability(model, low_rate_clean_features) >= thresholds[name]
        ))
        low_rate_evaluation[name] = {}
        for rate in LOW_RATES:
            stego_features = _low_rate_features(
                low_rate_clean, len(low_rate_clean), SEED + 50_000 + int(rate * 1_000_000),
                rate=rate,
            )
            recall = float(np.mean(
                _positive_probability(model, stego_features) >= thresholds[name]
            ))
            low_rate_evaluation[name][f"{rate * 100:g}%"] = {
                "stego_recall": recall,
                "clean_false_positive_rate": clean_fpr,
            }

    report = {"n_train": int(len(tr)), "n_test": int(len(te)), "n_features": int(X.shape[1]),
              "n_low_rate_training_variants": int(len(rf_augmented)),
              "classification_thresholds": thresholds,
              "threshold_calibration": {
                  "max_clean_false_positive_rate": MAX_CALIBRATION_FALSE_POSITIVE_RATE,
                  "measured_clean_false_positive_rate":
                      threshold_calibration["clean_false_positive_rate"],
                  "n_clean_images": int(len(calibration_clean)),
              },
              "metrics": results, "stego_recall_by_rate": per_rate,
              "low_rate_evaluation": low_rate_evaluation,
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
