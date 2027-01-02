"""Full-resolution preselection and immutable, versioned BGR memory for video."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np

from .motion import Motion, predict


@dataclass(frozen=True)
class Snapshot:
    index: int
    pts_ms: float
    width: int
    height: int
    tile: int
    pixels: bytes
    revisions: bytes

    def image(self) -> np.ndarray:
        # A view of immutable model bytes, never a camera or working buffer.
        return np.frombuffer(self.pixels, np.uint8).reshape(self.height, self.width, 3)


@dataclass(frozen=True)
class Signal:
    changed: np.ndarray
    strong: np.ndarray
    onset: bool
    revealed: np.ndarray | None = None
    unexpected: tuple[int, ...] = ()


@dataclass(frozen=True)
class Update:
    signal: Signal
    imported: np.ndarray
    reason: str | None
    snapshot: Snapshot | None
    motion: Motion | None = None


class VideoGrid:
    """One writer. Refresh and recognition run on separate clocks in media time."""

    def __init__(self, tile=24, threshold=38, refresh_ms=1200, interval_ms=300, native=False, motion=False,
                 packed=False, frontend=None):
        if not 4 <= tile <= 256 or not 1 <= threshold <= 255 or refresh_ms <= 0 or interval_ms < 0:
            raise ValueError("invalid video grid settings")
        self.motion = motion
        self.packed = packed
        if frontend is not None and native:
            raise ValueError("use a single tile scanner")
        self.frontend = frontend
        self.native = native
        if native:
            from .native import kernel
            kernel()
        self.tile = tile
        self.threshold = threshold
        self.refresh_ms = refresh_ms
        self.interval_ms = interval_ms
        self.image = None
        self.index = -1
        self.pts_ms = -1.0
        self.last_request = -float("inf")
        self.dirty = False

    def _init(self, frame):
        h, w = frame.shape[:2]
        self.image = np.zeros(frame.shape, np.uint8)
        self.x = np.r_[np.arange(0, w, self.tile), w]
        self.y = np.r_[np.arange(0, h, self.tile), h]
        shape = (len(self.y) - 1, len(self.x) - 1)
        self.areas = np.outer(np.diff(self.y), np.diff(self.x))
        self.revisions = np.zeros(shape, np.int32)
        self.imported_ms = np.zeros(shape, np.float64)
        self.previous = np.zeros(shape, bool)

    def _counts(self, binary):
        # Integrate at sensor resolution. Partial edge tiles keep their true area.
        table = cv2.integral(binary)[np.ix_(self.y, self.x)]
        return np.diff(np.diff(table, axis=0), axis=1) // 255

    def _compare_python(self, frame, expected):
        # Compare all three channels before any preview or detector resize.
        b, g, r = cv2.split(cv2.absdiff(frame, expected))
        peak = cv2.max(cv2.max(b, g), r)
        changed = self._counts(cv2.threshold(peak, self.threshold - 1, 255, cv2.THRESH_BINARY)[1])
        strong = self._counts(cv2.threshold(peak, 127, 255, cv2.THRESH_BINARY)[1])
        # Keep a single high-contrast pixel visible, require support for urgency.
        active = (changed >= np.minimum(4, self.areas)) | (strong > 0)
        urgent = strong >= 4
        return active, urgent, self._counts(cv2.threshold(peak, 0, 255, cv2.THRESH_BINARY)[1]) > 0

    def _compare(self, frame):
        expected, valid, motion = self.image, None, None
        if self.motion:
            expected, valid, motion = predict(self.image, frame, self.packed)
        if self.frontend is not None:
            active, urgent, modified = self.frontend.scan(frame, expected, self.tile, self.threshold)
        elif self.native:
            from .native import scan
            active, urgent, modified = scan(frame, expected, self.tile, self.threshold)
        else:
            active, urgent, modified = self._compare_python(frame, expected)
        previous = self.previous
        revealed = None
        if valid is not None:
            revealed = self._counts((~valid).astype(np.uint8) * 255) > 0
            h, w = valid.shape
            if self.packed:
                old = cv2.resize(previous.astype(np.uint8), None, fx=self.tile, fy=self.tile,
                                 interpolation=cv2.INTER_NEAREST)[:h, :w]
            else:
                old = previous.repeat(self.tile, 0).repeat(self.tile, 1)[:h, :w].astype(np.uint8)
            aligned = cv2.warpPerspective(old, motion.matrix,
                                          (w, h), flags=cv2.INTER_NEAREST)
            previous = self._counts(aligned * 255) > 0
        near = cv2.dilate(previous.astype(np.uint8), None).astype(bool)
        onset = bool(np.any(urgent & ~near))
        return Signal(active, urgent, onset, revealed), modified, motion

    def _write(self, frame, selected, modified):
        revised = selected if modified is None else selected & modified
        self.revisions[revised] += 1
        self.imported_ms[selected] = self.pts_ms
        if selected.all():
            np.copyto(self.image, frame)
        elif selected.any():
            mask = selected.repeat(self.tile, 0).repeat(self.tile, 1)
            cv2.copyTo(frame, mask[:frame.shape[0], :frame.shape[1]].astype(np.uint8), self.image)

    def freeze(self) -> Snapshot:
        h, w = self.image.shape[:2]
        return Snapshot(self.index, self.pts_ms, w, h, self.tile,
                        self.image.tobytes(), self.revisions.tobytes())

    def step(self, frame: np.ndarray, pts_ms: float,
             on_signal: Callable[[Signal], None] | None = None, *,
             forecast: Callable | None = None, defer=False) -> Update:
        if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8 or not frame.size:
            raise ValueError("expected an 8-bit BGR image")
        if not np.isfinite(pts_ms) or pts_ms < 0 or pts_ms <= self.pts_ms:
            raise ValueError("timestamps must be strictly increasing")
        if self.image is None:
            self._init(frame)
        elif frame.shape != self.image.shape:
            raise ValueError("video resolution changed")
        self.index += 1
        self.pts_ms = pts_ms
        motion = None
        if self.index == 0:
            signal = Signal(self.previous.copy(), self.previous.copy(), False)
            modified = None
        else:
            signal, modified, motion = self._compare(frame)
        if forecast is not None:
            regions = forecast(self.index, pts_ms, motion, signal, self.tile)
            if regions:
                signal = Signal(signal.changed, signal.strong, signal.onset, signal.revealed, regions)
        if on_signal is not None:
            on_signal(signal)
        self.previous = signal.changed.copy()
        # One tile of context reduces seams at edges of moving objects.
        selection = cv2.dilate(signal.changed.astype(np.uint8), None).astype(bool)
        selection |= (pts_ms - self.imported_ms >= self.refresh_ms)
        # Repeatedly resampling memory smears edges and lies about tile age.
        # Rebase from the camera after a warp or exposure correction. Revisions
        # are conservative because old coordinates or content no longer apply.
        if motion and (motion.moved or motion.offset):
            modified = None
        if modified is None or selection.mean() >= 0.6:
            selection.fill(True)
        self._write(frame, selection, modified)
        self.dirty |= bool(signal.changed.any() or (signal.revealed is not None and signal.revealed.any()))
        elapsed = pts_ms - self.last_request
        reason = None
        if self.index == 0:
            reason = "bootstrap"
        elif signal.onset:
            reason = "onset"
        elif signal.unexpected:
            reason = "surprise"
        elif self.dirty and elapsed >= self.interval_ms:
            reason = "change"
        elif elapsed >= 1000:
            reason = "periodic"
        if defer:
            return Update(signal, selection, reason, None, motion)
        return self.issue(signal, selection, reason, motion)

    def issue(self, signal, selection, reason, motion):
        """Freeze only authorised work. A denied request leaves the dirty bit set."""
        pts_ms = self.pts_ms
        # An extra surprise snapshot must not postpone the next scheduled check.
        if reason and reason != "surprise":
            self.last_request = pts_ms
            self.dirty = False
        return Update(signal, selection, reason, self.freeze() if reason else None, motion)

    def recheck(self, update: Update):
        """Schedule one ordinary review without changing the early signal."""
        if update.reason is not None:
            return update
        self.last_request = self.pts_ms
        self.dirty = False
        return Update(update.signal, update.imported, "recheck", self.freeze(), update.motion)

    def current(self, snapshot: Snapshot, box: tuple[int, int, int, int]) -> bool:
        """Check the content revision of each tile touched by a half-open box."""
        x1, y1, x2, y2 = box
        tile = self.tile
        if not (0 <= x1 < x2 <= snapshot.width and 0 <= y1 < y2 <= snapshot.height):
            return False
        region = np.s_[y1 // tile:(y2 - 1) // tile + 1, x1 // tile:(x2 - 1) // tile + 1]
        old = np.frombuffer(snapshot.revisions, np.int32).reshape(self.revisions.shape)
        return bool(np.array_equal(old[region], self.revisions[region]))
