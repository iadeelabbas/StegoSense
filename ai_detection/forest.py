"""Tiny NumPy implementation of trained decision trees / random forests.

Loads trees exported from scikit-learn (see ``export_models``) so the app and
the web API can predict without installing scikit-learn or SciPy.
"""
from __future__ import annotations

import numpy as np


class TreeSet:
    """One or more binary decision trees stored in flat arrays."""

    classes_ = np.array([0, 1])

    def __init__(self, left, right, feature, threshold, value, offsets):
        self.left, self.right = left, right
        self.feature, self.threshold, self.value = feature, threshold, value
        self.offsets = offsets                      # start index of each tree

    @property
    def n_trees(self) -> int:
        return len(self.offsets)

    def tree_probs(self, X: np.ndarray) -> np.ndarray:
        """Class probabilities per tree: shape (n_trees, n_samples, 2)."""
        X = np.asarray(X, dtype=np.float32)        # scikit-learn compares in float32
        out = np.empty((self.n_trees, len(X), 2))
        rows = np.arange(len(X))
        for t, root in enumerate(self.offsets):
            node = np.full(len(X), root, dtype=np.int64)
            while True:
                feat = self.feature[node]
                active = feat >= 0
                if not active.any():
                    break
                go_left = X[rows, np.where(active, feat, 0)] <= self.threshold[node]
                nxt = np.where(go_left, self.left[node], self.right[node])
                node = np.where(active, nxt, node)
            out[t] = self.value[node]
        return out

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return self.tree_probs(X).mean(axis=0)

    def predict(self, X: np.ndarray) -> np.ndarray:
        return self.predict_proba(X).argmax(axis=1)

    def save(self, path: str) -> None:
        np.savez_compressed(path, left=self.left, right=self.right, feature=self.feature,
                            threshold=self.threshold, value=self.value, offsets=self.offsets)

    @classmethod
    def load(cls, path: str) -> "TreeSet":
        z = np.load(path, allow_pickle=False)
        return cls(z["left"], z["right"], z["feature"], z["threshold"], z["value"], z["offsets"])

    @classmethod
    def from_sklearn(cls, model) -> "TreeSet":
        trees = getattr(model, "estimators_", [model])
        parts = [t.tree_ for t in trees]
        offsets = np.cumsum([0] + [p.node_count for p in parts])[:-1].astype(np.int64)
        left, right, feature, threshold, value = [], [], [], [], []
        for off, p in zip(offsets, parts):
            is_leaf = p.children_left == -1
            left.append(np.where(is_leaf, -1, p.children_left + off))
            right.append(np.where(is_leaf, -1, p.children_right + off))
            feature.append(np.where(is_leaf, -1, p.feature))
            threshold.append(p.threshold)
            v = p.value[:, 0, :].astype(np.float64)
            value.append(v / v.sum(axis=1, keepdims=True))
        cat = lambda xs, dt: np.concatenate(xs).astype(dt)
        return cls(cat(left, np.int64), cat(right, np.int64), cat(feature, np.int64),
                   cat(threshold, np.float64), cat(value, np.float64), offsets)
