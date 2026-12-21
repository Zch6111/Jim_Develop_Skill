"""CI entrypoint. A removed or skipped contract needs an explicit review."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent


def run():
    suite = unittest.defaultTestLoader.discover(str(HERE))
    required = set((HERE / "required.txt").read_text().split())

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            required.discard(test.id())
            super().startTest(test)

    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    summary = {"ran": result.testsRun, "missing": sorted(required), "skipped": len(result.skipped),
               "errors": len(result.errors), "failures": len(result.failures),
               "expected_failures": len(result.expectedFailures)}
    print(json.dumps(summary))
    return result.wasSuccessful() and not (required or result.skipped or result.expectedFailures)


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
