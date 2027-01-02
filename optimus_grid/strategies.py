"""Perception strategies. No evaluator, event labels or world state is imported."""

from __future__ import annotations

from statistics import median
from time import perf_counter_ns
from collections.abc import Callable, Sequence

from .attention import FullFieldAttention
from .model import VisualModel
from .core import AttentionRegion, AttentionSignal, Config, Coordinate, Decision, Grid, Observation, grid_coordinates, translate_grid

STRATEGIES = (
    {"id": "full", "name": "Volledige analyse", "color": "#b3bde5", "description": "Iedere frame de synthetische detector; referentie voor detectie en kosten."},
    {"id": "dense", "name": "Dichte vergelijking", "color": "#82b7ff", "description": "Iedere cel goedkoop vergelijken, volledige analyse bij afwijkingen."},
    {"id": "static", "name": "Vast raster", "color": "#fbba72", "description": "Steeds dezelfde meetpunten. Blinde vlekken blijven mogelijk."},
    {"id": "rotating", "name": "Verschuivend raster", "color": "#d8a5fb", "description": "Andere rasterfase per frame. Volledige dekking na step² fasen, zonder snelheidsgarantie."},
    {"id": "predictive", "name": "Voorspellend + adaptief", "color": "#54dfb2", "description": "Verschuivend raster, bekende eigen beweging, belichtingscorrectie, lokale aandacht en periodieke analyse."},
    {"id": "sentinel", "name": "Volledig beeld + aandachtslaag", "color": "#ffd36c", "description": "Alle cellen goedkoop controleren, direct aandacht of urgentie melden en geselecteerde gebieden gericht analyseren."},
)


def synthetic_analyze(values: Grid, regions: Sequence[AttentionRegion] | None = None) -> tuple[Coordinate, ...]:
    """Dense brightness segmentation, not an AI model and not a truth oracle.

    This deliberately simple detector can make errors at high noise levels or
    with unsuitable image data. An escalation is never itself a detection.
    """
    if regions is None:
        return tuple((x, y) for y, row in enumerate(values) for x, value in enumerate(row) if value >= 0.72)
    points = {(x, y) for region in regions
              for y in range(region.y, region.y + region.height)
              for x in range(region.x, region.x + region.width)}
    return tuple((x, y) for x, y in sorted(points, key=lambda p: (p[1], p[0])) if values[y][x] >= 0.72)


class Strategy:
    def __init__(self, strategy_id: str, config: Config) -> None:
        if strategy_id == "sentinel":
            raise ValueError("use SentinelStrategy or make_strategy for the full-field attention strategy")
        if strategy_id not in {entry["id"] for entry in STRATEGIES}:
            raise ValueError(f"unknown strategy: {strategy_id!r}")
        self.id = strategy_id
        self.config = config
        self._model: Grid | None = None
        self._last_index = -1
        self._last_analysis = -1
        self._last_seen = [[0] * config.width for _ in range(config.height)]
        self._focus: set[Coordinate] = set()
        self._focus_frame = -1

    def process(self, observation: Observation) -> Decision:
        started = perf_counter_ns()
        cfg = self.config
        actual = observation.values
        if len(actual) != cfg.height or len(actual[0]) != cfg.width:
            raise ValueError("observation shape does not match config")
        if observation.index != self._last_index + 1:
            raise ValueError("observations must start at zero and be consecutive")
        index = observation.index
        self._last_index = index
        bootstrap = self._model is None
        predicted = actual if bootstrap else self._model
        assert predicted is not None
        reasons = []
        points: tuple[Coordinate, ...] = ()
        surprises: tuple[Coordinate, ...] = ()

        if self.id == "predictive" and not bootstrap:
            dx, dy = observation.shift
            if dx or dy:
                predicted = translate_grid(predicted, dx, dy)
                self._last_seen = [list(row) for row in translate_grid(tuple(tuple(row) for row in self._last_seen), dx, dy)]
                self._focus = {((x + dx) % cfg.width, (y + dy) % cfg.height) for x, y in self._focus}

        if bootstrap:
            reasons.append("bootstrap")
        elif self.id == "full":
            reasons.append("always")
        else:
            if self.id == "dense":
                points = grid_coordinates(cfg.width, cfg.height, 1)
            elif self.id == "static":
                points = grid_coordinates(cfg.width, cfg.height, cfg.step)
            else:
                points = grid_coordinates(cfg.width, cfg.height, cfg.step, index)

            if self.id == "predictive":
                # Extra points come only from previous detector output. They
                # cannot use the hidden location of an undetected event.
                base_points = points
                if index - self._focus_frame <= max(6, cfg.step * cfg.step):
                    extra = {((x + dx) % cfg.width, (y + dy) % cfg.height)
                             for x, y in self._focus for dy in range(-1, 2) for dx in range(-1, 2)}
                    points = tuple(sorted(set(points) | extra, key=lambda p: (p[1], p[0])))
                # Use uniformly spaced points for exposure estimation so a
                # concentrated focus region does not dominate the median.
                if base_points:
                    offset = median(actual[y][x] - predicted[y][x] for x, y in base_points)
                    if abs(offset) > max(0.02, 3 * cfg.noise):
                        predicted = tuple(tuple(max(0.0, min(1.0, value + offset)) for value in row) for row in predicted)

            surprises = tuple((x, y) for x, y in points if abs(actual[y][x] - predicted[y][x]) > cfg.threshold)
            if surprises:
                reasons.append("surprise")
            if self.id == "predictive" and index - self._last_analysis >= cfg.refresh_frames:
                reasons.append("refresh")

        escalated = bool(reasons)
        detections = synthetic_analyze(actual) if escalated else ()
        # A dense inference is an observation of all cells. Updating its image
        # memory never removes an object from the independent simulated world.
        if escalated:
            self._model = actual
            self._last_analysis = index
            self._last_seen = [[index] * cfg.width for _ in range(cfg.height)]
            self._focus = set(detections)
            self._focus_frame = index
        else:
            self._model = predicted
            for x, y in points:
                self._last_seen[y][x] = index
        max_age = index - min(min(row) for row in self._last_seen)
        elapsed_ms = (perf_counter_ns() - started) / 1_000_000
        model_ms = len(points) * cfg.comparison_cost_us / 1000 + (cfg.heavy_cost_ms if escalated else 0)
        return Decision(points, surprises, detections, predicted, escalated, tuple(reasons), elapsed_ms, model_ms, max_age,
                        analysis_cell_count=cfg.width * cfg.height if escalated else 0,
                        analysis_scope="full" if escalated else "none")


