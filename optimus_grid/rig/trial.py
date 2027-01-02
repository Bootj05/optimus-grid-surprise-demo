"""Paired grid trial. The renderer and labels never enter either perception path."""

from __future__ import annotations

import base64
import gzip
import json
from math import dist
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from ..vision.grid import VideoGrid
from ..vision.tracks import TrackMemory
from .detector import orange
from .world import COUNT, FPS, H, SCENES, W, World


class Observer:
    """A two-argument sensor boundary with no access to the world or its clock."""

    def __init__(self, native=False, feedback=True):
        self.raw = VideoGrid(native=native)
        self.grid = VideoGrid(motion=True, native=native)
        self.memory = TrackMemory()
        self.feedback = feedback

    def step(self, image, pts_ms):
        raw = self.raw.step(image, pts_ms)
        update = self.memory.step(self.grid, image, pts_ms, feedback=self.feedback)
        if update.snapshot is not None:
            self.memory.observe(update.snapshot, orange(update.snapshot))
        motion = update.motion
        return dict(
            raw=np.flatnonzero(raw.signal.changed).tolist(), raw_onset=raw.signal.onset,
            hot=np.flatnonzero(update.signal.changed).tolist(), onset=update.signal.onset,
            fresh=np.flatnonzero(update.signal.revealed).tolist() if update.signal.revealed is not None else [],
            motion=motion.report(image.shape[1], image.shape[0]) if motion else None,
            surprise=update.signal.unexpected, reason=update.reason, tracks=self.memory.view(), imported=int(self.grid.areas[update.imported].sum()),
        )


def grade(row, truth):
    """Attach independent labels only after both decisions. Score latest evidence."""
    center = truth.center
    inside = center and 0 <= center[0] < W and 0 <= center[1] < H
    state = ("empty" if not center else "outside" if not inside else
             "hidden" if not truth.visible else "partial" if truth.visible < .98 else "clear")
    row["truth"] = dict(state=state, center=[round(v, 2) for v in center] if center else None,
                        visible=round(truth.visible, 4), yaw=round(truth.yaw, 5), light=truth.light)
    track = max(row["tracks"], key=lambda t: t["source"], default=None)
    row["error"] = round(dist(center, track["center"]), 2) if inside and track else None
    row["hold_error"] = round(dist(center, track["hold"]), 2) if inside and track else None
    return row


def summarize(rows, n_tiles):
    def typical(values):
        return round(median(values), 2) if values else None

    def confirmed(i):
        return any(t["observed"] for t in rows[i]["tracks"])

    def identity(i):
        return next((t["id"] for t in rows[i]["tracks"] if t["observed"]), None)

    hidden = [i for i, row in enumerate(rows) if row["truth"]["state"] == "hidden"]
    before = after = None
    if hidden:
        before = next((i for i in range(hidden[0]-1, -1, -1) if confirmed(i)), None)
        after = next((i for i in range(hidden[-1]+1, len(rows)) if confirmed(i)), None)
    held = [rows[i] for i in hidden if rows[i]["error"] is not None]
    clear = [i for i, row in enumerate(rows) if row["truth"]["state"] == "clear"]
    growth = [t["growth"] for row in rows for t in row["tracks"]
              if t["observed"] and t["growth"] is not None]
    return dict(
        frames=len(rows), tile_comparisons=(len(rows)-1)*n_tiles,
        raw_active=sum(len(row["raw"]) for row in rows), active=sum(len(row["hot"]) for row in rows),
        raw_onsets=sum(row["raw_onset"] for row in rows), onsets=sum(row["onset"] for row in rows),
        revealed=sum(len(row["fresh"]) for row in rows),
        import_pct=round(100*sum(row["imported"] for row in rows)/(len(rows)*W*H), 2),
        calls=sum(row["reason"] is not None for row in rows),
        surprises=[i for i, row in enumerate(rows) if row["surprise"]],
        rechecks=sum(row["reason"] == "recheck" for row in rows),
        observations=sum(confirmed(i) for i in range(len(rows))),
        fallback=sum(r["motion"]["status"] == "uncertain" for r in rows[1:]),
        light_corrections=sum(bool(r["motion"]["offset"]) for r in rows[1:]),
        hidden_frames=hidden, covered=len(held), hidden_observations=sum(confirmed(i) for i in hidden),
        prediction_median_px=typical([r["error"] for r in held]),
        hold_median_px=typical([r["hold_error"] for r in held]),
        before=before, after=after,
        same_id=identity(before) == identity(after) if None not in (before, after) else None,
        clear_frames=len(clear), clear_within_15px=sum(
            rows[i]["error"] is not None and rows[i]["error"] <= 15 for i in clear),
        growth_samples=len(growth), positive_growth=sum(g > 0 for g in growth),
    )


