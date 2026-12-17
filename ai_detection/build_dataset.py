"""Build the labelled clean/stego dataset.

1. Downloads real photographs (Lorem Picsum, which serves Unsplash photos)
   and stores them losslessly as PNG in dataset/clean/.
2. For each clean image, embeds a random payload with the application's own
   LSB embedder and stores the result in dataset/stego/. The embedding rate
   (fraction of capacity) cycles through RATES so the models see several
   difficulty levels.

File names: clean/img_0012.png  <->  stego/img_0012_r10.png (rate 10 %).
The shared "img_0012" prefix is the group id used to keep each pair in the
same train/test split.
"""
from __future__ import annotations

import argparse
import io
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from security.steganography import capacity_bytes, embed_bytes

RATES = [0.02, 0.05, 0.10, 0.25, 0.50]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _download(args):
    pid, size, out = args
    if os.path.exists(out):
        return True
    url = f"https://picsum.photos/id/{pid}/{size}/{size}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            data = r.read()
        Image.open(io.BytesIO(data)).convert("RGB").save(out, "PNG")
        return True
    except Exception:
        return False


def build(count: int, size: int, seed: int, dataset_dir: str) -> None:
    clean_dir = os.path.join(dataset_dir, "clean")
    stego_dir = os.path.join(dataset_dir, "stego")
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(stego_dir, exist_ok=True)

    jobs = [(i, size, os.path.join(clean_dir, f"img_{i:04d}.png")) for i in range(count)]
    with ThreadPoolExecutor(16) as ex:
        ok = list(ex.map(_download, jobs))
    print(f"Downloaded {sum(ok)}/{count} clean images")

    rng = np.random.default_rng(seed)
    made = 0
    for n, (pid, _, path) in enumerate(jobs):
        if not os.path.exists(path):
            continue
        rate = RATES[n % len(RATES)]
        out = os.path.join(stego_dir, f"img_{pid:04d}_r{int(rate * 100):02d}.png")
        if os.path.exists(out):
            made += 1
            continue
        arr = np.array(Image.open(path).convert("RGB"), dtype=np.uint8)
        nbytes = max(1, int(capacity_bytes(arr) * rate))
        payload = rng.integers(0, 256, nbytes, dtype=np.uint8).tobytes()
        key = f"train-key-{pid}"
        Image.fromarray(embed_bytes(arr, payload, key), "RGB").save(out, "PNG")
        made += 1
    print(f"Stego images available: {made}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--count", type=int, default=1000, help="photo ids 0..count-1")
    ap.add_argument("--size", type=int, default=384)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dataset", default=os.path.join(ROOT, "dataset"))
    a = ap.parse_args()
    build(a.count, a.size, a.seed, a.dataset)
