"""Run NanoDet on real clips and a digitally panned crop, without simulated labels."""

from __future__ import annotations

from dataclasses import replace
from math import sin
from pathlib import Path
from time import process_time

import cv2

from ..cli import write_json
from ..vision.assets import BIKES, DIGEST, SAMPLE, checksum
from ..vision.benchmark import load_labels, score
from ..vision.detector import NanoDet
from ..vision.grid import VideoGrid
from ..vision.source import frames
from ..vision.tracks import TrackMemory


def replay(detector, path, limit, labels, pan=False):
    digest = checksum(path)
    events = load_labels(Path(labels), digest, limit)
    modes = ("original", "motion", "feedback")
    grids = {name: VideoGrid(motion=name != "original") for name in modes}
    memory = TrackMemory()
    rows = {name: dict(active=0, onsets=0, calls=0, rechecks=0, warped=0, cpu_s=0.) for name in modes}
    observations = {name: [] for name in modes}
    stamps = []
    for frame in frames(path, limit):
        h, w = frame.image.shape[:2]
        i, ms = frame.index, frame.pts_ms
        stamps.append(ms)
        # 80 columns removed. All three bike windows fit in the overlap.
        left = round(40 + 40*sin(i*.083)) if pan else 0
        image = frame.image[:, left:left+w-80] if pan else frame.image
        for name in (modes if i % 2 else reversed(modes)):
            start = process_time()
            grid, row = grids[name], rows[name]
            update = memory.step(grid, image, ms) if name == "feedback" else grid.step(image, ms)
            row["surprises"] = row.get("surprises", 0) + int(bool(update.signal.unexpected))
            row["warped"] += int(bool(update.motion and update.motion.moved))
            row["active"] += int(update.signal.changed.sum())
            row["onsets"] += int(update.signal.onset)
            if update.snapshot:
                row["calls"] += 1
                row["rechecks"] += int(update.reason == "recheck")
                found = detector(update.snapshot)
                if name == "feedback":
                    memory.observe(update.snapshot, found)
                # Restore original coordinates only in the evaluator.
                results = [replace(d, box=(a+left, b, c+left, e)) for d in found for a, b, c, e in [d.box]]
                observations[name].append((i, ms, results))
            row["cpu_s"] += process_time()-start
    for name, row in rows.items():
        matches = score(events, observations[name], stamps, (w, h), 0)
        row["first_source"] = {e["id"]: e["source"] for e in matches}
        row["cpu_s"] = round(row["cpu_s"], 3)
    return dict(video=path.name, digest=digest, pan=pan, frames=len(stamps),
                tile_comparisons=(len(stamps)-1)*grid.areas.size, policies=rows)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    net = NanoDet()
    net(VideoGrid().step(next(frames(SAMPLE, 1)).image, 0).snapshot)
    report = [replay(net, SAMPLE, 96, "docs/vision/crossing.json")]
    report += [replay(net, BIKES, 160, "docs/vision/bikes.json", pan) for pan in (False, True)]
    write_json(Path("results/motion-video.json"), dict(model=DIGEST, opencv=cv2.__version__, clips=report))
