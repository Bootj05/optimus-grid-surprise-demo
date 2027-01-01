"""Integration checks for fair replay, result serialization and aggregation."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from optimus_grid.core import Config, EventTruth, Observation, WorldFrame, validate_grid
from optimus_grid.experiment import run_benchmark, run_experiment


def without_measured_timing(value):
    if isinstance(value, dict):
        return {key: without_measured_timing(item) for key, item in value.items()
                if not key.startswith("processing_")
                and key not in ("worst_run_processing_p99_ms", "attention_processing_p99_ms",
                                "worst_run_attention_processing_p99_ms")}
    if isinstance(value, (list, tuple)):
        return [without_measured_timing(item) for item in value]
    return value


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=12, height=9, frames=24, seed=7, noise=0.01)

    def test_strategy_order_cannot_change_observations_or_decisions(self):
        ids = ("full", "dense", "static", "rotating", "predictive", "sentinel")
        first = run_experiment(self.config, strategy_ids=ids)
        second = run_experiment(self.config, strategy_ids=tuple(reversed(ids)))
        self.assertEqual(without_measured_timing(first["frames"]), without_measured_timing(second["frames"]))
        first_summary = {row["strategy"]: without_measured_timing(row) for row in first["summary"]}
        second_summary = {row["strategy"]: without_measured_timing(row) for row in second["summary"]}
        self.assertEqual(first_summary, second_summary)

    def test_trace_option_does_not_change_results(self):
        traced = run_experiment(self.config, include_trace=True)
        compact = run_experiment(self.config, include_trace=False)
        self.assertEqual(compact["frames"], [])
        self.assertEqual(len(traced["frames"]), self.config.frames)
        self.assertEqual(without_measured_timing(traced["summary"]), without_measured_timing(compact["summary"]))
        self.assertEqual(traced["events"], compact["events"])

    def test_ground_truth_labels_cannot_change_algorithm_output(self):
        config = replace(self.config, width=2, height=2, frames=3, noise=0)
        empty = validate_grid([[0.1, 0.1], [0.1, 0.1]])
        bright = validate_grid([[0.9, 0.1], [0.1, 0.1]])
        observations = [Observation(0, 0, empty), Observation(1, 50, bright), Observation(2, 100, bright)]
        labelled = [WorldFrame(observations[0]),
                    WorldFrame(observations[1], (EventTruth("object", "Object", ((0, 0),)),)),
                    WorldFrame(observations[2], (EventTruth("object", "Object", ((0, 0),)),))]
        unlabelled = [WorldFrame(observation) for observation in observations]
        with patch("optimus_grid.experiment.generate_scenario", return_value=labelled):
            first = run_experiment(config)
        with patch("optimus_grid.experiment.generate_scenario", return_value=unlabelled):
            second = run_experiment(config)
        for expected, actual in zip(first["frames"], second["frames"]):
            self.assertEqual(without_measured_timing(expected["results"]), without_measured_timing(actual["results"]))
        self.assertEqual(first["summary"][0]["event_count"], 1)
        self.assertEqual(second["summary"][0]["event_count"], 0)

    def test_results_are_strict_json_with_null_for_unavailable_metrics(self):
        result = run_experiment(replace(self.config, scenario="quiet"))
        restored = json.loads(json.dumps(result, allow_nan=False))
        self.assertEqual(restored["schema_version"], 1)
        self.assertEqual(len(restored["summary"]), 6)
        self.assertTrue(all(row["event_recall"] is None for row in restored["summary"]))

    def test_benchmark_aggregates_counts_without_awarding_empty_scenes_recall(self):
        result = run_benchmark(self.config, seeds=(2, 7), scenarios=("quiet", "blind_spot", "mixed"))
        self.assertEqual(len(result["runs"]), 6)
        for combined in result["aggregate"]:
            rows = [row for run in result["runs"] for row in run["summary"]
                    if row["strategy"] == combined["strategy"]]
            event_count = sum(row["event_count"] for row in rows)
            detected = sum(row["detected_events"] for row in rows)
            self.assertEqual(combined["event_count"], event_count)
            self.assertEqual(combined["detected_events"], detected)
            self.assertEqual(combined["event_recall"], detected / event_count)
            self.assertEqual(combined["modeled_cost_ms"], sum(row["modeled_cost_ms"] for row in rows))
            self.assertEqual(combined["worst_run_processing_p99_ms"], max(row["processing_p99_ms"] for row in rows))

    def test_duplicate_strategies_and_benchmark_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            run_experiment(self.config, strategy_ids=("static", "static"))
        with self.assertRaises(ValueError):
            run_benchmark(self.config, seeds=(7, 7), scenarios=("quiet",))
        with self.assertRaises(ValueError):
            run_benchmark(self.config, seeds=(7,), scenarios=("quiet", "quiet"))


if __name__ == "__main__":
    unittest.main()
