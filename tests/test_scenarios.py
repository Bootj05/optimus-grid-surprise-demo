"""The physical sequence must be identical for every compared strategy."""

import random
import unittest
from dataclasses import replace

from optimus_grid.core import Config, translate_grid
from optimus_grid.scenarios import SCENARIOS, generate_scenario


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=11, height=7, frames=42, scenario="mixed", seed=17)

    def test_seed_reproduces_values_motion_and_event_labels(self):
        self.assertEqual(generate_scenario(self.config), generate_scenario(self.config))

    def test_strategy_tuning_cannot_change_the_world(self):
        changed = replace(self.config, step=7, threshold=0.65, refresh_frames=2, heavy_cost_ms=1,
                          comparison_cost_us=9, tile_size=10, urgent_threshold=0.85)
        self.assertEqual(generate_scenario(self.config), generate_scenario(changed))

    def test_generation_does_not_consume_the_process_global_rng(self):
        state = random.getstate()
        generate_scenario(self.config)
        self.assertEqual(random.getstate(), state)

    def test_world_frames_and_event_coordinates_are_valid_at_small_sizes(self):
        for scenario in SCENARIOS:
            for width, height in ((1, 1), (3, 2), (11, 7)):
                with self.subTest(scenario=scenario["id"], width=width, height=height):
                    config = replace(self.config, scenario=scenario["id"], width=width, height=height)
                    frames = generate_scenario(config)
                    self.assertEqual(len(frames), config.frames)
                    for index, frame in enumerate(frames):
                        observation = frame.observation
                        self.assertEqual(observation.index, index)
                        self.assertEqual(observation.time_ms, index * config.dt_ms)
                        self.assertEqual(len(observation.values), height)
                        self.assertTrue(all(len(row) == width for row in observation.values))
                        for event in frame.events:
                            self.assertTrue(event.cells)
                            self.assertTrue(all(0 <= x < width and 0 <= y < height for x, y in event.cells))

    def test_ego_motion_matches_the_sensor_shift_without_noise(self):
        frames = generate_scenario(replace(self.config, scenario="ego_motion", noise=0))
        for previous, current in zip(frames, frames[1:]):
            self.assertFalse(current.events)
            dx, dy = current.observation.shift
            self.assertEqual(translate_grid(previous.observation.values, dx, dy), current.observation.values)

    def test_transient_really_disappears_after_two_frames(self):
        frames = generate_scenario(replace(self.config, scenario="transient"))
        active = [frame.observation.index for frame in frames if frame.events]
        self.assertEqual(len(active), 2)
        self.assertEqual(active[1], active[0] + 1)

    def test_persistent_object_does_not_depend_on_detection(self):
        frames = generate_scenario(replace(self.config, scenario="blind_spot", noise=0))
        active = [frame for frame in frames if frame.events]
        self.assertTrue(active)
        self.assertEqual(active[-1].observation.index, self.config.frames - 1)
        for frame in active:
            for x, y in frame.events[0].cells:
                self.assertGreaterEqual(frame.observation.values[y][x], 0.9)

    def test_unknown_scenario_is_rejected(self):
        with self.assertRaises(ValueError):
            generate_scenario(replace(self.config, scenario="not-a-scenario"))


if __name__ == "__main__":
    unittest.main()
