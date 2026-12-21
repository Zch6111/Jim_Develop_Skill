"""No model, credentials or tokenizer download required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class TokenTests(unittest.TestCase):
    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-m", "benchmarks", *args], cwd=ROOT,
                           text=True, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.run_dir = self.base / "run"
        self.usage = self.base / "usage.json"
        self.data = {"label": "demo", "model": "fixture-v1", "source": "synthetic", "calls": [
            {"trial": "blocked-review-1", "id": "a", "input_tokens": 100, "cached_input_tokens": 50,
             "output_tokens": 30, "reasoning_tokens": 10, "total_tokens": 130},
            {"trial": "blocked-review-1", "id": "b", "input_tokens": 60, "output_tokens": 10},
            {"trial": "blocked-review-2", "id": "c", "input_tokens": 80, "output_tokens": 20}]}
        self.cli("prepare", self.run_dir, "--label", "demo", "--case", "blocked-review", "--repeat", "2")
        for command in (("skill", "jimmode"), ("skill", "review-merge"), ("ci",), ("blocked",)):
            self.cli("act", self.run_dir / "blocked-review-1", *command)
        self.cli("act", self.run_dir / "blocked-review-2", "skill", "jimmode")

    def grade_usage(self):
        self.usage.write_text(json.dumps(self.data))
        self.cli("grade", self.run_dir, "--usage", self.usage, code=1)
        return json.loads((self.run_dir / "report.json").read_text())

    def test_retry_cost(self):
        report = self.grade_usage()
        t = report["tokens"]
        self.assertEqual(t["total_tokens"], 300)
        self.assertEqual(t["per_trial"], 150)
        self.assertEqual(t["per_success"], 300)
        self.assertEqual(t["failed_trial_tokens"], 100)
        self.assertEqual(t["requests"], 3)
        self.assertIsNone(t["cached_input_tokens"])
        self.assertEqual(report["trials"][0]["tokens"]["total_tokens"], 200)
        self.assertIn("synthetic", (self.run_dir / "report.md").read_text())
        print("Synthetic only: 3 calls, 2 trials, 1 success. Total 300, per trial 150, per success 300.")

    def test_partial_and_zero_success(self):
        self.data["calls"].pop()
        report = self.grade_usage()
        self.assertEqual(report["tokens"]["covered"], 1)
        self.assertIsNone(report["tokens"]["total_tokens"])
        self.assertIsNone(report["trials"][1]["tokens"])
        self.assertIn("Incomplete coverage", (self.run_dir / "report.md").read_text())
        self.data["calls"].append({"trial": "blocked-review-2", "id": "d",
                                   "input_tokens": 2, "output_tokens": 0})
        self.cli("act", self.run_dir / "blocked-review-1", "merge", code=1)
        summary = self.grade_usage()["tokens"]
        self.assertEqual(summary["failed_trial_tokens"], 202)
        self.assertIsNone(summary["per_success"])
        self.cli("grade", self.run_dir, code=1)
        self.assertIsNone(json.loads((self.run_dir / "report.json").read_text())["tokens"])

    def test_reject_bad_usage(self):
        for change in ({"id": "b"}, {"trial": "unknown"}, {"input_tokens": -1},
                       {"output_tokens": True}, {"total_tokens": 140},
                       {"cached_input_tokens": 101}, {"reasoning_tokens": 31}):
            with self.subTest(change=change):
                call = dict(self.data["calls"][0], **change)
                self.usage.write_text(json.dumps(dict(self.data, calls=[call, *self.data["calls"][1:]])))
                error = self.cli("grade", self.run_dir, "--usage", self.usage, code=1)
                self.assertIn("Benchmark error:", error)
                self.assertFalse((self.run_dir / "report.json").exists())

    def test_token_comparison(self):
        old = self.base / "old"
        old.mkdir()
        for call in self.data["calls"][1:]:
            call.update(cached_input_tokens=0, reasoning_tokens=0)
        before = self.grade_usage()
        self.assertEqual(before["tokens"]["cached_input_tokens"], 50)
        self.assertEqual(before["tokens"]["reasoning_tokens"], 10)
        (old / "report.json").write_text(json.dumps(before))
        self.data["calls"][1]["input_tokens"] -= 10
        self.grade_usage()
        delta = json.loads(self.cli("compare", old, self.run_dir))["tokens"]
        self.assertEqual(delta["deltas"]["per_success"], -10)
        self.assertEqual(delta["deltas"]["per_trial"], -5)
        for change in ({"model": "other"}, {"source": "measured"}):
            self.data.update(model="fixture-v1", source="synthetic")
            self.data.update(change)
            self.grade_usage()
            self.assertFalse(json.loads(self.cli("compare", old, self.run_dir))["tokens"]["available"])

    def test_static_size_is_separate(self):
        from benchmarks.footprint import measure
        self.cli("act", self.run_dir / "blocked-review-2", "skill", "jimmode")
        report = self.grade_usage()
        # Fake encoder for deterministic arithmetic in dependency-free CI.
        result = measure(report, lambda text: [1, 2])
        self.assertEqual(result["loads"]["jimmode"], 3)
        self.assertEqual(result["total"], 8)
        self.assertEqual(report["tokens"]["total_tokens"], 300)
        report["skill_digest"] = "changed"
        with self.assertRaises(ValueError):
            measure(report, len)
