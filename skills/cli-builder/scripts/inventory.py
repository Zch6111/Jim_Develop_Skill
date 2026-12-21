"""Read-only project inventory. No project imports, shell commands or remote requests."""
import ast
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import subprocess


def project_path(value):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Invalid relative path: {value}")
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"Symlink in project path: {value}")
    return path


def read(path):
    obj = json.loads(project_path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: expected JSON object")
    return obj


def required(obj, field, path):
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: expected non-empty {field}")
    return value


def strings(obj, field, path, *, optional=False):
    items = obj.get(field, [] if optional else None)
    if (not isinstance(items, list) or not (items or optional)
            or any(not isinstance(s, str) or not s.strip() for s in items)):
        raise ValueError(f"{path}: expected list of strings for {field}")
    return items


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").rstrip("\0\n")


def changes(base):
    if base is None:
        return None
    if git("rev-parse", "--show-prefix"):
        raise ValueError("--base requires a Git repository root")
    revision = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    fork = git("merge-base", revision, "HEAD")
    tracked = git("diff", "--name-only", "--no-renames", "-z", fork, "--")
    new = git("ls-files", "--others", "--exclude-standard", "-z")
    return (set(tracked.split("\0")) | set(new.split("\0"))) - {""}


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {"page"}

    def handle_starttag(self, tag, attrs):
        if tag not in {"button", "input", "textarea", "select", "a", "form", "dialog"}:
            return
        values = dict(attrs)
        label = next((values[k] for k in ("data-action-id", "id", "aria-label", "name")
                      if values.get(k)), None)
        if not label:
            label = "line-" + str(self.getpos()[0])
        self.entries.add(f"{tag}:{label}")


def surfaces(file):
    path = project_path(file)
    if path.suffix not in (".py", ".html") or not path.is_file():
        return set()
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        parser = Controls()
        parser.feed(source)
        return parser.entries
    entries = set()
    for node in ast.walk(ast.parse(source, filename=file)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for call in node.decorator_list:
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            method = call.func.attr
            if method not in {"get", "post", "delete", "put", "patch", "route", "websocket"}:
                continue
            if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
                entries.add(f"{method.upper()} {call.args[0].value}")
    return entries


def discover(base=None):
    changed = changes(base)
    if changed is not None:
        files = changed
    elif Path(".git").exists():
        files = git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    else:
        files = (p.as_posix() for p in Path(".").rglob("*"))
    found = set()
    ignored = {".git", ".venv", ".jim", "venv", "node_modules", "dist", "build", "__pycache__"}
    for file in files:
        path = Path(file)
        if (path.suffix not in (".html", ".py") or ignored.intersection(path.parts)
                or path.is_symlink() or not path.is_file()):
            continue
        found.update(f"{file}::{entry}" for entry in surfaces(file))
    return {"surfaces": sorted(found), "changed": sorted(changed) if changed is not None else None}


def audit(catalog, base, feature, strict):
    inventory = discover(base)
    changed = inventory["changed"]
    selected, checks, mapped, owners = set(), set(), set(), set()
    features, problems, selected_files = {}, [], set()
    known = set(inventory["surfaces"])
    for path in sorted(project_path(".jim/features").glob("*.json")):
        obj = read(path)
        for field in ("title", "entry"):
            required(obj, field, path)
        for field in ("steps", "expect"):
            strings(obj, field, path)
        references = strings(obj, "checks", path)
        files = set(strings(obj, "files", path))
        entries = strings(obj, "surfaces", path, optional=True)
        features[path.stem] = references
        mapped.update(entries)
        for file in files:
            if not project_path(file).is_file():
                problems.append(f"{path}: missing file {file}")
        for entry in entries:
            source = entry.partition("::")[0]
            if source not in files:
                problems.append(f"{path}: add source file to files for {entry}")
            if changed is not None and source not in changed and path.as_posix() in changed:
                known.update(f"{source}::{item}" for item in surfaces(source))
            if (changed is None or source in changed or path.as_posix() in changed) and entry not in known:
                problems.append(f"{path}: stale surface {entry}")
        for tool in references:
            if tool not in catalog:
                problems.append(f"{path}: unknown check {tool}")
            elif not project_path(".jim/tests/test_" + tool.replace("-", "_") + ".py").is_file():
                problems.append(f"{path}: missing self-test for {tool}")
            files.update((f".jim/tools/{tool}.py", ".jim/tests/test_" + tool.replace("-", "_") + ".py"))
        files.add(path.as_posix())
        owners.update(files)
        if (not feature or path.stem == feature) and (changed is None or files.intersection(changed)):
            selected.add(path.stem)
            selected_files.update(files)

    for path in sorted(project_path(".jim/lessons").glob("*.json")):
        obj = read(path)
        for field in ("symptom", "cause", "prevention"):
            required(obj, field, path)
        target = required(obj, "feature", path)
        check = required(obj, "check", path)
        if check not in features.get(target, []):
            problems.append(f"{path}: missing regression {target}/{check}")
        owners.add(path.as_posix())
        if changed and path.as_posix() in changed and target in features:
            selected.add(target)

    if not selected:
        problems.append("No features selected. Check the map, scope or diff.")
    for item in selected:
        checks.update(features[item])
    if feature:
        known = {s for s in known if s.partition("::")[0] in selected_files}
    unknown = sorted(known - mapped)
    unassigned = sorted(set(changed or []) - owners)
    if strict and unassigned:
        problems.append("Unassigned file changes require review")
    if changed is not None:
        for file in unassigned:
            if file.startswith(".jim/features/"):
                problems.append(f"Removed feature map, review explicitly: {file}")
    return {"ok": not problems and not unknown, "features": sorted(selected), "checks": sorted(checks),
            "problems": problems, "unmapped_surfaces": unknown,
            "unassigned_changes": unassigned,
            "candidates": len(known), "mapped": len(known & mapped)}


def guard():
    """Enforce direct Python import boundaries, including package-relative imports."""
    config = Path(".jim/architecture.json")
    rules = read(config).get("forbid")
    if not isinstance(rules, list) or not rules:
        raise ValueError("Expected non-empty forbid array")
    violations = []
    for rule in rules:
        if not isinstance(rule, dict):
            raise ValueError("Invalid import rule")
        folder = project_path(required(rule, "from", config))
        forbidden = required(rule, "import", config)
        files = sorted(folder.rglob("*.py"))
        if not files:
            raise ValueError(f"No Python sources in {folder}")
        for path in files:
            source = project_path(path).read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source, filename=str(path))):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if node.level:
                        try:
                            module = importlib.util.resolve_name("." * node.level + module,
                                                                 ".".join(path.parent.parts))
                        except ImportError as error:
                            raise ValueError(f"{path}:{node.lineno}: {error}") from error
                    names = [module] + [f"{module}.{a.name}" for a in node.names]
                else:
                    continue
                if any(n == forbidden or n.startswith(forbidden + ".") for n in names):
                    violations.append(f"{path}:{node.lineno}: forbidden import {forbidden}")
    return {"ok": not violations, "violations": violations}
