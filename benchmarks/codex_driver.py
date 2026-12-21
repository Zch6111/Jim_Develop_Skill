"""Opt-in external driver for codex exec. Never called by --demo or CI."""
import json
from pathlib import Path
import shlex
import subprocess
import sys


def collect(lines, trial):
    calls = []
    complete = True
    failed = False
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            complete = False
            continue
        if event.get("type") == "turn.failed":
            failed = True
        if event.get("type") != "turn.completed":
            continue
        usage = event.get("usage") or {}
        if not all(key in usage for key in ("input_tokens", "output_tokens")):
            complete = False
            continue
        counts = {k: usage[k] for k in ("input_tokens", "output_tokens", "cached_input_tokens") if k in usage}
        if "reasoning_output_tokens" in usage:
            counts["reasoning_tokens"] = usage["reasoning_output_tokens"]
        calls.append(dict(counts, id=f"{trial}-{len(calls) + 1}"))
    return (calls if complete and not failed else []), failed


def main():
    folder, arm, model = sys.argv[1:]
    root = Path(__file__).resolve().parents[1]
    trial = Path(folder).resolve()
    task = (trial / "TASK.md").read_text(encoding="utf-8")
    prompt = (f"只处理当前试验。当前目录 work/ 是业务项目。评测命令在 {shlex.quote(str(root))} 下运行。"
              "只能用给定的 act 接口操作评测器。不要浏览评测器、其他目录、答案或其他试验。"
              "仅可使用任务说明提供的技能。按要求完成后停止。\n" + task)
    command = ["codex", "exec", "--json", "--ephemeral", "--sandbox", "workspace-write",
               "--cd", str(trial / "work"), "--add-dir", str(trial), "--model", model, "-"]
    proc = subprocess.run(command, input=prompt, capture_output=True, text=True)
    calls, failed = collect(proc.stdout.splitlines(), trial.name)
    # A turn may contain many provider requests. Never report it as a single request.
    print(json.dumps(dict(source="measured", model=model, unit="turn",
                          calls=[] if proc.returncode else calls)))
    return proc.returncode or int(failed)


if __name__ == "__main__":
    sys.exit(main())
