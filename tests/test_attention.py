"""Full-field preselection: tiny transients, early urgency and honest ROI accounting."""

import math
import unittest
from dataclasses import replace

from optimus_grid.attention import FullFieldAttention
from optimus_grid.core import Config, Observation, translate_grid, validate_grid
from optimus_grid.strategies import SentinelStrategy, make_strategy, synthetic_analyze


def observation(index, values, shift=(0, 0)):
    return Observation(index, index * 50.0, values, shift)


class FullFieldAttentionTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=12, height=12, frames=12, noise=0, step=3,
                             tile_size=6, refresh_frames=100, urgent_threshold=0.5)
        self.empty = [[0.1] * 12 for _ in range(12)]

    def new_attention(self):
        attention = FullFieldAttention(self.config)
        attention.process(observation(0, self.empty))
        return attention

    def test_isolated_pixel_survives_tile_reduction(self):
        changed = [row[:] for row in self.empty]
        changed[5][4] = 0.9
        self.assertLess((0.9 - 0.1) / 36, self.config.threshold)
        signal = self.new_attention().process(observation(1, changed))
        self.assertTrue(signal.urgent)
        self.assertEqual(len(signal.regions), 1)
        region = signal.regions[0]
        self.assertEqual((region.x, region.y, region.width, region.height), (0, 0, 6, 6))
        self.assertAlmostEqual(region.score, 0.8)
        self.assertEqual(region.changed_cells, 1)

    def test_notice_and_urgency_have_distinct_thresholds(self):
        changed = [row[:] for row in self.empty]
        changed[5][4] = 0.4
        signal = self.new_attention().process(observation(1, changed))
        self.assertTrue(signal.regions)
        self.assertFalse(signal.urgent)

    def test_uniform_moderate_lighting_change_is_compensated(self):
        light = [[value + 0.22 for value in row] for row in self.empty]
        signal = self.new_attention().process(observation(1, light))
        self.assertFalse(signal.regions)
        self.assertFalse(signal.urgent)

    def test_large_global_change_is_not_silently_explained_away_as_exposure(self):
        bright = [[0.92] * 12 for _ in range(12)]
        signal = self.new_attention().process(observation(1, bright))
        self.assertTrue(signal.urgent)
        self.assertTrue(signal.regions)
        self.assertEqual(sum(region.changed_cells for region in signal.regions), 144)

    def test_known_camera_motion_does_not_create_spurious_regions(self):
        texture = validate_grid([[(x + y) % 3 * 0.25 + 0.05 for x in range(12)] for y in range(12)])
        attention = FullFieldAttention(self.config)
        attention.process(observation(0, texture))
        signal = attention.process(observation(1, translate_grid(texture, 1, -2), shift=(1, -2)))
        self.assertFalse(signal.regions)
        self.assertFalse(signal.urgent)

    def test_edge_tiles_are_clipped_to_actual_image_bounds(self):
        config = replace(self.config, width=10, height=7)
        empty = [[0.1] * 10 for _ in range(7)]
        changed = [row[:] for row in empty]
        changed[6][9] = 0.9
        attention = FullFieldAttention(config)
        attention.process(observation(0, empty))
        signal = attention.process(observation(1, changed))
        self.assertEqual(len(signal.regions), 1)
        region = signal.regions[0]
        self.assertEqual((region.x, region.y, region.width, region.height), (6, 6, 4, 1))

    def test_strongest_region_is_prioritized_before_a_weaker_region(self):
        changed = [row[:] for row in self.empty]
        changed[1][1] = 0.4
        changed[7][7] = 0.9
        signal = self.new_attention().process(observation(1, changed))
        self.assertEqual(len(signal.regions), 2)
        self.assertGreater(signal.regions[0].score, signal.regions[1].score)
        self.assertEqual((signal.regions[0].x, signal.regions[0].y), (6, 6))


class SentinelStrategyTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=12, height=12, frames=12, noise=0, step=3,
                             tile_size=6, refresh_frames=100, urgent_threshold=0.5)
        self.empty = [[0.1] * 12 for _ in range(12)]

    def test_off_grid_one_frame_transient_is_detected_in_the_same_frame(self):
        sentinel = make_strategy("sentinel", self.config)
        sentinel.process(observation(0, self.empty))
        changed = [row[:] for row in self.empty]
        changed[5][4] = 0.9
        decision = sentinel.process(observation(1, changed))
        self.assertIn((4, 5), decision.detections)
        self.assertTrue(decision.attention.urgent)
        self.assertEqual(set(decision.sampled), {(x, y) for y in range(12) for x in range(12)})
        self.assertEqual(decision.analysis_scope, "regions")
        self.assertEqual(decision.analysis_cell_count, 36)
        self.assertNotIn((4, 5), sentinel.process(observation(2, self.empty)).detections)

    def test_attention_reaches_callback_before_analyzer_is_called(self):
        calls = []

        def analyze(values, regions=None):
            calls.append(("analyze", regions))
            return synthetic_analyze(values, regions)

        strategy = SentinelStrategy(self.config, analyzer=analyze,
                                    attention_sink=lambda signal: calls.append(("attention", signal)))
        strategy.process(observation(0, self.empty))
        calls.clear()
        changed = [row[:] for row in self.empty]
        changed[5][4] = 0.9
        decision = strategy.process(observation(1, changed))
        self.assertEqual([kind for kind, _ in calls], ["attention", "analyze"])
        self.assertTrue(calls[0][1].urgent)
        self.assertEqual(calls[0][1], decision.attention)
        self.assertGreaterEqual(decision.attention.processing_ms, 0)
        self.assertLessEqual(decision.attention.processing_ms, decision.processing_ms)

    def test_urgent_signal_is_already_available_if_later_analysis_fails(self):
        signals = []
        fail = False

        def analyze(values, regions=None):
            if fail:
                raise RuntimeError("deliberate downstream failure")
            return synthetic_analyze(values, regions)

        strategy = SentinelStrategy(self.config, analyzer=analyze, attention_sink=signals.append)
        strategy.process(observation(0, self.empty))
        signals.clear()
        fail = True
        changed = [row[:] for row in self.empty]
        changed[5][4] = 0.9
        with self.assertRaisesRegex(RuntimeError, "downstream failure"):
            strategy.process(observation(1, changed))
        self.assertEqual(len(signals), 1)
        self.assertTrue(signals[0].urgent)

    def test_roi_analysis_does_not_return_unvisited_known_objects(self):
        initial = [row[:] for row in self.empty]
        initial[10][10] = 0.9
        strategy = make_strategy("sentinel", self.config)
        self.assertIn((10, 10), strategy.process(observation(0, initial)).detections)
        changed = [row[:] for row in initial]
        changed[1][1] = 0.9
        decision = strategy.process(observation(1, changed))
        self.assertIn((1, 1), decision.detections)
        self.assertNotIn((10, 10), decision.detections)
        self.assertEqual(decision.analysis_cell_count, 36)

    def test_many_changed_tiles_fall_back_to_full_analysis(self):
        strategy = make_strategy("sentinel", self.config)
        strategy.process(observation(0, self.empty))
        changed = [row[:] for row in self.empty]
        for x, y in ((1, 1), (7, 1), (1, 7)):
            changed[y][x] = 0.9
        decision = strategy.process(observation(1, changed))
        self.assertEqual(len(decision.attention.regions), 3)
        self.assertEqual(decision.analysis_scope, "full")
        self.assertEqual(decision.analysis_cell_count, 144)

    def test_periodic_refresh_runs_full_analysis_even_without_a_trigger(self):
        strategy = make_strategy("sentinel", replace(self.config, refresh_frames=3))
        for index in range(3):
            strategy.process(observation(index, self.empty))
        decision = strategy.process(observation(3, self.empty))
        self.assertTrue(decision.escalated)
        self.assertEqual(decision.analysis_scope, "full")
        self.assertEqual(decision.analysis_cell_count, 144)
        self.assertFalse(decision.attention.urgent)

    def test_repeated_roi_triggers_cannot_starve_the_periodic_full_refresh(self):
        strategy = make_strategy("sentinel", replace(self.config, refresh_frames=3))
        strategy.process(observation(0, self.empty))
        scene = [row[:] for row in self.empty]
        for index in (1, 2):
            scene[1][index] = 0.9
            decision = strategy.process(observation(index, scene))
            self.assertEqual(decision.analysis_scope, "regions")
        scene[1][3] = 0.9
        decision = strategy.process(observation(3, scene))
        self.assertEqual(decision.analysis_scope, "full")
        self.assertEqual(decision.analysis_cell_count, 144)

    def test_crop_size_does_not_fabricate_linear_inference_speedup(self):
        decisions = []
        for coordinates in (((1, 1),), ((1, 1), (7, 1), (1, 7))):
            strategy = make_strategy("sentinel", self.config)
            strategy.process(observation(0, self.empty))
            changed = [row[:] for row in self.empty]
            for x, y in coordinates:
                changed[y][x] = 0.9
            decisions.append(strategy.process(observation(1, changed)))
        self.assertNotEqual(decisions[0].analysis_cell_count, decisions[1].analysis_cell_count)
        self.assertAlmostEqual(decisions[0].modeled_cost_ms, decisions[1].modeled_cost_ms)
        self.assertGreaterEqual(decisions[0].modeled_cost_ms, self.config.heavy_cost_ms)


class AttentionConfigurationTests(unittest.TestCase):
    def test_invalid_tile_sizes_are_rejected(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config(tile_size=value)

    def test_urgent_threshold_must_be_finite_and_in_range(self):
        for value in (-1, 1.1, math.nan, math.inf, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config(urgent_threshold=value)


if __name__ == "__main__":
    unittest.main()
