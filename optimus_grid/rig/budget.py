"""Paired, synchronous 0.4 / 0.5 trials. Only the evaluator sees labels."""

from __future__ import annotations

from math import dist
import platform
from pathlib import Path
from statistics import median
from time import process_time_ns

import cv2
import numpy as np
import onnxruntime as ort

from ..vision.assets import BIKES, DIGEST, SAMPLE, checksum
from ..vision.benchmark import load_labels, score
from ..vision.detector import NanoDet
from ..vision.forecast import ScenarioMemory
from ..vision.grid import VideoGrid
from ..vision.source import frames
from ..vision.tracks import TrackMemory
from .detector import orange
from .trial import Recording
from .world import COUNT, FPS, W, H, World


MODES = ("v04", "matched", "adaptive")
RESERVES = {"adaptive": .15, "reserve0": 0., "reserve5": .05, "reserve10": .10, "reserve20": .20, "reserve25": .25}
SCENES = ("bounce", "pass", "dual", "stop", "approach", "empty")


class Trial:
    def __init__(self, mode, slots, duration_ms, tiles):
        self.grid = VideoGrid(motion=True, packed=mode != "v04")
        self.memory = TrackMemory()
        if mode in ("matched", "flat"):
            self.memory = ScenarioMemory(tiles, slots=slots, flat=mode == "flat")
        elif mode in RESERVES:
            # Reserve a share of nominal calls (default 15%) for planning. A fixed
            # headroom rule is deliberately independent of the labels and host.
            rate = max(1, (1-RESERVES[mode])*len(slots)-2)*1000/max(1., duration_ms)
            self.memory = ScenarioMemory(tiles, hz=rate, limit=len(slots))
        self.rows, self.observations, self.cost = [], [], []
        self.elapsed = self.inference = 0

    def step(self, image, ms, detector):
        start = process_time_ns()
        update = self.memory.step(self.grid, image, ms)
        snap = update.snapshot
        if snap:
            begin = process_time_ns()
            found = detector(snap)
            self.inference += process_time_ns()-begin
            self.memory.observe(snap, found)
        self.elapsed += process_time_ns()-start
        self.cost.append(self.elapsed)
        # Serialization, evaluation, visualization and decode are outside timing.
        if snap:
            self.observations.append((snap.index, ms, found))
        self.rows.append(dict(reason=update.reason, surprise=bool(update.signal.unexpected),
                              calls=len(self.observations), tracks=self.memory.view(),
                              plan=getattr(self.memory, "plan", [])))
        return snap

    def metrics(self):
        return dict(calls=len(self.observations), probes=getattr(self.memory, "probes", 0),
                    denied=self.memory.budget.denied if isinstance(self.memory, ScenarioMemory) else 0,
                    surprises=[i for i, row in enumerate(self.rows) if row["surprise"]],
                    cpu_ms=round(self.elapsed/1e6, 3), detector_ms=round(self.inference/1e6, 3))


def paired(samples, detector, tiles=12, repeats=1, flat=False, sweep=False):
    """Get slots with a 0.4 warmup. Rotate the timed order for every frame."""
    pilot = Trial("v04", {}, 0, tiles)
    slots = {}
    for i, (image, ms) in enumerate(samples):
        if pilot.step(image, ms, detector):
            slots[i] = pilot.rows[-1]["reason"]
    modes = (*MODES, "flat") if flat else MODES
    if sweep:
        modes = (*modes, *(name for name in RESERVES if name not in modes))
    runs = {mode: [] for mode in modes}
    for repeat in range(repeats):
        trials = {name: Trial(name, slots, samples[-1][1]-samples[0][1], tiles) for name in modes}
        for i, (image, ms) in enumerate(samples):
            j = (i+repeat) % len(modes)
            snaps = {k: trials[k].step(image, ms, detector) for k in modes[j:]+modes[:j]}
            for name in ("matched", "flat") if flat else ("matched",):
                if snaps["v04"] != snaps[name]:
                    raise RuntimeError(f"Different detector input on matched frame {i}")
        for name, run in trials.items():
            if len(run.observations) > len(slots):
                raise RuntimeError("recognition budget exceeded")
            if name not in RESERVES and [i for i, *_ in run.observations] != list(slots):
                raise RuntimeError("0.4 slot schedule was not reproduced")
            if runs[name] and run.observations != runs[name][0].observations:
                raise RuntimeError("non-reproducible detector results")
            runs[name].append(run)
    report = {}
    # Use the same CPU ceiling as the measured baseline median. Never truncate
    # camera intake. Also report how much would fit if the clock cut us off.
    ceiling = median(r.elapsed for r in runs["v04"])
    for name, trials in runs.items():
        row = trials[0].metrics()
        times = [r.elapsed for r in trials]
        costs = [median(v) for v in zip(*(r.cost for r in trials))]
        row.update(cpu_ms=round(median(times)/1e6, 3), cpu_runs_ms=[round(t/1e6, 3) for t in times],
                   detector_ms=round(median(t.inference for t in trials)/1e6, 3),
                   within_cpu=median(times) <= ceiling, frames_within_cpu=sum(c <= ceiling for c in costs))
        report[name] = row
    return {name: runs[name][0] for name in modes}, report


