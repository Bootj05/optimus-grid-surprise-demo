"""Exercise the runnable entry points and local API, not only helper functions."""

import csv
import http.client
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from optimus_grid.core import Config
from optimus_grid.server import make_server


ROOT = Path(__file__).resolve().parents[1]


class LocalAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(Config(width=10, height=8, frames=12), port=0)
        cls.server.RequestHandlerClass.log_message = lambda *args: None
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=3)
        cls.server.server_close()

    def request(self, path, method="GET"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_catalog_and_run_share_the_documented_contract(self):
        status, headers, body = self.request("/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        catalog = json.loads(body)
        self.assertEqual(len(catalog["strategies"]), 6)
        self.assertEqual(len(catalog["scenarios"]), 7)
        status, _, body = self.request("/api/run?scenario=blind_spot&seed=2")
        self.assertEqual(status, 200)
        run = json.loads(body)
        self.assertEqual(run["config"]["seed"], 2)
        self.assertEqual(len(run["frames"]), 12)
        self.assertEqual(len(run["summary"]), 6)

    def test_invalid_requests_return_an_explanatory_json_error(self):
        for query in ("frames=-1", "threshold=NaN", "noise=inf", "seed=1.5",
                      "frames=2&frames=3", "frames=", "unknown=1", "frames=361",
                      "width=64&height=48&frames=100", "scenario=unknown", "tile_size=0",
                      "tile_size=2.5", "urgent_threshold=NaN", "urgent_threshold=1.1"):
            with self.subTest(query=query):
                status, headers, body = self.request("/api/run?" + query)
                self.assertEqual(status, 400)
                self.assertIn("application/json", headers["Content-Type"])
                self.assertTrue(json.loads(body)["error"])

    def test_only_whitelisted_assets_are_served(self):
        for path in ("/README.md", "/../README.md", "/%2e%2e/README.md", "/.git/config"):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertEqual(json.loads(body)["error"], "not found")
        for path in ("/", "/app.js", "/style.css", "/icon.svg"):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertTrue(body)

    def test_head_request_does_not_run_an_experiment(self):
        with patch("optimus_grid.server.run_experiment") as run:
            status, _, body = self.request("/api/run", method="HEAD")
            self.assertEqual(status, 405)
            self.assertEqual(body, b"")
            run.assert_not_called()

    def test_second_expensive_request_is_rejected_while_first_is_running(self):
        entered = threading.Event()
        release = threading.Event()
        result = []

        def delayed_run(config):
            entered.set()
            release.wait(timeout=3)
            return {"complete": True}

        with patch("optimus_grid.server.run_experiment", side_effect=delayed_run):
            first = threading.Thread(target=lambda: result.append(self.request("/api/run")), daemon=True)
            first.start()
            try:
                self.assertTrue(entered.wait(timeout=2))
                status, _, body = self.request("/api/run")
                self.assertEqual(status, 503)
                self.assertIn("running", json.loads(body)["error"])
            finally:
                release.set()
                first.join(timeout=3)
        self.assertEqual(result[0][0], 200)


class CLITests(unittest.TestCase):
    def test_compare_exports_parseable_json_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            json_path = Path(directory) / "comparison.json"
            csv_path = Path(directory) / "comparison.csv"
            run = subprocess.run([sys.executable, "demo.py", "compare", "--frames", "12",
                                  "--width", "10", "--height", "8", "--json", str(json_path),
                                  "--csv", str(csv_path)], cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)
            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["summary"]), 6)
            self.assertEqual(data["frames"], [])
            with csv_path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 6)
            self.assertEqual({row["strategy"] for row in rows}, {row["strategy"] for row in data["summary"]})

    def test_module_entry_point_exports_a_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "replay.json"
            run = subprocess.run([sys.executable, "-m", "optimus_grid", "replay", "--frames", "12",
                                  "--width", "10", "--height", "8", "--scenario", "transient",
                                  "--json", str(output)], cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)
            data = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(data["frames"]), 12)
            self.assertEqual(len(data["frames"][0]["results"]), 6)

    def test_legacy_injection_supports_custom_dimensions_without_mutation(self):
        from demo import generate_expected_scene, simulate_frame

        expected = generate_expected_scene(width=3, height=2)
        changed = simulate_frame(expected, surprise_prob=1, rng=random.Random(4))
        self.assertEqual(expected, [[0, 0, 0], [0, 0, 0]])
        self.assertEqual(len(changed), 2)
        self.assertTrue(all(len(row) == 3 for row in changed))
        self.assertEqual(sum(value != 0 for row in changed for value in row), 1)


if __name__ == "__main__":
    unittest.main()
