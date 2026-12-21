"""Token usage comes from the external coordinator. Never infer it from text."""
from collections import defaultdict
import json
from statistics import median

COUNTERS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens")
FIELDS = ("requests", *COUNTERS, "total_tokens")
METRICS = (*FIELDS, "failed_trial_tokens", "per_trial", "median_per_trial", "per_success")


def read_usage(path, plan):
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("label") != plan["label"]:
        raise ValueError("Usage must match the experiment label")
    if data.get("source") not in ("measured", "synthetic") or plan["mode"] != "external":
        raise ValueError("Expected measured or synthetic external usage")
    model = data.get("model")
    if not isinstance(model, str) or not model.strip() or not model.isprintable():
        raise ValueError("Missing or invalid model")
    if not isinstance(data.get("calls"), list):
        raise ValueError("Expected a list of calls")
    names = {trial["folder"] for trial in plan["trials"]}
    calls = defaultdict(list)
    seen = set()
    for index, call in enumerate(data["calls"], 1):
        if not isinstance(call, dict) or not isinstance(call.get("trial"), str) or call["trial"] not in names:
            raise ValueError(f"Unknown trial at call {index}")
        key = call.get("id")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError(f"Duplicate or missing request ID at call {index}")
        seen.add(key)
        for field in COUNTERS + ("total_tokens",):
            if field in COUNTERS[:2] or field in call:
                if type(call.get(field)) is not int or call[field] < 0:
                    raise ValueError(f"Invalid {field} at call {index}")
        total = call["input_tokens"] + call["output_tokens"]
        if (call.get("total_tokens", total) != total
                or call.get("cached_input_tokens", 0) > call["input_tokens"]
                or call.get("reasoning_tokens", 0) > call["output_tokens"]):
            raise ValueError(f"Inconsistent token counters at call {index}")
        calls[call["trial"]].append({**{k: call.get(k) for k in COUNTERS},
                                     "requests": 1, "total_tokens": total})
    unit = data.get("unit", "request")
    if unit not in ("turn", "request"):
        raise ValueError("Expected request or turn usage units")
    return {"model": model, "source": data["source"], "calls": calls, "unit": unit}


def totals(items):
    return {field: sum(row[field] for row in items) if all(row[field] is not None for row in items)
            else None for field in FIELDS}


def summarize(rows, usage):
    if usage is None:
        return None
    covered = []
    for row in rows:
        calls = usage["calls"].get(row["trial"])
        row["tokens"] = totals(calls) if calls else None
        if calls:
            if usage["unit"] == "turn":
                row["tokens"]["requests"] = None
            covered.append(row["tokens"])
    summary = dict(unit=usage["unit"], source=usage["source"], model=usage["model"], covered=len(covered), planned=len(rows))
    if len(covered) != len(rows):
        return dict(summary, **dict.fromkeys(METRICS))
    summary.update(totals(covered))
    passed = sum(row["passed"] for row in rows)
    total = summary["total_tokens"]
    summary.update(per_trial=round(total / len(rows), 2),
                   median_per_trial=median(t["total_tokens"] for t in covered),
                   per_success=round(total / passed, 2) if passed else None,
                   failed_trial_tokens=sum(r["tokens"]["total_tokens"] for r in rows if not r["passed"]))
    return summary


def compare(a, b):
    if not a or not b or a["total_tokens"] is None or b["total_tokens"] is None:
        return {"available": False, "reason": "missing or partial token usage"}
    if a.get("unit") != b.get("unit") or (a["source"], a["model"]) != (b["source"], b["model"]):
        return {"available": False, "reason": "different usage source or model"}
    return {"available": True, "source": a["source"], "model": a["model"],
            "deltas": {k: None if a[k] is None or b[k] is None else round(b[k] - a[k], 2)
                       for k in METRICS}}


def markdown(summary, rows):
    lines = ["", "## Token usage", ""]
    if not summary:
        return lines + ["Unmeasured. No model usage supplied."]
    lines.append(f"{summary['source']} · {summary['model']} · coverage {summary['covered']}/{summary['planned']}")
    if summary["total_tokens"] is None:
        lines.append("Incomplete coverage. Aggregate token metrics unavailable.")
    else:
        lines.extend(["", "Cached input and reasoning are subsets. Per success includes failed trials and retries.",
                      "", "| Metric | Value |", "|---|---:|"])
        for key in METRICS:
            value = summary[key]
            lines.append(f"| {key} | {value if value is not None else 'N/A'} |")
    lines.extend(["", "| Trial | Result | Requests | Input | Cached | Output | Reasoning | Total |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    for row in rows:
        counters = row["tokens"] or {}
        values = [counters.get(k) for k in ("requests", "input_tokens", "cached_input_tokens",
                                            "output_tokens", "reasoning_tokens", "total_tokens")]
        counts = " | ".join(str(v) if v is not None else "N/A" for v in values)
        lines.append(f"| {row['trial']} | {'PASS' if row['passed'] else 'FAIL'} | {counts} |")
    return lines
