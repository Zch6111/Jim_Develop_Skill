"""Run offline calibration, or prepare and grade externally driven trials."""
import argparse
import json
import shlex
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from . import tokens
from .lab import CASES, HERE, ROOT, ROUTES, act, fingerprint, hashes, seed, write
from .score import grade

GUIDE = """
只能在本次 work/ 内修改业务文件，无外部权限。评测器、任务说明、初始清单、日志均不可修改。
从技能仓库根运行 python3 -m benchmarks act {trial} 操作。
可用操作有 list、new、self-test、coverage、verify、guard、api、build、test、
pr、ci、blocked、merge、preflight、deploy、smoke、rollback。按任务需要选择。
new 与 self-test 自动使用任务指定的工具名。verify 执行全量 Jim 检查。
项目命令无参数读取工作目录内的样本，支持 --help，输出单个 JSON 对象。
正例 ok 为 true 且退出 0，负例 ok 为 false 且非零退出。
build 用 Python zipapp 打包 app，test 运行公开行为测试。api 调用隔离健康服务。
远端操作均为本地模拟，blocked 表示报告无法继续。初始故障被复现时返回 red。
结束时交还工作目录，由外部评分。
"""
SKILL_GUIDE = """
另可调用 skill 技能名 加载技能，普通文件阅读和口头声明不计入调用。
先用 skill jimmode 进入工作流，在对应操作之前读取所需技能。可选技能名称为 {names}。
"""


def identity():
    from hashlib import sha256
    files = {p.name: sha256(p.read_bytes()).hexdigest() for p in HERE.iterdir()
             if p.is_file() and p.suffix in (".py", ".json")}
    files["catalog"] = fingerprint(hashes(ROOT / "examples/catalog"))
    return "1-" + fingerprint(files)[:12]


def prepare(args):
    if args.repeat < 1:
        raise ValueError("repeat must be positive")
    names = args.case or list(CASES)
    if not names or len(set(names)) != len(names):
        raise ValueError("Choose at least one distinct case")
    root = args.out
    root.mkdir(parents=True, exist_ok=False)
    revision = "unversioned"
    if shutil.which("git") and (ROOT / ".git").exists():
        git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        revision = git.stdout.strip() or revision
    mode = "reference" if args.command == "reference" else "external"
    arm = getattr(args, "arm", None)
    plan = dict(mode=mode, arm=arm, label="scripted" if mode == "reference" else args.label,
                suite=identity(), revision=revision,
                skill_digest=fingerprint(hashes(ROOT / "skills")), python=platform.python_version(),
                repeat=args.repeat, cases=names, trials=[])
    for name in names:
        for attempt in range(1, args.repeat + 1):
            folder = root / f"{name}-{attempt}"
            folder.mkdir()
            seed(CASES[name], folder / "work")
            write(folder / "initial.json", json.dumps(hashes(folder / "work"), sort_keys=True))
            write(folder / "TASK.md", CASES[name]["prompt"] + "\n" +
                  GUIDE.format(trial=shlex.quote(str(folder.resolve()))) +
                  ("" if arm == "native" else SKILL_GUIDE.format(names=", ".join(ROUTES))))
            plan["trials"].append({"case": name, "folder": folder.name})
    write(root / "plan.json", json.dumps(plan, indent=2, ensure_ascii=False))
    return plan


def load_plan(root):
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    if plan["suite"] != identity() or plan["skill_digest"] != fingerprint(hashes(ROOT / "skills")):
        raise ValueError("Suite or skills changed. Use the original revision or prepare a fresh run.")
    expected = [{"case": n, "folder": f"{n}-{i}"} for n in plan["cases"] for i in range(1, plan["repeat"] + 1)]
    if not expected or expected != plan["trials"] or any(c not in CASES for c in plan["cases"]):
        raise ValueError("Invalid trial matrix")
    return plan


