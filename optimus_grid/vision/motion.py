"""Estimate a dominant image warp from the retained model and one camera frame."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Motion:
    status: str
    matrix: np.ndarray
    support: int = 0
    offset: int = 0

    @property
    def moved(self):
        return self.status == "warped"

    def report(self, width, height):
        x, y = width / 2, height / 2
        a, b, z = self.matrix @ (x, y, 1)
        return dict(status=self.status, dx=round(float(a/z-x), 2), dy=round(float(b/z-y), 2),
                    support=self.support, offset=self.offset)


def _fit(previous, current):
    """Use distributed, bidirectionally consistent optical flow. Reject weak fits."""
    h, w = previous.shape
    identity = np.eye(3)
    fallback = Motion("uncertain", identity)
    if min(h, w) < 48:
        return fallback
    points = cv2.goodFeaturesToTrack(previous, maxCorners=200, qualityLevel=.012,
                                     minDistance=max(6, min(h, w) // 28), blockSize=5)
    if points is None or len(points) < 12:
        return fallback
    # Rough brightness normalization for flow only. Estimate the final correction
    # independently on corresponding, valid pixels after the geometric fit.
    shift = round(cv2.mean(previous)[0] - cv2.mean(current)[0])
    if 4 <= abs(shift) <= 68:
        current = cv2.add(current, shift)
    opts = dict(winSize=(17, 17), maxLevel=2,
                criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 16, .025))
    matched, ok, _ = cv2.calcOpticalFlowPyrLK(previous, current, points, None, **opts)
    reverse, good, _ = cv2.calcOpticalFlowPyrLK(current, previous, matched, None, **opts)
    keep = (ok & good).ravel().astype(bool) & (np.linalg.norm(reverse-points, axis=2).ravel() < 1)
    src, dst = points[keep, 0], matched[keep, 0]
    if len(src) < max(12, .5 * len(points)):
        return fallback
    delta = dst - src
    vector = np.median(delta, axis=0)
    residual = np.linalg.norm(delta - vector, axis=1)
    mask = residual < .29
    if mask.mean() >= .85:
        matrix = identity.copy()
        matrix[:2, 2] = np.median(delta[mask], axis=0)
        # Exact integer shifts should not introduce interpolation noise.
        if np.median(residual) < .07:
            for axis in (0, 1):
                v = matrix[axis, 2]
                if abs(v-round(v)) < .07:
                    matrix[axis, 2] = round(v)
    else:
        matrix, mask = cv2.findHomography(src, dst, cv2.RANSAC, 1.25, maxIters=300)
        if matrix is None or not np.isfinite(matrix).all():
            return fallback
        mask = mask.ravel().astype(bool)
    n = int(mask.sum())
    if n < max(12, .64 * len(src), .45 * len(points)):
        return fallback
    hull = cv2.convexHull(src[mask])
    if cv2.contourArea(hull) < .23 * w * h or np.any(np.ptp(src[mask], axis=0) < [.55*w, .48*h]):
        return fallback
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    warped = cv2.perspectiveTransform(corners[None], matrix)[0]
    if (not cv2.isContourConvex(warped) or not .72 < cv2.contourArea(warped, oriented=True)/(h*w) < 1.35
            or np.any(np.abs(warped-corners) > [.23*w, .23*h])
            or np.any(corners @ matrix[2, :2] + matrix[2, 2] < .6)):
        return fallback
    if np.max(np.abs(warped-corners)) < .13:
        return Motion("still", identity, n)
    return Motion("warped", matrix, n)


def predict(memory, frame, packed=False):
    """Return expected pixels, a validity mask and a previous→current mapping."""
    h, w = frame.shape[:2]
    prev = cv2.cvtColor(memory, cv2.COLOR_BGR2GRAY)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # Frozen or duplicated frames need no optical flow. Colour-only changes
    # still pass through the full BGR comparison downstream.
    if cv2.norm(prev, gray, cv2.NORM_INF) == 0:
        return memory, None, Motion("still", np.eye(3))
    motion = _fit(prev, gray)
    if motion.status == "uncertain":
        return memory, None, motion
    expected, valid = memory, None
    if motion.moved:
        if packed:
            # The opaque alpha channel transports exactly the same coverage
            # as warping a separate white plane with zero border.
            bgra = cv2.cvtColor(memory, cv2.COLOR_BGR2BGRA)
            warped = cv2.warpPerspective(bgra, motion.matrix, (w, h))
            expected = cv2.cvtColor(warped, cv2.COLOR_BGRA2BGR)
            coverage = cv2.extractChannel(warped, 3)
        else:
            expected = cv2.warpPerspective(memory, motion.matrix, (w, h))
            coverage = cv2.warpPerspective(np.full((h, w), 255, np.uint8), motion.matrix, (w, h))
        valid = coverage == 255
    diff = gray[::6, ::6].astype(np.int16) - cv2.cvtColor(expected[::6, ::6], cv2.COLOR_BGR2GRAY)
    if valid is not None:
        diff = diff[valid[::6, ::6]]
    offset = int(np.median(diff)) if diff.size else 0
    if 5 <= abs(offset) <= 60 and np.mean(np.abs(diff-offset) <= 8) >= .65:
        expected = cv2.add(expected, (offset, offset, offset, 0))
        motion = Motion(motion.status, motion.matrix, motion.support, offset)
    if valid is not None:
        # Never count the warp's black border as an object. New pixels have their
        # own tile mask, enter memory immediately and schedule a normal check.
        cv2.copyTo(frame, (~valid).astype(np.uint8), expected)
        integer = np.eye(3)
        integer[:2, 2] = np.rint(motion.matrix[:2, 2])
        if not np.array_equal(integer, motion.matrix):
            # One-pixel registration tolerance at interpolated edges. Constrain
            # expected colours to the local envelope, never blur the actual frame.
            lo = cv2.erode(expected, None)
            hi = cv2.dilate(expected, None)
            expected = cv2.max(lo, cv2.min(hi, frame))
    return expected, valid, motion
