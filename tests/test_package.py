"""Check the portable skill bundle and replay the documented positive/negative example."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def test_links_and_skill_metadata(self):
        skills = ROOT / "skills"
        docs = list(skills.rglob("*.md")) + [ROOT / "README.md"]
        router = (skills / "jimmode/SKILL.md").read_text(encoding="utf-8")
        for folder in skills.iterdir():
            if not folder.is_dir():
                continue
            path = folder / "SKILL.md"
            meta = path.read_text(encoding="utf-8").split("---", 2)[1]
            self.assertIn("name: " + folder.name + "\n", meta)
            self.assertRegex(meta, r"\ndescription: \S+")
            if folder.name != "jimmode":
                self.assertIn("../" + folder.name + "/SKILL.md", router)
        for doc in docs:
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if "://" not in link:
                    self.assertTrue((doc.parent / link.split("#")[0]).exists(), (doc, link))

    def test_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "other repo"
            shutil.copytree(ROOT / "examples/catalog", root)
            command = [sys.executable, str(ROOT / "skills/cli-builder/scripts/jim.py"),
                       "--project", str(root), "verify", "--feature", "catalog"]
            for code in (0, 1):
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                report = json.loads(result.stdout)
                self.assertTrue(report["tests"]["unique-id"]["ok"])
                self.assertIs(report["results"]["unique-id"]["ok"], code == 0)
                (root / "catalog.json").write_text('[{"id":1},{"id":1}]')
