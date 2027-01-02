"""Optional real encode/decode tests using only generated, silent animations."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from optimus_grid.core import Config, EventTruth, Observation, WorldFrame
from optimus_grid.experiment import run_frames
from optimus_grid.strategies import SentinelStrategy, synthetic_analyze
from optimus_grid.video_tests import (
    area_average_frame, decode_clip, decoded_world_frames, encode_clip,
    pixel_roundtrip_error, run_video_tests,
)


class VideoPoolingTests(unittest.TestCase):
    def test_all_pixels_contribute_to_area_mean(self):
        data = bytes([255, 0, 20, 20,
                      0, 0, 20, 20,
                      40, 40, 60, 60,
                      40, 40, 60, 60])
        grid = area_average_frame(data, 4, 4, 2, 2)
        self.assertAlmostEqual(grid[0][0], 0.25)
        self.assertAlmostEqual(grid[0][1], 20 / 255)
        self.assertAlmostEqual(grid[1][0], 40 / 255)
        self.assertAlmostEqual(grid[1][1], 60 / 255)
        self.assertAlmostEqual(sum(sum(row) for row in grid) * 4 * 255, sum(data))

    def test_pooling_rejects_partial_buffers_and_nonintegral_blocks(self):
        for data, width, height, grid_width, grid_height in (
            (b"\0" * 15, 4, 4, 2, 2), (b"\0" * 16, 4, 4, 3, 2),
        ):
            with self.subTest(grid_width=grid_width), self.assertRaises(ValueError):
                area_average_frame(data, width, height, grid_width, grid_height)

    def test_masks_remain_outside_the_decoded_observation(self):
        source = (WorldFrame(Observation(0, 0, [[0.1, 0.1]], shift=(1, 0)),
                             (EventTruth("test", "Test", ((1, 0),)),)),)
        decoded = decoded_world_frames(source, (((0.2, 0.3),),))
        self.assertEqual(decoded[0].observation.values, ((0.2, 0.3),))
        self.assertEqual(decoded[0].events, source[0].events)
        self.assertEqual(decoded[0].observation.shift, (1, 0))
        self.assertFalse(hasattr(decoded[0].observation, "events"))
        with self.assertRaises(ValueError):
            decoded_world_frames(source, ())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "Optional video round-trip tests require FFmpeg and FFprobe")
class VideoCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.path = Path(cls.temporary.name) / "codec-test.mp4"
        cls.config = Config(width=6, height=4, frames=12, tile_size=2, noise=0,
                            scenario="transient", refresh_frames=100)
        frames = []
        for index in range(cls.config.frames):
            values = [[0.1 + 0.04 * index] * 6 for _ in range(4)]
            events = ()
            if index == 5:
                values[2][4] = 0.95
                events = (EventTruth("flash", "One-frame flash", ((4, 2),)),)
            frames.append(WorldFrame(Observation(index, index * 50, values), events))
        cls.source = tuple(frames)
        cls.encoded_metadata = encode_clip(cls.source, cls.path, fps=20, scale=4)
        cls.grids, cls.metadata = decode_clip(cls.path, 6, 4, expected_frames=12)
        cls.decoded = decoded_world_frames(cls.source, cls.grids)

    def test_actual_clip_codec_dimensions_count_and_silence(self):
        self.assertEqual(self.metadata["codec"], "h264")
        self.assertEqual((self.metadata["width"], self.metadata["height"]), (24, 16))
        self.assertEqual(self.metadata["decoded_frame_count"], 12)
        self.assertEqual(self.metadata["fps"], 20)
        self.assertEqual(self.metadata["audio_streams"], 0)
        self.assertGreater(self.metadata["size_bytes"], 0)
        self.assertEqual(len(self.grids), 12)
        self.assertTrue(all(len(grid) == 4 and all(len(row) == 6 for row in grid) for grid in self.grids))

    def test_decoder_preserves_presentation_order_and_visible_transient(self):
        for index, grid in enumerate(self.grids):
            self.assertAlmostEqual(grid[0][0], 0.1 + 0.04 * index, delta=0.05)
        self.assertGreater(self.grids[5][2][4], 0.8)
        self.assertLess(self.grids[4][2][4], 0.72)
        self.assertLess(self.grids[6][2][4], 0.72)
        error = pixel_roundtrip_error(self.source, self.decoded)
        self.assertEqual(error["compared_cells"], 12 * 6 * 4)
        self.assertLess(error["mean_absolute_error"], 0.03)

    def test_decoder_refuses_misaligned_labels_or_geometry(self):
        with self.assertRaises(ValueError):
            decode_clip(self.path, 6, 4, expected_frames=11)
        with self.assertRaises(ValueError):
            decode_clip(self.path, 5, 4, expected_frames=12)

    def test_decoded_pixels_use_the_same_model_pipeline_and_event_evaluator(self):
        result = run_frames(self.config, self.decoded, include_trace=True,
                            scenario_metadata={"id": "codec_test", "name": "Codec test"})
        rows = {row["strategy"]: row for row in result["summary"]}
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows["full"]["detected_events"], 1)
        self.assertEqual(rows["sentinel"]["detected_events"], 1)
        self.assertEqual(rows["sentinel"]["first_detection_median_ms"], 0)
        for index, frame in enumerate(result["frames"]):
            sentinel = frame["results"]["sentinel"]
            self.assertEqual(sentinel["analysis_source"], "visual_model")
            self.assertEqual(sentinel["model_version"], index + 1)
            self.assertIsNotNone(sentinel["model_values"])

    def test_recognizer_reads_published_model_not_decoded_camera_buffer(self):
        calls = []
        instance = None

        def analyze(values, regions=None):
            snapshot = instance.model.snapshot
            camera = self.decoded[snapshot.frame_index].observation.values
            self.assertIs(values, snapshot.values)
            self.assertIsNot(values, camera)
            self.assertTrue(all(model_row is not camera_row for model_row, camera_row in zip(values, camera)))
            calls.append(snapshot.frame_index)
            return synthetic_analyze(values, regions)

        def factory(strategy_id, config):
            nonlocal instance
            self.assertEqual(strategy_id, "sentinel")
            instance = SentinelStrategy(config, analyzer=analyze)
            return instance

        with patch("optimus_grid.experiment.make_strategy", side_effect=factory):
            result = run_frames(self.config, self.decoded, strategy_ids=("sentinel",))
        self.assertTrue(calls)
        self.assertIn(5, calls)
        self.assertEqual(result["summary"][0]["detected_events"], 1)

    def test_report_contains_actual_roundtrips_and_no_full_frame_dump(self):
        with tempfile.TemporaryDirectory() as directory:
            report = run_video_tests(Path(directory), frames=12)
            saved = json.loads((Path(directory) / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["kind"], "video_validation")
            self.assertEqual(len(saved["clips"]), 3)
            for clip in report["clips"]:
                self.assertTrue((Path(directory) / clip["file"]).is_file())
                self.assertEqual(clip["decoded_frame_count"], 12)
                self.assertEqual(clip["video_metadata"]["audio_streams"], 0)
                self.assertEqual(len(clip["decoded_summary"]), 6)
                self.assertEqual(clip["pixel_roundtrip"]["compared_cells"], 12 * 30 * 20)
                self.assertNotIn("frames", clip)


if __name__ == "__main__":
    unittest.main()
