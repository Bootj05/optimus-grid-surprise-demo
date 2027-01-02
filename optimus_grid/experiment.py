"""Fair comparisons and ground-truth scoring, separate from perception."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace
import math
from statistics import median

from . import __version__
from .core import Config, Decision, WorldFrame
from .scenarios import SCENARIOS, generate_scenario, scenario_info
from .strategies import STRATEGIES, make_strategy


def percentile(values: Sequence[float], quantile: float) -> float | None:
    """Nearest-rank percentile. Empty input has no estimated percentile."""
    if not 0 < quantile <= 1:
        raise ValueError("quantile must be in (0, 1]")
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * quantile) - 1)]


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def score_decisions(config: Config, frames: Sequence[WorldFrame], decisions: Sequence[Decision], strategy_id: str) -> tuple[dict, list[dict]]:
    """Score only overlap with actual detector output, never a trigger alone.

    Ground-truth event masks are available to this evaluator only, after the
    algorithm has returned a decision. A missed event's delay remains null.
    """
    if not frames or len(frames) != len(decisions):
        raise ValueError("frames and decisions must have the same non-zero length")
    metadata = next((entry for entry in STRATEGIES if entry["id"] == strategy_id), None)
    if metadata is None:
        raise ValueError(f"unknown strategy: {strategy_id!r}")
    event_rows: dict[str, dict] = {}
    event_frame_count = detected_event_frames = 0
    true_pixels = predicted_pixels = false_positive_frames = 0
    background_escalations = sampled_cells = observed_cells = escalations = analyzed_cells = 0
    attention_signals = urgent_signals = 0
    attention_timings = []
    pixels_per_frame = config.width * config.height

    for frame, decision in zip(frames, decisions):
        index, time_ms = frame.observation.index, frame.observation.time_ms
        detections = set(decision.detections)
        truth = {point for event in frame.events for point in event.cells}
        predicted_pixels += len(detections)
        true_pixels += len(detections & truth)
        false_positive_frames += bool(detections - truth)
        escalations += decision.escalated
        background_escalations += decision.escalated and not frame.events
        sampled_cells += len(decision.sampled)
        observed_cells += pixels_per_frame if decision.escalated else len(decision.sampled)
        analyzed_cells += decision.analysis_cell_count if decision.analysis_cell_count is not None else (pixels_per_frame if decision.escalated else 0)
        attention_points = set()
        if decision.attention is not None:
            signal = decision.attention
            attention_signals += signal.level != "none"
            urgent_signals += signal.urgent
            attention_timings.append(signal.processing_ms)
            attention_points = {(x, y) for region in signal.regions
                                for y in range(region.y, region.y + region.height)
                                for x in range(region.x, region.x + region.width)}
        for event in frame.events:
            if event.id not in event_rows:
                event_rows[event.id] = {
                    "strategy": strategy_id, "id": event.id, "label": event.label,
                    "start_frame": index, "end_frame": index, "active_frames": 0,
                    "start_ms": time_ms, "detected": False,
                    "first_detection_frame": None, "delay_ms": None, "detected_frames": 0,
                    "attended": False, "first_attention_frame": None, "attention_delay_ms": None,
                    "attended_frames": 0,
                }
            row = event_rows[event.id]
            row["end_frame"] = index
            row["active_frames"] += 1
            event_frame_count += 1
            if attention_points.intersection(event.cells):
                row["attended_frames"] += 1
                if not row["attended"]:
                    row["attended"] = True
                    row["first_attention_frame"] = index
                    row["attention_delay_ms"] = time_ms - row["start_ms"]
            if detections.intersection(event.cells):
                detected_event_frames += 1
                row["detected_frames"] += 1
                if not row["detected"]:
                    row["detected"] = True
                    row["first_detection_frame"] = index
                    row["delay_ms"] = time_ms - row["start_ms"]

    rows = list(event_rows.values())
    delays = [row["delay_ms"] for row in rows if row["detected"]]
    timings = [decision.processing_ms for decision in decisions]
    attention_delays = [row["attention_delay_ms"] for row in rows if row["attended"]]
    model_updates = [decision.model_updated_cells for decision in decisions if decision.model_updated_cells is not None]
    model_ages = [decision.model_max_age_frames for decision in decisions if decision.model_max_age_frames is not None]
    sources = {decision.analysis_source for decision in decisions}
    cost_ms = sum(decision.modeled_cost_ms for decision in decisions)
    baseline_cost = len(frames) * config.heavy_cost_ms
    total_cells = len(frames) * pixels_per_frame
    summary = {
        "strategy": strategy_id, "name": metadata["name"], "frames": len(frames),
        "event_count": len(rows), "detected_events": len(delays), "missed_events": len(rows) - len(delays),
        "event_recall": _ratio(len(delays), len(rows)),
        "event_frame_count": event_frame_count, "detected_event_frames": detected_event_frames,
        "event_frame_recall": _ratio(detected_event_frames, event_frame_count),
        "first_detection_median_ms": median(delays) if delays else None,
        "first_detection_p95_ms": percentile(delays, 0.95),
        "escalations": escalations, "escalation_rate": escalations / len(frames),
        "unnecessary_escalations": background_escalations,
        "false_positive_frames": false_positive_frames,
        "detected_pixels": predicted_pixels, "true_positive_pixels": true_pixels,
        "pixel_precision": _ratio(true_pixels, predicted_pixels),
        "sampled_cells": sampled_cells, "total_cells": total_cells,
        "sample_fraction": sampled_cells / total_cells,
        "analyzed_cells": analyzed_cells,
        "analysis_cell_fraction": analyzed_cells / total_cells,
        "observed_cell_fraction": observed_cells / total_cells,
        "max_sample_age_frames": max(decision.max_sample_age_frames for decision in decisions),
        "processing_p50_ms": percentile(timings, 0.5),
        "processing_p95_ms": percentile(timings, 0.95),
        "processing_p99_ms": percentile(timings, 0.99),
        "processing_total_ms": sum(timings),
        "modeled_cost_ms": cost_ms,
        "modeled_baseline_cost_ms": baseline_cost,
        "modeled_saving_fraction": 1 - cost_ms / baseline_cost if baseline_cost else None,
        "attention_signals": attention_signals, "urgent_signals": urgent_signals,
        "attention_processing_p99_ms": percentile(attention_timings, 0.99),
        "attended_events": len(attention_delays) if attention_timings else None,
        "attention_event_recall": _ratio(len(attention_delays), len(rows)) if attention_timings else None,
        "first_attention_median_ms": median(attention_delays) if attention_delays else None,
        "first_attention_p95_ms": percentile(attention_delays, 0.95),
        "analysis_source": next(iter(sources)) if len(sources) == 1 else "mixed",
        "model_updated_cells": sum(model_updates) if model_updates else None,
        "model_update_fraction": sum(model_updates) / total_cells if model_updates else None,
        "max_model_age_frames": max(model_ages) if model_ages else None,
    }
    return summary, rows


def run_experiment(config: Config, include_trace: bool = True, strategy_ids: Sequence[str] | None = None) -> dict:
    return run_frames(config, generate_scenario(config), include_trace, strategy_ids)


def run_frames(config: Config, frames: Sequence[WorldFrame], include_trace: bool = False,
               strategy_ids: Sequence[str] | None = None, scenario_metadata: dict | None = None) -> dict:
    """Run the same pipeline on prepared observations, including decoded video.

    Scene generation and video decoding happen before this function. Event
    masks remain evaluator-only; strategies receive just the observations.
    """
    frames = tuple(frames)
    if len(frames) != config.frames:
        raise ValueError("input frame count must match Config.frames")
    ids = list(strategy_ids) if strategy_ids is not None else [entry["id"] for entry in STRATEGIES]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("choose at least one strategy, without duplicates")
    instances = {strategy_id: make_strategy(strategy_id, config) for strategy_id in ids}
    # The prepared immutable observations are shared, never regenerated by a strategy.
    decisions: dict[str, list[Decision]] = {strategy_id: [] for strategy_id in ids}
    trace = []
    for frame in frames:
        results = {}
        for strategy_id, strategy in instances.items():
            decision = strategy.process(frame.observation)
            decisions[strategy_id].append(decision)
            if include_trace:
                results[strategy_id] = decision.to_dict()
        if include_trace:
            trace.append({
                "index": frame.observation.index,
                "time_ms": frame.observation.time_ms,
                "values": frame.observation.values,
                "shift": frame.observation.shift,
                "events": [asdict(event) for event in frame.events],
                "results": results,
            })
    summaries, event_rows = [], []
    for strategy_id in ids:
        summary, rows = score_decisions(config, frames, decisions[strategy_id], strategy_id)
        summaries.append(summary)
        event_rows.extend(rows)
    return {
        "schema_version": 1, "version": __version__, "kind": "experiment",
        "config": config.to_dict(), "scenario": scenario_metadata if scenario_metadata is not None else scenario_info(config.scenario),
        "strategies": [dict(entry) for entry in STRATEGIES if entry["id"] in ids],
        "summary": summaries, "events": event_rows, "frames": trace,
        "notes": [
            "Synthetische 2D-wereld en helderheidsdetector; geen getraind AI-model of robotbesturing.",
            "Alle strategieën krijgen identieke volledige beelden; bespaarde rastervergelijkingen zijn geen gemeten sensorbandbreedtewinst.",
            "processing_*_ms is gemeten Python-rekentijd, exclusief wereldgeneratie, evaluatie, transport en tekenen.",
            "delay_ms is gesimuleerde tijd tot eerste detectie; gemiste events hebben null als vertraging.",
            "modeled_* gebruikt aangenomen kosten per vergelijking en detectoraanroep; geen gemeten AI-latency, energie of totale systeemkosten.",
            "Rasterdekking over meerdere frames garandeert niet dat kort zichtbare of bewegende objecten worden gezien.",
        ],
    }


def run_benchmark(config: Config, seeds: Sequence[int], scenarios: Sequence[str]) -> dict:
    """Keep per-run results and aggregate by counts, not means of percentages."""
    if not seeds or not scenarios:
        raise ValueError("benchmark needs at least one seed and scenario")
    if len(seeds) != len(set(seeds)) or len(scenarios) != len(set(scenarios)):
        raise ValueError("benchmark seeds and scenarios must be unique")
    runs = []
    for scenario in scenarios:
        scenario_info(scenario)
        for seed in seeds:
            experiment = run_experiment(replace(config, scenario=scenario, seed=seed), include_trace=False)
            runs.append({"scenario": scenario, "seed": seed, "config": experiment["config"],
                         "summary": experiment["summary"], "events": experiment["events"]})
    aggregate = []
    for metadata in STRATEGIES:
        strategy_id = metadata["id"]
        rows = [row for run in runs for row in run["summary"] if row["strategy"] == strategy_id]
        combined = {"strategy": strategy_id, "name": metadata["name"], "runs": len(rows)}
        for key in ("frames", "event_count", "detected_events", "missed_events", "event_frame_count",
                    "detected_event_frames", "escalations", "unnecessary_escalations", "false_positive_frames",
                    "sampled_cells", "total_cells", "detected_pixels", "true_positive_pixels", "processing_total_ms",
                    "modeled_cost_ms", "modeled_baseline_cost_ms", "analyzed_cells", "attention_signals", "urgent_signals"):
            combined[key] = sum(row[key] for row in rows)
        combined["event_recall"] = _ratio(combined["detected_events"], combined["event_count"])
        combined["event_frame_recall"] = _ratio(combined["detected_event_frames"], combined["event_frame_count"])
        combined["pixel_precision"] = _ratio(combined["true_positive_pixels"], combined["detected_pixels"])
        combined["sample_fraction"] = _ratio(combined["sampled_cells"], combined["total_cells"])
        combined["analysis_cell_fraction"] = _ratio(combined["analyzed_cells"], combined["total_cells"])
        combined["escalation_rate"] = _ratio(combined["escalations"], combined["frames"])
        baseline = combined["modeled_baseline_cost_ms"]
        combined["modeled_saving_fraction"] = 1 - combined["modeled_cost_ms"] / baseline if baseline else None
        delays = [event["delay_ms"] for run in runs for event in run["events"]
                  if event["strategy"] == strategy_id and event["detected"]]
        combined["first_detection_median_ms"] = median(delays) if delays else None
        combined["first_detection_p95_ms"] = percentile(delays, 0.95)
        # A percentile of per-run percentiles is not a pooled percentile.
        # Report maxima explicitly; raw per-run percentiles remain in runs.
        combined["worst_run_processing_p99_ms"] = max(row["processing_p99_ms"] for row in rows)
        attention_p99 = [row["attention_processing_p99_ms"] for row in rows if row["attention_processing_p99_ms"] is not None]
        combined["worst_run_attention_processing_p99_ms"] = max(attention_p99) if attention_p99 else None
        attended_events = sum(row["attended_events"] for row in rows if row["attended_events"] is not None)
        combined["attended_events"] = attended_events if attention_p99 else None
        combined["attention_event_recall"] = _ratio(attended_events, combined["event_count"]) if attention_p99 else None
        attention_delays = [event["attention_delay_ms"] for run in runs for event in run["events"]
                            if event["strategy"] == strategy_id and event["attended"]]
        combined["first_attention_median_ms"] = median(attention_delays) if attention_delays else None
        combined["first_attention_p95_ms"] = percentile(attention_delays, 0.95)
        combined["analysis_source"] = rows[0]["analysis_source"]
        model_updates = [row["model_updated_cells"] for row in rows if row["model_updated_cells"] is not None]
        model_ages = [row["max_model_age_frames"] for row in rows if row["max_model_age_frames"] is not None]
        combined["model_updated_cells"] = sum(model_updates) if model_updates else None
        combined["model_update_fraction"] = sum(model_updates) / combined["total_cells"] if model_updates else None
        combined["max_model_age_frames"] = max(model_ages) if model_ages else None
        aggregate.append(combined)
    return {"schema_version": 1, "version": __version__, "kind": "benchmark",
            "base_config": config.to_dict(), "seeds": list(seeds), "scenarios": list(scenarios),
            "aggregate": aggregate, "runs": runs,
            "notes": ["Aggregate recall uses summed counts; it is not an unweighted mean of scenario percentages.",
                      "Detection delays exclude misses; always read delay with missed_events.",
                      "Timing is host-dependent; worst_run_processing_p99_ms is a maximum, not a pooled percentile.",
                      "Modeled costs are assumptions, not measured AI speed or energy."]}
