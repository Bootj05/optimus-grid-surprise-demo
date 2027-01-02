"""Budget, recorded evidence, source-time association and spatial allocation."""

from __future__ import annotations

import gzip
import json
import unittest

from optimus_grid.cli import build_parser
from tests.test_vision import ROOT, VISION

if VISION:
    import cv2
    import numpy as np
    from optimus_grid.rig.budget import paired
    from optimus_grid.rig.detector import orange
    from optimus_grid.rig.world import World
    from optimus_grid.vision.detector import Detection
    from optimus_grid.vision.forecast import Allowance, ScenarioMemory, allocate, hypotheses
    from optimus_grid.vision.grid import VideoGrid
    from optimus_grid.vision.tracks import Track


class RecordedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(ROOT/"web/forecast.json.gz") as f:
            cls.data = json.load(f)
        cls.scenes = cls.data["scenes"]
        cls.report = json.loads((ROOT/"docs/forecast/results.json").read_text())

    def test_bench_and_stream_options_are_separate(self):
        parser = build_parser()
        self.assertTrue(parser.parse_args(["forecast-bench", "--videos"]).videos)
        live = parser.parse_args(["watch", "--predict", "--tiles", "9", "--hz", "3"])
        self.assertEqual((live.predict, live.tiles, live.hz), (True, 9, 3.))
        self.assertFalse(parser.parse_args(["stress", "--feedback"]).predict)

    def test_replay_matches_report_and_causal_budget(self):
        self.assertEqual(len(self.scenes), 6)
        for name, take in self.scenes.items():
            summary = next(r["policies"] for r in self.report["synthetic"]
                           if r["seed"] == self.data["seed"] and r["scene"] == name)
            self.assertEqual(summary, take["summary"])
            for i, frame in enumerate(take["frames"]):
                self.assertEqual(frame["v04"]["reason"], frame["matched"]["reason"])
                for key in summary:
                    rows = frame[key]["plan"]
                    used = [k for p in rows for k in p["tiles"]]
                    self.assertLessEqual(len(used), take["tiles"])
                    self.assertEqual(len(used), len(set(used)))
                    self.assertTrue(all(p["source"] < i for p in rows))
                    self.assertTrue(all(0 <= k < 336 for k in used))
                    for identity in {p["id"] for p in rows}:
                        branches = [p for p in rows if p["id"] == identity]
                        self.assertEqual([p["mode"] for p in branches], ["go", "stop", "return"])
                        self.assertAlmostEqual(sum(p["weight"] for p in branches), 1., places=3)
            for key, metrics in summary.items():
                self.assertEqual(metrics["calls"], take["frames"][-1][key]["calls"])
                self.assertLessEqual(metrics["calls"], summary["v04"]["calls"])

    def test_hidden_reversal_is_not_oracle_data(self):
        a,b = (self.scenes[s]["frames"] for s in ("bounce","pass"))
        for i in range(51):
            self.assertEqual(a[i]["image"], b[i]["image"])
            self.assertEqual(a[i]["matched"], b[i]["matched"])
        self.assertNotEqual(a[52]["center"], b[52]["center"])
        self.assertEqual(a[52]["matched"], b[52]["matched"])
        self.assertTrue(a[59]["matched"]["surprise"])
        self.assertEqual(a[63]["matched"]["tracks"][0]["mode"], "return")
        self.assertFalse(a[63]["matched"]["tracks"][0]["observed"])
        self.assertEqual([t["id"] for t in a[66]["matched"]["tracks"]], [1])
        self.assertEqual([t["id"] for t in a[66]["v04"]["tracks"]], [1, 2])

    def test_outcomes_include_controls_and_misses(self):
        for run in self.report["synthetic"]:
            arms = run["policies"]
            if run["scene"] in ("dual", "bounce"):
                self.assertFalse(arms["v04"]["same_id"])
                self.assertTrue(arms["matched"]["same_id"])
            if run["scene"] == "dual":
                self.assertEqual(arms["matched"]["probes"], arms["flat"]["probes"])
                self.assertGreater(arms["matched"]["near_tiles"], arms["flat"]["near_tiles"])
            if run["scene"] == "stop":
                self.assertLess(arms["matched"]["covered"], arms["matched"]["hidden"])
            for row in arms.values():
                self.assertEqual(row["hidden_observed"], 0)
                self.assertLessEqual(row["calls"], arms["v04"]["calls"])
        for clip in self.report["clips"]:
            arms = clip["policies"]
            self.assertEqual(arms["v04"]["requested"], arms["matched"]["requested"])
            self.assertEqual(arms["v04"]["first_source"], arms["matched"]["first_source"])
            self.assertLessEqual(arms["adaptive"]["calls"], arms["v04"]["calls"])
            for row in arms.values():
                self.assertEqual(len(row["cpu_runs_ms"]), self.report["video_repeats"])
                self.assertLessEqual(row["hits_within_cpu"], row["hits"])
                self.assertEqual(row["hits"], sum(t is not None for t in row["first_source"].values()))

    def test_hardware_replay_charges_map_writes_and_never_delays_normal_irq(self):
        rtl = json.loads((ROOT/"web/interrupts.json").read_text())
        self.assertTrue(rtl["parity"])
        for trial in rtl["runs"]:
            self.assertEqual(len(trial["events"]), trial["frames"]-1)
            for row in trial["events"]:
                a,b = row["normal"], row["predict"]
                self.assertEqual(a["clocks"], 576*324)
                self.assertEqual(b["setup"], row["armed"]+bool(row["armed"]))
                if a["clock"]:
                    self.assertLessEqual(b["clock"], a["clock"])
                if not row["armed"]:
                    self.assertEqual(a, b)


