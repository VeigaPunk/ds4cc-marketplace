"""afg-token against a local server that plays the gateway. Nothing leaves this machine."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "bin" / "afg-token"
KEY = "afg_0123456789ab_" + "k" * 43


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("authorization") != f"Bearer {KEY}":
            return self.answer(401, {"error": "Unknown key"})
        if self.path.startswith("/v1/tokens"):
            values = {"YOUTUBE_ACCESS_TOKEN": "ya29.fresh", "X_USER_ACCESS_TOKEN": "x.fresh"}
            missing = {"TIKTOK_ACCESS_TOKEN": "TikTok is not connected. Connect it in the panel."}
            if "names=" in self.path:
                name = self.path.split("names=")[1]
                values = {k: v for k, v in values.items() if k == name}
                missing = {k: v for k, v in missing.items() if k == name}
            return self.answer(200, {"values": values, "missing": missing})
        if self.path == "/v1/ledger":
            document = {"kind": "afg-posts", "schema_version": 1, "post": "abc/../1", "platforms": {
                "youtube": {"status": "published", "url": "https://youtu.be/dQw4w9WgXcQ", "video": {"sha256": "a" * 64, "bytes": 5, "name": "a.mp4"}}}}
            return self.answer(200, {"documents": [document]})
        self.answer(404, {"error": "There is nothing here"})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Elsewhere(BaseHTTPRequestHandler):
    """Sends every request on to another address."""

    target = ""

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(302)
        self.send_header("location", self.target + self.path)
        self.end_headers()


class AfgTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def tool(self, *args, key=KEY, url=None, config=None):
        env = {"PATH": os.environ["PATH"], "XDG_CONFIG_HOME": config or tempfile.mkdtemp(), "HOME": tempfile.mkdtemp()}
        if key:
            env |= {"AFG_URL": url or self.url, "AFG_KEY": key}
        return subprocess.run([sys.executable, str(TOOL), *args], env=env, capture_output=True, text=True, timeout=30)

    def test_prints_one_token_and_nothing_else(self):
        result = self.tool("YOUTUBE_ACCESS_TOKEN")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "ya29.fresh\n", ""))

    def test_an_unconnected_account_stops_with_exit_3_and_the_reason(self):
        result = self.tool("TIKTOK_ACCESS_TOKEN")
        self.assertEqual((result.returncode, result.stdout), (3, ""))
        self.assertIn("TikTok is not connected", result.stderr)

    def test_a_wrong_key_stops_with_exit_3_and_is_not_echoed(self):
        result = self.tool("YOUTUBE_ACCESS_TOKEN", key="afg_wrong")
        self.assertEqual(result.returncode, 3)
        self.assertNotIn("afg_wrong", result.stdout + result.stderr)

    def test_without_a_gateway_it_says_how_to_set_one_up(self):
        result = self.tool("YOUTUBE_ACCESS_TOKEN", key=None)
        self.assertEqual(result.returncode, 3)
        self.assertIn("afg-token --save", result.stderr)

    def test_run_puts_the_tokens_in_the_command_environment_only(self):
        script = "import os; print(os.environ.get('YOUTUBE_ACCESS_TOKEN'), os.environ.get('X_USER_ACCESS_TOKEN'), os.environ.get('TIKTOK_ACCESS_TOKEN'))"
        result = self.tool("--run", "--", sys.executable, "-c", script)
        self.assertEqual((result.returncode, result.stdout), (0, "ya29.fresh x.fresh None\n"))
        self.assertIn("TIKTOK_ACCESS_TOKEN is not set", result.stderr)
        self.assertNotIn("ya29.fresh", result.stderr)

    def test_ledger_writes_one_file_per_post_inside_the_folder(self):
        folder = Path(tempfile.mkdtemp()) / "evidence"
        result = self.tool("--ledger", str(folder))
        self.assertEqual(result.returncode, 0)
        self.assertEqual([p.name for p in folder.iterdir()], ["afg-abc1.json"])
        document = json.loads((folder / "afg-abc1.json").read_text())
        self.assertEqual(document["platforms"]["youtube"]["video"]["sha256"], "a" * 64)

    def test_a_plain_http_address_that_is_not_local_is_refused(self):
        result = self.tool("YOUTUBE_ACCESS_TOKEN", url="http://gateway.example")
        self.assertEqual(result.returncode, 2)
        self.assertIn("https://", result.stderr)

    def test_a_redirect_is_not_followed_with_the_key(self):
        Elsewhere.target = self.url
        moved = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
        threading.Thread(target=moved.serve_forever, daemon=True).start()
        self.addCleanup(moved.server_close)
        self.addCleanup(moved.shutdown)
        result = self.tool("YOUTUBE_ACCESS_TOKEN", url=f"http://127.0.0.1:{moved.server_address[1]}")
        self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_a_config_file_that_others_can_read_is_refused(self):
        config = tempfile.mkdtemp()
        path = Path(config) / "afg" / "config.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"url": self.url, "key": KEY}))
        path.chmod(0o644)
        self.assertEqual(self.tool("YOUTUBE_ACCESS_TOKEN", key=None, config=config).returncode, 3)
        path.chmod(0o600)
        self.assertEqual(self.tool("YOUTUBE_ACCESS_TOKEN", key=None, config=config).stdout, "ya29.fresh\n")

    def test_wrong_usage_exits_2(self):
        self.assertEqual(self.tool().returncode, 2)
        self.assertEqual(self.tool("--run").returncode, 2)
        self.assertEqual(self.tool("lowercase").returncode, 2)


if __name__ == "__main__":
    unittest.main()
