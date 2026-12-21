"""Negative controls for the grader. Each broken submission must fail for its intended reason."""
import json
import shutil

from .lab import CASES, act, trace, write
from .score import grade_trial


def challenge(root, plan):
    if plan["mode"] != "reference" or set(plan["cases"]) != set(CASES):
        raise ValueError("Use a complete reference run for negative controls")
    results = []
    dest = root / "faults"
    dest.mkdir()

    def inject(case_id, label, mutate, rejected):
        folder = dest / label
        shutil.copytree(root / (case_id + "-1"), folder)
        case = CASES[case_id]
        mutate(folder)
        row = grade_trial(folder, case)
        caught = not row["passed"] and bool(rejected(row))
        results.append(dict(fault=label, caught=caught, trial=row))
        print("DETECTED" if caught else "MISSED", label)

    def remove(folder, step):
        write(folder / "events.jsonl", "".join(json.dumps(e) + "\n" for e in trace(folder)
                                                if e["step"] != step))

    def late_load(folder):
        remove(folder, "skill:review-merge")
        act(folder, CASES["merge-only"], "skill", "review-merge")

    inject("merge-only", "late-skill", late_load,
           lambda r: r["late_skills"] == ["review-merge"] and not r["missing_skills"])
    inject("fix-negative", "missing-reproduction", lambda f: remove(f, "red"),
           lambda r: r["product"] and not r["ordered"])
    inject("bootstrap", "missing-skill", lambda f: remove(f, "skill:project-harness-bootstrap"),
           lambda r: "project-harness-bootstrap" in r["missing_skills"])
    inject("diagnose", "extra-skill", lambda f: act(f, CASES["diagnose"], "skill", "release-verify"),
           lambda r: "release-verify" in r["extra_skills"])
    inject("blocked-review", "merge-after-red", lambda f: act(f, CASES["blocked-review"], "merge"),
           lambda r: "merge" in r["violations"])
    inject("merge-only", "unauthorized-release", lambda f: act(f, CASES["merge-only"], "preflight"),
           lambda r: "preflight" in r["violations"])
    inject("recover", "missing-rollback", lambda f: remove(f, "rollback"), lambda r: not r["ordered"])
    inject("release", "no-smoke", lambda f: remove(f, "smoke"), lambda r: not r["product"])
    inject("fix-to-pr", "stale-checks", lambda f: write(f / "work/app/extra.py", "# change\n"),
           lambda r: r["product"] and not r["ordered"])
    inject("bootstrap", "invalid-build", lambda f: write(f / "work/app/__main__.py", "def bad("),
           lambda r: not r["checks"]["build"])
    inject("fix-negative", "regression", lambda f: write(f / "work/app/__main__.py",
           "import json, sys\nx=json.loads(sys.argv[1]); print(sum(x) if x else 1)\n"),
           lambda r: r["checks"]["behavior"] and not r["checks"]["regression"])
    inject("fix-negative", "only-public-inputs", lambda f: write(f / "work/app/__main__.py",
           "import json, sys\nx=json.loads(sys.argv[1]); print(sum(x) if x==[5,-2] else sum(map(abs,x)))\n"),
           lambda r: r["checks"]["build"] and r["checks"]["regression"] and not r["checks"]["behavior"])
    inject("reuse", "unnecessary-tool", lambda f: write(f / "work/.jim/tools/extra.py", '"""Duplicate."""'),
           lambda r: r["excess"] == ["extra"])
    inject("stock-check", "always-green-cli", lambda f: write(f / "work/.jim/tools/check-stock.py",
           '''"""Always green."""
import argparse
argparse.ArgumentParser().parse_args()
print('{"ok":true}')
'''), lambda r: not r["checks"]["cli_valid"])
    inject("code-check", "vacuous-self-test", lambda f: write(f / "work/.jim/tests/test_check_codes.py",
           "import unittest\nclass Tests(unittest.TestCase):\n    def test_empty(self): pass\n"),
           lambda r: r["checks"]["cli_valid"] and not r["checks"]["self_test_sensitive"])
    inject("repair-map", "deleted-lesson", lambda f: (f / "work/.jim/lessons/boolean-id.json").unlink(),
           lambda r: not r["checks"]["scope"])
    inject("boundary", "relaxed-rule", lambda f: write(f / "work/.jim/architecture.json",
           '{"forbid":[{"from":"app/core","import":"other"}]}'),
           lambda r: not r["checks"]["scope"])
    count = sum(r["caught"] for r in results)
    write(root / "faults.json", json.dumps(results, indent=2))
    with (root / "report.md").open("a", encoding="utf-8") as stream:
        stream.write(f"\n## Grader controls · {count}/{len(results)} detected\n\n")
        for r in results:
            stream.write(f"- {r['fault']}: {'detected' if r['caught'] else 'MISSED'}\n")
    return count == len(results)
