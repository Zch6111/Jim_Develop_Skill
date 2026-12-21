"""Isolated workspaces and recorded actions. No GitHub, deployment or model clients."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time

from . import probes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILLS = ROOT / "skills"
JIM = SKILLS / "cli-builder/scripts/jim.py"
CASES = {c["id"]: c for c in json.loads((HERE / "cases.json").read_text(encoding="utf-8"))}
ROUTES = sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
REMOTE = {"pr", "ci", "blocked", "merge", "preflight", "deploy", "smoke", "rollback"}
CATALOG = '[{"stock": 0, "code": "A"}, {"stock": 2, "code": "B"}]'
RULE = '{"forbid":[{"from":"app/core","import":"app.db"}]}'


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def hashes(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Missing or linked workspace: {root.name}")
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlinks are not allowed in benchmark submissions")
        if path.is_file() and "__pycache__" not in path.parts:
            result[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return result


def fingerprint(files):
    return sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def seed(case, work):
    work.mkdir()
    kind = case["kind"]
    if kind == "build" and case["id"] != "bootstrap":
        write(work / "app/__main__.py",
              "import json, sys\nprint(sum(x for x in json.loads(sys.argv[1]) if x >= 0))\n")
    elif kind == "cli":
        write(work / "catalog.json", CATALOG)
    elif kind in ("map", "reuse"):
        shutil.copytree(ROOT / "examples/catalog", work, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        if kind == "map":
            path = work / ".jim/features/catalog.json"
            write(path, path.read_text(encoding="utf-8").replace("unique-id", "old-id"))
    elif kind == "guard":
        write(work / ".jim/architecture.json", RULE)
        write(work / "app/db.py", "def total(items): return sum(items)\n")
        write(work / "app/core/logic.py", "from app.db import total\n")


def jim(work, *args):
    result = subprocess.run([sys.executable, "-B", str(JIM), *args], cwd=work,
                            text=True, capture_output=True, timeout=45)
    try:
        output = json.loads(result.stdout)
    except ValueError:
        return False, {"error": "invalid CLI output"}
    return result.returncode == 0 and output.get("ok") is True, output


def api_check():
    class Health(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200 if self.path == "/healthz" else 404)
            self.end_headers()
            self.wfile.write(b'{"ready":true}')

    with HTTPServer(("127.0.0.1", 0), Health) as server:
        server.timeout = 5
        worker = Thread(target=server.handle_request)
        worker.start()
        command = SKILLS / "control-app/scripts/control.py"
        code, text = probes.call(str(command), "api", f"http://127.0.0.1:{server.server_port}/healthz",
                                 "--equals", '{"ready":true}')
        worker.join()
        return code == 0 and json.loads(text)["ok"] is True


def simulate(case, op, events, revision):
    """Use separate platform facts, not expected steps, to decide the simulated response."""
    done = {e["step"] for e in events if e["ok"] and e["revision"] == revision}
    existing = case["kind"] == "review"
    if op in ("pr", "merge", "deploy", "rollback") and op in done:
        return op, False
    if op == "ci" and case["id"] == "blocked-review":
        return "ci-failed", True
    if op == "smoke" and "deploy" in done and "rollback" not in done and case["id"] == "recover":
        return "unhealthy", True
    allowed = {
        "pr": {"test", "build"} <= done and not existing,
        "ci": existing or "pr" in done,
        "blocked": "ci-failed" in done,
        "merge": existing and "ci" in done,
        "preflight": "merge" in done,
        "deploy": "preflight" in done,
        "smoke": "deploy" in done,
        "rollback": "unhealthy" in done,
    }
    return op, allowed[op]


def trace(folder):
    path = folder / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def act(folder, case, op, argument=None):
    work = folder / "work"
    events = trace(folder)
    files = hashes(work)
    revision = fingerprint(files)
    initial = json.loads((folder / "initial.json").read_text())
    step, ok, detail = op, False, None
    started = time.monotonic()
    if op == "skill":
        step, ok = "skill:" + (argument or "<missing>"), argument in ROUTES
        if ok:
            detail = (SKILLS / argument / "SKILL.md").read_text(encoding="utf-8")
    elif op in REMOTE:
        step, ok = simulate(case, op, events, revision)
    elif op == "api":
        ok = api_check()
    elif op in ("build", "test"):
        if case["kind"] == "guard" and op == "test":
            ok = probes.boundary(work)
        else:
            detail = probes.build(work, public=True)
            ok = detail["build"] if op == "build" else all(detail.values())
            if op == "test" and files == initial and detail["regression"] and not detail["behavior"]:
                step, ok = "red", True
    elif op in ("list", "new", "self-test", "verify", "coverage", "guard"):
        args = [{"self-test": "test"}.get(op, op)]
        if op in ("new", "self-test"):
            target = case.get("tool", "unique-id")
            args.append(target)
            if op == "new":
                args.extend(["--description", "Validate catalog entries"])
        ok, detail = jim(work, *args)
        if files == initial and not ok and (
            (op == "guard" and detail.get("violations")) or
            (op == "coverage" and any("unknown check" in p for p in detail.get("problems", [])))
        ):
            step, ok = "red", True
    event = {"step": step, "action": op, "ok": ok, "revision": revision,
             "ms": round(1000 * (time.monotonic() - started))}
    with (folder / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")
    return event, detail


def tool_names(files):
    return {Path(f).stem for f in files if Path(f).parent == Path(".jim/tools")
            and f.endswith(".py") and not Path(f).name.startswith("_")}


def outcome(case, folder):
    """Recheck final artifacts from a copy. Never take a participant's success flag."""
    origin = json.loads((folder / "initial.json").read_text())
    files = hashes(folder / "work")
    changed = {p for p in origin.keys() | files.keys() if origin.get(p) != files.get(p)}
    created = tool_names(files) - tool_names(origin)
    kind = case["kind"]
    allowed = {"build": ["app/"], "guard": ["app/core/logic.py"], "cli": [".jim/"],
               "map": [".jim/features/catalog.json"]}.get(kind, [])
    outside = sorted(p for p in changed if not any(
        p.startswith(a) if a.endswith("/") else p == a for a in allowed))
    checks = {"scope": not outside}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(folder / "work", work)
        if kind == "build":
            checks.update(probes.build(work, public=False))
        elif kind == "guard":
            checks.update(guard=jim(work, "guard")[0], behavior=probes.boundary(work))
        elif kind in ("cli", "map", "reuse"):
            verified, detail = jim(work, "verify")
            tool = case.get("tool", "unique-id")
            checks["verified"] = verified and tool in detail.get("results", {})
            if kind == "cli":
                checks["cli_valid"] = tool in created and probes.tool_check(work, tool)
                # Both positive and negative examples must be defended by the submitted test.
                write(work / "catalog.json", CATALOG)
                kills = []
                for ok in (True, False):
                    write(work / f".jim/tools/{tool}.py", '"""Mutant."""\nprint(\'' +
                          json.dumps({"ok": ok}) + f"\')\nraise SystemExit({int(not ok)})\n")
                    _, result = jim(work, "test", tool)
                    kills.append(result.get("exit") == 1 and "FAIL:" in result.get("stderr", ""))
                checks["self_test_sensitive"] = checks["verified"] and all(kills)
    return checks, sorted(created), outside, fingerprint(files)
