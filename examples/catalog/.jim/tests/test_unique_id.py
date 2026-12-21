import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class UniqueIDTests(unittest.TestCase):
    def test_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            for ids, ok in [([1, 2], True), ([1, 1], False), ([], False), ([True], False)]:
                with self.subTest(ids=ids):
                    path.write_text(json.dumps([{"id": key} for key in ids]), encoding="utf-8")
                    result = subprocess.run([sys.executable, ".jim/tools/unique-id.py", "--file", str(path)],
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0 if ok else 1)
                    self.assertIs(json.loads(result.stdout)["ok"], ok)
