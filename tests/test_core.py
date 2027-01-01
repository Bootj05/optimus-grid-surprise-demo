"""Check sampling geometry and prevent silent data-alignment errors."""

import math
import unittest
from collections import Counter
from dataclasses import FrozenInstanceError, replace

from optimus_grid.core import (
    Config,
    Observation,
    detect_surprises,
    grid_coordinates,
    sample_grid,
    translate_grid,
    validate_grid,
)


class GridValidationTests(unittest.TestCase):
    def test_grid_is_an_immutable_snapshot(self):
        source = [[0.0, 0.1], [0.2, 0.3]]
        grid = validate_grid(source)
        source[0][0] = 9.0
        self.assertEqual(grid[0][0], 0.0)
        self.assertIsInstance(grid, tuple)
        self.assertTrue(all(isinstance(row, tuple) for row in grid))

    def test_empty_and_ragged_grids_are_rejected(self):
        for scene in ([], [[]], [[0], [1, 2]]):
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                validate_grid(scene)

    def test_nonfinite_values_are_rejected(self):
        for value in (math.inf, -math.inf, math.nan):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_grid([[value]])

    def test_invalid_steps_are_rejected(self):
        for step in (0, -1):
            with self.subTest(step=step), self.assertRaises(ValueError):
                sample_grid([[0, 0]], grid_step=step)


class SamplingGeometryTests(unittest.TestCase):
    def test_original_static_raster_has_exactly_sixteen_points(self):
        points = grid_coordinates(10, 10, 3)
        self.assertEqual(len(points), 16)
        self.assertEqual(set(points), {(x, y) for x in (0, 3, 6, 9) for y in (0, 3, 6, 9)})

    def test_original_blind_spot_is_exhaustively_reproduced(self):
        expected = [[0.0] * 10 for _ in range(10)]
        reference = sample_grid(expected, grid_step=3)
        hits = 0
        for y in range(10):
            for x in range(10):
                actual = [row[:] for row in expected]
                actual[y][x] = 1.0
                hits += bool(detect_surprises(reference, sample_grid(actual, grid_step=3)))
        self.assertEqual(hits, 16)
        self.assertEqual(100 - hits, 84)

    def test_rotating_cycle_visits_each_cell_exactly_once(self):
        for width, height, step in ((10, 10, 3), (11, 7, 4), (3, 2, 7), (1, 1, 1)):
            with self.subTest(width=width, height=height, step=step):
                counts = Counter()
                for phase in range(step * step):
                    points = grid_coordinates(width, height, step, phase=phase)
                    self.assertEqual(len(points), len(set(points)))
                    self.assertTrue(all(0 <= x < width and 0 <= y < height for x, y in points))
                    counts.update(points)
                self.assertEqual(counts, Counter({(x, y): 1 for y in range(height) for x in range(width)}))

    def test_sampler_reads_the_requested_coordinates(self):
        scene = [[100 * y + x for x in range(7)] for y in range(5)]
        for phase in range(9):
            samples = sample_grid(scene, grid_step=3, phase=phase)
            self.assertEqual({(x, y) for x, y, _ in samples}, set(grid_coordinates(7, 5, 3, phase)))
            self.assertTrue(all(value == scene[y][x] for x, y, value in samples))

    def test_translation_round_trip_preserves_non_square_grid(self):
        grid = validate_grid([[1, 2, 3], [4, 5, 6]])
        for dx, dy in ((1, 0), (0, -1), (17, -13), (0, 0)):
            with self.subTest(dx=dx, dy=dy):
                shifted = translate_grid(grid, dx, dy)
                self.assertEqual(translate_grid(shifted, -dx, -dy), grid)


class SampleComparisonTests(unittest.TestCase):
    def test_comparison_aligns_coordinates_instead_of_list_order(self):
        expected = [(0, 0, 0.1), (1, 0, 0.9)]
        reordered = [(1, 0, 0.9), (0, 0, 0.1)]
        self.assertEqual(detect_surprises(expected, reordered), [])

    def test_threshold_is_strict(self):
        expected = [(0, 0, 0.0), (1, 0, 0.0)]
        actual = [(0, 0, 0.5), (1, 0, 0.6)]
        self.assertEqual(detect_surprises(expected, actual, threshold=0.5), [(1, 0, 0.6)])

    def test_unequal_sample_counts_are_not_silently_truncated(self):
        with self.assertRaises(ValueError):
            detect_surprises([(0, 0, 0.0)], [(0, 0, 0.0), (1, 0, 1.0)])

    def test_mismatched_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            detect_surprises([(0, 0, 0.0)], [(1, 0, 0.0)])

    def test_duplicate_coordinates_are_rejected_on_either_side(self):
        unique = [(0, 0, 0.0), (1, 0, 0.0)]
        duplicate = [(0, 0, 0.0), (0, 0, 1.0)]
        for expected, actual in ((duplicate, unique), (unique, duplicate)):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                detect_surprises(expected, actual)

    def test_invalid_thresholds_are_rejected(self):
        for threshold in (-0.1, math.inf, math.nan):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                detect_surprises([(0, 0, 0.0)], [(0, 0, 1.0)], threshold=threshold)


class ConfigTests(unittest.TestCase):
    def test_config_cannot_be_mutated_after_initialization(self):
        config = Config()
        with self.assertRaises(FrozenInstanceError):
            config.seed = 8

    def test_nonfinite_and_nonpositive_timing_is_rejected(self):
        for value in (0, -1, math.nan, math.inf):
            with self.subTest(value=value), self.assertRaises(ValueError):
                replace(Config(), dt_ms=value)

    def test_nonfinite_noise_and_costs_are_rejected(self):
        for name in ("noise", "threshold", "heavy_cost_ms", "comparison_cost_us"):
            for value in (math.nan, math.inf, -1):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    replace(Config(), **{name: value})

    def test_boolean_counts_and_seeds_are_rejected(self):
        for name in ("width", "height", "frames", "step", "refresh_frames", "seed"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                replace(Config(), **{name: True})

    def test_excessive_cell_frame_budget_is_rejected(self):
        with self.assertRaises(ValueError):
            Config(width=128, height=128, frames=5000)


class ObservationTests(unittest.TestCase):
    def test_observation_freezes_values_and_motion_at_its_boundary(self):
        values = [[0.1, 0.2]]
        motion = [1, 0]
        observation = Observation(0, 0, values, motion)
        values[0][0] = 9
        motion[0] = 7
        self.assertEqual(observation.values, ((0.1, 0.2),))
        self.assertEqual(observation.shift, (1, 0))

    def test_ragged_observation_is_rejected_before_it_reaches_a_strategy(self):
        with self.assertRaises(ValueError):
            Observation(0, 0, [[0.1, 0.2], [0.1]])

    def test_invalid_motion_index_and_timestamp_are_rejected(self):
        for kwargs in ({"index": -1}, {"index": True}, {"time_ms": math.nan},
                       {"time_ms": -1}, {"shift": (1,)}, {"shift": (0.5, 0)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Observation(**{"index": 0, "time_ms": 0, "values": [[0.1]], **kwargs})


if __name__ == "__main__":
    unittest.main()
