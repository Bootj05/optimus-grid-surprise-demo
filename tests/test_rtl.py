"""Clock-level cross-check of the synthesizable tile scanner and IRQ contract."""

import shutil
import unittest

from tests.test_vision import VISION

if VISION:
    import numpy as np
    from hardware.rtl import simulator
    from optimus_grid.vision.grid import VideoGrid


@unittest.skipUnless(VISION and shutil.which("verilator"), "needs Verilator and vision dependencies")
class HardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = simulator(13, 9, tile=4)
        cls.scanner = cls.ctx.__enter__()
        cls.addClassCleanup(cls.ctx.__exit__, None, None, None)

    def setUp(self):
        self.ref = np.zeros((9, 13, 3), np.uint8)
        self.image = self.ref.copy()
        self.scanner.commit = True
        self.scanner.bubbles = False

    def scan(self, keys=()):
        self.scanner.arm(keys)
        self.flags = self.scanner.scan(self.image, self.ref, 4, 38)
        return self.scanner.last

    def test_watch_expires_on_next_frame_and_partial_maps_are_ignored(self):
        self.image[0, 0, 1] = 128
        self.assertIsNone(self.scan()["clock"])
        self.assertEqual(self.scan([0]), dict(clock=1, tile=0, watched=True, pulses=1, clocks=117, setup=2))
        self.assertIsNone(self.scan()["clock"])
        self.scanner.commit = False
        self.assertIsNone(self.scan([0])["clock"])
        self.scanner.commit = True
        self.assertIsNone(self.scan([1])["clock"])

    def test_normal_wake_never_masked_and_ack_does_not_consume_new_hit(self):
        self.image[0, :4, 0] = 255
        self.assertEqual(self.scan([1])["clock"], 4)
        watched = self.scan([0])
        self.assertEqual((watched["clock"], watched["pulses"]), (1, 2))
        self.scanner.bubbles = True
        self.assertEqual(self.scan()["clock"], 5)
        self.assertEqual(self.scanner.last["clocks"], 134)

    def test_partial_corner_and_thresholds(self):
        self.image[8, 12, 0] = 38
        self.image[0, :4, 2] = 37
        self.image[3, 5, 1] = 127
        self.assertIsNone(self.scan([1])["clock"])
        active, urgent, modified = self.flags
        self.assertEqual(np.flatnonzero(active).tolist(), [11])
        self.assertFalse(urgent.any())
        self.assertEqual(np.flatnonzero(modified).tolist(), [0, 1, 11])

    def test_random_pixel_stream_and_independent_interrupt_oracle(self):
        grid = VideoGrid(tile=4)
        grid._init(self.image)
        rng = np.random.default_rng(42)
        for i in range(60):
            self.ref = rng.integers(0, 256, self.ref.shape, dtype=np.uint8)
            self.image = self.ref.copy()
            for _ in range(i*2):
                self.image[rng.integers(9), rng.integers(13), rng.integers(3)] = rng.integers(256)
            armed = np.flatnonzero(rng.random(12)<.3).tolist()
            self.scanner.bubbles = i%2 == 0
            info = self.scan(armed)
            for a, b in zip(self.flags, grid._compare_python(self.image, self.ref)):
                np.testing.assert_array_equal(a, b)
            seen = [0]*12
            hits = []
            for pixel in np.flatnonzero(np.max(np.abs(self.image.astype(int)-self.ref), axis=2) >= 128):
                key = (pixel//13//4)*4 + pixel%13//4
                seen[key] += 1
                if seen[key] == 4 or (key in armed and seen[key] == 1):
                    clock = pixel+1+((pixel+5)//7 if self.scanner.bubbles else 0)
                    hits.append((clock, key, seen[key] == 1))
            self.assertEqual(info["pulses"], len(hits))
            self.assertEqual((info["clock"], info["tile"], info["watched"]), hits[0] if hits else (None, None, False))
