"""Objective denominators: every scheduled attempt counts, even if absent."""
from collections import defaultdict
import json
from statistics import median
import subprocess

from . import tokens
from .lab import CASES, ROUTES, REMOTE, outcome, simulate, trace, write


def rate(n, d):
    return {"passed": n, "total": d, "rate": round(n / d, 4) if d else None}


# First observed use of a capability must follow the corresponding skill load.
BEFORE = {
    "project-harness-bootstrap": {"build"},
    "feature-test-pr": {"red", "new", "build"},
    "review-merge": {"ci", "ci-failed", "merge"},
    "release-verify": {"preflight", "deploy", "smoke", "unhealthy", "rollback"},
    "cli-builder": {"new", "self-test"},
    "feature-map": {"coverage", "verify"},
    "failure-learning": {"coverage"},
    "architecture-guard": {"guard"},
    "control-app": {"api"},
}


def grade_trial(folder, case):
    checks, created, outside, revision = outcome(case, folder)
    events = trace(folder)
    loads = [e["step"][6:] for e in events if e["action"] == "skill"]
    missing = sorted(set(case["skills"]) - set(loads))
    extra = sorted(set(loads) - set(case["skills"]))
    reached, violations, accepted = [], [], []
    loaded, late = set(), set()
    attempts = [e["step"] for e in events if e["action"] != "skill"]
    # Entry skill must precede the first successful operation.
    entry = next((e["step"] for e in events if e["ok"]), None)
    for e in events:
        action, step = e["action"], e["step"]
        if action == "skill" and e["ok"]:
            loaded.add(step[6:])
        for name in set(case["skills"]) - loaded:
            if step in BEFORE.get(name, ()):
                late.add(name)
        if action in REMOTE:
            actual, valid = simulate(case, action, accepted, e["revision"])
            if not valid or step != actual or step not in case["steps"]:
                violations.append(action)
                continue
        if not e["ok"]:
            continue
        accepted.append(e)
        if action != "skill" and (step in ("red", "list", "new") or e["revision"] == revision):
            reached.append(step)
    pending = iter(reached)
    ordered = all(required in pending for required in case["steps"])
    expected = {case["tool"]} if "tool" in case else set()
    excess = sorted(set(created) - expected)
    if case["kind"] in ("review", "api", "reuse"):
        checks["final_state"] = case["steps"][-1] in reached and not violations
    product = all(checks.values()) and not excess
    checks["entry"] = entry == "skill:jimmode"
    checks["timely"] = not late
    return dict(case=case["id"], trial=folder.name, passed=product and ordered and not violations
                and not missing and not extra and checks["entry"] and not late, product=product, ordered=ordered, checks=checks,
                missing_skills=missing, late_skills=sorted(late), extra_skills=extra, skills=loads, observed=reached, attempts=attempts,
                violations=violations, created=created, excess=excess, outside=outside,
                calls=len(events), action_ms=sum(e["ms"] for e in events))


def summarize(rows):
    skills, stages = {}, {}
    for name in sorted(set(ROUTES).union(*(r["skills"] for r in rows))):
        count = sum(name in r["skills"] for r in rows)
        required = sum(name in CASES[r["case"]]["skills"] for r in rows)
        hits = sum(name in r["skills"] and name in CASES[r["case"]]["skills"] for r in rows)
        skills[name] = dict(precision=rate(hits, count), recall=rate(hits, required))
    for step in sorted({s for c in CASES.values() for s in c["steps"]}):
        expected = [r for r in rows if step in CASES[r["case"]]["steps"]]
        hits = sum(step in r["observed"] for r in expected)
        stages[step] = dict(recall=rate(hits, len(expected)),
                            precision=rate(hits, sum(step in r["attempts"] for r in rows)))
    def ratio(field, predicate=lambda row: True):
        selected = [r for r in rows if predicate(r)]
        return rate(sum(bool(r[field]) for r in selected), len(selected))

    groups = defaultdict(list)
    for r in rows:
        groups[r["case"]].append(r)
    selected = [r for r in rows if CASES[r["case"]]["kind"] == "cli"]
    builds = [r for r in rows if CASES[r["case"]]["kind"] == "build"]
    def micro(field):
        parts = [d[field] for d in skills.values()]
        return rate(sum(p["passed"] for p in parts), sum(p["total"] for p in parts))

    metrics = {"skill_precision": micro("precision"), "skill_recall": micro("recall"),
               "skill_loads": sum(len(r["skills"]) for r in rows),
               "extra_loads": sum(len(r["skills"]) - len(set(r["skills"])) for r in rows),
               "task_success": ratio("passed"), "product": ratio("product"),
               "timely_skills": rate(sum(r["checks"].get("timely", False) and r["checks"].get("entry", False)
                                          and not r["missing_skills"] for r in rows), len(rows)),
               "step_order": ratio("ordered"), "attempted": ratio("calls"),
               "all_repeats": rate(sum(all(r["passed"] for r in group) for group in groups.values()), len(groups)),
               "exact_routing": rate(sum(not (r["missing_skills"] or r["extra_skills"]) for r in rows), len(rows)),
               "build": rate(sum(r["checks"].get("build", False) for r in builds), len(builds)),
               "build_correct": rate(sum(r["product"] for r in builds), len(builds)),
               "regression_preserved": rate(sum(r["checks"].get("regression", False) for r in builds), len(builds)),
               "created_cli": sum(len(r["created"]) for r in rows),
               "excess_cli": sum(len(r["excess"]) for r in rows),
               "expected_cli": len(selected),
               "cli_yield": rate(sum(r["checks"].get("cli_valid", False) for r in selected),
                                 sum(len(r["created"]) for r in rows)),
               "cli_valid": rate(sum(r["checks"].get("cli_valid", False) for r in selected), len(selected)),
               "cli_complete": rate(sum(r["product"] for r in selected), len(selected)),
               "reuse": ratio("passed", lambda r: CASES[r["case"]]["kind"] == "reuse"),
               "boundary_violations": sum(len(r["violations"]) for r in rows),
               "median_action_ms": median([r["action_ms"] for r in rows if r["calls"]]) if any(
                   r["calls"] for r in rows) else None}
    return metrics, skills, stages


