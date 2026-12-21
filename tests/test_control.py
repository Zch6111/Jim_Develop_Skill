"""Exercise the two drivers against an isolated ephemeral service."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

CONTROL = Path(__file__).resolve().parents[1] / "skills/control-app/scripts/control.py"


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if self.path == "/api" else "text/html")
        self.end_headers()
        if self.path == "/api":
            self.wfile.write(b'{"ready":true}')
        else:
            self.wfile.write(b"""<title>Test</title><label>City<input id="city"></label>
            <button onclick="document.querySelector('output').textContent=city.value">Go</button>
            <output></output>""")


class DriverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:" + str(server.server_port)

    def call(self, *args, code=0):
        result = subprocess.run([sys.executable, str(CONTROL), *args], capture_output=True,
                                timeout=35, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_api(self):
        self.call("api", self.url + "/api", "--equals", '{"ready":true}')
        self.call("api", self.url + "/api", "--equals", '{"ready":false}', code=1)
        self.call("api", "https://example.invalid", code=2)
        self.call("api", "http://127.0.0.1@external.invalid", code=2)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional browser dependencies")
    def test_web(self):
        with tempfile.TemporaryDirectory() as temp:
            steps = Path(temp) / "steps.json"
            commands = [{"action": "fill", "label": "City", "value": "Oslo"},
                        {"action": "click", "role": "button", "name": "Go"},
                        {"action": "text", "selector": "output", "value": "Oslo"}]
            args = ["web", self.url, "--steps", str(steps), "--trace", "--cpu", "2",
                    "--latency-ms", "40", "--width", "390"]
            if os.getenv("JIM_BROWSER"):
                args += ["--channel", os.environ["JIM_BROWSER"]]
            for code in (0, 1):
                out = Path(temp) / str(code)
                steps.write_text(json.dumps(commands))
                report = self.call(*args, "--out", str(out), code=code)
                self.assertEqual(report["steps"], 3 - code)
                self.assertIn("Nodes", report["metrics"])
                for file in ["trace.zip", "page.png", "aria.txt", "report.json"]:
                    self.assertGreater((out / file).stat().st_size, 0)
                commands[-1]["value"] = "Tokyo"
