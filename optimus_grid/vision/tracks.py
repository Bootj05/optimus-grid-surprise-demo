"""Short-lived image tracks. All updates use the detector's source clock."""

from __future__ import annotations

from dataclasses import dataclass
from math import exp, hypot, log, sqrt

import cv2
import numpy as np

from .grid import Snapshot


@dataclass(frozen=True)
class Track:
    id: int
    label: str
    frame: int
    ms: float
    x: float
    y: float
    w: float
    h: float
    vx: float = 0.
    vy: float = 0.
    growth: float = 0.
    hits: int = 1
    error: float | None = None
    unexpected: bool = False


def _box(detection):
    x, y, x2, y2 = detection.box
    return (x+x2)/2, (y+y2)/2, x2-x, y2-y


def _project(track, matrix, dt):
    # Local Jacobian of the image warp transports size and velocity as well as
    # centre. Its scale is removed before estimating apparent object expansion.
    a, b, z = matrix @ (track.x, track.y, 1)
    if z <= .1:
        return None
    x, y = a/z, b/z
    jac = (matrix[:2, :2] - np.outer([x, y], matrix[2, :2])) / z
    vx, vy = jac @ (track.vx, track.vy)
    w, h = np.linalg.norm(jac, axis=0) * [track.w, track.h]
    if min(w, h) <= 0:
        return None
    radius = max(4., .18 * max(w, h)) + dt * (max(w, h)*.22 + 8 + .12 * hypot(vx, vy))
    return x, y, w, h, vx, vy, radius


