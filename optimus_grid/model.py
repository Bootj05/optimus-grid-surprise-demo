"""Explicit visual memory between camera preselection and recognition.

Recognition consumes ModelSnapshot.values, never the incoming Observation.
Only grid-selected regions (or a full refresh) import fresh camera values.
Other cells retain their motion/exposure-corrected prediction and its age.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Sequence

from .core import AttentionRegion, Config, Grid, Observation, translate_grid, validate_grid


@dataclass(frozen=True)
class ModelSnapshot:
    values: Grid
    version: int
    frame_index: int
    updated_cells: int
    max_age_frames: int


class VisualModel:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.snapshot: ModelSnapshot | None = None
        self._last_seen: tuple[tuple[int, ...], ...] | None = None

    @property
    def reference(self) -> Grid | None:
        return self.snapshot.values if self.snapshot is not None else None

    def update(self, observation: Observation, prediction: Grid,
               regions: Sequence[AttentionRegion] | None = None) -> ModelSnapshot:
        """Publish an immutable version; None means full refresh, () no imports."""
        cfg = self.config
        previous_index = -1 if self.snapshot is None else self.snapshot.frame_index
        if observation.index != previous_index + 1:
            raise ValueError("model updates must start at zero and be consecutive")
        predicted = validate_grid(prediction)
        if len(predicted) != cfg.height or len(predicted[0]) != cfg.width:
            raise ValueError("model prediction shape does not match config")
        if len(observation.values) != cfg.height or len(observation.values[0]) != cfg.width:
            raise ValueError("observation shape does not match model")
        if self.snapshot is None and regions is not None:
            raise ValueError("the model needs a full initial observation")
        if regions is None:
            points = {(x, y) for y in range(cfg.height) for x in range(cfg.width)}
        else:
            points = set()
            for region in regions:
                if region.x < 0 or region.y < 0 or region.width <= 0 or region.height <= 0 or region.x + region.width > cfg.width or region.y + region.height > cfg.height:
                    raise ValueError("model update region is outside the image")
                points.update((x, y) for y in range(region.y, region.y + region.height)
                              for x in range(region.x, region.x + region.width))
        values = [list(row) for row in predicted]
        if self._last_seen is None:
            ages = [[observation.index] * cfg.width for _ in range(cfg.height)]
        else:
            shifted_seen = translate_grid(self._last_seen, *observation.shift) if observation.shift != (0, 0) else self._last_seen
            ages = [list(row) for row in shifted_seen]
        for x, y in points:
            values[y][x] = observation.values[y][x]
            ages[y][x] = observation.index
        self._last_seen = tuple(tuple(row) for row in ages)
        version = 1 if self.snapshot is None else self.snapshot.version + 1
        # New rows prevent the model buffer itself from aliasing a camera row.
        snapshot = ModelSnapshot(tuple(tuple(row) for row in values), version, observation.index,
                                 len(points), observation.index - min(min(row) for row in ages))
        self.snapshot = snapshot
        return snapshot
