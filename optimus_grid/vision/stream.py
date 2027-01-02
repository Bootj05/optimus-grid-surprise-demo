"""Paced playback. Publish attention immediately, then submit model snapshots."""

from __future__ import annotations

from base64 import b64encode
from dataclasses import asdict
from math import ceil
from time import perf_counter

import cv2
import numpy as np

from .grid import VideoGrid
from .source import frames
from .tracks import TrackMemory
from .worker import Job, Recognizer


def percentile(values, p=99):
    return round(sorted(values)[ceil(len(values) * p / 100) - 1], 3) if values else None


def preview(frame, width=512):
    h, w = frame.shape[:2]
    factor = min(1.0, width / max(h, w))
    if factor < 1:
        frame = cv2.resize(frame, (max(1, round(w * factor)), max(1, round(h * factor))),
                           interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
    if not ok:
        raise RuntimeError("preview encoding failed")
    return b64encode(data).decode("ascii")


def stream(path, limit, detect, delay_ms=0, signal_sink=None, previews=False, stop=None, native=False,
           preview_width=512, motion=False, feedback=False, predict=False, tiles=12, hz=5.):
    """Emit telemetry. A slow network reader must consume via the lossy display channel."""
    motion = motion or feedback or predict
    grid = VideoGrid(native=native, motion=motion, packed=predict)
    if predict:
        from .forecast import ScenarioMemory
        memory = ScenarioMemory(tiles, hz)
    else:
        memory = TrackMemory() if motion else None
    warps = uncertain = exposed = corrections = 0
    surprises = []
    worker = Recognizer(detect, delay_ms)
    times, model_times, lag, latencies = [], [], [], []
    calls, estimated, selected, strong, onsets, busy_frames = 0, 0, 0, 0, 0, 0
    history, recent, result_image = [], None, None
    samples = frames(path, limit, paced=True)

    def publish(signal):
        nonlocal signal_ms
        signal_ms = (perf_counter() - received) * 1000
        if signal_sink is not None and (signal.changed.any() or (
                signal.revealed is not None and signal.revealed.any())):
            signal_sink(frame.index, frame.pts_ms, signal)

    def collect():
        nonlocal recent, result_image
        results, stats = worker.poll()
        for result in results:
            snap = result.job.snapshot
            elapsed = (result.finished - result.job.received) * 1000
            accepted = False
            if result.error is None:
                latencies.append(elapsed)
                if memory is not None:
                    accepted = memory.observe(snap, result.detections)
            history.append({
                "source": snap.index, "pts": round(snap.pts_ms, 2), "seen_at": grid.index,
                "reason": result.job.reason, "error": result.error,
                "queue_ms": round((result.started - result.job.received) * 1000, 2),
                "latency_ms": round(elapsed, 2),
                "boxes": [asdict(d) for d in result.detections],
                "current_on_receipt": [grid.current(snap, d.box) for d in result.detections],
            })
            if memory is not None:
                history[-1].update(tracked=accepted, tracks=memory.view())
            recent = result
            if previews:
                result_image = preview(snap.image(), preview_width)
        return stats

    signal_ms = 0.0
    started = perf_counter()
    try:
        for frame in samples:
            if stop is not None and stop.is_set():
                return
            received = perf_counter()
            if predict:
                update = memory.step(grid, frame.image, frame.pts_ms, publish)
            elif memory is not None:
                update = memory.step(grid, frame.image, frame.pts_ms, publish, feedback=feedback)
            else:
                update = grid.step(frame.image, frame.pts_ms, publish)
            ready_ms = (perf_counter() - received) * 1000
            if update.snapshot is not None:
                worker.submit(Job(update.snapshot, update.reason, received))
                calls += 1
            if memory is not None:
                if update.signal.unexpected:
                    surprises.append(grid.index)
                if update.motion:
                    warps += int(update.motion.moved)
                    uncertain += int(update.motion.status == "uncertain")
                    corrections += int(bool(update.motion.offset))
                if update.signal.revealed is not None:
                    exposed += int(update.signal.revealed.sum())
            stats = collect()
            times.append(signal_ms)
            model_times.append(ready_ms)
            lag.append(frame.lag_ms)
            strong += int(update.signal.strong.any())
            onsets += int(update.signal.onset)
            estimated += int(frame.estimated)
            selected += int(grid.areas[update.imported].sum())
            busy_frames += int(stats["busy"])
            if not previews:
                continue
            h, w = grid.image.shape[:2]
            age = frame.pts_ms - grid.imported_ms
            last = None
            if recent is not None:
                snap = recent.job.snapshot
                last = dict(history[-1], image=result_image,
                            current=[grid.current(snap, d.box) for d in recent.detections])
            yield {
                "type": "frame", "index": grid.index, "pts": round(frame.pts_ms, 2),
                "size": [w, h], "tile": grid.tile, "camera": preview(frame.image, preview_width),
                "model": preview(grid.image, preview_width), "last": last,
                "motion": update.motion.report(w, h) if update.motion else None,
                "forecast": memory.plan if predict else [],
                "tracks": memory.view() if memory is not None else [],
                "revealed": np.flatnonzero(update.signal.revealed).tolist() if update.signal.revealed is not None else [],
                "surprise": update.signal.unexpected,
                "hot": np.flatnonzero(update.signal.changed).tolist(),
                "strong": np.flatnonzero(update.signal.strong).tolist(),
                "age": np.rint(age).astype(int).ravel().tolist(),
                "reason": update.reason, "stats": stats, "high_contrast_frames": strong, "onsets": onsets,
                "import_pct": round(selected * 100 / ((grid.index + 1) * w * h), 1),
                "attention_ms": round(signal_ms, 2), "lag_ms": round(frame.lag_ms, 2),
                "model_ms": round(ready_ms, 2),
            }
        worker.close()
        stats = collect()
        count = grid.index + 1
        yield {
            "type": "summary", "frames": count, "delay_ms": delay_ms, "native": native,
            "forecast": dict(tiles=tiles, hz=hz, probes=memory.probes, denied=memory.budget.denied)
                        if predict else None,
            "motion": dict(feedback=feedback or predict, surprises=surprises, warps=warps, uncertain=uncertain, exposure_corrections=corrections,
                           revealed_tiles=exposed, created=memory.created, discarded=memory.discarded)
                      if memory is not None else None,
            "elapsed_ms": round((perf_counter() - started) * 1000, 2),
            "estimated_timestamps": estimated, "requested": calls, "high_contrast_frames": strong, "onsets": onsets,
            "busy_frames": busy_frames, "stats": stats, "history": history,
            "attention_p99_ms": percentile(times), "attention_max_ms": percentile(times, 100),
            "model_p99_ms": percentile(model_times), "schedule_lag_p99_ms": percentile(lag),
            "recognition_p99_ms": percentile(latencies),
            "import_pct": round(selected * 100 / int(count * grid.areas.sum()), 2),
        }
    finally:
        samples.close()
        worker.close(drain=False)
