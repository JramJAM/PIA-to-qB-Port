"""Offline Windows regression tests. Run with python -B tests/test_launcher.py."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

SOURCE = Path(__file__).resolve().parents[1] / "src" / "PIA to qB Port.bat"
PIA = r"""
using System;
public class FakePIA {
    public static int Main(string[] args) {
        if (args.Length != 2 || args[0] != "get" || args[1] != "portforward") return 2;
        if (Environment.GetEnvironmentVariable("STALL") == "yes") System.Threading.Thread.Sleep(30000);
        Console.Write(Environment.GetEnvironmentVariable("OUTPUT"));
        return int.Parse(Environment.GetEnvironmentVariable("STATUS"));
    }
}
"""
GOOD = '{"listen_port":48123}'
OLD = '{"listen_port":12345}'
GET = "/api/v2/app/preferences"
SET = "/api/v2/app/setPreferences"
LOGIN = "/api/v2/auth/login"


class WebUI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.calls.append((self.command, self.path, parse_qs(body.decode()), self.headers))
        status, text = self.server.replies.pop(0) if self.server.replies else (500, "")
        if text == "stall":
            time.sleep(7)
            return
        self.send_response(status)
        if self.path == LOGIN and text in ("Ok.", ""):
            self.send_header("Set-Cookie", "QBT_SID_1=fixture; Path=/; HttpOnly")
        if status == 302:
            self.send_header("Location", "/unexpected")
        self.end_headers()
        self.wfile.write(text.encode())

    do_GET = do_POST = respond


@unittest.skipUnless(os.name == "nt", "Windows launcher")
class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="PIA \u00e9 & test! ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.script = cls.root / SOURCE.name
        shutil.copyfile(SOURCE, cls.script)
        cls.system = Path(os.environ["SystemRoot"])
        stub = cls.root / "Private Internet Access" / "piactl.exe"
        stub.parent.mkdir()
        source = cls.root / "fixture.cs"
        source.write_text(PIA, encoding="ascii")
        compiler = cls.system / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
        subprocess.run([compiler, "/nologo", "/out:" + str(stub), source], check=True, cwd=cls.root)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), WebUI)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)

    def launch(self, replies=(), output="48123\r\n", success=False, login=False, **extra):
        self.server.calls = []
        self.server.replies = list(replies)
        env = dict(SystemRoot=str(self.system), WINDIR=str(self.system),
                   COMSPEC=str(self.system / "System32/cmd.exe"),
                   PATH=str(self.system / "System32"), ProgramFiles=str(self.root),
                   TEMP=str(self.root), TMP=str(self.root), USERPROFILE=str(self.root),
                   PIA_QB_WEB_PORT=str(self.server.server_port), PIA_QB_LOGIN="0",
                   OUTPUT=output, STATUS="0", PORT="9999")
        env.update(extra)
        launcher = self.script
        if login:
            # Only replace interactive input. Exercise the real login and cookie handling.
            env["PIA_QB_LOGIN"] = "1"
            launcher = self.root / "prompt fixture.bat"
            prompt = """
