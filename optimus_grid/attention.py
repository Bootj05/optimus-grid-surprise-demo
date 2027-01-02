"""Full-field preselection: all image cells enter a cheap attention stage.

The layer emits spatial priorities before semantic analysis. It can be used
without any analyzer. 'Urgent' means strong visual contrast in this model,
not an established physical hazard or a real-time motor-control interrupt.
"""

from __future__ import annotations

from statistics import median
from time import perf_counter_ns

from .core import AttentionRegion, AttentionSignal, Config, Grid, Observation, translate_grid

MAX_EXPOSURE_COMPENSATION = 0.25


class FullFieldAttention:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._previous: Grid | None = None
        self._last_index = -1
        self.last_prediction: Grid | None = None
        self.last_changed: tuple[tuple[int, int], ...] = ()

    def process(self, observation: Observation, reference: Grid | None = None) -> AttentionSignal:
        started = perf_counter_ns()
        cfg = self.config
        actual = observation.values
        if len(actual) != cfg.height or len(actual[0]) != cfg.width:
            raise ValueError("observation shape does not match config")
        if observation.index != self._last_index + 1:
            raise ValueError("observations must start at zero and be consecutive")
        self._last_index = observation.index
        if self._previous is None:
            self._previous = actual
            self.last_prediction = actual
            self.last_changed = ()
            region = AttentionRegion(0, 0, cfg.width, cfg.height, 0.0, 0)
            return AttentionSignal("notice", False, (region,), (perf_counter_ns() - started) / 1_000_000, "bootstrap")

        # Sentinel supplies its maintained visual model. Standalone use can
        # fall back to the preceding complete observation.
        predicted = self._previous if reference is None else reference
        if observation.shift != (0, 0):
            predicted = translate_grid(predicted, *observation.shift)

        # A small evenly spaced sample estimates common brightness movement;
        # the subsequent surprise pass still checks EVERY cell.
        total = cfg.width * cfg.height
        stride = max(1, math_ceil_div(total, 128))
        exposure = median(actual[i // cfg.width][i % cfg.width] - predicted[i // cfg.width][i % cfg.width]
                          for i in range(0, total, stride))
        corrected = max(0.02, 3 * cfg.noise) < abs(exposure) <= MAX_EXPOSURE_COMPENSATION
        if corrected:
            predicted = tuple(tuple(max(0.0, min(1.0, value + exposure)) for value in row) for row in predicted)

        # Each tile retains its maximum residual, so a one-cell change cannot
        # disappear through averaging. Tile positions are image coordinates.
        tile_stats: dict[tuple[int, int], list[float | int]] = {}
        changed = []
        for y, row in enumerate(actual):
            for x, value in enumerate(row):
                residual = abs(value - predicted[y][x])
                if residual > cfg.threshold:
                    changed.append((x, y))
                    origin = (x // cfg.tile_size * cfg.tile_size, y // cfg.tile_size * cfg.tile_size)
                    tile = tile_stats.setdefault(origin, [0.0, 0])
                    tile[0] = max(tile[0], residual)
                    tile[1] += 1

        regions = tuple(AttentionRegion(x, y, min(cfg.tile_size, cfg.width - x),
                                        min(cfg.tile_size, cfg.height - y), float(score), int(count))
                        for (x, y), (score, count) in sorted(tile_stats.items(), key=lambda item: (-item[1][0], item[0][1], item[0][0])))
        urgent = bool(regions) and max(region.score for region in regions) >= cfg.urgent_threshold
        level = "urgent" if urgent else "notice" if regions else "none"
        if regions:
            reason = "global_change" if abs(exposure) > MAX_EXPOSURE_COMPENSATION else "strong_change" if urgent else "local_change"
        else:
            reason = "exposure_compensated" if corrected else "stable"
        self.last_prediction = predicted
        self.last_changed = tuple(changed)
        # Sensory memory evolves regardless of whether an expensive analyzer
        # is available; it is separate from semantic interpretation.
        self._previous = actual
        elapsed_ms = (perf_counter_ns() - started) / 1_000_000
        return AttentionSignal(level, urgent, regions, elapsed_ms, reason)


def math_ceil_div(value: int, divisor: int) -> int:
    return (value + divisor - 1) // divisor
