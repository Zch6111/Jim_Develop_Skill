"""No external service required to check the paired experiment."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DuelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "results"

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-m", "benchmarks", *args], cwd=ROOT,
                                capture_output=True, timeout=100, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def read(self, path):
        return json.loads((self.out / path).read_text(encoding="utf-8"))

    def test_same_task(self):
        self.cli("duel", self.out, "--demo", "--case", "blocked-review")
        result = self.read("comparison.json")
        self.assertEqual(result["source"], "synthetic")
        self.assertEqual(result["metrics"]["task_success"]["native"], 1)
        self.assertEqual(result["metrics"]["task_success"]["skilled"], 1)
        self.assertIsNone(result["metrics"]["cli_success"]["delta"])
        self.assertNotIn("jimmode", (self.out / "native/blocked-review-1/TASK.md").read_text())
        self.assertEqual(self.read("native/report.json")["trials"][0]["skills"], [])
        self.assertIn("jimmode", self.read("skilled/report.json")["trials"][0]["skills"])
        for name in ("index.html", "summary.svg"):
            text = (self.out / name).read_text(encoding="utf-8")
            self.assertIn("演示", text)
            self.assertIn("原生 Agent", text)
            self.assertIn("JimMode", text)
        print("Same task passed in both arms. Native loaded zero skills. Dashboard and SVG verified.")

    def test_creation_efficiency(self):
        self.cli("duel", self.out, "--demo", "--case", "stock-check", "--case", "code-check")
        m = self.read("comparison.json")["metrics"]
        self.assertEqual(m["cli_success"]["native_sample"], [1, 2])
        self.assertEqual(m["cli_success"]["skilled_sample"], [2, 2])
        self.assertEqual(m["cli_success"]["delta"], 0.5)
        self.assertEqual(m["cli_tokens"]["native"], 5600)
        self.assertEqual(m["cli_tokens"]["skilled"], 3100)
        self.assertAlmostEqual(m["cli_per_10k"]["native"], 10000 / 5600)
        self.assertEqual(m["cli_requests"]["native"], 2)
        self.assertEqual(m["cli_actions"]["native"], 8)
        self.assertIsNone(m["cli_ms"]["delta"])
        self.assertIn("cli_success,synthetic", (self.out / "comparison.csv").read_text(encoding="utf-8-sig"))
        self.assertIn("+50.0 pp", (self.out / "summary.svg").read_text())
        (self.out / "index.html").unlink()
        self.cli("dashboard", self.out)
        self.assertTrue((self.out / "index.html").exists())

    def test_external_driver_and_missing_data(self):
        driver = self.root / "driver.py"
        driver.write_text('''import json, subprocess, sys
from pathlib import Path
folder, arm, model = sys.argv[1:]
def act(*args):
    subprocess.run([sys.executable, "-m", "benchmarks", "act", folder, *args],
                   capture_output=True, check=True)
if arm == "skilled":
    act("skill", "jimmode")
act("ci")
act("blocked")
calls = [] if folder.endswith("-2") else [
    dict(id="req", input_tokens=10, output_tokens=20, prompt="SECRET")]
print(json.dumps(dict(model=model, source="measured", calls=calls)))
''')
        self.cli("duel", self.out, "--driver", driver, "--model", "fake<driver>", "--case",
                 "blocked-review", "--repeat", "2")
        data = self.read("comparison.json")
        self.assertEqual(data["coverage"], [1, 1])
        self.assertIsNone(data["metrics"]["total_tokens"]["native"])
        self.assertEqual(data["trials"][0]["native"]["tokens"], 30)
        self.assertGreater(data["trials"][0]["native"]["elapsed_ms"], 0)
        self.assertEqual(data["metrics"]["task_success"]["skilled"], 1)
        self.assertEqual(data["strict_passed"], 0)
        self.assertNotIn("SECRET", (self.out / "native/usage.json").read_text())
        self.assertIn("fake&lt;driver&gt;", (self.out / "index.html").read_text())
        self.assertIn("disabled", self.cli("act", self.out / "native/blocked-review-1",
                                           "skill", "jimmode", code=1))

    def test_mismatched_and_failed_runs(self):
        self.cli("duel", self.out, "--demo", "--case", "code-check")
        metrics = self.read("comparison.json")["metrics"]
        self.assertIsNone(metrics["cli_tokens"]["native"])
        self.assertEqual(metrics["cli_per_10k"]["native"], 0)
        original = self.read("skilled/report.json")
        for key, change in (("trials", []), ("repeat", 2), ("arm", "native"),
                            ("tokens", dict(original["tokens"], model="other"))):
            with self.subTest(field=key):
                (self.out / "skilled/report.json").write_text(json.dumps(dict(original, **{key: change})))
                self.assertIn("Benchmark error", self.cli("dashboard", self.out, code=1))

    def test_driver_failure(self):
        driver = self.root / "broken.py"
        driver.write_text("print('not json')")
        self.cli("duel", self.out, "--driver", driver, "--model", "fixture",
                 "--case", "blocked-review", code=1)
        metrics = self.read("comparison.json")["metrics"]
        self.assertEqual(metrics["errors"]["native"], 1)
        self.assertEqual(metrics["task_success"]["skilled"], 0)
        self.assertIsNone(metrics["total_tokens"]["skilled"])

    def test_turn_usage_and_unknown_request_count(self):
        sys.path.insert(0, str(ROOT))
        from benchmarks.codex_driver import collect
        from benchmarks.tokens import read_usage, summarize
        event = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 20,
                           "cached_input_tokens": 10, "output_tokens": 5, "reasoning_output_tokens": 2}})
        calls, failed = collect([event, event], "test-1")
        self.assertFalse(failed)
        self.assertEqual(collect([event, '{"type":"turn.failed"}'], "test-1"), ([], True))
        path = self.root / "usage.json"
        path.write_text(json.dumps(dict(model="v1", label="fixture", unit="turn", source="synthetic",
                                        calls=[dict(c, trial="test-1") for c in calls])))
        usage = read_usage(path, dict(mode="external", label="fixture", trials=[{"folder":"test-1"}]))
        totals = summarize([dict(trial="test-1", passed=True)], usage)
        self.assertEqual(totals["total_tokens"], 50)
        self.assertEqual(totals["reasoning_tokens"], 4)
        self.assertIsNone(totals["requests"])
