#!/usr/bin/env python3
"""JimMode 2.0. Project commands live in the target, never in this dispatcher."""
import argparse
import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap

sys.dont_write_bytecode = True
from inventory import audit, discover, guard, project_path

VERSION = "2.0.0"


def name(value):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", value):
        raise ValueError(f"Invalid tool name: {value!r}")
    return value


def tools():
    result = {}
    for path in sorted(project_path(".jim/tools").glob("*.py")):
        if path.name.startswith("_"):
            continue
        source = project_path(path).read_text(encoding="utf-8")
        doc = ast.get_docstring(ast.parse(source, filename=str(path)))
        if not doc:
            raise ValueError(f"{path}: missing module description")
        result[name(path.stem)] = doc.splitlines()[0]
    return result


def create(tool, description):
    name(tool)
    if not description.strip():
        raise ValueError("Empty description")
    command = project_path(f".jim/tools/{tool}.py")
    test = project_path(f".jim/tests/test_{tool.replace('-', '_')}.py")
    if command.exists() or test.exists():
        raise ValueError(f"{tool}: refusing to overwrite a tool or its test")
    for path in (command, test):
        path.parent.mkdir(parents=True, exist_ok=True)
    with command.open("x", encoding="utf-8") as stream:
        stream.write(textwrap.dedent(f'''\
            {description!r}
            import argparse
            import json


            def main():
                parser = argparse.ArgumentParser(description=__doc__)
                parser.parse_args()
                # Replace with a real check. Make the failure case testable too.
                print(json.dumps({{"ok": False, "reason": "not implemented"}}))
                return 1


            if __name__ == "__main__":
                raise SystemExit(main())
        '''))
    with test.open("x", encoding="utf-8") as stream:
        stream.write(textwrap.dedent(f'''\
            import json
            import subprocess
            import sys
            import unittest


            class CommandTest(unittest.TestCase):
                def test_default_check(self):
                    # Adapt to isolated fixtures; add a negative case for the actual invariant.
                    result = subprocess.run([sys.executable, ".jim/tools/{tool}.py"],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIs(json.loads(result.stdout)["ok"], True)


            if __name__ == "__main__":
                unittest.main()
        '''))
    return {"created": [str(command), str(test)], "ready": False}


def execute(tool, args, *, test=False, timeout=120):
    """Explicit execution only. A local script is trusted project code, not sandboxed."""
    if test:
        filename = f".jim/tests/test_{tool.replace('-', '_')}.py"
    else:
        filename = f".jim/tools/{tool}.py"
    path = project_path(filename)
    if not path.is_file():
        raise ValueError(f"Missing {filename}")
    prefix = [str(Path(__file__).with_name("run_checks.py"))] if test else []
    control = Path(__file__).resolve().parents[2] / "control-app/scripts/control.py"
    env = dict(os.environ, JIM_CONTROL=str(control), PYTHONDONTWRITEBYTECODE="1")
    try:
        process = subprocess.run([sys.executable, "-B", *prefix, str(path), *args], env=env, timeout=timeout,
                                 text=True, capture_output=True, encoding="utf-8")
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"{tool}: timeout"}
    if not test and args == ["--help"]:
        return {"ok": process.returncode == 0, "help": process.stdout, "stderr": process.stderr}
    try:
        data = json.loads(process.stdout)
    except ValueError:
        data = None
    ok = process.returncode == 0 and isinstance(data, dict) and data.get("ok") is True
    return {"ok": ok, "exit": process.returncode, "result": data, "stderr": process.stderr}


def dispatch(a):
    if not a.project.is_dir():
        raise ValueError("Project directory does not exist")
    os.chdir(a.project)
    if a.timeout < 1:
        raise ValueError("Timeout must be positive")
    if a.command == "doctor":
        return {"version": VERSION, "python": sys.version.split()[0], "project": str(Path.cwd()),
                "initialized": Path(".jim").is_dir(), "tools": tools(),
                "playwright_installed": importlib.util.find_spec("playwright") is not None}
    if a.command == "init":
        for folder in ("features", "lessons", "tools", "tests"):
            project_path(f".jim/{folder}").mkdir(exist_ok=True, parents=True)
        return {"project": str(Path.cwd()), "version": VERSION}
    if a.command == "new":
        return create(a.name, a.description)
    if a.command == "discover":
        return discover(a.base)
    if a.command == "guard":
        return guard()
    catalog = tools()
    if a.command == "list":
        return {"tools": catalog}
    if a.command in ("run", "test"):
        if name(a.name) not in catalog:
            raise ValueError(f"Unknown command: {a.name}")
        return execute(a.name, a.args, test=a.command == "test", timeout=a.timeout)
    if a.strict and not a.base:
        raise ValueError("--strict requires --base")
    report = audit(catalog, a.base, a.feature, a.strict)
    if a.command == "coverage":
        return report
    if Path(".jim/architecture.json").exists():
        report["guard"] = guard()
        report["ok"] &= report["guard"]["ok"]
    report.update(tests={}, results={})
    if not report["ok"]:
        return report
    for tool in report["checks"]:
        test = execute(tool, [], test=True, timeout=a.timeout)
        report["tests"][tool] = test
        if test["ok"]:
            report["results"][tool] = execute(tool, [], timeout=a.timeout)
    results = report["results"]
    report["ok"] = bool(results) and len(results) == len(report["checks"]) and all(
        r["ok"] for r in results.values())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--timeout", type=int, default=120, help="seconds per tool")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd, help_text in (("init", "create missing project directories"), ("doctor", "inspect environment"),
                           ("list", "read tool descriptions without importing tools"),
                           ("guard", "check configured architecture boundaries")):
        sub.add_parser(cmd, help=help_text)
    new = sub.add_parser("new", help="write a failing tool and matching test")
    new.add_argument("name")
    new.add_argument("--description", required=True)
    for cmd in ("run", "test"):
        p = sub.add_parser(cmd, help="execute a reviewed local tool" if cmd == "run" else "run its unit tests")
        p.add_argument("name")
        if cmd == "run":
            p.add_argument("args", nargs=argparse.REMAINDER)
        else:
            p.set_defaults(args=[])
    for cmd in ("discover", "coverage", "verify"):
        p = sub.add_parser(cmd, help={"discover": "find candidate surfaces", "coverage": "audit feature links",
                                     "verify": "run selected feature checks"}[cmd])
        scope = p.add_mutually_exclusive_group()
        scope.add_argument("--base", help="scope to changes since merge base, including local edits")
        if cmd != "discover":
            scope.add_argument("--feature", help="one feature ID")
            p.add_argument("--strict", action="store_true", help="fail on any unassigned file in --base diff")
    args = parser.parse_args()
    try:
        result = dispatch(args)
        result.setdefault("ok", True)
        status = 0 if result["ok"] else 1
    except (OSError, SyntaxError, ValueError, subprocess.CalledProcessError) as error:
        result, status = {"ok": False, "error": str(error)}, 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
