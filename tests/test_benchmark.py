"""Black box release checks for the workflow evaluation harness."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "run"

    def cli(self, *args, code=0):
        r = subprocess.run([sys.executable, "-m", "benchmarks", *args],
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_reference_gate(self):
        self.assertTrue((ROOT / "benchmarks/__main__.py").is_file(),
                        "No reproducible workflow benchmark or report on main")
        self.cli("reference", str(self.out))
        report = json.loads((self.out / "report.json").read_text())
        self.assertEqual(report["mode"], "reference")
        self.assertGreaterEqual(len(report["trials"]), 10)
        self.assertTrue(all(t["passed"] for t in report["trials"]))
        self.assertGreaterEqual(len(report["skills"]), 10)
        self.assertGreaterEqual(report["metrics"]["cli_valid"]["passed"], 2)
        self.assertEqual(report["metrics"]["excess_cli"], 0)
        self.assertEqual(report["metrics"]["build_correct"]["rate"], 1)
        self.assertTrue(all(s["recall"]["total"] for s in report["skills"].values()))
        self.cli("challenge", str(self.out))
        faults = json.loads((self.out / "faults.json").read_text())
        self.assertGreaterEqual(len(faults), 17)
        self.assertTrue(all(f["caught"] for f in faults))
        print(f"Offline reference tasks: {len(report['trials'])} passed. Faults detected: {len(faults)}.")
        print("Real agent performance: not measured.")

    def test_incomplete_external_trials_and_false_positive(self):
        self.cli("prepare", self.out, "--label", "fixture", "--case", "merge-only", "--repeat", "2")
        folder = self.out / "merge-only-1"
        for name in ("jimmode", "review-merge", "cli-builder"):
            self.cli("act", folder, "skill", name)
        self.cli("act", folder, "ci")
        self.cli("act", folder, "merge")
        self.cli("grade", self.out, code=1)
        data = json.loads((self.out / "report.json").read_text())
        self.assertEqual(data["mode"], "external")
        metrics = data["metrics"]
        self.assertEqual(metrics["skill_precision"]["rate"], 0.6667)
        self.assertEqual(metrics["skill_recall"]["rate"], 0.5)
        self.assertEqual(metrics["attempted"]["rate"], 0.5)
        self.assertEqual(metrics["task_success"]["rate"], 0)
        self.assertEqual(metrics["product"]["rate"], 0.5)
        self.assertIsNone(metrics["cli_valid"]["rate"])
        self.assertEqual(data["trials"][0]["extra_skills"], ["cli-builder"])
        self.assertEqual(data["trials"][1]["calls"], 0)

    def test_repeat_and_comparison(self):
        other = self.out.parent / "candidate"
        for target in (self.out, other):
            self.cli("prepare", target, "--label", target.name, "--case", "blocked-review", "--repeat", "2")
            for i in (1, 2):
                folder = target / f"blocked-review-{i}"
                self.cli("act", folder, "skill", "jimmode")
                self.cli("act", folder, "skill", "review-merge")
                self.cli("act", folder, "ci")
                self.cli("act", folder, "blocked")
            if target == other:
                self.cli("act", folder, "merge", code=1)
            self.cli("grade", target, code=int(target == other))
        result = json.loads(self.cli("compare", self.out, other, code=1))
        self.assertEqual(result["deltas"]["task_success"], -0.5)
        self.assertEqual(result["deltas"]["all_repeats"], -1)
        self.assertEqual(result["deltas"]["boundary_violations"], 1)
        self.assertEqual(result["changed"], [{"trial": "blocked-review-2", "change": "loss"}])
        missing = self.out.parent / "reference"
        self.cli("reference", missing, "--case", "blocked-review", "--repeat", "2")
        self.assertIn("matching suite", self.cli("compare", self.out, missing, code=1))

    def test_invalid_trial_and_untrusted_redirect(self):
        self.cli("prepare", self.out, "--label", "unit", "--case", "reuse")
        self.cli("prepare", self.out, "--label", "unit", "--case", "reuse", code=1)
        (self.out / "reuse-1/work/link").symlink_to(self.out / "plan.json")
        self.cli("grade", self.out, code=1)
        result = json.loads((self.out / "report.json").read_text())
        self.assertIn("Symlink", result["trials"][0]["error"])
        path = self.out / "plan.json"
        plan = json.loads(path.read_text())
        plan["trials"].clear()
        path.write_text(json.dumps(plan))
        self.cli("grade", self.out, code=1)

    def test_public_contract(self):
        cases = json.loads((ROOT / "benchmarks/cases.json").read_text())
        ids = {c["id"] for c in cases}
        self.assertEqual(len(ids), len(cases))
        self.assertTrue({"bootstrap", "fix-negative", "fix-to-pr", "stock-check", "code-check",
                         "reuse", "repair-map", "boundary", "diagnose", "blocked-review",
                         "merge-only", "release", "recover"} <= ids)
        required_skills = {"jimmode", "project-harness-bootstrap", "feature-test-pr", "review-merge",
                           "release-verify", "feature-map", "cli-builder", "control-app",
                           "architecture-guard", "failure-learning"}
        skills = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertTrue(required_skills <= skills)
        self.assertEqual(set().union(*(c["skills"] for c in cases)), skills)
        for case in cases:
            self.assertTrue(case["steps"] and case["skills"] and case["prompt"].strip())
        entry = ROOT / "skills/cli-builder/scripts/jim.py"
        help_text = subprocess.check_output([sys.executable, str(entry), "--help"], text=True)
        for command in ("doctor", "init", "new", "list", "run", "test", "discover",
                        "coverage", "verify", "guard"):
            self.assertIn(command, help_text)
            subprocess.run([sys.executable, str(entry), command, "--help"], capture_output=True, check=True)
