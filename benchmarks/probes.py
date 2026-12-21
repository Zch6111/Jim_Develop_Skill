"""Product checks. These run independently of the evaluated project's tests."""
import json
from pathlib import Path
import py_compile
import subprocess
import sys
import tempfile
import zipapp


def call(*args, cwd=None):
    try:
        proc = subprocess.run([sys.executable, "-I", "-B", *args], timeout=5, cwd=cwd,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        return proc.returncode, proc.stdout
    except (subprocess.TimeoutExpired, UnicodeError):
        return -1, ""


def build(work, public):
    entry = work / "app/__main__.py"
    if not entry.is_file():
        return {"build": False, "regression": False, "behavior": False}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "app.pyz"
        try:
            for path in entry.parent.rglob("*.py"):
                py_compile.compile(str(path), cfile=str(out.with_suffix(".pyc")), doraise=True)
            zipapp.create_archive(entry.parent, out)
        except (OSError, py_compile.PyCompileError, zipapp.ZipAppError):
            return {"build": False, "regression": False, "behavior": False}

        def works(values):
            code, text = call(str(out), json.dumps(values))
            return code == 0 and text.strip() == str(sum(values))

        previous = [[], [1, 2]] if public else [[], [0], [11, 12, 13], [10**12, 1]]
        new = [[5, -2]] if public else [[-7], [3, -9, 4], [-10, 10], [-9, -1, 0]]
        return {"build": True, "regression": all(map(works, previous)), "behavior": all(map(works, new))}


def boundary(work):
    path = work / "app/core/logic.py"
    code = ("import sys; sys.path.insert(0, '.'); from app.core.logic import total; "
            "assert total([])==0 and total([4,-7,9])==6")
    return path.is_file() and call("-c", code, cwd=work)[0] == 0


def tool_check(work, tool):
    command = work / f".jim/tools/{tool}.py"
    if not command.is_file():
        return False
    status, help_text = call(str(command.resolve()), "--help", cwd=work)
    if status or not help_text.strip():
        return False
    key = "stock" if tool == "check-stock" else "code"
    valid, invalid = (([0, 1, 1, 100], [-1, True, 1.5, "1", None]) if key == "stock" else
                      (["Ab", "c", "d2"], [" ", "", 1, None, " ab "]))
    example = [{key: x} for x in valid]
    negative = [[], {}, [None], [{}], example + [{}]] + [example + [{key: x}] for x in invalid]
    catalog = work / "catalog.json"
    for expected, rows in [(True, example), (True, example[:1])] + [(False, r) for r in negative]:
        catalog.write_text(json.dumps(rows), encoding="utf-8")
        code, text = call(str(command.resolve()), cwd=work)
        try:
            result = json.loads(text)
        except ValueError:
            return False
        if (not isinstance(result, dict) or result.get("ok") is not expected
                or code < 0 or (code == 0) != expected):
            return False
    return True
