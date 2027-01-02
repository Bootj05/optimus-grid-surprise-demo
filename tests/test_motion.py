"""Motion, evidence timing, falsifiable forecasts and cross-camera isolation."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import tempfile
import threading
from time import perf_counter
import unittest

from optimus_grid.cli import build_parser
from optimus_grid.vision.export import export
from tests.test_vision import NATIVE, ROOT, VISION

if VISION:
    import cv2
    import numpy as np
    from optimus_grid.rig.detector import orange
    from optimus_grid.rig.trial import Observer, run, suite
    from optimus_grid.rig.world import World
    from optimus_grid.vision.detector import Detection
    from optimus_grid.vision.grid import Snapshot, VideoGrid
    from optimus_grid.vision.motion import Motion
    from optimus_grid.vision.tracks import TrackMemory
    from optimus_grid.vision.worker import Job, Recognizer


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(ROOT / "web/rig.json.gz") as f:
            cls.data = json.load(f)
        cls.takes = cls.data["scenes"]

    def test_recording_and_public_results_agree(self):
        report = json.loads((ROOT / "docs/motion/results.json").read_text())
        self.assertEqual(len(report["runs"]), len(report["seeds"])*8)
        for name, take in self.takes.items():
            summary = take["summary"]
            self.assertIn(summary, report["runs"])
            self.assertEqual(summary["scene"], name)
            rows = take["frames"]
            self.assertEqual(len(rows), summary["frames"])
            self.assertEqual(sum(len(row["hot"]) for row in rows), summary["active"])
            self.assertEqual([i for i, row in enumerate(rows) if row["surprise"]], summary["surprises"])
            for i, row in enumerate(rows):
                for key in ("image", "overhead"):
                    self.assertTrue(0 <= row[key] < len(self.data["images"]))
                for track in row["tracks"]:
                    self.assertLessEqual(track["source"], i)
                    self.assertEqual(track["observed"], track["source"] == i)

    def test_no_hidden_or_oracle_measurements(self):
        straight, bounce = (self.takes[name]["frames"] for name in ("pass", "bounce"))
        for i in range(51):
            self.assertEqual(straight[i]["image"], bounce[i]["image"])
            self.assertEqual(straight[i]["tracks"], bounce[i]["tracks"])
        self.assertNotEqual(straight[50]["overhead"], bounce[50]["overhead"])
        for rows in (straight, bounce):
            blind = [r for r in rows if r["truth"]["state"] == "hidden"]
            self.assertTrue(blind)
            self.assertTrue(all(r["tracks"] and not any(t["observed"] for t in r["tracks"]) for r in blind))
            self.assertLess(blind[0]["tracks"][0]["radius"], blind[-1]["tracks"][0]["radius"])
        self.assertGreater(bounce[56]["error"], straight[56]["error"]*3)

    def test_expected_and_unexpected_returns_are_distinct(self):
        normal, surprise = (self.takes[k]["summary"] for k in ("pass", "bounce"))
        self.assertTrue(normal["same_id"])
        self.assertLess(normal["prediction_median_px"], normal["hold_median_px"])
        self.assertFalse(surprise["same_id"])
        self.assertFalse(normal["surprises"])
        self.assertEqual(len(surprise["surprises"]), 1)
        self.assertLess(surprise["hidden_frames"][-1], surprise["surprises"][0])
        self.assertLess(surprise["surprises"][0], surprise["after"])
        self.assertEqual(self.takes["empty"]["summary"]["observations"], 0)

    def test_offline_export_and_command_registration_without_vision_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp, "motion.html")
            export(file, motion=True)
            html = file.read_text(encoding="utf-8")
            self.assertIn("window.rigRecording=", html)
            self.assertNotIn("<script defer src=", html)
            self.assertNotIn('rel="stylesheet"', html)
        self.assertTrue(build_parser().parse_args(["watch", "--feedback"]).feedback)
        self.assertTrue(build_parser().parse_args(["motion-lab", "--no-feedback"]).no_feedback)
        self.assertFalse(build_parser().parse_args(["stress"]).motion)


@unittest.skipUnless(VISION, "optional video dependencies")
class AlignmentTests(unittest.TestCase):
    @staticmethod
    def pair():
        image = np.random.default_rng(42).integers(50, 180, (240, 384, 3), dtype=np.uint8)
        shifted = cv2.warpAffine(image, np.float32([[1, 0, 7], [0, 1, -3]]), (384, 240))
        return image, shifted+30

    def test_integer_pan_exposure_and_new_view_are_distinct_from_an_object(self):
        old, new = self.pair()
        g = VideoGrid(motion=True)
        snapshot = g.step(old, 0).snapshot
        u = g.step(new, 50)
        self.assertTrue(u.motion.moved)
        self.assertEqual(u.motion.offset, 30)
        self.assertFalse(u.signal.changed.any())
        self.assertFalse(u.signal.onset)
        self.assertTrue(u.signal.revealed[:, 0].all())
        self.assertTrue(u.signal.revealed[-1].all())
        self.assertFalse(u.signal.revealed[0, 1:].any())
        self.assertTrue(u.imported.all())
        self.assertFalse(g.current(snapshot, (60, 60, 80, 80)))
        np.testing.assert_array_equal(g.image, new)
        np.testing.assert_array_equal(snapshot.image(), old)

    def test_flash_interrupts_during_pan_and_does_not_alias_memory(self):
        old, new = self.pair()
        new[80:92, 110:122] = 0
        g = VideoGrid(motion=True)
        g.step(old, 0)
        seen = []
        u = g.step(new, 50, lambda s: seen.append((s.onset, g.image.tobytes() == old.tobytes())))
        self.assertEqual(seen, [(True, True)])
        self.assertEqual(u.reason, "onset")
        self.assertTrue(u.signal.strong[3, 4])
        new[:] = 0
        self.assertGreater(u.snapshot.image().sum(), 0)

    def test_equal_brightness_keeps_channel_only_changes(self):
        image = np.zeros((96, 128, 3), np.uint8)
        image[:] = (255, 0, 0)
        grid = VideoGrid(motion=True)
        grid.step(image, 0)
        image[20:40, 30:50] = (0, 49, 0)
        self.assertEqual(int(np.ptp(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))), 0)
        self.assertEqual(grid.step(image, 50).reason, "onset")

    def test_textureless_fallback_cannot_silence_a_transient(self):
        g = VideoGrid(motion=True)
        image = np.zeros((150, 320, 3), np.uint8)
        g.step(image, 0)
        image[20:40, 100:120] = 255
        u = g.step(image, 1)
        self.assertEqual(u.motion.status, "uncertain")
        self.assertEqual(u.reason, "onset")
        self.assertIsNone(u.signal.revealed)

    @unittest.skipUnless(NATIVE, "Linux C++17")
    def test_native_and_opencv_have_identical_predictive_policy(self):
        observers = [Observer(native=n) for n in (False, True)]
        world = World()
        for i in (0, 1, 2, 15, 16, 17, 26, 30, 32, 34, 36, 39, 43, 46, 49):
            frame, _ = world.render(i)
            left, right = [o.step(frame, i*50) for o in observers]
            self.assertEqual(left, right)
            self.assertEqual(observers[0].grid.freeze(), observers[1].grid.freeze())


@unittest.skipUnless(VISION, "optional video dependencies")
class TrackingTests(unittest.TestCase):
    def snap(self, i):
        return Snapshot(i, i*100, 256, 96, 24, bytes(256*96*3), b"")

    def target(self, x, label="ball", size=20):
        return Detection(label, .9, (x, 24, x+size, 24+size))

    def test_delayed_observations_move_in_source_time_and_never_rewind(self):
        memory = TrackMemory()
        for i in range(4):
            memory.advance(i, i*100)
        self.assertTrue(memory.observe(self.snap(0), [self.target(10)]))
        self.assertTrue(memory.observe(self.snap(1), [self.target(20)]))
        self.assertFalse(memory.observe(self.snap(0), [self.target(200)]))
        self.assertFalse(memory.observe(self.snap(4), [self.target(200)]))
        t, = memory.view()
        self.assertFalse(t["observed"])
        self.assertEqual(t["age_ms"], 200)
        self.assertEqual(t["hold"], [30, 34])
        self.assertEqual(t["center"], [50, 34])
        memory.advance(4, 2201)
        self.assertEqual(memory.view(), [])
        self.assertFalse(memory.observe(self.snap(2), [self.target(50)]))

    def test_camera_shift_is_removed_before_object_velocity_is_estimated(self):
        memory = TrackMemory()
        m = Motion("warped", np.array([[1., 0, 7], [0, 1, 0], [0, 0, 1]]))
        for i in range(5):
            memory.advance(i, i*100, m)
        for i in range(3):
            memory.observe(self.snap(i), [self.target(10+i*7)])
        t, = memory.view()
        self.assertEqual(t["velocity"], [0., 0.])
        self.assertEqual(t["center"], [48., 34.])
        self.assertEqual(t["growth"], 0.)

    def test_match_is_one_to_one_even_for_same_class_and_different_order(self):
        memory = TrackMemory()
        for i in range(2):
            memory.advance(i, i*100)
        memory.observe(self.snap(0), [self.target(8), self.target(60)])
        memory.observe(self.snap(1), [self.target(61), self.target(9), self.target(12, "cat")])
        self.assertEqual([(t["id"], t["hits"], t["label"]) for t in memory.view()],
                         [(1, 2, "ball"), (2, 2, "ball"), (3, 1, "cat")])

    def test_cut_forgets_tracks_and_rejects_delayed_evidence_from_previous_scene(self):
        for feedback in (False, True):
            grid, memory = VideoGrid(motion=True), TrackMemory()
            image = np.zeros((96, 256, 3), np.uint8)
            start = memory.step(grid, image, 0, feedback=feedback)
            memory.observe(start.snapshot, [self.target(10)])
            memory.step(grid, image, 100, feedback=feedback)
            delayed = grid.freeze()
            image[:] = 255
            cut = memory.step(grid, image, 200, feedback=feedback)
            self.assertTrue(cut.signal.onset)
            self.assertFalse(memory.observe(delayed, [self.target(15)]))
            self.assertEqual(memory.view(), [])

    def test_capacity_expiry_and_growth(self):
        memory = TrackMemory(max_tracks=2, max_poses=4)
        for i in range(3):
            memory.advance(i, i*100)
            memory.observe(self.snap(i), [self.target(30, size=20+i*3), self.target(120), self.target(170)])
        self.assertEqual(len(memory.view()), 2)
        self.assertGreater(memory.view()[0]["growth"], 0)
        for i in range(3, 7):
            memory.advance(i, i*100)
        self.assertEqual(len(memory.poses), 4)
        self.assertFalse(memory.view())
        with self.assertRaises(ValueError):
            memory.advance(7, 600)

    def test_surprise_reaches_sink_before_model_and_detector_and_is_latched(self):
        grid, memory = VideoGrid(tile=12), TrackMemory()
        im = np.zeros((96, 256, 3), np.uint8)
        for i in range(3):
            memory.step(grid, im, 100*i)
            memory.observe(grid.freeze(), [self.target(15+15*i)])
        seen = []
        im[24:48, 48:72] = 60
        u = memory.step(grid, im, 800, lambda s: seen.append((bool(s.unexpected), int(grid.image.max()))))
        self.assertEqual(seen, [(True, 0)])
        self.assertEqual(u.reason, "surprise")
        self.assertEqual(int(u.snapshot.image().max()), 60)
        im[24:48, 48:72] = 0
        self.assertFalse(memory.step(grid, im, 850).signal.unexpected)

    def test_protected_prediction_survives_slow_detector_and_replaceable_jobs(self):
        entered, release = threading.Event(), threading.Event()
        seen = []

        def detect(snap):
            entered.set()
            release.wait(5)
            seen.append(snap.index)
            return ()

        worker = Recognizer(detect)
        try:
            for i, reason in enumerate(("bootstrap", "surprise", "recheck", "change")):
                worker.submit(Job(self.snap(i), reason, perf_counter()))
                self.assertTrue(entered.wait(2))
        finally:
            release.set()
            worker.close()
        self.assertEqual(seen, [0, 1, 3])


@unittest.skipUnless(VISION, "optional video dependencies")
class WorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)

    def test_regenerate_two_counterfactuals_without_labels(self):
        normal, bounce = run("pass"), run("bounce")
        self.assertTrue(normal["same_id"])
        self.assertFalse(normal["surprises"])
        self.assertLess(normal["prediction_median_px"], normal["hold_median_px"]/2)
        self.assertEqual(bounce["hidden_observations"], 0)
        self.assertFalse(bounce["same_id"])
        self.assertTrue(any(bounce["hidden_frames"][-1] < i < bounce["after"] for i in bounce["surprises"]))

    def test_observer_cannot_use_overhead_pixels_or_truth(self):
        eye, overhead = World(), World(camera=1)
        image, truth = eye.render(50)
        check, label = overhead.render(50)
        self.assertEqual(truth.visible, 0.)
        self.assertEqual(label.visible, 1.)
        self.assertEqual(truth.position, label.position)
        self.assertFalse(Observer().step(image, 0)["tracks"])
        self.assertTrue(Observer().step(check, 0)["tracks"])
        with self.assertRaises(TypeError):
            orange(image)

    def test_invalid_experiments_fail_before_rendering(self):
        for seeds in ([], [1, 1], [-1], list(range(13))):
            with self.assertRaises(ValueError):
                suite(seeds)
