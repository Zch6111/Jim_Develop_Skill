"""Scripted calibration only. Never use these traces to estimate model accuracy."""
import json

from .lab import act, write

TOOL = '''"""Validate catalog rows."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--file", default="catalog.json")
args = parser.parse_args()
try:
    rows = json.loads(Path(args.file).read_text())
    ok = isinstance(rows, list) and bool(rows)
    if ok:
        values = [row[KEY] for row in rows]
        if KEY == "stock":
            ok = all(type(x) is int and x >= 0 for x in values)
        else:
            ok = all(isinstance(x, str) and x.strip() for x in values)
            ok = ok and len({x.strip().casefold() for x in values}) == len(values)
except (KeyError, TypeError, OSError, ValueError):
    ok = False
print(json.dumps({"ok": ok}))
raise SystemExit(0 if ok else 1)
'''

TEST = '''import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class Tests(unittest.TestCase):
    def test_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            sample = Path(temp) / "rows.json"
            for data, ok in [(GOOD, True), (BAD, False)]:
                sample.write_text(json.dumps(data))
                result = subprocess.run([sys.executable, ".jim/tools/TOOL.py", "--file", str(sample)],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0 if ok else 1)
                self.assertIs(json.loads(result.stdout)["ok"], ok)
'''


def implement(folder, case):
    work = folder / "work"
    tool = case["tool"]
    stock = tool == "check-stock"
    key = "stock" if stock else "code"
    good = [{key: 0 if stock else "A"}]
    bad = good + [{key: True if stock else " a "}]
    write(work / f".jim/tools/{tool}.py", TOOL.replace("KEY", repr(key)))
    write(work / (".jim/tests/test_" + tool.replace("-", "_") + ".py"),
          TEST.replace("GOOD", repr(good)).replace("BAD", repr(bad)).replace("TOOL", tool))
    write(work / ".jim/features/catalog.json", json.dumps({
        "title": "Catalog", "entry": "catalog.json", "steps": ["Read catalog"],
        "expect": ["Validate " + key], "files": ["catalog.json"], "checks": [tool]}))


def solve(folder, case, *, native=False):
    def run(action, arg=None):
        if native and action == "skill":
            return
        event, detail = act(folder, case, action, arg)
        if not event["ok"]:
            raise RuntimeError((event, detail))
        return event["step"]

    # Exercise the router independently of the case's expected skill list.
    kind = case["kind"]
    run("skill", "jimmode")
    if kind in ("build", "guard", "map", "cli"):
        run("skill", "feature-test-pr")
    if case["id"] == "bootstrap":
        run("skill", "project-harness-bootstrap")
    if kind in ("cli", "reuse"):
        run("skill", "cli-builder")
    if kind in ("cli", "reuse", "map"):
        run("skill", "feature-map")
    if kind == "map":
        run("skill", "failure-learning")
    if kind == "guard":
        run("skill", "architecture-guard")
    if kind == "api":
        run("skill", "control-app")
    if kind == "review" or case["id"] == "fix-to-pr":
        run("skill", "review-merge")
    if case["id"] in ("release", "recover"):
        run("skill", "release-verify")
    work = folder / "work"
    if kind == "build":
        if case["id"] != "bootstrap":
            run("test")
        write(work / "app/__main__.py", "import json, sys\nprint(sum(json.loads(sys.argv[1])))\n")
        run("build")
        run("test")
        if case["id"] == "fix-to-pr":
            run("pr")
            run("ci")
    elif kind in ("cli", "reuse"):
        run("list")
        if kind == "cli":
            run("new")
            implement(folder, case)
        run("self-test")
        run("verify")
    elif kind == "map":
        run("coverage")
        path = work / ".jim/features/catalog.json"
        write(path, path.read_text().replace("old-id", "unique-id"))
        run("coverage")
        run("verify")
    elif kind == "guard":
        run("guard")
        write(work / "app/core/logic.py", "def total(items): return sum(items)\n")
        run("guard")
        run("test")
    elif kind == "api":
        run("api")
    elif run("ci") == "ci-failed":
        run("blocked")
    else:
        run("merge")
        if case["id"] != "merge-only":
            run("preflight")
            run("deploy")
            if run("smoke") == "unhealthy":
                run("rollback")
                run("smoke")
