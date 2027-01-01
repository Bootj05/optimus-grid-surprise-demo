"""Validated data contracts. Observations deliberately contain no ground truth."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Iterable, Sequence

Coordinate = tuple[int, int]
Grid = tuple[tuple[float, ...], ...]
Sample = tuple[int, int, float]


def positive_integer(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def finite_number(value: float, name: str, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number >= {minimum}")
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f"{name} must be a finite number >= {minimum}")
    return float(value)


@dataclass(frozen=True)
class Config:
    width: int = 30
    height: int = 20
    frames: int = 180
    step: int = 3
    threshold: float = 0.18
    refresh_frames: int = 30
    dt_ms: float = 50.0
    noise: float = 0.01
    seed: int = 7
    scenario: str = "mixed"
    heavy_cost_ms: float = 10.0
    comparison_cost_us: float = 0.5
    tile_size: int = 6
    urgent_threshold: float = 0.5

    def __post_init__(self) -> None:
        for name in ("width", "height", "frames", "step", "refresh_frames", "tile_size"):
            positive_integer(getattr(self, name), name)
        if self.width > 128 or self.height > 128:
            raise ValueError("width and height must be <= 128")
        if self.frames > 5000 or self.step > 128 or self.tile_size > 128:
            raise ValueError("frames must be <= 5000; step and tile_size must be <= 128")
        if self.width * self.height * self.frames > 8_000_000:
            raise ValueError("experiment exceeds the 8,000,000 cell-frame limit")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed must be an integer")
        for name in ("threshold", "noise", "heavy_cost_ms", "comparison_cost_us", "urgent_threshold"):
            finite_number(getattr(self, name), name)
        finite_number(self.dt_ms, "dt_ms", minimum=0.001)
        if self.threshold > 1 or self.urgent_threshold > 1 or self.noise > 0.25:
            raise ValueError("threshold and urgent_threshold must be <= 1 and noise <= 0.25")
        if self.heavy_cost_ms > 1_000_000 or self.comparison_cost_us > 1_000_000:
            raise ValueError("modeled costs must be <= 1,000,000")
        if not isinstance(self.scenario, str) or not self.scenario:
            raise ValueError("scenario must be a non-empty string")

    def to_dict(self) -> dict:
        return asdict(self)


def validate_grid(scene: Sequence[Sequence[float]]) -> Grid:
    """Return an immutable, rectangular, finite-valued grid."""
    if not scene or not scene[0]:
        raise ValueError("scene must be a non-empty rectangular grid")
    width = len(scene[0])
    result = []
    for row in scene:
        if len(row) != width:
            raise ValueError("scene rows must have equal length")
        values = []
        for value in row:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("scene values must be finite numbers")
            if not math.isfinite(value):
                raise ValueError("scene values must be finite numbers")
            values.append(float(value))
        result.append(tuple(values))
    return tuple(result)


def grid_coordinates(width: int, height: int, step: int, phase: int = 0) -> tuple[Coordinate, ...]:
    """One phase of a structured raster; step**2 phases partition the grid.

    This remains correct when dimensions are not divisible by step, or step is
    larger than either dimension. Some phases then legitimately have no points.
    """
    for value, name in ((width, "width"), (height, "height"), (step, "step")):
        positive_integer(value, name)
    if isinstance(phase, bool) or not isinstance(phase, int) or phase < 0:
        raise ValueError("phase must be a non-negative integer")
    phase %= step * step
    offset_x, offset_y = phase % step, phase // step
    return tuple((x, y) for y in range(offset_y, height, step) for x in range(offset_x, width, step))


def sample_grid(scene: Sequence[Sequence[float]], grid_step: int = 2, phase: int = 0) -> list[Sample]:
    grid = validate_grid(scene)
    return [(x, y, grid[y][x]) for x, y in grid_coordinates(len(grid[0]), len(grid), grid_step, phase)]


def _sample_map(samples: Iterable[Sample]) -> dict[Coordinate, float]:
    points = {}
    for sample in samples:
        if len(sample) != 3:
            raise ValueError("each sample must contain x, y, value")
        x, y, value = sample
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (x, y)):
            raise ValueError("sample coordinates must be non-negative integers")
        if (x, y) in points:
            raise ValueError("duplicate sample coordinate")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("sample values must be finite numbers")
        points[x, y] = float(value)
    return points


def detect_surprises(expected_samples: Iterable[Sample], actual_samples: Iterable[Sample], threshold: float = 0.5) -> list[Sample]:
    """Match by coordinate, refusing missing/duplicate points instead of zip truncation."""
    finite_number(threshold, "threshold")
    expected, actual = _sample_map(expected_samples), _sample_map(actual_samples)
    if expected.keys() != actual.keys():
        raise ValueError("expected and actual sample coordinates must match")
    return [(x, y, value) for (x, y), value in actual.items() if abs(expected[x, y] - value) > threshold]


def translate_grid(grid: Grid, dx: int, dy: int) -> Grid:
    """Shift an image using known integer motion, with explicit toroidal boundaries."""
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (dx, dy)):
        raise ValueError("translation must use integer dx, dy")
    height, width = len(grid), len(grid[0])
    return tuple(tuple(grid[(y - dy) % height][(x - dx) % width] for x in range(width)) for y in range(height))


@dataclass(frozen=True)
class Observation:
    index: int
    time_ms: float
    values: Grid
    shift: Coordinate = (0, 0)

    def __post_init__(self) -> None:
        if isinstance(self.index, bool) or not isinstance(self.index, int) or self.index < 0:
            raise ValueError("observation index must be a non-negative integer")
        finite_number(self.time_ms, "time_ms")
        if len(self.shift) != 2 or any(isinstance(v, bool) or not isinstance(v, int) for v in self.shift):
            raise ValueError("shift must contain integer dx, dy")
        object.__setattr__(self, "shift", tuple(self.shift))
        object.__setattr__(self, "values", validate_grid(self.values))


@dataclass(frozen=True)
class EventTruth:
    id: str
    label: str
    cells: tuple[Coordinate, ...]


@dataclass(frozen=True)
class WorldFrame:
    observation: Observation
    events: tuple[EventTruth, ...] = ()


@dataclass(frozen=True)
class AttentionRegion:
    x: int
    y: int
    width: int
    height: int
    score: float
    changed_cells: int


@dataclass(frozen=True)
class AttentionSignal:
    level: str
    urgent: bool
    regions: tuple[AttentionRegion, ...]
    processing_ms: float
    reason: str


@dataclass(frozen=True)
class Decision:
    sampled: tuple[Coordinate, ...]
    surprises: tuple[Coordinate, ...]
    detections: tuple[Coordinate, ...]
    predicted: Grid
    escalated: bool
    reasons: tuple[str, ...]
    processing_ms: float
    modeled_cost_ms: float
    max_sample_age_frames: int
    attention: AttentionSignal | None = None
    analysis_cell_count: int | None = None
    analysis_scope: str = "none"
    model_values: Grid | None = None
    model_version: int | None = None
    model_updated_cells: int | None = None
    model_max_age_frames: int | None = None
    analysis_source: str = "observation"

    def to_dict(self) -> dict:
        return asdict(self)
