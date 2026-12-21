"""Paired evaluation. A driver can report usage, but cannot supply task scores."""
from argparse import Namespace
import csv
import json
import os
import signal
import subprocess
import sys
import time

from . import tokens
from .lab import CASES, ROOT, write
from .score import grade

ARMS = ("native", "skilled")


def demo(folder, case, arm):
    """Exercise both directions of change. These numbers are fixtures, never estimates."""
    from .reference import solve
    solve(folder, case, native=arm == "native")
    if arm == "native" and case["id"] == "code-check":
        write(folder / "work/.jim/tools/check-codes.py", "raise SystemExit(1)\n")
    if arm == "skilled" and case["id"] == "fix-negative":
        write(folder / "work/app/__main__.py", "print(0)\n")
    steps = len(case["steps"])
    return [{"id": folder.name, "input_tokens": 500 * steps + (300 if arm == "skilled" else 0),
             "output_tokens": 200 * steps, "cached_input_tokens": 100, "reasoning_tokens": 50}]


def drive(args, folder, arm):
    start = time.monotonic()
    info, calls = {}, []
    try:
        command = [sys.executable, str(args.driver.resolve()), str(folder.resolve()), arm, args.model]
        with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              start_new_session=os.name == "posix") as proc:
            try:
                output, _ = proc.communicate(timeout=args.timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
                proc.communicate()
                raise
        data = json.loads(output)
        if not isinstance(data, dict) or data.get("model") != args.model:
            raise ValueError("Driver must return the requested model ID")
        if data.get("source") != "measured":
            raise ValueError("Use --demo for synthetic usage. Driver output must declare measured usage.")
        if not isinstance(data.get("calls"), list) or not all(isinstance(c, dict) for c in data["calls"]):
            raise ValueError("Expected a calls array from the driver")
        info["unit"] = data.get("unit", "request")
        calls = data["calls"]
        if proc.returncode:
            info["error"] = "driver failed"
    except subprocess.TimeoutExpired:
        info["error"] = "driver timeout"
    except (json.JSONDecodeError, UnicodeDecodeError):
        info["error"] = "invalid driver output"
    info["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    return calls, info


def run(args, prepare):
    if args.timeout < 1 or (not args.demo and (not args.model or not args.driver.is_file())):
        raise ValueError("Supply a positive timeout and either --demo or --driver FILE --model ID")
    if args.demo and args.model:
        raise ValueError("Demo uses no model")
    args.out.mkdir(parents=True, exist_ok=False)
    plans, ledgers, execution = {}, {}, {}
    for arm in ARMS:
        plans[arm] = prepare(Namespace(command="prepare", out=args.out / arm, arm=arm, label=arm,
                                       repeat=args.repeat, case=args.case))
        if args.demo:
            plans[arm]["demo"] = True
            write(args.out / arm / "plan.json", json.dumps(plans[arm], indent=2))
        ledgers[arm] = dict(label=arm, source="synthetic" if args.demo else "measured",
                            model="fixture" if args.demo else args.model, calls=[])
        execution[arm] = {}
    for i, trial in enumerate(plans["native"]["trials"]):
        name = trial["folder"]
        for arm in (ARMS if i % 2 == 0 else reversed(ARMS)):
            folder = args.out / arm / name
            if args.demo:
                calls = demo(folder, CASES[trial["case"]], arm)
            else:
                calls, execution[arm][name] = drive(args, folder, arm)
                unit = execution[arm][name].get("unit")
                if unit and ledgers[arm].setdefault("unit", unit) != unit:
                    raise ValueError("Mixed usage units")
            # Retain counters only. Never copy prompts, API keys or raw responses.
            for call in calls:
                item = {k: call[k] for k in ("id", *tokens.COUNTERS, "total_tokens") if k in call}
                ledgers[arm]["calls"].append(dict(item, trial=name))
            write(folder.parent / "usage.json", json.dumps(ledgers[arm], indent=2))
            write(folder.parent / "execution.json", json.dumps(execution[arm], indent=2))
    for arm in ARMS:
        root = args.out / arm
        usage = tokens.read_usage(root / "usage.json", plans[arm])
        grade(root, plans[arm], usage, execution[arm])


def ratio(n, d):
    return n / d if d else None


def measure(report):
    rows = report["trials"]
    metrics = {}

    def metric(key, label, unit, value, better="up", sample=None):
        metrics[key] = dict(label=label, unit=unit, value=value, better=better, sample=sample)

    def rate(key, label, subset, check):
        hits = sum(bool(check(row)) for row in subset)
        metric(key, label, "%", ratio(hits, len(subset)), sample=[hits, len(subset)])

    def subset(kind):
        return [r for r in rows if CASES[r["case"]]["kind"] == kind]

    cli = subset("cli")
    cost = report.get("tokens") or {}
    delivered = sum(r["passed"] for r in cli)

    def per_cli(get_value):
        values = [get_value(r) for r in cli]
        return None if None in values else ratio(sum(values), delivered)

    counts = [(r.get("tokens") or {}).get("total_tokens") for r in cli]
    cli_total = None if None in counts else sum(counts)
    cli_tokens = ratio(cli_total, delivered) if cli_total is not None else None
    rate("task_success", "任务成功率", rows, lambda r: r["passed"])
    rate("cli_success", "CLI 创建成功率", cli, lambda r: r["passed"])
    metric("per_success", "每成功任务 Token", "Token", cost.get("per_success"), "down")
    metric("cli_tokens", "每成功创建一个 CLI 的 Token", "Token", cli_tokens, "down")
    metric("cli_ms", "每成功创建一个 CLI 的耗时", "ms", per_cli(lambda r: r.get("elapsed_ms")), "down")
    metric("cli_requests", "每成功创建一个 CLI 的模型请求数", "次",
           per_cli(lambda r: (r.get("tokens") or {}).get("requests")), "down")
    metric("cli_actions", "每成功创建一个 CLI 的操作数", "次",
           per_cli(lambda r: len(r["attempts"]) if not r.get("error") else None), "down")
    metric("cli_per_10k", "每万 Token 成功交付 CLI", "个",
           ratio(delivered * 10000, cli_total))
    rate("cli_valid", "CLI 独立功能验收率", cli, lambda r: r["checks"].get("cli_valid"))
    rate("cli_complete", "CLI 完整产物合格率", cli, lambda r: r["product"])
    rate("reuse", "已有 CLI 复用成功率", subset("reuse"), lambda r: r["passed"])
    metric("created", "新增 CLI 数量", "个", sum(len(r["created"]) for r in rows), None)
    metric("valid", "通过完整任务的目标 CLI", "个", sum(r["passed"] for r in cli))
    metric("excess", "多余 CLI 数量", "个", sum(len(r["excess"]) for r in rows), "down")
    for key, label in (("total_tokens", "总 Token"), ("input_tokens", "输入 Token"),
                       ("cached_input_tokens", "其中缓存输入"), ("output_tokens", "输出 Token"),
                       ("reasoning_tokens", "其中推理用量"), ("failed_trial_tokens", "失败任务 Token"),
                       ("per_trial", "平均每次任务 Token"), ("median_per_trial", "单次任务 Token 中位数"),
                       ("requests", "模型请求总数")):
        metric(key, label, "次" if key == "requests" else "Token", cost.get(key),
               None if key in ("cached_input_tokens", "reasoning_tokens") else "down")
    rate("build", "构建产物正确率", subset("build"), lambda r: r["product"])
    rate("retained", "原有行为保留率", subset("build"), lambda r: r["checks"].get("regression"))
    rate("ordered", "必要步骤顺序正确率", rows, lambda r: r["ordered"])
    rate("product", "最终产物或状态合格率", rows, lambda r: r["product"])
    rate("stable", "所有轮次均通过的任务比例", report["cases"],
         lambda c: all(r["passed"] for r in rows if r["case"] == c))
    metric("violations", "越权操作", "次", sum(len(r["violations"]) for r in rows), "down")
    metric("errors", "执行或评分异常", "次", sum(bool(r.get("driver_error") or r.get("error")) for r in rows), "down")
    return metrics


def paired(a, b):
    if a.get("arm") != "native" or b.get("arm") != "skilled" or a["mode"] != "external":
        raise ValueError("Expected native and skilled external reports")
    if any(a[k] != b[k] for k in ("suite", "mode", "cases", "repeat", "skill_digest", "python")):
        raise ValueError("Paired reports must use the same suite, tasks, repeats, skills and Python")
    expected = [(c, f"{c}-{i}") for c in a["cases"] for i in range(1, a["repeat"] + 1)]
    if not expected or any([(r["case"], r["trial"]) for r in data["trials"]] != expected for data in (a, b)):
        raise ValueError("Missing or unmatched paired trials")
    if any(r["skills"] for r in a["trials"]):
        raise ValueError("Native arm loaded skills")
    costs = [data.get("tokens") or {} for data in (a, b)]
    if (a.get("demo") or b.get("demo")) and not (a.get("demo") and b.get("demo")
            and all(c.get("source") == "synthetic" for c in costs)):
        raise ValueError("Scripted demo may only use its synthetic ledger")
    if any(costs[0].get(k) != costs[1].get(k) for k in ("source", "model")):
        raise ValueError("Mismatched models or usage sources")
    left, right = measure(a), measure(b)
    metrics = {}
    for key, item in left.items():
        x, y = item["value"], right[key]["value"]
        delta = None if None in (x, y) else y - x
        metrics[key] = dict(label=item["label"], unit=item["unit"], better=item["better"],
                            native=x, skilled=y, delta=delta, native_sample=item["sample"],
                            skilled_sample=right[key]["sample"])
    trials = []
    for old, new in zip(a["trials"], b["trials"], strict=True):
        row = {"trial": old["trial"]}
        for arm, rec in zip(ARMS, (old, new), strict=True):
            row[arm] = {"passed": rec["passed"], "tokens": (rec.get("tokens") or {}).get("total_tokens"),
                        "elapsed_ms": rec.get("elapsed_ms"), "error": rec.get("driver_error") or rec.get("error")}
        trials.append(row)
    return dict(demo=a.get("demo", False) and b.get("demo", False), source=costs[0].get("source", "unmeasured"), model=costs[0].get("model"),
                coverage=[c.get("covered", 0) for c in costs], suite=a["suite"], revision=a["revision"],
                repeat=a["repeat"], cases=a["cases"], trials=trials, metrics=metrics,
                skill_loads=b["metrics"]["skill_loads"],
                strict_passed=sum(bool(r.get("strict_passed")) for r in b["trials"]))


def dashboard(root):
    from .charts import render
    data = paired(*(json.loads((root / arm / "report.json").read_text(encoding="utf-8")) for arm in ARMS))
    write(root / "comparison.json", json.dumps(data, indent=2, ensure_ascii=False))
    with (root / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["metric", "source", *data["metrics"]["task_success"]])
        writer.writeheader()
        for key, values in data["metrics"].items():
            writer.writerow(dict(metric=key, source=data["source"], **values))
    render(root, data)
    print(f"Dashboard ({data['source']}): {(root / 'index.html').resolve()}")
    return int(any(data["metrics"]["errors"][arm] for arm in ARMS))