@unittest.skipUnless(VISION, "needs optional vision dependencies")
class ForecastTests(unittest.TestCase):
    def setUp(self):
        cv2.setNumThreads(1)

    def test_bucket_has_one_global_ceiling_and_no_idle_credit_spike(self):
        bucket = Allowance(4, 5)
        self.assertEqual([bucket.request(t) for t in (0, 10, 20, 250, 8000, 8001, 8900)],
                         [True, True, False, True, True, True, False])
        self.assertEqual((bucket.used, bucket.denied), (5, 2))
        for kw in (dict(tiles=0), dict(tiles=129), dict(hz=float("nan")), dict(limit=-1)):
            with self.assertRaises(ValueError):
                ScenarioMemory(**kw)

    def test_consequence_and_uncertainty_compete_across_tracks(self):
        base = dict(id=1, source=1, age_ms=80, hold=[60, 60], velocity=[80, 0],
                    growth=0., size=[30, 30], radius=6.)
        other = dict(base, id=2, hold=[300, 240])
        for a,b,flat in ((base, other, False), (base, dict(other, age_ms=1200, radius=36.), True)):
            plan = [p for row in (a,b) for p in hypotheses(row, 576, 324, (0.,0.,0.), flat=flat)]
            allocate(plan, np.zeros((14,24),bool), 24, 12)
            self.assertGreater(sum(len(p["tiles"]) for p in plan[3:]), 6)
            self.assertEqual(sum(len(p["tiles"]) for p in plan), 12)

    def test_intake_and_signal_do_not_wait_for_allowance(self):
        grid, memory = VideoGrid(), ScenarioMemory(limit=0)
        image = np.zeros((48,96,3), np.uint8)
        seen = []
        memory.step(grid,image,0)
        image[1:4, 4:7] = 255
        row = memory.step(grid,image,50,lambda sig: seen.append((sig.onset, grid.image.max())))
        self.assertEqual(seen, [(True,0)])
        self.assertIsNone(row.snapshot)
        self.assertTrue(grid.dirty)
        np.testing.assert_array_equal(grid.image, image)

    def test_source_time_association_does_not_borrow_later_evidence(self):
        for valid in (True, False):
            g, m = VideoGrid(), ScenarioMemory(slots={0:"bootstrap", 1:"recheck", 2:"recheck"})
            pixels = np.zeros((100, 440, 3), np.uint8)
            m.step(g,pixels,0)
            m.tracks[1] = Track(1,"ball",0,0.,120.,50.,32.,32.,100.,0.,hits=4)
            m.created = 1
            m.colors[1] = ((0,0,180),(40,40,255))
            if valid:
                pixels[38:62,95:125,2] = 255
            snap = m.step(g,pixels,1200).snapshot
            pixels[35:65,90:125,2] = 200
            m.step(g,pixels,1250)
            self.assertGreater(m.plan[2]["support"], .12)
            self.assertTrue(m.observe(snap,[Detection("ball",.95,(99,34,131,66))]))
            self.assertEqual(m.created, 1 if valid else 2)
            self.assertFalse(m.observe(snap,[]))

    def test_no_phantom_updates_and_bounded_history(self):
        m,g = ScenarioMemory(slots={i:"recheck" for i in range(35)}, max_poses=4), VideoGrid()
        pixels = np.ones((100,120,3), np.uint8)
        snap=m.step(g,pixels,0).snapshot
        m.observe(snap, [Detection("ball",.99,(30,30,50,50))])
        for i in range(1,35):
            m.step(g,pixels,i*60)
            self.assertLessEqual(len(m.pending), 4)
        self.assertFalse(m.view() or m.colors or m.evidence or m.plan)

    def test_real_code_uses_identical_model_bytes_at_matched_slots(self):
        scene=World("bounce")
        samples=[(scene.render(i)[0], i*50) for i in range(6)]
        trials, metrics = paired(samples, orange, tiles=6, repeats=2)
        self.assertEqual(trials["matched"].observations, trials["v04"].observations)
        self.assertLessEqual(metrics["adaptive"]["calls"], metrics["v04"]["calls"])
