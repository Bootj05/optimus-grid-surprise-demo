"""Software vs RTL on a 3D replay, including feedback from previous frames."""

from pathlib import Path

import cv2
import numpy as np

from optimus_grid.cli import write_json
from optimus_grid.rig.detector import orange
from optimus_grid.rig.world import COUNT, FPS, H, W, World
from optimus_grid.vision.forecast import ScenarioMemory
from optimus_grid.vision.grid import VideoGrid

from .rtl import simulator


class PairedScan:
    """Compare two passes of the same pixels. Only the second pass drives the grid."""

    def __init__(self, rtl):
        self.rtl = rtl
        self.comparisons = []
        self.selected = []
        self.reference = VideoGrid()
        self.reference._init(np.zeros((H, W, 3), np.uint8))

    def arm(self, tiles):
        self.selected = list(tiles)

    def scan(self, frame, expected, tile, threshold):
        reference = self.reference._compare_python(frame, expected)
        result = dict(frame=len(self.comparisons)+1, armed=len(self.selected))
        for mode, keys in (("normal", []), ("predict", self.selected)):
            self.rtl.arm(keys)
            flags = self.rtl.scan(frame, expected, tile, threshold)
            if not all(np.array_equal(a, b) for a, b in zip(flags, reference)):
                raise AssertionError(f"RTL tile mismatch in frame {result['frame']}")
            result[mode] = self.rtl.last
        first, second = result["normal"]["clock"], result["predict"]["clock"]
        if first and (not second or second > first):
            raise AssertionError("arming masked the ordinary wake")
        if result["predict"]["watched"] and result["predict"]["tile"] not in self.selected:
            raise AssertionError("wake outside the previous frame's selection")
        self.comparisons.append(result)
        return flags


def run(rtl, scene):
    frontend = PairedScan(rtl)
    grid = VideoGrid(motion=True, packed=True, frontend=frontend)
    memory = ScenarioMemory()
    world = World(scene)
    for i in range(COUNT):
        image, _ = world.render(i)
        update = memory.step(grid, image, i*1000/FPS)
        if update.snapshot:
            memory.observe(update.snapshot, orange(update.snapshot))
    saved = []
    extra = 0
    for row in frontend.comparisons:
        a, b = row["normal"]["clock"], row["predict"]["clock"]
        if a and a != b:
            saved.append(a-b)
        if not a and b:
            extra += 1
    return dict(scene=scene, frames=COUNT, comparisons=len(frontend.comparisons), calls=memory.budget.used,
                earlier=len(saved), extra=extra, max_saved=max(saved, default=0), events=frontend.comparisons)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    with simulator(W, H) as sim:
        runs = [run(sim, name) for name in ("bounce", "dual", "empty")]
    write_json(Path("results/rtl.json"),
               dict(schema=1, size=[W, H], tile=24, threshold=38, seed=7, parity=True, runs=runs))
    for row in runs:
        print(row["scene"], row["comparisons"], "paired scans,", row["earlier"], "earlier,", row["extra"], "extra")
