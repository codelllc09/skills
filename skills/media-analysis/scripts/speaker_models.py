#!/usr/bin/env python3
"""Explicitly fetch the two pinned speaker models. Transcription itself never downloads weights."""
import argparse
from pathlib import Path
import shutil
import tarfile
import tempfile
from urllib.request import urlopen

from media_io import model_root, publish_new
from media_probe import file_sha256

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
MODELS = {
    "campplus.onnx": ("speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
                      "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b"),
    "segmentation.onnx": ("speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
                          "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"),
}
ARCHIVE_HASH = "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"


def default_dir():
    return model_root(ROOT) / "diarization"


def verify(path, digest):
    if path.is_symlink() or not path.is_file() or file_sha256(path) != digest:
        raise ValueError(f"unexpected file or SHA-256 mismatch: {path.name}")


def install(folder, check=False):
    for name, (url, digest) in MODELS.items():
        target = folder / name
        if check or target.exists() or target.is_symlink():
            verify(target, digest)
        else:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                staged = Path(tmp) / name
                compressed = url.endswith(".tar.bz2")
                download = Path(tmp) / "archive" if compressed else staged
                with urlopen(BASE + url, timeout=90) as src, download.open("wb") as out:
                    shutil.copyfileobj(src, out)
                if compressed:
                    verify(download, ARCHIVE_HASH)
                    with tarfile.open(download, "r:bz2") as archive, staged.open("wb") as out:
                        item = archive.extractfile("sherpa-onnx-pyannote-segmentation-3-0/model.onnx")
                        with item:
                            shutil.copyfileobj(item, out)
                verify(staged, digest)
                try:
                    publish_new(staged, target)
                except FileExistsError:
                    verify(target, digest)
        print(f"{name} verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=default_dir())
    parser.add_argument("--check", action="store_true", help="verify only, never download")
    options = parser.parse_args()
    try:
        install(options.dir, options.check)
    except (OSError, ValueError, tarfile.TarError, KeyError) as exc:
        parser.error(str(exc))