class SentinelStrategy:
    """Full sensory coverage, early attention output and scoped interpretation.

    The sink is called synchronously before the analyzer. A physical design
    would route this small message independently of heavy inference and define
    bounded execution/failure handling. This simulator makes no such timing
    guarantee. Analyzer and sink must not block if used in a real pipeline.
    """

    def __init__(self, config: Config, analyzer: Callable | None = None,
                 attention_sink: Callable[[AttentionSignal], None] | None = None) -> None:
        self.config = config
        self.id = "sentinel"
        self.attention = FullFieldAttention(config)
        self.model = VisualModel(config)
        self.analyzer = synthetic_analyze if analyzer is None else analyzer
        self.attention_sink = attention_sink
        self._last_analysis = -1
        self._last_full_analysis = -1
        self._coordinates = grid_coordinates(config.width, config.height, 1)

    def process(self, observation: Observation) -> Decision:
        started = perf_counter_ns()
        cfg = self.config
        signal = self.attention.process(observation, reference=self.model.reference)
        if signal.level != "none" and self.attention_sink is not None:
            self.attention_sink(signal)
        reasons = []
        full = False
        if observation.index == 0:
            reasons.append("bootstrap")
            full = True
        elif observation.index - self._last_full_analysis >= cfg.refresh_frames:
            reasons.append("refresh")
            full = True
        if signal.regions and observation.index > 0:
            reasons.append("attention")
            region_area = sum(region.width * region.height for region in signal.regions)
            if region_area >= 0.6 * cfg.width * cfg.height:
                full = True
                reasons.append("widespread_change")
        escalated = bool(reasons)
        scope = "full" if full else "regions" if escalated else "none"
        analyzed_cells = (cfg.width * cfg.height if full else
                          sum(region.width * region.height for region in signal.regions) if escalated else 0)
        model = self.model.update(observation, self.attention.last_prediction, None if full else signal.regions)
        # The recognizer's only image input is the published visual memory.
        # Camera observations are confined to attention and model updates.
        detections = self.analyzer(model.values, None if full else signal.regions) if escalated else ()
        if escalated:
            self._last_analysis = observation.index
        if full:
            self._last_full_analysis = observation.index
        points = self._coordinates if observation.index else ()
        elapsed_ms = (perf_counter_ns() - started) / 1_000_000
        cost_ms = len(points) * cfg.comparison_cost_us / 1000 + (cfg.heavy_cost_ms if escalated else 0)
        return Decision(points, self.attention.last_changed, tuple(detections), self.attention.last_prediction,
                        escalated, tuple(reasons), elapsed_ms, cost_ms, 0, attention=signal,
                        analysis_cell_count=analyzed_cells, analysis_scope=scope,
                        model_values=model.values, model_version=model.version,
                        model_updated_cells=model.updated_cells, model_max_age_frames=model.max_age_frames,
                        analysis_source="visual_model")


def make_strategy(strategy_id: str, config: Config, attention_sink: Callable[[AttentionSignal], None] | None = None) -> Strategy | SentinelStrategy:
    if strategy_id == "sentinel":
        return SentinelStrategy(config, attention_sink=attention_sink)
    return Strategy(strategy_id, config)
