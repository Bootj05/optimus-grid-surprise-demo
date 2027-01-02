"""Three motion hypotheses per track, one shared pool of model-tile probes.

Nothing in this module can mark an object as observed except a detector result.
Indices, coordinates and budgets use the source frame, not the worker's clock.
"""

from __future__ import annotations

from heapq import heapify, heappop, heappush
from math import exp, hypot, isfinite, log

import cv2

from .tracks import TrackMemory


class Allowance:
    """Token bucket in media time. Charge at submission, including dropped work."""

    def __init__(self, hz=5., limit=None):
        if not isfinite(hz) or hz <= 0 or (limit is not None and (not isinstance(limit, int) or limit < 0)):
            raise ValueError("invalid recognition budget")
        self.hz, self.limit = hz, limit
        self.left = 2.
        self.last = None
        self.used = self.denied = 0

    def request(self, ms):
        if self.last is not None:
            self.left = min(2., self.left + (ms-self.last)*self.hz/1000)
        self.last = ms
        if self.left < 1-1e-9 or (self.limit is not None and self.used >= self.limit):
            self.denied += 1
            return False
        self.used += 1
        self.left -= 1
        return True


def paths(row, seconds):
    """Continue, decelerate to rest, or reverse after travelling about 1.6 widths."""
    x, y = row["hold"]
    vx, vy = row["velocity"]
    size = max(row["size"]) / exp(min(.6, max(-.6, (row["growth"] or 0.) * row["age_ms"]/1000)))
    turn = max(.35, min(.85, 1.6*size / max(1., hypot(vx, vy))))
    brake = min(seconds, .9)
    for name, distance, speed in (
        ("go", seconds, 1.),
        ("stop", brake*(1-brake/1.8), 1-brake/.9),
        ("return", seconds-1.85*max(0., seconds-turn), 1. if seconds <= turn else -.85),
    ):
        yield name, [round(x+distance*vx, 2), round(y+distance*vy, 2)], speed


def consequence(row, point, width, height):
    """A configurable task would replace this image-space corridor heuristic."""
    x, y = point
    extent = max(row["size"])
    alignment = max(0., 1-abs(x-width/2)/(.32*width+extent/2))
    low = min(1., max(0., (y+.5*extent)/height))
    growth = min(1., max(0., (row["growth"] or 0.)*2))
    return min(1., alignment*low**2*.65 + growth*.2 + min(.3, extent/height*.8))


def hypotheses(row, width, height, evidence, *, flat=False):
    age = row["age_ms"]/1000
    loss = min(1., age/1.3)
    priors = (1-.57*loss, .30*loss, .27*loss)
    raw = [max(.025, p)*exp(v) for p, v in zip(priors, evidence)]
    total = sum(raw)
    weights = [v/total for v in raw]
    entropy = -sum(p*log(p) for p in weights)/log(3)
    uncertainty = .55*entropy + .25*loss + .2*min(1., row["radius"]/max(row["size"]))
    for p, (mode, now, speed), (_, future, _) in zip(weights, paths(row, age), paths(row, age+.35)):
        impact = consequence(row, future, width, height)
        # Keep a scouting share even for a low-probability high-consequence path.
        priority = (.15+p)*(.22+uncertainty)*(.65 if flat else .15+impact)
        yield dict(id=row["id"], source=row["source"], mode=mode, center=now, future=future,
                   speed=speed, weight=round(p, 4), uncertainty=round(uncertainty, 4),
                   consequence=round(impact, 4), priority=round(priority, 5), tiles=[], support=0.)


