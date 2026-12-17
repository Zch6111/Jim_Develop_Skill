#!/usr/bin/env python3
"""Run a test command and take a browser screenshot of its captured output."""

import argparse
import html
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


BROWSER_COMMANDS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "msedge", "chrome")
BROWSER_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
ANSI_SEQUENCE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_LOG_BYTES = 64 * 1024
MAX_VISIBLE_LINES = 26
MAX_VISIBLE_COLUMNS = 138


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--output", type=Path, required=True, help="Path for the PNG screenshot")
    parser.add_argument("--browser", help="Local Chrome, Chromium, or Edge executable")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    if not args.command:
        parser.error("provide a test command after --")
    if args.output.suffix.lower() != ".png":
        parser.error("--output must end in .png")
    return args


def find_browser(explicit):
    if explicit:
        return shutil.which(os.path.expanduser(explicit))
    for name in BROWSER_COMMANDS:
        executable = shutil.which(name)
        if executable:
            return executable
    paths = list(BROWSER_PATHS)
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        directory = os.environ.get(variable)
        if directory:
            paths.extend(
                str(Path(directory) / relative)
                for relative in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
            )
    return next((path for path in paths if os.path.isfile(path)), None)


def display_tail(log_path):
    with log_path.open("rb") as log:
        size = log_path.stat().st_size
        log.seek(max(0, size - MAX_LOG_BYTES))
        output = log.read().decode("utf-8", errors="replace")
    output = ANSI_SEQUENCE.sub("", output)
    lines = output.splitlines()
    if size > MAX_LOG_BYTES:
        lines = lines[1:]
    visible = [line.expandtabs() for line in lines[-MAX_VISIBLE_LINES:]]
    cropped = size > MAX_LOG_BYTES or len(lines) > MAX_VISIBLE_LINES or any(
        len(line) > MAX_VISIBLE_COLUMNS for line in visible
    )
    visible = [
        line if len(line) <= MAX_VISIBLE_COLUMNS else line[:MAX_VISIBLE_COLUMNS - 1] + "…"
        for line in visible
    ]
    return "\n".join(visible) or "(No output was captured.)", cropped


def render_page(phase, command, status, log_path, finished_at):
    output, cropped = display_tail(log_path)
    label = "Before implementation" if phase == "before" else "After implementation"
    color = "#95edb6" if status == 0 else "#ffad9f"
    display_command = shlex.join(command) if os.name != "nt" else subprocess.list2cmdline(command)
    caption = "Output excerpt · " if cropped else ""
    caption += f"Complete log: {log_path.name}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Captured test output</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 36px 44px; background: #111821; color: #edf3fa;
          font: 16px system-ui, sans-serif; }}
  h1 {{ font-size: 32px; margin: 6px 0 12px; }}
  p {{ margin: 0 0 10px; }}
  .meta {{ color: #bfccd9; }}
  strong {{ color: {color}; }}
  code, pre {{ font: 14px/21px ui-monospace, Consolas, monospace; }}
  .command {{ min-height: 21px; max-height: 63px; overflow: hidden; overflow-wrap: anywhere; }}
  pre {{ border: 1px solid #394a5c; padding: 18px; margin: 14px 0 12px;
        border-radius: 8px; background: #18232f; white-space: pre; overflow: hidden; }}
</style>
</head>
<body>
<p class="meta">Captured test output</p>
<h1>{label}</h1>
<p><strong>Exit code {status}</strong> <span class="meta">· {finished_at}</span></p>
<p class="command"><code>{html.escape(display_command)}</code></p>
<pre>{html.escape(output)}</pre>
<p class="meta">{html.escape(caption)}</p>
</body>
</html>
"""


def screenshot(browser, page, output):
    with tempfile.TemporaryDirectory(prefix="feature-test-evidence-") as folder:
        scratch = Path(folder)
        source = scratch / "evidence.html"
        rendered = scratch / "evidence.png"
        source.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                browser, "--headless", "--disable-gpu", "--hide-scrollbars",
                "--window-size=1440,920", f"--user-data-dir={scratch / 'profile'}",
                f"--screenshot={rendered}", source.as_uri(),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=35,
        )
        with rendered.open("rb") as png:
            if png.read(len(PNG_SIGNATURE)) != PNG_SIGNATURE:
                raise ValueError("Browser did not produce a PNG screenshot")
            png.seek(0)
            with output.open("xb") as destination:
                shutil.copyfileobj(png, destination)


def main():
    args = parse_args()
    output = args.output.resolve()
    log_path = output.with_suffix(".log")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            raise FileExistsError(f"Screenshot already exists: {output}")
        with log_path.open("xb") as log:
            try:
                test = subprocess.run(args.command, stdout=log, stderr=subprocess.STDOUT)
            except OSError as error:
                log.write(f"Could not start the test command: {error}\n".encode("utf-8"))
                print(f"Could not start the test command: {error}\nLog: {log_path}", file=sys.stderr)
                return 2
    except OSError as error:
        print(f"Could not save test evidence: {error}", file=sys.stderr)
        return 2
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    status = test.returncode if test.returncode >= 0 else 128 - test.returncode
    print(f"Test exit code: {status}\nLog: {log_path}", flush=True)

    try:
        browser = find_browser(args.browser)
        if not browser:
            raise ValueError("Chrome, Chromium, or Edge executable unavailable. Use --browser to specify one.")
        page = render_page(args.phase, args.command, status, log_path, finished_at)
        screenshot(browser, page, output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Could not capture screenshot: {error}", file=sys.stderr)
        return 2
    print(f"Screenshot: {output}")
    return status


if __name__ == "__main__":
    sys.exit(main())
