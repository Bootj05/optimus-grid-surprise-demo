"""Bounded inference, detector provenance, real replay and video regressions."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest

from optimus_grid.vision.assets import SAMPLE, WEIGHTS
from optimus_grid.vision.export import export

ROOT = Path(__file__).resolve().parents[1]
VISION = all(importlib.util.find_spec(m) for m in ("cv2", "numpy", "onnxruntime"))
NATIVE = sys.platform.startswith("linux") and shutil.which("c++") is not None
if VISION:
    import cv2
    import numpy as np
    from optimus_grid.vision.benchmark import load_labels, score
    from optimus_grid.vision.grid import VideoGrid
    from optimus_grid.vision.source import frames
    from optimus_grid.vision.detector import Detection, NanoDet
    from optimus_grid.vision.worker import Recognizer, Job
    from optimus_grid.vision.stream import stream


class DemoTests(unittest.TestCase):
    def test_bundled_pulse_is_historical_even_when_recognition_is_late(self):
        with gzip.open(ROOT / "web/take.json.gz") as f:
            data = json.load(f)
        for demo in data.values():
            a, b = [run["frames"] for run in demo["runs"].values()]
            self.assertEqual(len(a), 60)
            self.assertEqual([(f["age"], f["hot"]) for f in a], [(f["age"], f["hot"]) for f in b])
        delayed = data["pulse"]["runs"]["500"]
        self.assertEqual(delayed["frames"][3]["reason"], "onset")
        event = next(r for r in delayed["summary"]["history"] if r["source"] == 3)
        self.assertGreater(event["seen_at"], 4)
        self.assertGreaterEqual(event["latency_ms"], 500)
        targets = [ok for box, ok in zip(event["boxes"], event["current_on_receipt"])
                   if box["label"] == "person" and 548 <= box["box"][0] < 633]
        self.assertEqual(targets, [False, False])
        self.assertEqual(data["pulse"]["images"][0], data["pulse"]["images"][5])

    def test_standalone_export_embeds_data_script_and_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "preview.html"
            export(target)
            html = target.read_text(encoding="utf-8")
            self.assertIn("window.gridRecording=", html)
            self.assertNotIn("<script defer src=", html)
            self.assertNotIn('rel="stylesheet"', html)


@unittest.skipUnless(VISION, "optional video dependencies")
class GridTests(unittest.TestCase):
    def test_no_alias_and_unselected_pixel_is_invisible_to_detector(self):
        camera = np.zeros((90, 90, 3), np.uint8)
        grid = VideoGrid()
        grid.step(camera, 0)
        camera[-1, -1, 0] = 240
        camera[0, 0] = 23
        update = grid.step(camera, 1)
        self.assertTrue(update.signal.changed[-1, -1])
        self.assertFalse(update.signal.strong.any())
        self.assertEqual(grid.image[0, 0].tolist(), [0, 0, 0])
        frozen = grid.freeze()
        camera.fill(65)
        grid.step(camera, 2)
        self.assertEqual(frozen.image()[-1, -1].tolist(), [240, 0, 0])
        self.assertFalse(np.shares_memory(camera, frozen.image()))
        with self.assertRaises(ValueError):
            frozen.image().setflags(write=True)

    def test_regional_validity_and_independent_age_refresh(self):
        camera = np.zeros((48, 96, 3), np.uint8)
        grid = VideoGrid(refresh_ms=200)
        old = grid.step(camera, 0).snapshot
        camera[:4, :4] = 255
        first = grid.step(camera, 100)
        self.assertEqual(first.reason, "onset")
        self.assertTrue(grid.current(old, (70, 0, 94, 24)))
        self.assertFalse(grid.current(old, (2, 0, 35, 18)))
        camera[2, -1] = 12
        update = grid.step(camera, 201)
        self.assertIsNone(update.reason)
        self.assertEqual(grid.image[2, -1, 0], 12)
        self.assertFalse(grid.current(old, (72, 0, 96, 24)))
        self.assertTrue(grid.current(first.snapshot, (0, 0, 22, 24)))
        with self.assertRaises(ValueError):
            grid.step(camera, 201)

    @unittest.skipUnless(NATIVE, "Linux C++17")
    def test_native_matches_reference_ragged_edges_strides_and_thresholds(self):
        rng = np.random.default_rng(44)
        for shape in [(27, 38), (1, 1), (64, 49), (160, 113)]:
            a = VideoGrid(tile=12)
            b = VideoGrid(tile=12, native=True)
            data = np.zeros((*shape, 3), dtype=np.uint8)
            for i in range(24):
                if i % 4:
                    data[-2:, -2:, i % 3] = [127, 128, 38, 37, 255][i % 5]
                else:
                    data[:] = rng.integers(0, 255, data.shape, dtype=np.uint8)
                updates = [g.step(data[:, ::-1], i * 75) for g in (a, b)]
                self.assertEqual(a.freeze(), b.freeze())
                self.assertEqual(updates[0].reason, updates[1].reason)
                for key in ("changed", "strong"):
                    np.testing.assert_array_equal(*(getattr(u.signal, key) for u in updates))
                np.testing.assert_array_equal(a.imported_ms, b.imported_ms)

@unittest.skipUnless(VISION, "optional video dependencies")
class WorkerTests(unittest.TestCase):
    def test_stalled_detector_keeps_onsets_and_coalesces_replaceable_work(self):
        entered, release = threading.Event(), threading.Event()
        grid = VideoGrid()
        camera = np.zeros((60, 90, 3), np.uint8)
        seen = []

        def detect(snap):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")
            seen.append((snap.index, int(snap.image()[0, 0, 0])))
            return ()

        worker = Recognizer(detect)
        signals = []
        try:
            def send(i, reason):
                camera[:5, :5] = 255 if i == 1 else 0
                grid.step(camera, i * 10, lambda s: signals.append(s.onset))
                return worker.submit(Job(grid.freeze(), reason, time.perf_counter()))
            send(0, "bootstrap")
            self.assertTrue(entered.wait(2))
            self.assertTrue(send(1, "onset"))
            self.assertTrue(send(2, "onset"))
            self.assertFalse(send(3, "onset"))
            for i in range(4, 25):
                send(i, "change")
            self.assertTrue(signals[1])
            self.assertEqual(len(signals), 25)
            self.assertFalse(seen)
            _, stats = worker.poll()
            self.assertEqual((stats["pending"], stats["coalesced"], stats["overflow"]), (3, 20, 1))
        finally:
            release.set()
            worker.close()
        self.assertEqual(seen, [(0, 0), (1, 255), (2, 0), (24, 0)])

    def test_exception_has_no_fabricated_detections_and_next_job_runs(self):
        grid = VideoGrid()
        def occasionally_fails(snapshot):
            if not snapshot.index:
                raise ValueError("detector offline")
            return ("ok",)
        worker = Recognizer(occasionally_fails)
        try:
            for i in range(2):
                grid.step(np.zeros((32, 32, 3), np.uint8), 50*i)
                worker.submit(Job(grid.freeze(), "onset", time.perf_counter()))
        finally:
            worker.close()
        results, stats = worker.poll()
        self.assertEqual([r.detections for r in results], [(), ("ok",)])
        self.assertEqual((stats["failed"], stats["completed"]), (1, 1))

    def test_delayed_detector_cannot_stop_video_and_attention(self):
        signals = []
        def sink(i, pts, event):
            signals.append((i, pts))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short.avi"
            output = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"FFV1"), 50, (96, 48))
            for i in range(8):
                frame = np.zeros((48, 96, 3), np.uint8)
                if i == 2:
                    frame[4:16, 5:18] = 255
                output.write(frame)
            output.release()
            def detect(snap):
                return (Detection("pulse", 1.0, (5, 4, 18, 16)),) if snap.image()[7, 7, 0] else ()
            report = next(stream(path, 8, detect, delay_ms=180, signal_sink=sink))
        self.assertEqual(report["frames"], 8)
        self.assertEqual(signals, [(2, 40.0), (3, 60.0)])
        event = next(r for r in report["history"] if r["source"] == 2)
        self.assertEqual(event["current_on_receipt"], [False])
        self.assertGreater(event["seen_at"], event["source"])

    def test_evaluator_requires_class_position_time_and_real_completion(self):
        label = dict(id="entry", start=1, end=2, label="person", box=[0, 0, 0.5, 0.5])
        target = Detection("person", 0.9, (4, 4, 16, 16))
        wrong = Detection("car", 0.8, (4, 4, 16, 16))
        outside = Detection("person", 0.9, (54, 4, 86, 16))
        obs = [(0, 1, [target]), (1, 105, [wrong, outside]), (3, 305, [target])]
        def evaluate():
            return score([label], obs, [0, 100, 200, 300], (100, 100), 200)[0]
        self.assertIsNone(evaluate()["delay_ms"])
        obs.append((2, 301, [target]))
        self.assertEqual(evaluate()["delay_ms"], 201)
        self.assertFalse(evaluate()["on_time"])
        with self.assertRaises(ValueError):
            load_labels(ROOT / "docs/vision/crossing.json", "wrong", 96)

    @unittest.skipUnless(SAMPLE.exists() and WEIGHTS.exists(), "run vision-setup --sample")
    def test_real_detector_reads_immutable_video_memory_only(self):
        clip = frames(SAMPLE, 2)
        first, second = list(clip)
        self.assertEqual((first.pts_ms, second.pts_ms), (0, 100))
        model = VideoGrid()
        frozen = model.step(first.image, first.pts_ms).snapshot
        first.image.fill(0)
        model.step(first.image, second.pts_ms)
        detector = NanoDet()
        with self.assertRaises(TypeError):
            detector(first.image)
        self.assertGreaterEqual(sum(d.label == "person" for d in detector(frozen)), 3)
        self.assertEqual(detector(model.freeze()), ())
