"""Fixture-specific detector. No simulation state, trajectory or scene parameters."""

import cv2
import numpy as np

from ..vision.detector import Detection
from ..vision.grid import Snapshot


def orange(snapshot: Snapshot):
    """Recognize sufficiently complete round orange objects from model pixels."""
    if not isinstance(snapshot, Snapshot):
        raise TypeError("recognition requires an immutable model snapshot")
    hsv = cv2.cvtColor(snapshot.image(), cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (4, 115, 115), (15, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        fill = cv2.contourArea(contour)/(w*h)
        if min(w, h) >= 12 and .79 <= w/h <= 1.33 and .60 <= fill <= .90:
            found.append(Detection("ball", round(fill, 4), (x, y, x+w, y+h)))
    return tuple(found)