def run(scene, seed=7, camera=0, native=False, feedback=True, record=None):
    world = World(scene, camera, seed)
    observer = Observer(native, feedback)
    rows = []
    for i in range(COUNT):
        image, truth = world.render(i)
        row = observer.step(image, i*1000/FPS)
        rows.append(grade(row, truth))
        if record:
            record(i, image, row)
    summary = summarize(rows, observer.grid.areas.size)
    return dict(scene=scene, camera=camera, seed=seed, feedback=feedback, **summary)


class Recording:
    """WebP previews are encoded after scoring and never used by the detector."""

    def __init__(self):
        self.images, self.takes = {}, {}

    def add(self, scene, camera):
        take = self.takes.setdefault(scene, {"frames": [{} for _ in range(COUNT)]})

        def save(i, image, row):
            thumb = cv2.resize(image, (320, 180), interpolation=cv2.INTER_AREA) if camera else image
            ok, data = cv2.imencode(".webp", thumb, [cv2.IMWRITE_WEBP_QUALITY, 55 if camera else 66])
            if not ok:
                raise RuntimeError("no WebP encoder available")
            key = self.images.setdefault(base64.b64encode(data).decode("ascii"), len(self.images))
            if camera:
                take["frames"][i]["overhead"] = key
            else:
                take["frames"][i].update(row, image=key)
        return save

    def write(self, path, seed):
        from tempfile import TemporaryDirectory
        payload = dict(version=1, seed=seed, size=[W, H], fps=FPS, tile=24,
                       images=list(self.images), scenes=self.takes)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            out = Path(tmp, "rig.json.gz")
            raw = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
            out.write_bytes(gzip.compress(raw, mtime=0))
            out.replace(path)


def suite(seeds, native=False, recording: Path | None = None, feedback=True):
    if not 1 <= len(seeds) <= 12 or len(set(seeds)) != len(seeds) or not all(0 <= s < 2**31 for s in seeds):
        raise ValueError("Kies 1 tot 12 verschillende seeds van 0 t/m 2147483647.")
    cv2.setNumThreads(1)
    runs = []
    recorder = Recording() if recording else None
    for seed in seeds:
        for scene in SCENES:
            for camera in (0, 1):
                save = recorder.add(scene, camera) if recorder and seed == seeds[0] else None
                row = run(scene, seed, camera, native, feedback, save)
                if save and not camera:
                    recorder.takes[scene]["summary"] = row
                runs.append(row)
                print(f"{scene:10} seed {seed:3}  camera {camera}  "
                      f"actieve tegels {row['raw_active']:5} → {row['active']:5}  "
                      f"analyses {row['calls']:3}  verborgen {row['covered']}/{len(row['hidden_frames'])}", flush=True)
    if recorder:
        recorder.write(recording, seeds[0])
    return dict(kind="motion", schema=1, fps=FPS, size=[W, H], seeds=seeds, native=native,
                opencv=cv2.__version__, numpy=np.__version__, runs=runs)
