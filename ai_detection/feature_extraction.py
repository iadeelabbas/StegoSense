"""Numerical features for clean/stego classification.

All features are normalised frequencies or rates, so they do not depend on
image size. Groups:

* basic statistics: per-channel mean, standard deviation, local variation
* LSB-plane statistics: mean, neighbour agreement, cross-channel agreement
* pairs-of-values chi-square statistic (histogram equalisation by LSB embedding)
* LSB 2x2 block pattern frequencies
* weighted-stego (WS) estimate of the LSB-replacement embedding rate
* SPAM-style co-occurrences of truncated second-order pixel residuals
"""
from __future__ import annotations

import numpy as np

_T = 2                      # residual truncation threshold
_Q = 2 * _T + 1             # residual alphabet size

FEATURE_NAMES: list[str] = (
    [f"mean_{c}" for c in "RGB"]
    + [f"std_{c}" for c in "RGB"]
    + [f"local_var_{c}" for c in "RGB"]
    + [f"lsb_mean_{c}" for c in "RGB"]
    + [f"lsb_h_agree_{c}" for c in "RGB"]
    + [f"lsb_v_agree_{c}" for c in "RGB"]
    + ["lsb_agree_RG", "lsb_agree_GB", "lsb_agree_RB"]
    + [f"pov_chi_{c}" for c in "RGB"]
    + [f"lsb_block_{i:02d}" for i in range(16)]
    + [f"ws_{c}" for c in "RGB"] + ["ws_mean", "ws_median_abs"]
    + [f"ws_smooth_{c}" for c in "RGB"] + ["ws_smooth_mean", "ws_8nb_mean"]
    + [f"spam_{i:03d}" for i in range(_Q ** 3)]
)


def _agree(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(a == b))


def _pov_chi(channel: np.ndarray) -> float:
    """Normalised chi-square of pairs of values (2k, 2k+1)."""
    hist = np.bincount(channel.ravel(), minlength=256).astype(np.float64)
    even, odd = hist[0::2], hist[1::2]
    total = even + odd
    mask = total > 0
    chi = np.sum((even[mask] - odd[mask]) ** 2 / total[mask])
    return float(chi / channel.size)


def _ws(channel: np.ndarray, smooth_only: bool = False, eight: bool = False) -> float:
    """Weighted-stego estimate of the LSB-replacement rate for one channel.

    Compares each pixel with a prediction from its neighbours. LSB
    replacement pulls pixels toward their LSB-flipped value, which shows up
    as a positive weighted correlation. ``smooth_only`` restricts the
    estimate to low-texture pixels, where LSB changes stand out most.
    """
    x = channel.astype(np.float64)
    c = x[1:-1, 1:-1]
    nb = np.stack([x[:-2, 1:-1], x[2:, 1:-1], x[1:-1, :-2], x[1:-1, 2:]])
    if eight:
        nb = np.concatenate([nb, np.stack([x[:-2, :-2], x[:-2, 2:], x[2:, :-2], x[2:, 2:]])])
    pred = nb.mean(axis=0)
    var = nb.var(axis=0)
    w = 1.0 / (5.0 + var)
    if smooth_only:
        w = w * (var < 8.0)
        if w.sum() == 0:
            return 0.0
    sign = 2.0 * (channel[1:-1, 1:-1] & 1) - 1.0   # x - flip_lsb(x)
    return float(2.0 * np.sum(w * sign * (c - pred)) / np.sum(w))


def _spam(arr: np.ndarray) -> np.ndarray:
    """Averaged horizontal/vertical third-order residual co-occurrences."""
    acc = np.zeros(_Q ** 3, dtype=np.float64)
    for c in range(3):
        x = arr[..., c].astype(np.int16)
        for view in (x, x.T):
            d = np.clip(view[:, 1:] - view[:, :-1], -_T, _T) + _T
            a, b, c3 = d[:, :-2], d[:, 1:-1], d[:, 2:]
            code = (a * _Q + b) * _Q + c3
            acc += np.bincount(code.ravel(), minlength=_Q ** 3) / code.size
    return acc / 6.0


def extract_features(arr: np.ndarray) -> np.ndarray:
    """Return a 1-D float64 feature vector for an (H, W, 3) uint8 image."""
    if arr.ndim != 3 or arr.shape[2] != 3 or arr.dtype != np.uint8:
        raise ValueError("Expected an (H, W, 3) uint8 array.")
    f: list[float] = []
    x = arr.astype(np.float64)
    lsb = arr & 1

    f += [float(x[..., c].mean()) for c in range(3)]
    f += [float(x[..., c].std()) for c in range(3)]
    f += [float(np.abs(np.diff(x[..., c], axis=1)).mean()) for c in range(3)]
    f += [float(lsb[..., c].mean()) for c in range(3)]
    f += [_agree(lsb[:, 1:, c], lsb[:, :-1, c]) for c in range(3)]
    f += [_agree(lsb[1:, :, c], lsb[:-1, :, c]) for c in range(3)]
    f += [_agree(lsb[..., 0], lsb[..., 1]), _agree(lsb[..., 1], lsb[..., 2]),
          _agree(lsb[..., 0], lsb[..., 2])]
    f += [_pov_chi(arr[..., c]) for c in range(3)]

    # 2x2 LSB block patterns, pooled over channels
    blocks = np.zeros(16, dtype=np.float64)
    for c in range(3):
        p = lsb[..., c].astype(np.int64)
        h, w = (p.shape[0] // 2) * 2, (p.shape[1] // 2) * 2
        p = p[:h, :w]
        code = p[0::2, 0::2] * 8 + p[0::2, 1::2] * 4 + p[1::2, 0::2] * 2 + p[1::2, 1::2]
        blocks += np.bincount(code.ravel(), minlength=16) / code.size
    f += list(blocks / 3.0)

    ws = [_ws(arr[..., c]) for c in range(3)]
    f += ws + [float(np.mean(ws)), float(np.median(np.abs(ws)))]
    wss = [_ws(arr[..., c], smooth_only=True) for c in range(3)]
    f += wss + [float(np.mean(wss)),
                float(np.mean([_ws(arr[..., c], eight=True) for c in range(3)]))]

    f += list(_spam(arr))
    return np.asarray(f, dtype=np.float64)
