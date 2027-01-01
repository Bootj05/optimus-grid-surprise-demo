"""Decode local files in presentation order. Keep presentation and wall time separate."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from time import perf_counter, sleep

import cv2
import numpy as np


@dataclass(frozen=True)
class Frame:
    index: int
    pts_ms: float
    image: np.ndarray
    decode_ms: float
    estimated: bool
    lag_ms: float


def frames(path: Path, limit: int, paced: bool = False):
    if not path.is_file() or not 1 <= limit <= 100_000:
        raise ValueError(f"Controleer het lokale videobestand {path} en de framelimiet (1–100000).")
    cap = cv2.VideoCapture(str(path.resolve()), cv2.CAP_FFMPEG,
                           [cv2.CAP_PROP_N_THREADS, 1])
    try:
        if not cap.isOpened():
            raise ValueError(f"Kan {path.name} niet als video openen.")
        fps = cap.get(cv2.CAP_PROP_FPS)
        last_pts = -1
        for index in range(limit):
            before = perf_counter()
            ok, image = cap.read()
            decoded = perf_counter()
            if not ok:
                if index == 0:
                    raise ValueError("Geen leesbare videoframes.")
                break
            if image.shape[0] * image.shape[1] > 4_194_304:
                raise ValueError("Videolab ondersteunt maximaal 4.194.304 pixels per frame.")
            stamp = cap.get(cv2.CAP_PROP_POS_MSEC)
            if index == 0:
                start_pts = stamp if math.isfinite(stamp) and stamp >= 0 else 0
                epoch = decoded
            pts = stamp - start_pts
            estimated = not math.isfinite(pts) or pts < 0 or pts <= last_pts
            if estimated:
                if not math.isfinite(fps) or fps <= 0:
                    raise ValueError("Video heeft geen bruikbare tijdstempels of framerate.")
                pts = last_pts + 1000 / fps if index else 0.0
            if paced:
                if index and pts - last_pts > 5000:
                    raise ValueError("Meer dan 5 s tussen frames. Gebruik vision-bench voor offline analyse.")
                sleep(max(0, epoch + pts / 1000 - perf_counter()))
            last_pts = pts
            lag = max(0, (perf_counter() - epoch) * 1000 - pts) if paced else 0
            yield Frame(index, pts, image, (decoded - before) * 1000, estimated, lag)
    finally:
        cap.release()
