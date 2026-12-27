"""Build paired clean/stego training images from a Kaggle image dataset.

The Kaggle dataset supplies clean images. For each image, this project creates
a stego twin with its own LSB embedder. Twins share a group id and are kept in
the same train/test split.

Usage: python -m ai_detection.build_dataset --kaggle-dataset owner/dataset-name
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

from security.steganography import capacity_bytes, embed_bytes
from .preprocessing import MAX_FILE_BYTES, MAX_PIXELS, MIN_SIDE

RATES = [0.02, 0.05, 0.10, 0.25, 0.50]
IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _download_kaggle_dataset(dataset_slug: str, destination: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", dataset_slug):
        raise ValueError("Kaggle dataset must use the owner/dataset-name format")
    try:
        subprocess.run(
            ["kaggle", "datasets", "download", "-d", dataset_slug,
             "-p", destination, "--unzip"],
            check=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "Kaggle CLI not found. Install training dependencies with "
            "`pip install -r requirements-train.txt`."
        ) from exc


def _prepare_clean_images(
    source_dir: str, clean_dir: str, count: int, image_prefix: str
) -> list[str]:
    os.makedirs(clean_dir, exist_ok=True)
    candidates = sorted(
        path for path in Path(source_dir).rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    clean_paths = []
    skipped = 0
    for source_path in candidates:
        if len(clean_paths) >= count:
            break
        try:
            with Image.open(source_path) as image:
                if image.width * image.height > MAX_PIXELS:
                    skipped += 1
                    continue
                image.load()
                rgb = image.convert("RGB")
                if min(rgb.size) < MIN_SIDE:
                    skipped += 1
                    continue
                clean_path = os.path.join(
                    clean_dir, f"{image_prefix}_{len(clean_paths):04d}.png"
                )
                rgb.save(clean_path, "PNG")
                if os.path.getsize(clean_path) > MAX_FILE_BYTES:
                    os.remove(clean_path)
                    skipped += 1
                    continue
                clean_paths.append(clean_path)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
            skipped += 1
    print(f"Prepared {len(clean_paths)} clean images from Kaggle")
    if skipped:
        print(f"Skipped {skipped} unreadable, unsupported, or oversized images")
    if not clean_paths:
        raise SystemExit("No usable images found in the Kaggle dataset")
    return clean_paths


def build(kaggle_dataset: str, count: int, seed: int, dataset_dir: str) -> None:
    if count < 1:
        raise ValueError("count must be at least 1")
    clean_dir = os.path.join(dataset_dir, "clean")
    stego_dir = os.path.join(dataset_dir, "stego")
    os.makedirs(stego_dir, exist_ok=True)
    dataset_tag = hashlib.sha256(kaggle_dataset.encode("utf-8")).hexdigest()[:10]
    image_prefix = f"kg_{dataset_tag}"

    with tempfile.TemporaryDirectory(prefix="stegosense-kaggle-") as download_dir:
        _download_kaggle_dataset(kaggle_dataset, download_dir)
        clean_paths = _prepare_clean_images(download_dir, clean_dir, count, image_prefix)

    rng = np.random.default_rng(seed)
    made = 0
    for n, clean_path in enumerate(clean_paths):
        rate = RATES[n % len(RATES)]
        image_id = Path(clean_path).stem
        out = os.path.join(stego_dir, f"{image_id}_r{int(rate * 100):02d}.png")
        arr = np.array(Image.open(clean_path).convert("RGB"), dtype=np.uint8)
        nbytes = max(1, int(capacity_bytes(arr) * rate))
        payload = rng.integers(0, 256, nbytes, dtype=np.uint8).tobytes()
        key = f"train-key-{image_id}"
        Image.fromarray(embed_bytes(arr, payload, key), "RGB").save(out, "PNG")
        made += 1
    print(f"Stego images available: {made}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--kaggle-dataset", required=True, help="Kaggle dataset slug: owner/dataset-name"
    )
    ap.add_argument("--count", type=int, default=1000, help="maximum clean images to use")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dataset", default=os.path.join(ROOT, "dataset"))
    a = ap.parse_args()
    build(a.kaggle_dataset, a.count, a.seed, a.dataset)
