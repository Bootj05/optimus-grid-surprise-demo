"""Compile the bundled scan kernel only when the caller requests --native."""

from __future__ import annotations

import ctypes
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np


@lru_cache(maxsize=1)
def kernel():
    if not sys.platform.startswith("linux"):
        raise ValueError("--native requires Linux and a C++17 compiler")
    with tempfile.TemporaryDirectory() as directory:
        lib = Path(directory) / "scan.so"
        source = Path(__file__).with_name("scan.cpp")
        try:
            subprocess.run(["c++", "-std=c++17", "-O3", "-shared", "-fPIC",
                            str(source), "-o", str(lib)], check=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"Cannot build --native kernel: {exc}") from exc
        function = ctypes.CDLL(str(lib)).scan_tiles
        image = np.ctypeslib.ndpointer(dtype=np.uint8, ndim=3, flags="C_CONTIGUOUS")
        output = np.ctypeslib.ndpointer(dtype=np.uint8, ndim=2, flags=("C_CONTIGUOUS", "WRITEABLE"))
        function.argtypes = [image, image, *([ctypes.c_int] * 4), output]
        function.restype = None
        return function


def scan(frame, memory, tile, threshold):
    if (frame.shape != memory.shape or frame.ndim != 3 or frame.shape[2] != 3
            or not 1 <= frame.size <= 3 * 4_194_304 or not 4 <= tile <= 256):
        raise ValueError("invalid native scan parameters")
    h, w = frame.shape[:2]
    bits = np.empty(((h + tile - 1) // tile, (w + tile - 1) // tile), dtype=np.uint8)
    kernel()(np.ascontiguousarray(frame), memory, h, w, tile, threshold, bits)
    return (bits & 1) != 0, (bits & 2) != 0, (bits & 4) != 0
