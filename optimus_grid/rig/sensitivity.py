"""Additional CPU and recall measurements over a grid of recognition reserves."""

from pathlib import Path
import platform

import cv2
import numpy as np
import onnxruntime as ort

from ..cli import write_json
from ..vision.assets import BIKES, DIGEST, SAMPLE
from ..vision.detector import NanoDet
from .budget import RESERVES, video


if __name__ == "__main__":
    cv2.setNumThreads(1)
    net = NanoDet()
    clips = []
    for path, limit, labels in ((SAMPLE, 96, "crossing"), (BIKES, 160, "bikes")):
        clip = video(path, limit, f"docs/vision/{labels}.json", net, 12, 3, sweep=True)
        clips.append(clip)
        for name, row in clip["policies"].items():
            print(path.name, name, row["calls"], row["hits"], row["cpu_ms"], flush=True)
    write_json(Path("results/sensitivity.json"),
               dict(kind="reserve-sweep", schema=1, video_repeats=3, tile_budget=12,
                    python=platform.python_version(), machine=platform.machine(),
                    opencv=cv2.__version__, numpy=np.__version__, ort=ort.__version__,
                    model=DIGEST, reserves=RESERVES, clips=clips))
