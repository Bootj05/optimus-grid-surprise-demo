"""Recognition is isolated from camera frames by explicitly maintained memory."""

import unittest

from optimus_grid.core import AttentionRegion, Config, Observation, translate_grid
from optimus_grid.model import VisualModel
from optimus_grid.strategies import SentinelStrategy, Strategy, synthetic_analyze


class VisualModelTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(width=8, height=8, frames=8, tile_size=2, noise=0, refresh_frames=6)
        self.base = [[0.1] * 8 for _ in range(8)]

    def observation(self, index, values, shift=(0, 0)):
        return Observation(index, index * 50, values, shift)

    def test_initial_model_is_an_independent_immutable_snapshot(self):
        observation = self.observation(0, self.base)
        model = VisualModel(self.cfg)
        snapshot = model.update(observation, observation.values)
        self.assertEqual(snapshot.values, observation.values)
        self.assertIsNot(snapshot.values, observation.values)
        self.assertIsNot(snapshot.values[0], observation.values[0])
        self.assertEqual(snapshot.version, 1)
        self.assertEqual(snapshot.updated_cells, 64)
        self.assertEqual(snapshot.max_age_frames, 0)
        with self.assertRaises(TypeError):
            snapshot.values[0][0] = 1

    def test_generic_strategy_cannot_silently_bypass_the_model_route(self):
        with self.assertRaisesRegex(ValueError, "SentinelStrategy"):
            Strategy("sentinel", self.cfg)

    def test_only_selected_grid_region_imports_new_camera_data(self):
        model = VisualModel(self.cfg)
        first = self.observation(0, self.base)
        initial = model.update(first, first.values)
        camera = [[0.12] * 8 for _ in range(8)]
        camera[1][1] = 0.9
        region = AttentionRegion(0, 0, 2, 2, 0.8, 1)
        snapshot = model.update(self.observation(1, camera), initial.values, (region,))
        self.assertEqual(snapshot.values[1][1], 0.9)
        self.assertEqual(snapshot.values[0][0], 0.12)
        self.assertEqual(snapshot.values[7][7], 0.1)
        self.assertEqual(snapshot.updated_cells, 4)
        self.assertEqual(snapshot.max_age_frames, 1)
        self.assertEqual(initial.values[1][1], 0.1)

    def test_prediction_moves_memory_without_claiming_a_camera_refresh(self):
        model = VisualModel(self.cfg)
        first = self.observation(0, [[(x + y) / 20 for x in range(8)] for y in range(8)])
        initial = model.update(first, first.values)
        predicted = translate_grid(initial.values, 1, -1)
        snapshot = model.update(self.observation(1, predicted, (1, -1)), predicted, ())
        self.assertEqual(snapshot.values, predicted)
        self.assertEqual(snapshot.updated_cells, 0)
        self.assertEqual(snapshot.max_age_frames, 1)

    def test_partial_bootstrap_and_out_of_bounds_regions_are_rejected(self):
        model = VisualModel(self.cfg)
        first = self.observation(0, self.base)
        with self.assertRaises(ValueError):
            model.update(first, first.values, ())
        model.update(first, first.values)
        with self.assertRaises(ValueError):
            model.update(self.observation(1, self.base), first.values,
                         (AttentionRegion(7, 7, 2, 2, 1, 1),))

    def test_analyzer_reads_model_not_raw_camera_even_when_both_exist(self):
        received = []

        def analyze(values, regions=None):
            received.append(values)
            return synthetic_analyze(values, regions)

        strategy = SentinelStrategy(self.cfg, analyzer=analyze)
        strategy.process(self.observation(0, self.base))
        camera = [[0.11] * 8 for _ in range(8)]
        camera[1][1] = 0.9
        observation = self.observation(1, camera)
        decision = strategy.process(observation)
        self.assertEqual(decision.analysis_source, "visual_model")
        self.assertIs(received[-1], decision.model_values)
        self.assertIsNot(received[-1], observation.values)
        self.assertEqual(received[-1][7][7], 0.1)
        self.assertEqual(observation.values[7][7], 0.11)
        self.assertEqual(received[-1][1][1], 0.9)
        self.assertIn((1, 1), decision.detections)
        self.assertEqual(decision.model_updated_cells, 4)
        self.assertEqual(decision.model_max_age_frames, 1)
        self.assertEqual(decision.max_sample_age_frames, 0)

    def test_small_changes_accumulate_against_model_instead_of_previous_frame(self):
        strategy = SentinelStrategy(self.cfg)
        strategy.process(self.observation(0, self.base))
        slow = [row[:] for row in self.base]
        slow[1][1] = 0.2
        first_change = strategy.process(self.observation(1, slow))
        self.assertFalse(first_change.attention.regions)
        self.assertEqual(first_change.model_values[1][1], 0.1)
        slow[1][1] = 0.31
        second_change = strategy.process(self.observation(2, slow))
        self.assertTrue(second_change.attention.regions)
        self.assertEqual(second_change.model_values[1][1], 0.31)
        self.assertEqual(second_change.model_version, 3)


if __name__ == "__main__":
    unittest.main()
