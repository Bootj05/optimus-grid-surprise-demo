"""Exercise the actual synthesizable front end on a stream of model/camera pairs."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


@contextmanager
def simulator(width, height, tile=24, threshold=38):
    if (min(width, height) <= 0 or width*height > 4194304 or not 4 <= tile <= 256
            or not 1 <= threshold <= 255):
        raise ValueError("invalid RTL geometry")
    source = Path(__file__).resolve().parent
    with TemporaryDirectory() as tmp:
        build = ["verilator", "-Wall", "--cc", "--exe", "--build", "-j", "2",
                 "--top-module", "grid_frontend", "--Mdir", tmp, f"-GWIDTH={width}", f"-GHEIGHT={height}",
                 f"-GTILE={tile}", f"-GTHRESHOLD={threshold}", str(source/"grid_frontend.sv"), str(source/"sim.cpp")]
        subprocess.run(build, check=True, stdout=subprocess.DEVNULL, timeout=180)
        command = [str(Path(tmp)/"Vgrid_frontend"), str(width), str(height), str(tile)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as pipe:
            try:
                yield Scanner(pipe, width, height, tile, threshold)
            finally:
                pipe.stdin.close()
                if pipe.wait(timeout=10):
                    raise RuntimeError(f"RTL driver exited with status {pipe.returncode}")


class Scanner:
    def __init__(self, pipe, width, height, tile, threshold):
        self.pipe, self.shape = pipe, (height, width, 3)
        self.tile, self.threshold = tile, threshold
        self.watch = np.zeros(((height+tile-1)//tile, (width+tile-1)//tile), np.uint8)
        self.last = None
        self.bubbles = False
        self.commit = True

    def arm(self, tiles):
        self.watch.fill(0)
        if tiles:
            if min(tiles) < 0 or max(tiles) >= self.watch.size:
                raise ValueError("invalid tile address")
            self.watch.flat[tiles] = 1

    def scan(self, frame, expected, tile, threshold):
        if (tile != self.tile or threshold != self.threshold or
                any(a.shape != self.shape or a.dtype != np.uint8 for a in (frame, expected))):
            raise ValueError("raster or threshold differs from synthesized configuration")
        pipe = self.pipe
        pipe.stdin.write(bytes([int(self.bubbles) | (int(not self.commit) << 1)]))
        for buf in (self.watch, frame, expected):
            pipe.stdin.write(np.ascontiguousarray(buf))
        pipe.stdin.flush()
        bits = np.frombuffer(pipe.stdout.read(self.watch.size), dtype=np.uint8).reshape(self.watch.shape)
        first, key, early, pulses, cycles, setup = map(int, pipe.stdout.readline().split())
        self.last = dict(clock=first if first > 0 else None, tile=key if key >= 0 else None,
                         watched=bool(early), pulses=pulses, clocks=cycles, setup=setup)
        return (bits & 1) != 0, (bits & 2) != 0, (bits & 4) != 0
