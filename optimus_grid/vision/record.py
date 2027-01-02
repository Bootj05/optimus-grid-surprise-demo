"""Refresh recorded comparisons. The short event is a controlled video composite."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import tempfile

import cv2

from .assets import DIGEST, SAMPLE, SAMPLE_DIGEST, checksum
from .detector import NanoDet
from .source import frames
from .stream import stream


def pulse_clip(path):
    # A two-frame appearance between two stable plateaus. No labels in the stream.
    source = frames(SAMPLE, 43)
    background = next(source).image
    for frame in source:
        pass
    flash = background.copy()
    flash[210:355, 548:633] = frame.image[210:355, 548:633]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"FFV1"), 20, (768, 576))
    if not writer.isOpened():
        raise RuntimeError("FFV1 encoder required")
    try:
        for i in range(60):
            writer.write(flash if i in (3, 4) else background)
    finally:
        writer.release()


def capture(path, detector):
    data = {"images": [], "runs": {}, "sha256": checksum(path), "weights": DIGEST}
    for delay in (0, 500):
        rows = []
        for packet in stream(path, 60, detector, delay, previews=True, native=True, preview_width=352):
            if packet["type"] == "summary":
                data["runs"][str(delay)] = {"frames": rows, "summary": packet}
                print(path.name, delay, packet["stats"], packet["attention_p99_ms"])
                continue
            if packet["last"]:
                packet["last"].pop("image")
            images = [packet.pop("camera"), packet.pop("model")]
            if delay == 0:
                data["images"].append(images)
            elif images != data["images"][packet["index"]]:
                raise RuntimeError("Attention or model changed under load.")
            rows.append(packet)
    if len(data["images"]) != 60:
        raise RuntimeError("Unexpected number of frames.")
    return data


def pack(data):
    # Intern duplicate thumbnails. An unchanged picture needs only one entry.
    for take in data.values():
        unique = {}
        take["images"] = [[unique.setdefault(img, len(unique)) for img in pair] for pair in take["images"]]
        take["pool"] = list(unique)
    packed = gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    target = Path("web/take.json.gz")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        path = Path(tmp, "take.json.gz")
        path.write_bytes(packed)
        path.replace(target)
    print(target, len(packed))


def record():
    if checksum(SAMPLE) != SAMPLE_DIGEST:
        raise ValueError("Unexpected video for the demo.")
    cv2.setNumThreads(1)
    detector = NanoDet()
    path = SAMPLE.parent / "pulse.avi"
    pulse_clip(path)
    pack({"street": capture(SAMPLE, detector), "pulse": capture(path, detector)})


if __name__ == "__main__":
    record()
