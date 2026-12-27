import hashlib
import os

import numpy as np
import pytest
from PIL import Image

from ai_detection import build_dataset


def test_kaggle_download_uses_dataset_slug_and_unzips(tmp_path, monkeypatch):
    calls = []

    def fake_run(args, check):
        calls.append((args, check))

    monkeypatch.setattr(build_dataset.subprocess, "run", fake_run)
    build_dataset._download_kaggle_dataset("owner/images", str(tmp_path))

    assert calls == [(
        ["kaggle", "datasets", "download", "-d", "owner/images",
         "-p", str(tmp_path), "--unzip"],
        True,
    )]


def test_kaggle_download_rejects_invalid_slug(tmp_path):
    with pytest.raises(ValueError, match="owner/dataset-name"):
        build_dataset._download_kaggle_dataset("../owner/dataset", str(tmp_path))


def test_prepare_clean_images_skips_invalid_files(tmp_path):
    source = tmp_path / "source"
    clean = tmp_path / "clean"
    source.mkdir()
    Image.fromarray(np.full((32, 32, 3), 127, dtype=np.uint8)).save(source / "cover.png")
    Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8)).save(source / "too-small.png")
    (source / "invalid.jpg").write_text("not an image")

    prepared = build_dataset._prepare_clean_images(str(source), str(clean), 10, "sample")

    assert len(prepared) == 1
    assert os.path.basename(prepared[0]) == "sample_0000.png"
    with Image.open(prepared[0]) as image:
        assert image.size == (32, 32)
        assert image.mode == "RGB"


def test_build_creates_clean_and_stego_pairs_from_download(monkeypatch, tmp_path):
    def fake_download(slug, destination):
        assert slug == "owner/images"
        Image.fromarray(
            np.random.default_rng(42).integers(0, 256, (48, 48, 3), dtype=np.uint8)
        ).save(os.path.join(destination, "cover.png"))

    monkeypatch.setattr(build_dataset, "_download_kaggle_dataset", fake_download)
    dataset_dir = tmp_path / "dataset"

    build_dataset.build("owner/images", 1, 42, str(dataset_dir))

    dataset_tag = hashlib.sha256(b"owner/images").hexdigest()[:10]
    clean = dataset_dir / "clean" / f"kg_{dataset_tag}_0000.png"
    stego = dataset_dir / "stego" / f"kg_{dataset_tag}_0000_r02.png"
    assert clean.is_file()
    assert stego.is_file()
