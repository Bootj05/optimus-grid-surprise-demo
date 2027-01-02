"""Paired CPU video benchmarks. Labels stay outside the decision path."""

from __future__ import annotations

import json
from pathlib import Path
import platform
from time import perf_counter, process_time

import cv2
import numpy as np
import onnxruntime as ort

from .assets import DIGEST, checksum
from .detector import NanoDet
from .grid import Snapshot, VideoGrid
from .source import frames
from .stream import percentile


def load_labels(path, digest, limit):
    if path is None:
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("sha256") != digest:
        raise ValueError("Labels horen bij een andere video.")
    events = raw.get("events")
    if not isinstance(events, list):
        raise ValueError("Ongeldige lijst met gebeurtenissen.")
    for event in events:
        try:
            a, b = event["start"], event["end"]
            x, y, x2, y2 = event["box"]
            valid = (isinstance(event["label"], str) and isinstance(event["id"], str)
                     and type(a) is int and type(b) is int and 0 <= a <= b < limit
                     and 0 <= x < x2 <= 1 and 0 <= y < y2 <= 1)
        except (KeyError, ValueError, TypeError):
            valid = False
        if not valid:
            raise ValueError("Ongeldig label of label buiten de ingestelde framelimiet.")
    if len({e["id"] for e in events}) != len(events):
        raise ValueError("Gebruik unieke gebeurtenisnamen.")
    return events


def score(events, observations, stamps, size, deadline_ms):
    """First correct label with box centre in the annotated time/space window."""
    w, h = size
    scores = []
    for event in events:
        left, top, right, bottom = event["box"]
        a, b = event["start"], event["end"]
        if b >= len(stamps):
            raise ValueError("Label valt buiten de gelezen videoframes.")
        match = None
        for index, finished, detections in observations:
            if not a <= index <= b:
                continue
            for detection in detections:
                x, y, x2, y2 = detection.box
                if (detection.label == event["label"] and left <= (x + x2) / (2*w) < right
                        and top <= (y + y2) / (2*h) < bottom):
                    match = (index, finished - stamps[a])
                    break
            if match:
                break
        scores.append({"id": event["id"], "source": match[0] if match else None,
                       "delay_ms": round(match[1], 2) if match else None,
                       "on_time": bool(match and match[1] <= deadline_ms)})
    return scores


def _run(path, limit, detector, mode, native, stride=1, phase=0, motion=False):
    # Compile and load before the timed loop. All policies pay decode and snapshot costs.
    grid = VideoGrid(native=native, motion=motion) if mode in ("sentinel", "fresh") else None
    stamps, observations, costs = [], [], []
    last = None
    finish = imported = estimated = 0
    decode_ms = infer_ms = 0.0
    attention = []
    start_cpu = process_time()
    start_wall = perf_counter()
    for frame in frames(path, limit):
        started = perf_counter()
        i, pts, image = frame.index, frame.pts_ms, frame.image
        h, w = image.shape[:2]
        if i and size != (w, h):
            raise ValueError("video resolution changed")
        size = (w, h)
        stamps.append(pts)
        snapshot = None
        if grid is not None:
            update = grid.step(image, pts, lambda s: attention.append((perf_counter() - started) * 1000))
            snapshot = update.snapshot
            if mode == "sentinel":
                imported += int(grid.areas[update.imported].sum())
        if mode != "sentinel":
            # 'fresh' follows exactly the same trigger history as sentinel. It also
            # maintains a fully refreshed memory, never passed a raw camera array.
            if mode == "fresh":
                last = image.copy()
                imported += w * h
                due = snapshot is not None
            elif mode == "difference":
                due = last is None or cv2.norm(image, last, cv2.NORM_INF) >= 38
            else:
                due = i % stride == phase
            if due:
                if mode != "fresh":
                    last = image.copy()
                    imported += w * h
                snapshot = Snapshot(i, pts, w, h, 24, last.tobytes(), b"")
        if snapshot is not None:
            before = perf_counter()
            detections = detector(snapshot)
            infer_ms += (perf_counter() - before) * 1000
        elapsed = (perf_counter() - started) * 1000 + frame.decode_ms
        decode_ms += frame.decode_ms
        estimated += int(frame.estimated)
        costs.append(elapsed)
        # Simulate a serial replay backlog from the measured stage durations.
        finish = max(finish, pts) + elapsed
        if snapshot is not None:
            observations.append((i, finish, detections))
    wall_ms = (perf_counter() - start_wall) * 1000
    cpu_ms = (process_time() - start_cpu) * 1000
    row = dict(policy=mode, stride=stride, phase=phase, frames=len(stamps),
               calls=len(observations), estimated_timestamps=estimated,
               cpu_ms=round(cpu_ms, 2), wall_ms=round(wall_ms, 2),
               decode_ms=round(decode_ms, 2), inference_ms=round(infer_ms, 2),
               processing_p99_ms=percentile(costs), attention_p99_ms=percentile(attention),
               import_pct=round(100 * imported / (w*h*len(stamps)), 2),
               analyses=[i for i, _, _ in observations])
    return row, observations, stamps, size

def compare(path: Path, limit: int, labels: Path | None, deadline: int, native: bool, motion: bool = False):
    if deadline < 1:
        raise ValueError("deadline must be positive")
    digest = checksum(path)
    events = load_labels(labels, digest, limit)
    detector = NanoDet()
    # Initialize the graph outside the benchmark, without peeking at the video.
    detector(Snapshot(0, 0, 416, 416, 24, bytes(416 * 416 * 3), b""))
    plans = [(name, 1, 0) for name in ("full", "sentinel", "fresh", "difference")]
    plans += [("timer", stride, phase) for stride in (2, 3, 4, 8) for phase in range(stride)]
    runs = []
    for mode, stride, phase in plans:
        row, observations, stamps, size = _run(path, limit, detector, mode, native, stride, phase, motion)
        if runs and row["frames"] != runs[0]["frames"]:
            raise RuntimeError("Niet alle strategieën ontvingen hetzelfde aantal frames.")
        scores = score(events, observations, stamps, size, deadline)
        row["events"] = scores
        row["detected"] = sum(s["source"] is not None for s in scores) if events else None
        row["on_time"] = sum(s["on_time"] for s in scores) if events else None
        runs.append(row)
    if runs[1]["analyses"] != runs[2]["analyses"]:
        raise RuntimeError("Trigger histories diverged")
    candidates = []
    for stride in (2, 3, 4, 8):
        rows = [r for r in runs if r["policy"] == "timer" and r["stride"] == stride]
        candidates.append(dict(stride=stride,
                               mean_cpu_ms=round(sum(r["cpu_ms"] for r in rows) / stride, 2),
                               mean_on_time=sum(r["on_time"] for r in rows) / stride if events else None,
                               mean_detected=sum(r["detected"] for r in rows) / stride if events else None))
    eligible = [r for r in candidates if r["mean_cpu_ms"] <= runs[1]["cpu_ms"]]
    return dict(kind="vision-benchmark", video=path.name, sha256=digest, model_sha256=DIGEST,
                opencv=cv2.__version__, onnxruntime=ort.__version__, numpy=np.__version__,
                python=platform.python_version(), machine=platform.machine(), native=native, motion=motion,
                threshold=detector.threshold, size=size, deadline_ms=deadline, labels=events,
                runs=runs, timers=candidates,
                best_timer_within_sentinel_cpu=max(eligible, key=lambda x: (x["mean_on_time"], -x["mean_cpu_ms"]))
                if events and eligible else None)