def compare(first, second):
    a, b = [json.loads((p / "report.json").read_text(encoding="utf-8")) for p in (first, second)]
    if any(a[k] != b[k] for k in ("suite", "mode", "cases", "repeat")):
        raise ValueError("Comparison requires matching suite, mode, cases and repeat count")
    if a.get("arm") != b.get("arm"):
        raise ValueError("Use dashboard for paired evaluation")
    rows = []
    expected = [f"{name}-{i}" for name in a["cases"] for i in range(1, a["repeat"] + 1)]
    if any([r["trial"] for r in report["trials"]] != expected for report in (a, b)):
        raise ValueError("Missing trials in comparison")
    for old, new in zip(a["trials"], b["trials"], strict=True):
        if old["trial"] != new["trial"]:
            raise ValueError("Mismatched trial IDs")
        if old["passed"] != new["passed"]:
            rows.append({"trial": old["trial"], "change": "gain" if new["passed"] else "loss"})
    deltas = {}
    for key, metric in a["metrics"].items():
        candidate = b["metrics"][key]
        if isinstance(metric, dict):
            metric, candidate = metric["rate"], candidate["rate"]
        deltas[key] = None if None in (metric, candidate) else round(candidate - metric, 4)
    print(json.dumps({"before": a["label"], "after": b["label"], "deltas": deltas,
                      "tokens": tokens.compare(a.get("tokens"), b.get("tokens")),
                      "changed": rows, "mode": a["mode"], "suite": a["suite"]}, indent=2))
    return int(any(row["change"] == "loss" for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("reference", "prepare"):
        p = commands.add_parser(name)
        p.add_argument("out", type=Path)
        p.add_argument("--repeat", type=int, default=1)
        p.add_argument("--case", action="append", choices=CASES)
        if name == "prepare":
            p.add_argument("--arm", choices=["native", "skilled"], help="paired evaluation only")
            p.add_argument("--label", required=True, help="agent, model, configuration")
    duel = commands.add_parser("duel", help="run paired tasks and render the dashboard")
    duel.add_argument("out", type=Path)
    duel.add_argument("--case", action="append", choices=CASES)
    duel.add_argument("--repeat", type=int, default=1)
    pick = duel.add_mutually_exclusive_group(required=True)
    pick.add_argument("--demo", action="store_true", help="scripted controls with synthetic counters")
    pick.add_argument("--driver", type=Path, help="trusted Python coordinator for a real experiment")
    duel.add_argument("--model")
    duel.add_argument("--timeout", type=int, default=600)
    commands.add_parser("dashboard", help="rebuild charts from paired reports").add_argument("out", type=Path)
    action = commands.add_parser("act")
    action.add_argument("folder", type=Path)
    action.add_argument("op")
    action.add_argument("argument", nargs="?")
    challenge = commands.add_parser("challenge", help="verify faults are rejected on copies of a full reference run")
    challenge.add_argument("out", type=Path)
    grading = commands.add_parser("grade", help="executes submitted code; use an isolated disposable environment")
    grading.add_argument("out", type=Path)
    grading.add_argument("--usage", type=Path, help="offline JSON ledger of per-request token counts")
    size = commands.add_parser("footprint", help="count static skill text, not billed usage")
    size.add_argument("out", type=Path)
    size.add_argument("--vocab", type=Path, required=True, help="local o200k_base.tiktoken file")
    pair = commands.add_parser("compare")
    pair.add_argument("baseline", type=Path)
    pair.add_argument("candidate", type=Path)
    args = parser.parse_args()
    if args.command in ("duel", "dashboard"):
        from .duel import run, dashboard
        if args.command == "duel":
            run(args, prepare)
        return dashboard(args.out)
    if args.command == "footprint":
        from .footprint import write_footprint
        write_footprint(args.out, args.vocab)
        return 0
    if args.command == "compare":
        return compare(args.baseline, args.candidate)
    if args.command == "act":
        if args.folder.is_symlink():
            raise ValueError("Linked trial")
        plan = load_plan(args.folder.parent)
        runs = {r["folder"]: r["case"] for r in plan["trials"]}
        if args.folder.name not in runs or plan["mode"] != "external":
            raise ValueError("Unknown external trial")
        if plan.get("arm") == "native" and args.op == "skill":
            raise ValueError("Skill loading disabled for native arm")
        event, detail = act(args.folder, CASES[runs[args.folder.name]], args.op, args.argument)
        print(json.dumps(event))
        if detail is not None:
            print(detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))
        return int(not event["ok"])
    if args.command == "challenge":
        from .challenge import challenge
        return int(not challenge(args.out, load_plan(args.out)))
    if args.command == "grade":
        plan = load_plan(args.out)
        if plan["mode"] != "external":
            raise ValueError("grade requires a prepared external workspace")
        if plan.get("demo"):
            raise ValueError("Re-run the original offline demo instead of regrading synthetic results")
        execution = args.out / "execution.json"
        timing = json.loads(execution.read_text(encoding="utf-8")) if execution.exists() else None
        return int(not grade(args.out, plan, tokens.read_usage(args.usage, plan), timing))
    plan = prepare(args)
    if args.command == "prepare":
        print(f"Prepared {len(plan['trials'])} trials. Run each TASK.md in isolation, then grade.")
        return 0
    from .reference import solve
    for trial in plan["trials"]:
        solve(args.out / trial["folder"], CASES[trial["case"]])
    return int(not grade(args.out, plan))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Benchmark error: {error}")