def evaluate(rows, labels, dual=False):
    """One primary target. A second foreground target never counts for a return."""
    hidden, errors, observations, clear = [], [], {}, []
    for i, (row, label) in enumerate(zip(rows, labels)):
        if not label.center or not (0 <= label.center[0] < W and 0 <= label.center[1] < H):
            continue
        # The foreground ball occupies a distinct depth band. Gate measurements
        # against truth, never pick the best of three predicted coordinates.
        track = max((t for t in row["tracks"] if not dual or t["center"][1] < 205),
                    key=lambda t: t["source"], default=None)
        error = dist(track["center"], label.center) if track else None
        if track and track["observed"] and error < 30:
            observations[i] = track["id"]
        if not label.visible:
            hidden.append(i)
            if error is not None:
                errors.append(error)
        if label.visible >= .98:
            clear.append(error is not None and error <= 15)
    before = after = None
    if hidden:
        before = max((i for i in observations if i < hidden[0]), default=None)
        after = min((i for i in observations if i > hidden[-1]), default=None)
    identity = observations[before] == observations[after] if None not in (before, after) else None
    return dict(before=before, after=after, same_id=identity, hidden=len(hidden), covered=len(errors),
                hidden_observed=sum(i in observations for i in hidden),
                hidden_px=round(median(errors), 2) if errors else None, clear=len(clear), accurate=sum(clear))


def synthetic(scene, seed, tiles, recorder=None):
    world = World(scene, seed=seed)
    images, labels = zip(*(world.render(i) for i in range(COUNT)))
    samples = [(im, i*1000/FPS) for i, im in enumerate(images)]
    runs, report = paired(samples, orange, tiles, flat=scene == "dual")
    for mode, run in runs.items():
        data = report[mode]
        data.update(evaluate(run.rows, labels, scene == "dual"))
        if scene == "dual":
            # Share of probes going to tracks in the foreground band.
            assignments = [(p["center"][1] >= 205, len(p["tiles"])) for r in run.rows for p in r["plan"]]
            data["near_tiles"] = sum(n for near, n in assignments if near)
    if recorder:
        save = recorder.add(scene, 0)
        for i, (image, label) in enumerate(zip(images, labels)):
            center = [round(v, 2) for v in label.center] if label.center else None
            save(i, image, dict(center=center, visible=round(label.visible, 3),
                                **{name: run.rows[i] for name, run in runs.items()}))
        recorder.takes[scene].update(summary=report, tiles=tiles)
    return dict(scene=scene, seed=seed, frames=COUNT, policies=report)


def video(path, limit, labels, detector, tiles, repeats, sweep=False):
    samples = [(f.image, f.pts_ms) for f in frames(path, limit)]
    digest = checksum(path)
    if len(samples) != limit:
        raise ValueError(f"{path.name} ended before frame {limit}")
    runs, report = paired(samples, detector, tiles, repeats, sweep=sweep)
    events = load_labels(Path(labels), digest, limit)
    stamps = [ms for _, ms in samples]
    size = samples[0][0].shape[1::-1]
    for mode, run in runs.items():
        data = report[mode]
        matches = score(events, run.observations, stamps, size, 0)
        data["first_source"] = {m["id"]: m["source"] for m in matches}
        data["hits"] = sum(m["source"] is not None for m in matches)
        data["hits_within_cpu"] = sum(m["source"] is not None and m["source"] < data["frames_within_cpu"]
                                      for m in matches)
        data["requested"] = [i for i, *_ in run.observations]
    return dict(video=path.name, digest=digest, frames=limit, events=len(events), policies=report)


def suite(seeds, tiles=12, repeats=3, record=None, videos=False):
    if not 1 <= len(seeds) <= 12 or len(set(seeds)) != len(seeds) or not all(0 <= s < 2**31 for s in seeds):
        raise ValueError("Kies 1 tot 12 verschillende seeds van 0 t/m 2147483647.")
    if not 1 <= repeats <= 9 or not 1 <= tiles <= 128:
        raise ValueError("Kies 1 t/m 9 herhalingen en 1 t/m 128 tegels.")
    cv2.setNumThreads(1)
    recorder = Recording() if record else None
    results, clips = [], []
    if videos:
        net = NanoDet()
        for path, limit, labels in ((SAMPLE, 96, "crossing"), (BIKES, 160, "bikes")):
            result = video(path, limit, f"docs/vision/{labels}.json", net, tiles, repeats)
            clips.append(result)
            for name, m in result["policies"].items():
                print(f"{path.name} {name} {m['calls']} calls, {m['hits']} hits, {m['cpu_ms']} ms", flush=True)
    for seed in seeds:
        for scene in SCENES:
            row = synthetic(scene, seed, tiles, recorder if seed == seeds[0] else None)
            results.append(row)
            print(scene, seed, [(k, m["calls"], m["same_id"], m["cpu_ms"])
                                for k, m in row["policies"].items()], flush=True)
    if recorder:
        recorder.write(record, seeds[0])
    return dict(kind="forecast", schema=1, seeds=seeds, tile_budget=tiles, fps=FPS, size=[W, H],
                video_repeats=repeats, python=platform.python_version(), machine=platform.machine(),
                opencv=cv2.__version__, numpy=np.__version__, ort=ort.__version__, model=DIGEST if videos else None,
                synthetic=results, clips=clips)