def allocate(plan, changed, tile, count):
    """Weighted fair sharing. Overlapping hypotheses pay once per physical tile."""
    rows, cols = changed.shape
    queue = [(-p["priority"], i) for i, p in enumerate(plan)]
    heapify(queue)
    taken = set()
    while queue and len(taken) < count:
        _, i = heappop(queue)
        path = plan[i]
        x, y = (v/tile for v in path["center"])
        ix, iy = int(x//1), int(y//1)
        best = None
        for r in range(max(0, iy-2), min(rows, iy+3)):
            for c in range(max(0, ix-2), min(cols, ix+3)):
                key = r*cols+c
                if key in taken:
                    continue
                distance = (r+.5-y)**2+(c+.5-x)**2
                value = distance - (1.3 if changed[r, c] else 0.)
                if best is None or value < best[0]:
                    best = (value, key)
        if best is not None:
            taken.add(best[1])
            path["tiles"].append(best[1])
            heappush(queue, (-path["priority"]/(1+len(path["tiles"])), i))


def swatch(snapshot, track):
    """Central patch of a measured box, stored as two small BGR tuples."""
    x, y = int(track.x), int(track.y)
    d = max(1, int(min(track.w, track.h)*.14))
    patch = snapshot.image()[max(0, y-d):y+d+1, max(0, x-d):x+d+1]
    if not patch.size:
        return None
    color = cv2.mean(patch)[:3]
    return tuple(c-52 for c in color), tuple(c+52 for c in color)


class ScenarioMemory(TrackMemory):
    """Plan after the early signal. Run bounded probes before issuing a snapshot."""

    def __init__(self, tiles=12, hz=5., limit=None, *, slots=None, flat=False, **kwargs):
        super().__init__(**kwargs)
        if not isinstance(tiles, int) or not 1 <= tiles <= 128:
            raise ValueError("choose 1 to 128 model tiles")
        self.budget = Allowance(hz, limit)
        # Offline matched-slot control only. Values are 0.4 request reasons.
        self.slots, self.flat = slots, flat
        self.tiles, self.probes = tiles, 0
        self.plan = []
        self.evidence, self.colors, self.pending = {}, {}, {}

    def _plan(self, grid, signal):
        h, w = grid.image.shape[:2]
        rows = super().view()
        self.plan = [branch for row in rows for branch in hypotheses(
            row, w, h, self.evidence.get(row["id"], (0., 0., 0.)), flat=self.flat)]
        allocate(self.plan, signal.changed, grid.tile, self.tiles)
        for i, row in enumerate(rows):
            key = row["id"]
            group = self.plan[3*i:3*i+3]
            samples = []
            for branch in group:
                for idx in branch["tiles"]:
                    r, c = divmod(idx, signal.changed.shape[1])
                    a, b = c*grid.tile, r*grid.tile
                    patch = grid.image[b:b+grid.tile, a:a+grid.tile]
                    self.probes += 1
                    if self.colors.get(key):
                        mask = cv2.inRange(patch, *self.colors[key])
                        strength = min(1., cv2.countNonZero(mask)/(.35*mask.size))
                        if strength and signal.changed[r, c]:
                            samples.append((a+patch.shape[1]/2, b+patch.shape[0]/2, strength))
            # Credit nearby paths of the same track even when their tiles overlap.
            # Occlusion alone is not negative evidence against an unprobed path.
            for branch in group:
                x, y = branch["center"]
                sigma = max(grid.tile, .55*max(row["size"]))
                branch["support"] = round(max((v*exp(-.5*((a-x)**2+(b-y)**2)/sigma**2)
                                               for a, b, v in samples), default=0.), 4)
            values = [b["support"] for b in group]
            old = self.evidence.get(key, (0., 0., 0.))
            self.evidence[key] = tuple(max(-3., .8*v + 1.4*(s-max(values))) for v, s in zip(old, values))

    def step(self, grid, image, pts_ms, on_signal=None):
        self.plan = []
        update = grid.step(image, pts_ms, on_signal, forecast=self._forecast, defer=True)
        for state in (self.colors, self.evidence):
            for key in state.keys()-self.tracks.keys():
                del state[key]
        for index in self.pending.keys()-self.poses.keys():
            del self.pending[index]
        self._plan(grid, update.signal)
        if grid.frontend is not None:
            # Only a completed frame can arm the *next* comparison.
            grid.frontend.arm([i for path in self.plan for i in path["tiles"]])
        reason = update.reason
        if self.slots is not None:
            reason = self.slots.get(self.index)
        else:
            elapsed = self.ms-grid.last_request
            priority = max((p["priority"]*(1+p["support"]) for p in self.plan), default=0.)
            if reason is None and priority and elapsed >= max(100, 265-240*priority):
                if any(p["support"] or self.ms-self.tracks[p["id"]].ms >= 450 for p in self.plan):
                    reason = "recheck"
            if reason and not self.budget.request(self.ms):
                reason = None
        if reason:
            self.pending[self.index] = {key: tuple(p for p in self.plan if p["id"] == key)
                                        for key in self.tracks}
        return grid.issue(update.signal, update.imported, reason, update.motion)

    def _match(self, track, origin, dt, cx, cy, scale):
        normal = super()._match(track, origin, dt, cx, cy, scale)
        if normal is not None or dt < .45 or track.hits < 3 or not .72 <= scale <= 1.4:
            return normal
        # A late result must never borrow a later frame's evidence. Likewise a
        # plan invalidated by an intervening measurement cannot extend the gate.
        group = self.pending.get(self.last_source, {}).get(track.id, ())
        x, y, w, h, vx, vy, radius = origin
        best = None
        for path in group:
            if path["source"] != track.frame or path["mode"] == "go" or path["support"] < .12:
                continue
            distance = hypot(cx-path["center"][0], cy-path["center"][1])
            gate = max(w, h)*.85
            if distance > gate:
                continue
            cost = .35 + distance/gate + .2*(1-path["weight"])
            if best is None or cost < best[0]:
                a, b = path["speed"]*vx, path["speed"]*vy
                best = cost, (cx-a*dt, cy-b*dt, w, h, a, b, radius), distance
        return best

    def observe(self, snapshot, detections):
        if not super().observe(snapshot, detections):
            return False
        for track in self.tracks.values():
            if track.frame == snapshot.index:
                self.colors[track.id] = swatch(snapshot, track)
                self.evidence.pop(track.id, None)
        self.pending.pop(snapshot.index, None)
        return True

    def view(self):
        rows = super().view()
        for row in rows:
            options = [p for p in self.plan if p["id"] == row["id"] and p["source"] == row["source"]]
            if options and not row["observed"]:
                best = max(options, key=lambda p: p["weight"])
                row.update(center=best["center"], mode=best["mode"])
        return rows
