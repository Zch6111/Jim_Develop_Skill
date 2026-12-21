"""Run one module in a child process. Empty or partly skipped suites cannot certify a tool."""
import contextlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest


def main(path):
    with contextlib.redirect_stdout(sys.stderr):
        sys.path.insert(0, str(path.parent))
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[path.stem] = module
        spec.loader.exec_module(module)
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        result = unittest.TextTestRunner().run(suite)
    ok = result.wasSuccessful() and result.testsRun > 0 and not result.skipped and not result.expectedFailures
    print(json.dumps({"ok": ok, "count": result.testsRun, "skipped": len(result.skipped)}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
