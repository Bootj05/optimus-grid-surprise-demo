"""Paired warm full-grid timing and byte-for-byte parity on the same decoded inputs."""

from __future__ import annotations

import platform
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import cv2
import numpy as np

from ..cli import write_json
from .assets import SAMPLE, checksum
from .grid import VideoGrid
from .source import frames
from .stream import percentile


def compare(path=SAMPLE, limit=100):
    cv2.setNumThreads(1)
    reference, native = VideoGrid(), VideoGrid(native=True)
    order = {"opencv": reference, "cpp": native}
    durations = {name: [] for name in order}
    for frame in frames(path, limit):
        outputs = []
        # Alternate order so that neither kernel always gets the second read.
        for name in (order if frame.index % 2 else reversed(order)):
            start = perf_counter_ns()
            update = order[name].step(frame.image, frame.pts_ms)
            durations[name].append((perf_counter_ns() - start) / 1e6)
            outputs.append(update)
        one, two = outputs
        if not (one.reason == two.reason and one.snapshot == two.snapshot
                and one.signal.onset == two.signal.onset
                and np.array_equal(one.signal.changed, two.signal.changed)
                and np.array_equal(one.signal.strong, two.signal.strong)
                and np.array_equal(one.imported, two.imported)
                and np.array_equal(reference.imported_ms, native.imported_ms)
                and reference.freeze() == native.freeze()):
            raise RuntimeError(f"Native mismatch at frame {frame.index}")
    return dict(video=path.name, frames=len(durations["cpp"]), sha256=checksum(path),
                platform=platform.machine(), python=platform.python_version(), opencv=cv2.__version__,
                parity=True, grid_ms={name: dict(median=round(median(t), 4), p99=percentile(t),
                                                 samples=t) for name, t in durations.items()})


if __name__ == "__main__":
    runs = [compare() for _ in range(5)]
    report = {"runs": runs}
    for name in ("opencv", "cpp"):
        values = [value for r in runs for value in r["grid_ms"][name]["samples"]]
        report[name] = dict(median_ms=round(median(values), 4), p99_ms=percentile(values))
        print(name, report[name])
    write_json(Path("results/scan.json"), report)
