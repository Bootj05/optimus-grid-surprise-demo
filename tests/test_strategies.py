"""Behavioral checks using hand-built observations, without event labels."""

import math
import unittest
from dataclasses import fields, replace

from optimus_grid.core import Config, Observation, translate_grid, validate_grid
from optimus_grid.strategies import make_strategy


STRATEGY_IDS = ("full", "dense", "static", "rotating", "predictive")


def observation(index, values, shift=(0, 0)):
    return Observation(index=index, time_ms=index * 50.0, values=validate_grid(values), shift=shift)


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=10, height=10, frames=30, noise=0, refresh_frames=100)
        self.empty = [[0.1] * 10 for _ in range(10)]

    def test_strategy_input_contains_no_ground_truth(self):
        self.assertEqual({field.name for field in fields(Observation)}, {"index", "time_ms", "values", "shift"})

    def test_all_strategies_share_a_full_bootstrap(self):
        for strategy_id in STRATEGY_IDS:
            with self.subTest(strategy=strategy_id):
                decision = make_strategy(strategy_id, self.config).process(observation(0, self.empty))
                self.assertTrue(decision.escalated)
                self.assertIn("bootstrap", decision.reasons)
                self.assertEqual(decision.max_sample_age_frames, 0)
                self.assertEqual(decision.modeled_cost_ms, self.config.heavy_cost_ms)
                self.assertFalse(decision.detections)

    def test_static_grid_misses_a_persistent_blind_spot(self):
        strategy = make_strategy("static", self.config)
        strategy.process(observation(0, self.empty))
        changed = [row[:] for row in self.empty]
        changed[1][1] = 0.9
        for index in range(1, 15):
            decision = strategy.process(observation(index, changed))
            self.assertFalse(decision.escalated)
            self.assertNotIn((1, 1), decision.detections)

    def test_rotating_grid_finds_a_persistent_blind_spot_within_one_cycle(self):
        strategy = make_strategy("rotating", self.config)
        strategy.process(observation(0, self.empty))
        changed = [row[:] for row in self.empty]
        changed[1][1] = 0.9
        hits = []
        for index in range(1, 10):
            if (1, 1) in strategy.process(observation(index, changed)).detections:
                hits.append(index)
        self.assertTrue(hits)
        self.assertLessEqual(hits[0], self.config.step**2)

    def test_refresh_catches_an_unsampled_short_lived_object(self):
        config = replace(self.config, step=10, refresh_frames=4)
        strategy = make_strategy("predictive", config)
        strategy.process(observation(0, self.empty))
        for index in range(1, 4):
            strategy.process(observation(index, self.empty))
        changed = [row[:] for row in self.empty]
        changed[8][8] = 0.9
        decision = strategy.process(observation(4, changed))
        self.assertTrue(decision.escalated)
        self.assertIn((8, 8), decision.detections)

    def test_detection_is_not_fabricated_between_analyses(self):
        strategy = make_strategy("static", self.config)
        strategy.process(observation(0, self.empty))
        changed = [row[:] for row in self.empty]
        changed[0][0] = 0.9
        first = strategy.process(observation(1, changed))
        second = strategy.process(observation(2, changed))
        self.assertIn((0, 0), first.detections)
        self.assertFalse(second.escalated)
        self.assertFalse(second.detections)

    def test_ego_motion_compensation_prevents_an_unnecessary_analysis(self):
        initial = validate_grid([[(x + y) % 3 * 0.25 + 0.05 for x in range(10)] for y in range(10)])
        shifted = translate_grid(initial, 1, 0)
        predictive = make_strategy("predictive", self.config)
        static = make_strategy("static", self.config)
        for strategy in (predictive, static):
            strategy.process(observation(0, initial))
        predictive_result = predictive.process(observation(1, shifted, shift=(1, 0)))
        static_result = static.process(observation(1, shifted, shift=(1, 0)))
        self.assertFalse(predictive_result.escalated)
        self.assertFalse(predictive_result.surprises)
        self.assertTrue(static_result.escalated)

    def test_uniform_lighting_change_is_separated_from_local_surprise(self):
        config = replace(self.config, threshold=0.05)
        shifted_light = [[value + 0.1 for value in row] for row in self.empty]
        predictive = make_strategy("predictive", config)
        dense = make_strategy("dense", config)
        for strategy in (predictive, dense):
            strategy.process(observation(0, self.empty))
        self.assertFalse(predictive.process(observation(1, shifted_light)).escalated)
        self.assertTrue(dense.process(observation(1, shifted_light)).escalated)

    def test_pure_raster_supports_empty_phases(self):
        config = replace(self.config, width=2, height=1, step=5)
        strategy = make_strategy("rotating", config)
        for index in range(1 + config.step**2):
            decision = strategy.process(observation(index, [[0.1, 0.1]]))
            self.assertTrue(all(0 <= x < 2 and y == 0 for x, y in decision.sampled))

    def test_synthetic_detector_uses_pixels_without_event_metadata(self):
        grid = [row[:] for row in self.empty]
        grid[4][7] = 0.95
        for strategy_id in STRATEGY_IDS:
            with self.subTest(strategy=strategy_id):
                decision = make_strategy(strategy_id, self.config).process(observation(0, grid))
                self.assertIn((7, 4), decision.detections)

    def test_cost_assumption_changes_model_only(self):
        cheap = make_strategy("full", replace(self.config, heavy_cost_ms=1))
        expensive = make_strategy("full", replace(self.config, heavy_cost_ms=101))
        first = cheap.process(observation(0, self.empty))
        second = expensive.process(observation(0, self.empty))
        self.assertAlmostEqual(second.modeled_cost_ms - first.modeled_cost_ms, 100)
        self.assertEqual(first.detections, second.detections)
        self.assertEqual(first.sampled, second.sampled)
        self.assertTrue(math.isfinite(first.processing_ms))
        self.assertGreaterEqual(first.processing_ms, 0)


if __name__ == "__main__":
    unittest.main()
