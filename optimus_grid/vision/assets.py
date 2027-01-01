"""Fetch only the explicitly requested, pinned video-lab resources."""

from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen


ASSETS = Path("results/assets")
WEIGHTS = ASSETS / "nanodet.onnx"
SAMPLE = ASSETS / "vtest.avi"
BIKES = ASSETS / "bikes.mp4"
DIGEST = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
SAMPLE_DIGEST = "45cddc9490be69345cbdab64ca583be65987e864ca408038e648db99e10516cf"
FILES = {
    BIKES: (
        "https://raw.githubusercontent.com/scikit-video/scikit-video/master/skvideo/datasets/data/bikes.mp4",
        "91028f9d6c72cc8137d8bd05678bdfcf5ab7c8fd9d7b77de70ce7a3ade257bb5", 509_868,
    ),
    WEIGHTS: (
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
        "object_detection_nanodet/object_detection_nanodet_2022nov.onnx",
        DIGEST, 3_800_954,
    ),
    SAMPLE: (
        "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi",
        SAMPLE_DIGEST, 8_131_690,
    ),
}


def checksum(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(256 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare(sample: bool) -> None:
    for path in ([WEIGHTS, SAMPLE, BIKES] if sample else [WEIGHTS]):
        url, digest, size = FILES[path]
        if path.exists():
            if checksum(path) != digest:
                raise ValueError(f"{path} wijkt af van het verwachte bestand. Verplaats het eerst.")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with urlopen(url, timeout=30) as response:
                data = response.read(size + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Downloadcontrole mislukt voor {path.name}.")
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                staged = Path(tmp) / path.name
                staged.write_bytes(data)
                staged.replace(path)
        print(f"OK  {path}")