class TrackMemory:
    """Bounded pose history for delayed results. A track never owns an image."""

    def __init__(self, ttl_ms=1800, max_tracks=64, max_poses=128):
        if ttl_ms <= 0 or max_tracks < 1 or max_poses < 2:
            raise ValueError("invalid track limits")
        self.ttl_ms, self.capacity, self.max_poses = ttl_ms, max_tracks, max_poses
        self.tracks = {}
        self.poses = {}
        self.stamps = {}
        self.index = self.last_source = -1
        self.ms = -1.
        self.created = self.discarded = 0
        self.alerted = set()

    def advance(self, index, ms, motion=None):
        if index != self.index + 1 or not np.isfinite(ms) or ms < 0 or ms <= self.ms:
            raise ValueError("expected consecutive frames and increasing timestamps")
        self.index, self.ms = index, ms
        while self.poses:
            oldest = next(iter(self.poses))
            if ms-self.stamps[oldest] <= self.ttl_ms and len(self.poses) < self.max_poses:
                break
            self.poses.pop(oldest)
            self.stamps.pop(oldest)
        self.tracks = {k: t for k, t in self.tracks.items() if t.frame in self.poses}
        self.alerted.intersection_update(self.tracks)
        if motion and motion.moved:
            for i, pose in self.poses.items():
                self.poses[i] = motion.matrix @ pose
        self.poses[index] = np.eye(3)
        self.stamps[index] = ms

    def observe(self, snapshot: Snapshot, detections):
        """One-to-one gated association, performed at exposure time, never arrival."""
        if not isinstance(snapshot, Snapshot):
            raise TypeError("track observations require a model snapshot")
        i, ms = snapshot.index, snapshot.pts_ms
        if i <= self.last_source or self.stamps.get(i) != ms:
            self.discarded += 1
            return False
        self.last_source = i
        items = sorted(detections, key=lambda d: -d.confidence)[:self.capacity]
        boxes = [_box(d) for d in items]
        candidates = []
        back = np.linalg.inv(self.poses[i])
        for track in self.tracks.values():
            dt = (ms-track.ms)/1000
            origin = _project(track, back @ self.poses[track.frame], dt)
            if origin is None or dt <= 0:
                continue
            x, y, w, h, vx, vy, radius = origin
            for j, (cx, cy, width, height) in enumerate(boxes):
                if items[j].label != track.label or min(width, height) <= 0:
                    continue
                scale = sqrt((width*height)/(w*h))
                if .52 <= scale <= 1.95:
                    match = self._match(track, origin, dt, cx, cy, scale)
                    if match is not None:
                        cost, estimate, distance = match
                        candidates.append((cost, track.id, j, estimate, distance, scale))
        used, assigned = set(), set()
        for _, key, j, origin, distance, scale in sorted(candidates):
            if key in used or j in assigned:
                continue
            old = self.tracks[key]
            x, y, _, _, vx, vy, radius = origin
            dt = (ms-old.ms)/1000
            cx, cy, w, h = boxes[j]
            # Limit the effect of one very short interval or a noisy box edge.
            alpha = min(1. if old.hits == 1 else .42, dt/.10)
            vx += alpha*((cx-x)/dt-vx)
            vy += alpha*((cy-y)/dt-vy)
            expansion = max(-1., min(1., log(scale)/dt))
            growth = old.growth + alpha*(expansion-old.growth)
            self.tracks[key] = Track(key, old.label, i, ms, cx, cy, w, h, vx, vy, growth, old.hits+1,
                                     distance, bool(old.hits >= 2 and distance > radius))
            self.alerted.discard(key)
            used.add(key)
            assigned.add(j)
        for j, detection in enumerate(items):
            if j in assigned or min(boxes[j][2:]) <= 0:
                continue
            if len(self.tracks) >= self.capacity:
                # A current observation takes priority over an old prediction.
                stale = [t for t in self.tracks.values() if t.frame < i]
                if not stale:
                    break
                del self.tracks[min(stale, key=lambda t: (t.ms, t.hits)).id]
            self.created += 1
            self.tracks[self.created] = Track(self.created, detection.label, i, ms, *boxes[j])
        return True

    def _match(self, track, origin, dt, cx, cy, scale):
        x, y, w, h, vx, vy, radius = origin
        distance = hypot(cx-x-vx*dt, cy-y-vy*dt)
        gate = max(w, h) * (1.5 if track.hits < 2 else 1.) + radius
        if distance <= gate:
            cost = distance/gate + .35*abs(log(scale)-track.growth*dt)
            return cost, origin, distance
        return None

    def view(self):
        rows = []
        for track in self.tracks.values():
            age = self.ms-track.ms
            dt = age/1000
            pose = _project(track, self.poses[track.frame], dt)
            if pose is None:
                continue
            x, y, w, h, vx, vy, radius = pose
            scale = exp(min(.6, max(-.6, dt*track.growth)))
            rows.append(dict(
                id=track.id, label=track.label, source=track.frame, hits=track.hits,
                age_ms=round(age, 2), observed=track.frame == self.index,
                center=[round(float(v), 2) for v in (x+vx*dt, y+vy*dt)],
                hold=[round(float(v), 2) for v in (x, y)],
                size=[round(float(v*scale), 2) for v in (w, h)],
                velocity=[round(float(v), 2) for v in (vx, vy)],
                radius=round(float(radius), 2), unexpected=track.unexpected,
                innovation=round(track.error, 2) if track.error is not None else None,
                growth=round(track.growth, 4) if track.hits >= 3 else None,
            ))
        return rows

    def _advance_frame(self, index, ms, motion, signal):
        # A failed alignment and a large scene change invalidate the reference
        # plane. Reject delayed observations from before this discontinuity.
        if motion and motion.status == "uncertain" and signal.changed.mean() >= .6:
            self.poses.clear()
            self.stamps.clear()
        self.advance(index, ms, motion)

    def _forecast(self, index, ms, motion, signal, tile):
        """Flag a local return along a lost track, outside every predicted position."""
        self._advance_frame(index, ms, motion, signal)
        if not self.tracks or (motion and motion.status == "uncertain"):
            return ()
        if not any(t.hits >= 3 and ms-t.ms >= 450 and t.id not in self.alerted for t in self.tracks.values()):
            return ()
        if signal.changed.mean() > .15:
            return ()
        iy, ix = np.nonzero(signal.changed)
        x, y = (ix+.5)*tile, (iy+.5)*tile
        eligible = np.ones(len(ix), bool)
        corridors = {}
        for track in self.view():
            a, b = track["center"]
            width = max(track["size"])
            eligible &= np.hypot(x-a, y-b) > track["radius"] + width/2 + tile/2
            if track["hits"] < 3 or track["age_ms"] < 450 or track["id"] in self.alerted:
                continue
            u, v = track["hold"]
            dx, dy = a-u, b-v
            if hypot(dx, dy) < 2*tile:
                continue
            along = np.clip(((x-u)*dx+(y-v)*dy)/(dx*dx+dy*dy), 0, 1)
            corridors[track["id"]] = np.hypot(x-u-along*dx, y-v-along*dy) <= width*.65 + tile
        if not corridors:
            return ()
        region = np.zeros_like(signal.changed, np.uint8)
        mask = eligible & np.logical_or.reduce(list(corridors.values()))
        region[iy[mask], ix[mask]] = 1
        _, labels, stats, _ = cv2.connectedComponentsWithStats(region, connectivity=4)
        cluster = (labels > 0) & (stats[labels, cv2.CC_STAT_AREA] >= 3)
        for key, corridor in corridors.items():
            if cluster[iy[corridor], ix[corridor]].any():
                self.alerted.add(key)
        return tuple(np.flatnonzero(cluster).tolist())

    def step(self, grid, image, pts_ms, on_signal=None, *, feedback=True):
        """Estimate first, publish before import, revisit at a bounded cadence."""
        if not feedback:
            update = grid.step(image, pts_ms, on_signal)
            self._advance_frame(grid.index, grid.pts_ms, update.motion, update.signal)
            return update
        update = grid.step(image, pts_ms, on_signal, forecast=self._forecast)
        if update.reason or self.ms - grid.last_request < 150:
            return update
        for row in self.view():
            if row["hits"] < 2:
                continue
            x, y = row["center"]
            r = row["radius"] + max(row["size"])/2
            h, w = grid.image.shape[:2]
            if x+r < 0 or y+r < 0 or x-r >= w or y-r >= h:
                continue
            tile = grid.tile
            roi = np.s_[max(0, int((y-r)//tile)):int((y+r)//tile)+1,
                        max(0, int((x-r)//tile)):int((x+r)//tile)+1]
            if update.signal.changed[roi].any() or row["age_ms"] >= 450:
                return grid.recheck(update)
        return update
