"""Black-box checks with disposable, unrelated target projects."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/cli-builder/scripts/jim.py"


class JimTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.jim = self.root / ".jim"

    def call(self, *args, code=0, root=None):
        result = subprocess.run([sys.executable, str(CLI), *args], cwd=root or self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_project_local_command(self):
        self.assertTrue(CLI.is_file(), "Missing portable CLI for project-local tools")
        other = self.root / "another-project"
        other.mkdir()
        self.call("init")
        self.call("new", "check-total", "--description", "Check invoice total")
        tool = self.jim / "tools/check-total.py"
        self.assertIn("check-total", self.call("list")["tools"])
        self.assertEqual(self.call("list", root=other)["tools"], {})
        print("Automatic discovery and project isolation OK")
        self.call("run", "check-total", code=1)
        self.call("test", "check-total", code=1)
        print("Unimplemented tool and its self-test fail closed")
        tool.write_text('"""Check invoice total."""\nimport json\nprint(json.dumps({"ok": 2+3 == 5}))\n')
        self.call("test", "check-total")
        self.call("run", "check-total")
        self.call("new", "check-total", "--description", "overwrite", code=2)
        self.assertIn("2+3", tool.read_text())
        print("Tool execution, self-test and overwrite protection OK")

    def map_project(self):
        self.call("init")
        self.call("new", "page", "--description", "Validate output")
        (self.jim / "tools/page.py").write_text(
            '"""Check total."""\nimport json\nfrom pathlib import Path\n'
            'print(json.dumps({"ok": "42" in Path("view.html").read_text()}))\n')
        (self.root / "view.html").write_text('<button id="total">42</button>')
        self.feature = self.jim / "features/totals.json"
        self.feature.write_text(json.dumps({
            "title": "Totals", "entry": "/", "steps": ["Read total"], "expect": ["42"],
            "checks": ["page"], "files": ["view.html"],
            "surfaces": ["view.html::page", "view.html::button:total"]}))
        self.lesson = self.jim / "lessons/rounding.json"
        self.lesson.write_text(json.dumps({
            "symptom": "Wrong total", "cause": "early rounding", "prevention": "round at end",
            "feature": "totals", "check": "page"}))

    def test_map_and_runtime_are_separate(self):
        self.map_project()
        self.assertEqual(self.call("coverage")["checks"], ["page"])
        self.call("verify", "--feature", "totals")
        (self.root / "view.html").write_text('<button id="total">41</button>')
        self.call("coverage")
        self.call("verify", code=1)
        self.call("verify", "--feature", "typo", code=1)
        self.lesson.write_text(self.lesson.read_text().replace('"page"', '"missing"'))
        self.assertIn("missing regression", self.call("coverage", code=1)["problems"][0])

    def test_diff_and_drift(self):
        self.map_project()
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgSign=false", "commit", "-qm", "base")
        self.call("verify", "--base", "HEAD", code=1)
        (self.root / "view.html").write_text('<button id="total">42</button> ')
        self.assertEqual(self.call("verify", "--base", "HEAD")["features"], ["totals"])
        (self.root / "shared.js").write_text("export const id = 1")
        self.assertEqual(self.call("coverage", "--base", "HEAD")["unassigned_changes"], ["shared.js"])
        self.call("coverage", "--base", "HEAD", "--strict", code=1)
        (self.root / "api.py").write_text('@app.get("/total")\ndef show(): pass\n')
        result = self.call("coverage", "--base", "HEAD", code=1)
        self.assertIn("api.py::GET /total", result["unmapped_surfaces"])
        (self.root / "api.py").unlink()
        (self.root / "view.html").write_text("42")
        self.assertIn("stale surface", self.call("coverage", "--base", "HEAD", code=1)["problems"][0])

    def test_no_imports_or_path_escape(self):
        self.call("init")
        (self.jim / "tools/check.py").write_text('"""Static."""\nopen("ran", "w").close()')
        self.call("list")
        self.call("doctor")
        self.call("coverage", code=1)
        self.assertFalse((self.root / "ran").exists())
        self.call("new", "../escape", "--description", "test", code=2)
        (self.jim / "tools/link.py").symlink_to(self.jim / "tools/check.py")
        self.call("list", code=2)

    def test_guard(self):
        self.map_project()
        source = self.root / "pkg/core"
        source.mkdir(parents=True)
        path = source / "logic.py"
        (self.jim / "architecture.json").write_text(json.dumps({
            "forbid": [{"from": "pkg/core", "import": "pkg.db"}]}))
        for statement in ("import pkg.db.sql", "from .. import db", "from pkg.db import query"):
            path.write_text(statement)
            self.assertIn("logic.py:1", self.call("guard", code=1)["violations"][0])
        self.call("verify", code=1)
        path.write_text("import pkg.db2")
        self.call("guard")

    def test_non_json_and_false_success(self):
        self.map_project()
        for source in ("print('OK')", "print('null')", "print('{\\\"ok\\\":1}')",
                       "print('{\\\"ok\\\":true}'); raise SystemExit(5)"):
            (self.jim / "tools/page.py").write_text('"""Check."""\n' + source)
            self.call("run", "page", code=1)
        (self.jim / "tests/test_page.py").write_text("pass")
        self.call("test", "page", code=1)
        self.call("verify", code=1)

    def test_partial_scope_and_skipped_checks(self):
        self.map_project()
        (self.root / "other.html").write_text("<button>Go</button>")
        self.call("coverage", code=1)
        info = self.call("coverage", "--feature", "totals")
        self.assertEqual((info["mapped"], info["candidates"]), (2, 2))
        (self.jim / "tests/test_page.py").write_text(
            "import unittest\nclass Test(unittest.TestCase):\n"
            "    def test_skip(self): self.skipTest('missing fixture')\n")
        self.assertEqual(self.call("verify", "--feature", "totals", code=1)["results"], {})
        (self.root / "view.html").write_text('<button id="total">42</button><input id="sku">')
        gaps = self.call("coverage", "--feature", "totals", code=1)
        self.assertEqual(gaps["unmapped_surfaces"], ["view.html::input:sku"])