function Read-Host($prompt, [switch]$AsSecureString) {
    if ($AsSecureString) { return ConvertTo-SecureString 'fixture&=+' -AsPlainText -Force }
    return 'sample user'
}
"""
            launcher.write_text(self.script.read_text().replace(
                "\n# PowerShell entry\n", "\n# PowerShell entry\n" + prompt), encoding="ascii")
        proc = subprocess.run([env["COMSPEC"], "/d", "/c", launcher.name], cwd=self.root,
                              env=env, input=b"\r\n", capture_output=True, timeout=22)
        result = (proc.stdout + proc.stderr).decode("ascii", errors="replace")
        self.assertEqual(proc.returncode, 0 if success else 1, result)
        self.assertEqual("Verified qBittorrent listening port:" in result, success, result)
        self.assertNotIn("fixture&=+", result)
        self.assertNotIn("QBT_SID", result)
        self.assertFalse((self.root / "unexpected.txt").exists())
        return result

    def test_update_and_repeat(self):
        replies = [(200, OLD), (200, ""), (200, GOOD)]
        self.assertIn("48123", self.launch(replies, success=True))
        calls = self.server.calls
        self.assertEqual([(m, p) for m, p, _, _ in calls],
                         [("GET", GET), ("POST", SET), ("GET", GET)])
        self.assertEqual(json.loads(calls[1][2]["json"][0]), {"listen_port": 48123})
        for _, _, _, headers in calls:
            self.assertEqual(headers["Referer"], f"http://127.0.0.1:{self.server.server_port}/")
            self.assertNotIn("Cookie", headers)
        self.launch([(200, GOOD)], success=True)
        self.assertEqual(len(self.server.calls), 1)

    def test_boundaries(self):
        for port in [1, 65535]:
            with self.subTest(port=port):
                self.launch([(200, json.dumps({"listen_port": port}))], str(port), success=True)

    def test_no_request_on_invalid_input(self):
        for value in ["", "\r\n", "Inactive", "0", "65536", "99999999999999", "-1", "1.0",
                      " 12", "12 13", "12\n13\n", "12\r\n\r\n", "12 & echo bad>unexpected.txt",
                      "1; Set-Content unexpected.txt bad", "1$(exit 0)", "%PORT%", "123|more"]:
            with self.subTest(value=value):
                self.assertIn("PIA", self.launch(output=value))
                self.assertFalse(self.server.calls)
        for options, msg in [({"STATUS": "3"}, "could not return"),
                             ({"ProgramFiles": str(self.root / "absent")}, "not found"),
                             ({"PIA_QB_WEB_PORT": "8080/other"}, "PIA_QB_WEB_PORT"),
                             ({"PIA_QB_LOGIN": "yes"}, "PIA_QB_LOGIN")]:
            with self.subTest(msg=msg):
                self.assertIn(msg, self.launch(**options))
                self.assertFalse(self.server.calls)

    def test_web_failures(self):
        with socket.socket() as unavailable:
            unavailable.bind(("127.0.0.1", 0))
            result = self.launch(PIA_QB_WEB_PORT=str(unavailable.getsockname()[1]))
            self.assertIn("Cannot reach", result)
            self.assertFalse(self.server.calls)
        for status in (401, 403, 302, 500):
            with self.subTest(status=status):
                self.assertIn(str(status), self.launch([(status, "")]))
                self.assertEqual(len(self.server.calls), 1)
        for response in [(403, ""), (500, ""), (200, "Fails.")]:
            with self.subTest(update=response):
                self.launch([(200, OLD), response])
                self.assertEqual(len(self.server.calls), 2)
        for status in (403, 500):
            with self.subTest(readback_status=status):
                result = self.launch([(200, OLD), (200, ""), (status, "")])
                self.assertIn(str(status), result)
                self.assertEqual(len(self.server.calls), 3)
        for body in ["", "{}", "<html>", "{bad", "null", "[" + GOOD + "]",
                     '{"listen_port":null}', '{"listen_port":"48123"}',
                     '{"listen_port":true}', '{"listen_port":65536}', OLD]:
            with self.subTest(readback=body):
                result = self.launch([(200, OLD), (200, ""), (200, body)])
                self.assertIn("instead of" if body == OLD else "Cannot verify", result)
                self.assertEqual(len(self.server.calls), 3)

    def test_login(self):
        for status, reply in [(200, "Ok."), (204, "")]:
            self.launch([(status, reply), (200, OLD), (200, ""), (200, GOOD)],
                        success=True, login=True)
            first, *rest = self.server.calls
            self.assertEqual(first[:3], ("POST", LOGIN, {"username": ["sample user"],
                                                        "password": ["fixture&=+"]}))
            self.assertTrue(all(h["Cookie"] == "QBT_SID_1=fixture" for _, _, _, h in rest))
        self.assertIn("login failed", self.launch([(200, "Fails.")], login=True))
        self.assertEqual(len(self.server.calls), 1)

    def test_timeouts(self):
        self.assertIn("timed out", self.launch(STALL="yes"))
        self.assertFalse(self.server.calls)
        self.assertIn("timed out", self.launch([(200, "stall")]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
