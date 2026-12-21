"""Static SKILL.md size for each recorded load, separate from model usage."""
import json
from statistics import median
from unittest.mock import patch

from .lab import SKILLS, ROUTES, fingerprint, hashes, write


def local_encoder(vocab):
    try:
        import tiktoken
        from tiktoken.load import load_tiktoken_bpe
        from tiktoken_ext import openai_public
    except ImportError as exc:
        raise ValueError("Footprint requires the optional tiktoken package") from exc
    if not vocab.is_file():
        raise ValueError("Provide a local o200k_base.tiktoken file")

    # Keep the encoding's original regex, special tokens and integrity check,
    # but force its loader to use only the supplied local file.
    def local_only(url, expected_hash):
        return load_tiktoken_bpe(str(vocab.resolve()), expected_hash=expected_hash)

    with patch.object(openai_public, "load_tiktoken_bpe", local_only):
        return tiktoken.Encoding(**openai_public.o200k_base()).encode_ordinary


def measure(report, encode):
    if report["skill_digest"] != fingerprint(hashes(SKILLS)):
        raise ValueError("Skill content differs from this report")
    sizes = {name: len(encode((SKILLS / name / "SKILL.md").read_text(encoding="utf-8"))) for name in ROUTES}
    trials = {row["trial"]: sum(sizes[name] for name in row["skills"]) for row in report["trials"]}
    loads = {name: sum(r["skills"].count(name) for r in report["trials"]) for name in ROUTES}
    return {"revision": report["revision"], "mode": report["mode"], "encoding": "o200k_base",
            "skill_tokens": sizes, "loads": loads, "trial_tokens": trials,
            "total": sum(trials.values()), "median": median(trials.values())}


def write_footprint(root, vocab):
    report = json.loads((root / "report.json").read_text(encoding="utf-8"))
    result = measure(report, local_encoder(vocab))
    sizes, loads = result["skill_tokens"], result["loads"]
    lines = ["# Skill 文本量 · o200k_base", "",
             f"{result['revision']} · {result['mode']} · {len(result['trial_tokens'])} 次试验", "",
             "只统计每次记录加载的 SKILL.md 正文。重复加载重复统计。模型实际用量需另行采集。", "",
             f"累计 {result['total']:,} Token，单次试验中位数 {result['median']:,} Token。", "",
             "| Skill | 单份 Token | 加载次数 | 累计 Token |", "|---|---:|---:|---:|"]
    for name in sorted(sizes, key=lambda k: -sizes[k] * loads[k]):
        lines.append(f"| {name} | {sizes[name]} | {loads[name]} | {sizes[name] * loads[name]} |")
    lines.extend(["", "| 试验 | 正文 Token |", "|---|---:|"])
    for name, count in result["trial_tokens"].items():
        lines.append(f"| {name} | {count} |")
    write(root / "footprint.json", json.dumps(result, indent=2))
    write(root / "footprint.md", "\n".join(lines) + "\n")
    print("\n".join(lines[:7]))