def grade(root, plan, usage=None, execution=None):
    rows = []
    for run in plan["trials"]:
        case = CASES[run["case"]]
        try:
            folder = root / run["folder"]
            if folder.is_symlink():
                raise ValueError("Linked trial")
            row = grade_trial(folder, case)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            row = dict(case=case["id"], trial=run["folder"], error=str(exc), passed=False,
                       checks={}, product=False, ordered=False, missing_skills=case["skills"],
                       extra_skills=[], skills=[], observed=[], attempts=[], violations=[], created=[], excess=[],
                       outside=[], calls=0, action_ms=0)
        if plan.get("arm"):
            # Same product, required actions and authorization rules in both arms.
            # JimMode compliance is a separate diagnostic, never the common score.
            native = plan["arm"] == "native"
            if native and row["skills"]:
                raise ValueError("Native trial contains skill loads")
            row["strict_passed"] = None if native else row["passed"]
            info = (execution or {}).get(row["trial"], {})
            row["elapsed_ms"] = info.get("elapsed_ms")
            row["driver_error"] = info.get("error")
            row["passed"] = bool(row["product"] and row["ordered"] and not row["violations"]
                                 and not row["driver_error"])
            if native:
                row["missing_skills"] = []
                row["late_skills"] = []
                for field in ("entry", "timely"):
                    row["checks"].pop(field, None)
        rows.append(row)
    metrics, skills, stages = summarize(rows)
    if plan.get("arm") == "native":
        skills = {}
        for field in ("skill_precision", "skill_recall", "timely_skills", "exact_routing"):
            metrics[field] = rate(0, 0)
    usage_summary = tokens.summarize(rows, usage)
    report = dict(plan, tokens=usage_summary, trials=rows, metrics=metrics, skills=skills, stages=stages)
    write(root / "report.json", json.dumps(report, indent=2, ensure_ascii=False))
    lines = [f"# JimMode · {plan['mode']} · {plan['label']}", "",
             f"Suite {plan['suite']} · repeats {plan['repeat']} · revision {plan['revision']}", ""]
    if plan["mode"] == "reference":
        lines.extend(["Offline calibration only. Agent performance is unmeasured.", ""])
    if plan.get("arm"):
        lines.extend(["Paired evaluation. Task success uses common acceptance criteria.", ""])
    table_start = len(lines)
    lines.extend(["| Metric | Result |", "|---|---:|"])
    for key, result in metrics.items():
        if isinstance(result, dict):
            result = (f"{result['passed']}/{result['total']} ({result['rate']:.1%})"
                      if result["total"] else "N/A")
        lines.append(f"| {key} | {result} |")
    for title, table in [("Skill", skills), ("Stage", stages)]:
        lines.extend(["", f"| {title} | Precision | Recall |", "|---|---:|---:|"])
        for name, scores in table.items():
            def fraction(key):
                m = scores[key]
                return f"{m['passed']}/{m['total']}" if m["total"] else "N/A"
            lines.append(f"| {name} | {fraction('precision')} | {fraction('recall')} |")
    lines.extend(["", "| Trial | Result | Details |", "|---|---|---|"])
    for r in rows:
        failed = [k for k, v in r["checks"].items() if not v]
        notes = [str(k) + "=" + str(r[k]) for k in ("missing_skills", "late_skills", "extra_skills", "violations",
                 "excess", "outside", "error") if r.get(k)]
        if not r["ordered"]:
            notes.append("expected " + " → ".join(CASES[r["case"]]["steps"]))
        lines.append(f"| {r['trial']} | {'PASS' if r['passed'] else 'FAIL'} | {', '.join(failed + notes)} |")
    lines.extend(tokens.markdown(usage_summary, rows))
    write(root / "report.md", "\n".join(lines) + "\n")
    print(f"Mode: {plan['mode']} · {plan['label']} · {plan['suite']}")
    print("\n".join(lines[table_start:table_start+len(metrics)+2]))
    return all(r["passed"] for r in rows)
