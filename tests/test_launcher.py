"""Offline Windows and Linux regression tests. Run with python -B tests/test_launcher.py."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

WINDOWS = os.name == "nt"
SOURCE = Path(__file__).resolve().parents[1] / "src" / ("PIA to qB Port.bat" if WINDOWS else "PIA to qB Port")
SUPPORT = SOURCE.parent / "app"
PLATFORM = "windows.ps1" if WINDOWS else "linux.ps1"
THEME_FILES = ("Palettes.cs", "Picker.cs", "Picker.xaml", "Manager.xaml") if WINDOWS else ("palettes.py", "picker.py")
# Allow cold PowerShell, WPF and compiler startup on busy build machines.
# The application's PIA and Web UI deadlines remain part of the tests.
PROCESS_TIMEOUT = 60
PIA = r"""
using System;
using System.IO;
public class FakePIA {
    public static int Main(string[] args) {
        if (args.Length != 2 || args[0] != "get" || args[1] != "portforward") return 2;
        if (File.Exists("ports.txt")) {
            string[] ports = File.ReadAllLines("ports.txt");
            int index = File.Exists("queries.txt") ? File.ReadAllLines("queries.txt").Length : 0;
            File.AppendAllText("queries.txt", System.Diagnostics.Process.GetCurrentProcess().Id + "\n");
            if (ports[0] == "stall") System.Threading.Thread.Sleep(30000);
            Console.WriteLine(ports[Math.Min(index, ports.Length - 1)]);
            return 0;
        }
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
        if self.path.endswith(LOGIN) and text in ("Ok.", ""):
            self.send_header("Set-Cookie", "QBT_SID_1=fixture; Path=/; HttpOnly")
        if status == 302:
            self.send_header("Location", "/unexpected")
        self.end_headers()
        self.wfile.write(text.encode())

    do_GET = do_POST = respond


class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="PIA \u00e9 & test! ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.script = cls.root / SOURCE.name
        shutil.copyfile(SOURCE, cls.script)
        cls.support = cls.root / "app"
        cls.support.mkdir()
        shutil.copytree(SUPPORT / "assets", cls.support / "assets")
        for name in THEME_FILES:
            shutil.copyfile(SUPPORT / name, cls.support / name)
        cls.core = cls.support / "monitor.ps1"
        cls.platform = cls.support / PLATFORM
        if WINDOWS:
            cls.system = Path(os.environ["SystemRoot"])
            stub = cls.root / "Private Internet Access" / "piactl.exe"
            stub.parent.mkdir()
            source = cls.root / "fixture.cs"
            source.write_text(PIA, encoding="ascii")
            compiler = cls.system / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
            subprocess.run([compiler, "/nologo", "/out:" + str(stub), source], check=True, cwd=cls.root)
        else:
            # No real piactl or secret-tool can be resolved from this private PATH.
            cls.script.chmod(0o700)
            cls.bin = cls.root / "bin"
            cls.bin.mkdir()
            for command in ("pwsh", "readlink", "dirname"):
                path = shutil.which(command)
                if not path:
                    raise RuntimeError(f"Missing {command} on PATH")
                (cls.bin / command).symlink_to(path)
            for command in ("piactl", "secret-tool"):
                target = cls.root / command
                shutil.copyfile(Path(__file__).parent / "fixtures" / command, target)
                target.chmod(0o700)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), WebUI)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        for script in (self.platform, self.core):
            shutil.copyfile(SUPPORT / script.name, script)

    def command(self, env, launcher):
        return [env["COMSPEC"], "/d", "/c", launcher.name] if WINDOWS else [launcher]

    def prepare(self, replies, output, login, **extra):
        self.server.calls = []
        self.server.replies = list(replies)
        env = dict(PIA_QB_WEB_PORT=str(self.server.server_port), PIA_QB_LOGIN="0",
                   OUTPUT=output, STATUS="0", PORT="9999", TEMP=str(self.root), TMP=str(self.root))
        profile = str(self.root / "profile")
        if WINDOWS:
            env.update(SystemRoot=str(self.system), WINDIR=str(self.system),
                       COMSPEC=str(self.system / "System32/cmd.exe"), LOCALAPPDATA=profile,
                       PATH=str(self.system / "System32"), ProgramFiles=str(self.root), USERPROFILE=str(self.root))
        else:
            search = str(self.bin) if "ProgramFiles" in extra else os.pathsep.join(map(str, (self.bin, self.root)))
            env.update(HOME=str(self.root), XDG_CONFIG_HOME=profile, PATH=search, LANG="C.UTF-8",
                       POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off", TERM="dumb")
        env.update(extra)
        env = {k: v for k, v in env.items() if v is not None}
        launcher = self.script
        if login:
            # Only replace interactive input. Exercise the real login and cookie handling.
            env["PIA_QB_LOGIN"] = "1"
            prompt = """
function Read-Host($prompt, [switch]$AsSecureString) {
    Write-Host 'Prompt requested'
    if ($AsSecureString) { return ConvertTo-SecureString 'fixture&=+' -AsPlainText -Force }
    return 'sample user'
}
"""
            self.core.write_text(prompt + (SUPPORT / self.core.name).read_text(), encoding="ascii")
        return env, launcher

    def launch(self, replies=(), output="48123\r\n", success=False, login=False, **extra):
        env, launcher = self.prepare(replies, output, login, PIA_QB_ONCE="1", **extra)
        proc = subprocess.run(self.command(env, launcher), cwd=self.root,
                              env=env, input=b"\r\n", capture_output=True, timeout=PROCESS_TIMEOUT)
        result = (proc.stdout + proc.stderr).decode("ascii", errors="replace")
        self.assertEqual(proc.returncode, 0 if success else 1, result)
        self.assertEqual("Verified qBittorrent listening port:" in result, success, result)
        self.assertNotIn("fixture&=+", result)
        self.assertNotIn("QBT_SID", result)
        self.assertFalse((self.root / "unexpected.txt").exists())
        return result

    def monitor(self, ports, replies, ready, key=b"c", login=False, shorten=True, **extra):
        env, launcher = self.prepare(replies, "", login, **extra)
        inputs = self.root / "ports.txt"
        queries = self.root / "queries.txt"
        inputs.write_text("\n".join(ports), encoding="ascii")
        self.addCleanup(inputs.unlink, missing_ok=True)
        self.addCleanup(queries.unlink, missing_ok=True)
        if shorten:
            source = self.core.read_text()
            self.assertEqual(source.count("[TimeSpan]::FromMinutes(10)"), 1)
            self.core.write_text(source.replace("[TimeSpan]::FromMinutes(10)",
                                                "[TimeSpan]::FromSeconds(2)"), encoding="ascii")
        if WINDOWS:
            caller = self.root / "caller.bat"
            caller.write_text(f'@echo off\ncall "{launcher.name}"\n'
                              'echo Caller resumed %errorlevel%\n', encoding="ascii")
            cmd = self.command(env, caller)
        else:
            cmd = ["/bin/sh", "-c", '"$0"; echo "Caller resumed $?"', launcher]
        with subprocess.Popen(cmd, cwd=self.root,
                              env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as proc:
            deadline = time.monotonic() + PROCESS_TIMEOUT
            try:
                while proc.poll() is None and not ready(queries) and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(ready(queries), self.server.calls)
                time.sleep(.3)
                proc.stdin.write(key)
                proc.stdin.flush()
                proc.wait(timeout=3)  # No newline or EOF to unblock a line reader.
            finally:
                if proc.poll() is None:
                    proc.stdin.close()
                    proc.wait(timeout=12)
            text = proc.stdout.read().decode("ascii", errors="replace")
        self.assertIn("Press C to stop and close", text)
        self.assertIn("Monitoring stopped.", text)
        self.assertIn("Caller resumed 0", text)
        self.assertNotIn("fixture&=+", text)
        pids = queries.read_text().splitlines()
        if not WINDOWS:
            for pid in pids:
                self.assertFalse(Path("/proc", pid).exists(), pid)
            return text
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        for pid in pids:
            handle = kernel.OpenProcess(0x100000, False, int(pid))
            if handle:
                try:
                    self.assertEqual(kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0), 0)
                finally:
                    kernel.CloseHandle(ctypes.c_void_p(handle))
        return text

    saved_env = dict(PIA_QB_WEB_PORT=None, PIA_QB_LOGIN=None)

    def settings_fixture(self, checks, dialog=None, replacements=()):
        # Run the launcher's definitions only. Pipe the fixture through stdin so
        # neither credentials nor script contents appear in process arguments.
        platform = self.platform.read_text().partition("\n# Run launcher\n")[0]
        definitions, end, _ = self.core.read_text().partition("\n# Run launcher\n")
        self.assertTrue(end, "Missing launcher section marker")
        definitions = platform + "\n" + definitions
        if dialog:
            self.assertEqual(definitions.count("[void]$window.ShowDialog()"), 1)
            definitions = definitions.replace("[void]$window.ShowDialog()", dialog)
        for original, replacement in replacements:
            self.assertTrue(original in definitions, original)
            definitions = definitions.replace(original, replacement)
        env, _ = self.prepare([], "", False, FIXTURE_PORT=str(self.server.server_port),
                              PIA_QB_SELF=str(self.script), **self.saved_env)
        profile = self.root / "profile"
        self.assertEqual(Path(env["LOCALAPPDATA" if WINDOWS else "XDG_CONFIG_HOME"]), profile)
        profile.mkdir(exist_ok=True)
        path = profile / "PIA to qB Port" / ("settings.dat" if WINDOWS else "settings.id")
        self.addCleanup(path.unlink, missing_ok=True)
        fixture = """
$url = 'http://127.0.0.1/qb'
$port = $env:FIXTURE_PORT
$user = 'fixture-user&\u00e9'
$secret = ConvertTo-SecureString 'fixture&=+\u2603' -AsPlainText -Force
function Save-FixtureLogin {
    Save-WebUISettings (New-WebUISettings $url $port $user $secret)
    $saved = Get-WebUISettings
    if ($saved.Base.AbsoluteUri -ne "http://127.0.0.1:$port/qb/" -or !$saved.Credential) {
        throw 'Saved connection did not round-trip'
    }
}
"""
        command = """$ErrorActionPreference = 'Stop'
$reader = [IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
& ([scriptblock]::Create($reader.ReadToEnd()))"""
        shell = self.system / "System32/WindowsPowerShell/v1.0/powershell.exe" if WINDOWS else "pwsh"
        proc = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", command],
                              cwd=self.root, env=env, capture_output=True, timeout=PROCESS_TIMEOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
                              input=(definitions + fixture + checks).encode("utf-8"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return path

    def test_settings_defaults_and_validation(self):
        self.settings_fixture("""
$defaults = Get-WebUISettings
if ($defaults.Base.AbsoluteUri -ne 'http://127.0.0.1:8080/' -or $defaults.Credential) {
    throw 'Unexpected default connection'
}
$remote = New-WebUISettings 'https://example.invalid/my/qb/' '65535' '' $null
if ($remote.Base.AbsoluteUri -ne 'https://example.invalid:65535/my/qb/') { throw 'Wrong base' }
$null = New-WebUISettings 'http://localhost' '1' '' $null
function Assert-InvalidSettings($address, $number, $name, $password) {
    try { $null = New-WebUISettings $address $number $name $password } catch { return }
    throw "Accepted invalid connection for $address on port $number"
}
foreach ($address in 'localhost', 'ftp://localhost', 'http://user@localhost',
                     'http://localhost/?query', 'http://localhost/#fragment',
                     'http://example.invalid', 'http://localhost:0', 'http://localhost:99999') {
    Assert-InvalidSettings $address $port '' $null
}
foreach ($number in '0', '65536', '-1', '12.3', '80/path') {
    Assert-InvalidSettings $url $number '' $null
}
Assert-InvalidSettings $url $port $user $null
Assert-InvalidSettings $url $port '' $secret
Assert-InvalidSettings 'http://localhost:80' '8080' '' $null
""")

    def test_saved_login_and_clear(self):
        path = self.settings_fixture("Save-FixtureLogin")
        blob = path.read_bytes()
        if not WINDOWS:
            self.assertRegex(blob, b"^[a-f0-9]{32}$")
        for token in ("fixture-user", "fixture&=+"):
            for encoding in ("utf-8", "utf-16le"):
                self.assertNotIn(token.encode(encoding), blob)
        replies = [(200, "Ok."), (200, OLD), (200, ""), (200, GOOD)]
        result = self.launch(replies, success=True, **self.saved_env)
        self.assertNotIn("fixture", result)
        first, *rest = self.server.calls
        self.assertEqual(first[:3], ("POST", "/qb" + LOGIN, {
            "username": ["fixture-user&\u00e9"], "password": ["fixture&=+\u2603"]}))
        self.assertEqual([c[1] for c in rest], ["/qb" + p for p in (GET, SET, GET)])
        for _, _, _, headers in self.server.calls:
            self.assertEqual(headers["Referer"], f"http://127.0.0.1:{self.server.server_port}/qb/")
        self.assertTrue(all(h["Cookie"] == "QBT_SID_1=fixture" for _, _, _, h in rest))
        result = self.launch([(200, "Fails.")], **self.saved_env)
        self.assertNotIn("fixture", result)
        self.assertEqual([c[1] for c in self.server.calls], ["/qb" + LOGIN])

        self.settings_fixture("Save-WebUISettings (New-WebUISettings $url $port '' $null)")
        if not WINDOWS:
            self.assertFalse((self.root / ("fake-keyring-" + blob.decode())).exists())
        self.launch([(200, GOOD)], success=True, **self.saved_env)
        self.assertEqual([c[1] for c in self.server.calls], ["/qb" + GET])
        self.assertNotIn("Cookie", self.server.calls[0][3])

    def test_settings_overrides_and_corruption(self):
        path = self.settings_fixture("Save-FixtureLogin")
        original = path.read_bytes()
        self.launch([(200, GOOD)], success=True, PIA_QB_LOGIN=None)
        self.assertEqual([c[1] for c in self.server.calls], [GET])
        self.assertNotIn("Cookie", self.server.calls[0][3])
        self.assertEqual(path.read_bytes(), original)

        path.write_bytes(b"broken settings")
        # Invalid PIA output also prevents a real request if defaults are used by mistake.
        result = self.launch(output="Inactive", **self.saved_env)
        self.assertNotIn("Getting forwarded port", result)
        self.assertFalse(self.server.calls)
        result = self.launch(output="Inactive", PIA_QB_WEB_PORT=None, PIA_QB_LOGIN="0")
        self.assertIn("PIA must return", result)
        self.assertEqual(path.read_bytes(), b"broken settings")

    @unittest.skipIf(WINDOWS, "Linux Secret Service")
    def test_keyring_unavailable(self):
        path = self.settings_fixture("Save-FixtureLogin")
        original = path.read_bytes()
        result = self.launch(output="Inactive", LOCKED="yes", **self.saved_env)
        self.assertIn("Could not read saved settings", result)
        self.assertNotIn("private keyring error", result)
        self.assertNotIn("Getting forwarded port", result)
        self.settings_fixture("""
$env:LOCKED = 'yes'
try { Save-WebUISettings (Get-DefaultSettings) } catch { $failed = $true }
if (!$failed) { throw 'Save should fail without the desktop keyring' }
""")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertFalse(self.server.calls)

    @unittest.skipIf(WINDOWS, "Linux settings shortcut")
    def test_linux_settings_shortcut(self):
        shortcut = self.support / "Settings"
        shutil.copyfile(SUPPORT / "Settings", shortcut)
        shortcut.chmod(0o700)
        (self.support / "settings.py").write_text("""
import json
import os
record = json.loads(input())
assert record['Port'] == 8080 and not record['Password']
record.update(Port='0')
print(json.dumps(record), flush=True)
response = json.loads(input())
assert not response['Saved'] and '65535' in response['Notice']
record.update(Port=os.environ['FIXTURE_PORT'], Username='sample', Password='2020-12-31T14:21:33Z')
print(json.dumps(record), flush=True)
assert json.loads(input())['Saved']
""")
        env, _ = self.prepare([], "Inactive", False, PIA_QB_ONCE="1",
                              FIXTURE_PORT=str(self.server.server_port), **self.saved_env)
        path = self.root / "profile/PIA to qB Port/settings.id"
        self.addCleanup(path.unlink, missing_ok=True)
        proc = subprocess.run([shortcut], cwd=self.root, env=env, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn(b"Getting forwarded port", proc.stdout)
        self.assertFalse(self.server.calls)
        self.assertTrue(path.exists())
        self.launch([(200, "Ok."), (200, GOOD)], success=True, **self.saved_env)
        self.assertEqual(self.server.calls[0][2]["password"], ["2020-12-31T14:21:33Z"])

    def test_check_report(self):
        self.settings_fixture(r"""
function Clear-Report { $lines.Clear() }
function Write-Host($text, [switch]$NoNewline, $ForegroundColor) {
    [void]$lines.Append($text)
    if (!$NoNewline) { [void]$lines.AppendLine() }
}
$lines = [Text.StringBuilder]::new()
$start = [datetime]'2026-01-01 23:55:06'
$times = @{Started=$start; Next=$start.AddMinutes(10)}
$columns = 60
Show-CheckReport @times -Forwarded 49327 -Listening 49327
$text = $lines.ToString()
foreach ($part in 'Listening port verified','PIA forwarded port +49327',
         'qBittorrent listening port +49327','Last check +23:55:06 +Next check +00:05:06',
         '\[S\] Settings +\[C\] Stop and close') {
    if ($text -notmatch $part) { throw "Missing $part in $text" }
}
$columns = 30
$override = $true
try { throw 'Fixture failure' } catch { Show-CheckReport @times -Forwarded 41111 -Failure $_ }
$text = $lines.ToString()
if ($text -match '49327|Listening port verified|\[S\]' -or
    $text -notmatch 'ERROR: Fixture failure' -or $text -notmatch 'Will retry' -or
    $text -notmatch '41111' -or $text -notmatch '\[C\] Stop and close') { throw $text }
foreach ($line in $text.Split([Environment]::NewLine.ToCharArray())) {
    if ($line.Length -gt $columns) { throw "Wide line: $line" }
}
""", replacements=[("[Console]::WindowWidth - 1", "$columns")])

    def test_report_appearance(self):
        self.settings_fixture(r"""
$folder = Join-Path $env:TEMP 'report'
[void][IO.Directory]::CreateDirectory($folder)
$pref = Join-Path $folder 'appearance.dat'
$appearanceFolder = $folder
$file = Join-Path $folder 'User Themes.json'
$reportCatalog = Join-Path $env:TEMP 'JAM Themes.json'
[IO.File]::WriteAllText($pref, 'System')
if (Get-ReportStyle $folder) { throw 'System should keep the terminal palette' }
[IO.File]::WriteAllText($pref, 'Dark')
$style = Get-ReportStyle $folder
if (!$style.Text.Contains('48;2;32;32;32;38;2;255;255;255m')) { throw 'Dark report' }
[IO.File]::WriteAllText($pref, 'theme:test')
$json = '{"themes":[{"id":"test","roles":{"appBackground":"s2","primaryText":"s1","graphicAccent":"s3"},"swatches":{"s1":"#111111","s2":"#111111","s3":"#77EEFF"}}]}'
[IO.File]::WriteAllText((Join-Path $folder 'color-themes.json'), $json)
if (Get-ReportStyle $folder) { throw 'Obsolete combined library was read' }
$stamp = Get-ReportStamp
[IO.File]::WriteAllText($reportCatalog, $json)
if (!$stamp -or (Get-ReportStamp) -eq $stamp) { throw 'Catalog change missed' }
$style = Get-ReportStyle $folder
if (!$style.Text.Contains('17;17;17;38;2;255;255;255m') -or !$style.Accent.Contains('119;238;255m') -or
    $style.End -ne "$([char]27)[0m") { throw 'Role lookup, contrast or reset' }
$stamp = Get-ReportStamp
$personal = $json.Replace('"test"', '"TEST"').Replace('#77EEFF', '#EEEE77')
[IO.File]::WriteAllText($file, $personal)
if ((Get-ReportStamp) -eq $stamp) { throw 'Personal change missed' }
if (!(Get-ReportStyle $folder).Accent.Contains('238;238;119m')) { throw 'Personal override' }
[IO.File]::WriteAllText($reportCatalog, 'broken')
if (!(Get-ReportStyle $folder).Accent.Contains('238;238;119m')) { throw 'Broken default blocked personal' }
[IO.File]::Delete($reportCatalog)
if (!(Get-ReportStyle $folder).Accent.Contains('238;238;119m')) { throw 'Missing default blocked personal' }
[IO.File]::WriteAllText($file, $json.Replace('#77EEFF', 'invalid'))
if (Get-ReportStyle $folder) { throw 'Unsafe color' }
[IO.File]::WriteAllText($reportCatalog, $json)
if (!(Get-ReportStyle $folder).Accent.Contains('119;238;255m')) { throw 'Invalid override hid default' }
[IO.File]::WriteAllText($file, 'broken')
if (!(Get-ReportStyle $folder).Accent.Contains('119;238;255m')) { throw 'Broken personal blocked default' }
[IO.File]::WriteAllText($reportCatalog, '{"themes":[]}')
if (Get-ReportStyle $folder) { throw 'Missing selection should keep the terminal palette' }
""", replacements=[("[Windows.SystemParameters]::HighContrast", "$false")])

    @unittest.skipUnless(WINDOWS, "Windows WPF")
    def test_settings_reflow(self):
        self.settings_fixture(r"""
function Inspect-Layout {
    $body = $window.Content
    $passwordBox.Password = 'sample'
    foreach ($sample in @(@(768,14,0), @(368,14,2), @(768,24,2), @(768,14,0))) {
        $width,$size,$row = $sample
        $window.FontSize = $size
        Update-SettingsLayout
        $body.Measure([Windows.Size]::new($width,1500))
        $body.Arrange([Windows.Rect]::new(0,0,$width,1500))
        $body.UpdateLayout()
        if ([Windows.Controls.Grid]::GetRow($signIn) -ne $row -or
            $passwordBox.Password -ne 'sample' -or $portBox.ActualWidth -lt 70) {
            throw "Incorrect layout or lost input at width $width and text size $size"
        }
    }
    $window.Close()
}
Show-WebUISettings
""", dialog="Inspect-Layout")

    @unittest.skipUnless(WINDOWS, "Windows WPF")
    def test_settings_window(self):
        # Instantiate the real WPF controls and click handlers without opening a desktop window.
        self.settings_fixture("""
function Click-Button($name) {
    $window.FindName($name).RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
}
function Exercise-Dialog {
    if (!$window.FindName('Cancel').IsCancel -or !$window.FindName('Save').IsDefault) {
        throw 'Missing keyboard shortcuts'
    }
    if ($case -eq 'first') {
        if ($urlBox.Text -ne 'http://127.0.0.1' -or $portBox.Text -ne '8080' -or
            $userBox.Text -or $passwordBox.Password) { throw 'Unexpected defaults in window' }
        $portBox.Text = '0'
        Click-Button Save
        if (!$notice.Text -or (Test-Path -LiteralPath (Get-SettingsPath))) { throw 'Invalid port saved' }
        $urlBox.Text = $url
        $portBox.Text = $port
        $userBox.Text = $user
        $passwordBox.Password = 'sample password'
        Click-Button Save
    } else {
        if ($userBox.Text -ne $user -or $passwordBox.Password -ne 'sample password') {
            throw 'Missing saved sign-in'
        }
        if ($case -eq 'reset') {
            Click-Button Reset
            Click-Button Save
        } else {
            if ($case -eq 'Url') { $passwordBox.Password += 'x' }
            $window.FindName($case).Text = 'changed'
            if ($passwordBox.Password) { throw 'Password retained for changed connection' }
            $window.Close()
        }
    }
}
$case = 'first'
if (!(Show-WebUISettings)) { throw 'Save failed' }
foreach ($case in 'Port', 'Url', 'Username') {
    if (Show-WebUISettings) { throw 'Close saved changes' }
}
$case = 'reset'
if (!(Show-WebUISettings)) { throw 'Reset failed' }
$restored = Get-WebUISettings
if ($restored.Credential -or $restored.Base.AbsoluteUri -ne 'http://127.0.0.1:8080/') {
    throw 'Restore defaults failed'
}
""", dialog="Exercise-Dialog")

    @unittest.skipUnless(WINDOWS, "Windows WPF")
    def test_settings_pointer(self):
        # Raise routed events on the real WPF window. Substitute only physical input,
        # capture and the nested modal call so the fixture never takes desktop focus.
        self.settings_fixture(r"""
$sample = @{ Modifiers = 'Shift'; Captured = $false; Opens = 0; X = 4; Y = 4 }
function Send-Pointer($kind, $button = 'Left') {
    $device = [Windows.Input.Mouse]::PrimaryDevice
    $argsForMouse = if ($kind -eq 'PreviewMouseMoveEvent') {
        [Windows.Input.MouseEventArgs]::new($device, 1)
    } else {
        [Windows.Input.MouseButtonEventArgs]::new($device, 1, $button)
    }
    $argsForMouse.RoutedEvent = [Windows.UIElement]::${kind}
    $window.RaiseEvent($argsForMouse)
    return $argsForMouse.Handled
}
function Exercise-Input {
    $handle = [Windows.Interop.WindowInteropHelper]::new($window).EnsureHandle()
    foreach ($modifier in 'None','Control','Shift, Control','Shift, Alt','Shift, Windows') {
        $sample.Modifiers = $modifier
        if (Send-Pointer PreviewMouseDownEvent) { throw 'Unexpected modifier accepted' }
    }
    $sample.Modifiers = 'Shift'
    foreach ($button in 'Right','Middle','XButton1','XButton2') {
        if (Send-Pointer PreviewMouseDownEvent $button) { throw 'Wrong button captured' }
    }
    foreach ($point in @(@(-0.01,4),@(8,4),@(4,-0.01),@(4,8))) {
        $sample.X, $sample.Y = $point
        if (Send-Pointer PreviewMouseDownEvent) { throw 'Outside press captured' }
    }
    foreach ($case in 'leave','drag','modifier','keyDown','keyUp','capture','focus','outside','other') {
        $sample.X = 0
        $sample.Y = 0
        if (!(Send-Pointer PreviewMouseDownEvent)) { throw "Missing press: $case" }
        switch ($case) {
            leave { $sample.X = -1; [void](Send-Pointer PreviewMouseMoveEvent); $sample.X = 0 }
            drag { $sample.X = 7; [void](Send-Pointer PreviewMouseMoveEvent); $sample.X = 0 }
            modifier { $sample.Modifiers = 'None' }
            { $_ -in 'keyDown','keyUp' } {
                $key = [Windows.Input.KeyEventArgs]::new([Windows.Input.Keyboard]::PrimaryDevice,
                    [Windows.Interop.HwndSource]::FromHwnd($handle), 1, 'LeftCtrl')
                $key.RoutedEvent = if ($case -eq 'keyDown') { [Windows.UIElement]::PreviewKeyDownEvent }
                                   else { [Windows.UIElement]::PreviewKeyUpEvent }
                $window.RaiseEvent($key)
            }
            capture {
                $sample.Captured = $false
                $lost = [Windows.Input.MouseEventArgs]::new([Windows.Input.Mouse]::PrimaryDevice, 1)
                $lost.RoutedEvent = [Windows.UIElement]::LostMouseCaptureEvent
                $window.RaiseEvent($lost)
                if ($state.Press) { throw 'Capture loss did not clear the pending press' }
            }
            focus {
                $lost = [Windows.Input.KeyboardFocusChangedEventArgs]::new(
                    [Windows.Input.Keyboard]::PrimaryDevice, 1, $urlBox, $null)
                $lost.RoutedEvent = [Windows.UIElement]::LostKeyboardFocusEvent
                $window.RaiseEvent($lost)
            }
            outside { $sample.Y = 8 }
            other { [void](Send-Pointer PreviewMouseDownEvent Right) }
        }
        if ((Send-Pointer PreviewMouseUpEvent) -or $sample.Opens -or $sample.Captured -or $state.Press) {
            throw "Click survived cancellation: $case"
        }
        $sample.Modifiers = 'Shift'
    }
    $sample.X = 4
    $sample.Y = 4
    if (!(Send-Pointer PreviewMouseDownEvent) -or !(Send-Pointer PreviewMouseUpEvent) -or
        (Send-Pointer PreviewMouseUpEvent) -or $sample.Opens -ne 1 -or $sample.Captured) {
        throw 'Expected a single activation'
    }
    $window.Close()
}
Show-WebUISettings
""", dialog="Exercise-Input", replacements=[
            ("[Windows.Input.Keyboard]::Modifiers", "[Enum]::Parse([Windows.Input.ModifierKeys],$sample.Modifiers)"),
            ("[Windows.Input.Mouse]::Captured", "$sample.Captured"),
            ("$window.CaptureMouse()", "($sample.Captured = $true)"),
            ("$window.IsMouseCaptured", "$sample.Captured"),
            ("$window.ReleaseMouseCapture()", "$sample.Captured = $false"),
            ("$e.GetPosition($window)", "[Windows.Point]::new($sample.X,$sample.Y)"),
            ("[Windows.SystemParameters]::MinimumHorizontalDragDistance", "4"),
            *[(f"$e.{button}", "'Released'") for button in ("RightButton", "MiddleButton", "XButton1", "XButton2")],
            ("Show-LicenseWindow $window", "$sample.Opens++"),
        ])

    @unittest.skipUnless(WINDOWS, "Windows WPF")
    def test_license_window(self):
        license_file = SOURCE.parents[1] / "LICENSE"
        for folder in ("src", "app"):
            (self.root / folder).mkdir(exist_ok=True)
        for target in (self.root / "LICENSE", self.root / "app/LICENSE"):
            shutil.copyfile(license_file, target)
            self.addCleanup(target.unlink, missing_ok=True)
        path = self.settings_fixture(r"""
function Inspect-License {
    Update-WindowTheme $dialog
    $expected = [IO.File]::ReadAllText((Join-Path $env:TEMP 'LICENSE'))
    if ($dialog.Owner -ne $window -or $state.License -ne $dialog -or
        $dialog.WindowStartupLocation -ne 'CenterOwner' -or $dialog.ResizeMode -ne 'CanResizeWithGrip' -or
        $dialog.Width -ne 646 -or $dialog.Height -ne 520 -or !$dialog.FindName('CloseButton').IsCancel) {
        throw 'Incorrect dialog ownership, sizing or dismissal'
    }
    $text = $dialog.FindName('LicenseText')
    if (!$text.IsReadOnly -or $text.TextWrapping -ne 'Wrap' -or $text.VerticalScrollBarVisibility -ne 'Auto' -or
        $text.VerticalOffset -ne 0 -or ![string]::Equals($expected, $text.Text, [StringComparison]::Ordinal)) {
        throw 'Incorrect license text or presentation'
    }
    $text.SelectAll()
    if (!$text.SelectedText) { throw 'Cannot select text' }
    $dialog.Close()
    $probe.Count++
}
function Exercise-License {
    [void][Windows.Interop.WindowInteropHelper]::new($window).EnsureHandle()
    $probe = @{ Count = 0 }
    $urlBox.Text = 'unsaved'
    $launcher = $env:PIA_QB_SELF
    $env:PIA_QB_SELF = Join-Path $env:TEMP 'src\PIA to qB Port.bat'
    Show-LicenseWindow $window
    $env:PIA_QB_SELF = $launcher
    Show-LicenseWindow $window
    if ($probe.Count -ne 2 -or $state.License -or $urlBox.Text -ne 'unsaved') { throw 'Settings changed' }
    $window.Close()
}
Show-WebUISettings
""", dialog="Exercise-License", replacements=[("[void]$dialog.ShowDialog()", "Inspect-License")])
        self.assertFalse(path.exists())
        self.assertFalse(self.server.calls)

    @unittest.skipUnless(WINDOWS, "Windows WPF")
    def test_settings_shortcut(self):
        env, _ = self.prepare([], "Inactive", False, PIA_QB_ONCE="1", **self.saved_env)
        shortcut = self.root / "Settings.bat"
        shutil.copyfile(SOURCE.with_name(shortcut.name), shortcut)
        # Stand in for the human closing the dialog and verify no PIA check follows.
        self.platform.write_bytes(self.platform.read_bytes().replace(b"[void]$window.ShowDialog()",
                                                 b"Write-Host 'Settings opened'; $window.Close()"))
        proc = subprocess.run([env["COMSPEC"], "/d", "/c", shortcut.name], cwd=self.root,
                              env=env, input=b"\r\n", capture_output=True, timeout=PROCESS_TIMEOUT)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(b"Settings opened", proc.stdout)
        self.assertNotIn(b"Getting forwarded port", proc.stdout)
        self.assertFalse(self.server.calls)

    def test_monitor_settings_change(self):
        self.settings_fixture("Save-FixtureLogin")
        # Queue the dialog during the first check. Save a different path without sign-in.
        self.core.write_text(self.core.read_text().replace("Settings = $false; Input", "Settings = $true; Input"))
        if WINDOWS:
            source = self.platform.read_text().replace("[void]$window.ShowDialog()", """
                $urlBox.Text = 'http://127.0.0.1/changed'
                $userBox.Clear()
                $window.FindName('Save').RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
            """)
            self.platform.write_text(source, encoding="ascii")
        else:
            (self.support / "settings.py").write_text("""
import json
record = json.loads(input())
assert record['Username'].startswith('fixture-user')
record.update(Url='http://127.0.0.1/changed', Username='', Password='')
print(json.dumps(record), flush=True)
assert json.loads(input())['Saved']
""")
        self.monitor(["48123"], [(200, "Ok."), (200, GOOD), (200, GOOD)],
                     lambda _: len(self.server.calls) >= 3, shorten=False, **self.saved_env)
        self.assertEqual([c[1] for c in self.server.calls], ["/qb" + LOGIN, "/qb" + GET, "/changed" + GET])
        self.assertNotIn("Cookie", self.server.calls[-1][3])

    def test_monitor_recovery(self):
        replies = [(200, GOOD), (503, ""), (200, GOOD), (200, ""), (200, OLD)]
        result = self.monitor(["48123", "Inactive", "12345", "12345"], replies,
                              lambda _: len(self.server.calls) >= 5)
        self.assertIn("PIA must return", result)
        self.assertIn("503", result)
        self.assertIn("Verified qBittorrent listening port: 12345", result)
        # Redirected output keeps the entire history without console refreshes.
        self.assertEqual(result.count("Monitoring every 10 minutes."), 1)
        self.assertEqual(result.count("Next check at"), 4)
        self.assertNotIn("\x1b", result)
        time.sleep(2.2)  # Wait past the next scheduled check after stopping.
        self.assertEqual(len((self.root / "queries.txt").read_text().splitlines()), 4)
        self.assertEqual([c[1] for c in self.server.calls], [GET, GET, GET, SET, GET])
        self.assertEqual(json.loads(self.server.calls[3][2]["json"][0]), {"listen_port": 12345})

    def test_monitor_login(self):
        replies = [(200, "Ok."), (200, GOOD), (403, ""), (200, "Ok."), (200, GOOD)]
        result = self.monitor(["48123"], replies, lambda _: len(self.server.calls) >= 5,
                              key=b"C", login=True)
        self.assertEqual(result.count("Prompt requested"), 2)
        self.assertEqual([c[1] for c in self.server.calls], [LOGIN, GET, GET, LOGIN, GET])

    def test_stop_during_pia(self):
        self.monitor(["stall"], [], lambda p: p.exists() and p.stat().st_size, shorten=False)
        self.assertFalse(self.server.calls)

    def test_stop_during_http(self):
        self.monitor(["48123"], [(200, "stall")], lambda _: self.server.calls, key=b"C",
                     shorten=False)
        self.assertEqual(len(self.server.calls), 1)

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

    def test_distribution(self):
        # Launch the intact build from a different working directory.
        external = os.environ.get("PIA_QB_TEST_DIST")
        if external:
            folder = Path(external).resolve()
        else:
            destination = self.root / "standalone"
            builder = SOURCE.parents[1] / "scripts/build.py"
            subprocess.run([sys.executable, "-B", builder, "--output", destination],
                           check=True, stdout=subprocess.PIPE, cwd=self.root)
            folder = destination / "PIA to qB Port"
        launcher = folder / SOURCE.name
        self.assertIn("app", os.listdir(folder))
        app = folder / "app"
        for name in ("README.md", "LICENSE", "monitor.ps1", PLATFORM):
            self.assertTrue((app / name).is_file(), name)
        for name in THEME_FILES:
            self.assertEqual((app / name).read_bytes(), (SUPPORT / name).read_bytes())
        catalog = app / "assets/JAM Themes.json"
        if not external:
            self.assertEqual(catalog.read_bytes(), (SUPPORT / "assets/JAM Themes.json").read_bytes())
        self.assertEqual(list((app / "assets").iterdir()), [catalog])
        excluded = {"user themes.json", "color-themes.json", "appearance.dat", "legacy-theme-ids.sha256"}
        for path in folder.rglob("*"):
            self.assertNotIn(path.name.casefold(), excluded)
            if path.name.casefold() == "jam themes.json":
                self.assertEqual(path, catalog)
        self.assertIsInstance(json.loads(catalog.read_text(encoding="utf-8-sig"))["themes"], list)
        for name in THEME_FILES:
            source = (app / name).read_bytes()
            self.assertNotIn(b'"swatches":', source)
            self.assertNotIn(b'"pairedThemeId":', source)
        for name in ("monitor.png", "settings.png", "linux-settings.png", "themes.png", "linux-themes.png",
                     "manage-themes.png"):
            relative = "docs/screenshots/" + name
            self.assertIn(f"]({relative})", (app / "README.md").read_text(encoding="utf-8"))
            self.assertEqual((app / relative).read_bytes(), (SOURCE.parents[1] / relative).read_bytes())
        self.assertEqual((app / "monitor.ps1").read_bytes(), (SUPPORT / "monitor.ps1").read_bytes())
        env, _ = self.prepare([(200, OLD), (200, ""), (200, GOOD)], "48123", False, PIA_QB_ONCE="1")
        if WINDOWS:
            self.assertIn(b"%~dp0..\\PIA to qB Port.bat", (app / "Settings.bat").read_bytes())
            caller = self.root / "standalone.bat"
            caller.write_text('@echo off\n"%TEST_LAUNCHER%"\n', encoding="ascii")
            env["TEST_LAUNCHER"] = str(launcher)
            command = self.command(env, caller)
        else:
            self.assertTrue(os.access(app / "Settings", os.X_OK))
            self.assertTrue((app / "settings.py").is_file())
            command = [launcher]
        proc = subprocess.run(command, cwd=self.root, env=env, input=b"\r\n", capture_output=True, timeout=45)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(b"Verified qBittorrent listening port: 48123", proc.stdout)
        self.assertEqual([call[1] for call in self.server.calls], [GET, SET, GET])

    def test_boundaries(self):
        for port in [1, 65535]:
            with self.subTest(port=port):
                self.launch([(200, json.dumps({"listen_port": port}))], str(port), success=True)

    def reject_ports(self, values):
        for value in values:
            with self.subTest(value=value):
                self.assertIn("PIA", self.launch(output=value))
                self.assertFalse(self.server.calls)

    def test_no_request_on_invalid_input(self):
        self.reject_ports(["", "\r\n", "Inactive", "0", "65536", "99999999999999", "-1"])

    def test_no_request_on_ambiguous_input(self):
        self.reject_ports(["1.0", " 12", "12 13", "12\n13\n", "12\r\n\r\n"])

    def test_no_request_on_shell_input(self):
        self.reject_ports(["12 & echo bad>unexpected.txt", "1; Set-Content unexpected.txt bad",
                           "1$(exit 0)", "%PORT%", "123|more"])

    def test_invalid_options(self):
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

    def test_web_update_failures(self):
        for response in [(403, ""), (500, ""), (200, "Fails.")]:
            with self.subTest(update=response):
                self.launch([(200, OLD), response])
                self.assertEqual(len(self.server.calls), 2)
        for status in (403, 500):
            with self.subTest(readback_status=status):
                result = self.launch([(200, OLD), (200, ""), (status, "")])
                self.assertIn(str(status), result)
                self.assertEqual(len(self.server.calls), 3)

    def test_web_malformed_readback(self):
        self.reject_readbacks(["", "{}", "<html>", "{bad", "null", "[" + GOOD + "]"])

    def test_web_wrong_readback(self):
        self.reject_readbacks(['{"listen_port":null}', '{"listen_port":"48123"}',
                               '{"listen_port":true}', '{"listen_port":65536}', OLD])

    def reject_readbacks(self, bodies):
        for body in bodies:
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


def worker_groups(suite):
    # Balance by cold process launches, not method count. Each group runs in a
    # different Python process with its own temp folder, fake PIA and Web UI.
    plans = {
        "input": [
            ["no_request_on_invalid_input"],
            ["no_request_on_ambiguous_input", "boundaries"],
            ["no_request_on_shell_input", "update_and_repeat"],
        ],
        "web": [
            ["web_failures", "timeouts"],
            ["web_update_failures", "monitor_login", "stop_during_http"],
            ["web_malformed_readback", "stop_during_pia"],
        ],
        "connection": [
            ["saved_login_and_clear", "monitor_settings_change"],
            ["settings_overrides_and_corruption", "login"],
            ["web_wrong_readback", "monitor_recovery"],
        ],
        "desktop": [
            # Let the runner finish cold PowerShell and WPF startup before the
            # separately timed launch of the untouched package.
            ["settings_window", "settings_reflow", "settings_shortcut", "distribution"],
            ["check_report", "license_window", "settings_pointer", "report_appearance"],
            ["invalid_options", "settings_defaults_and_validation"],
        ],
    }
    discovered = unittest.defaultTestLoader.getTestCaseNames(Launcher)
    assigned = ["test_" + name for groups in plans.values() for group in groups for name in group]
    if len(set(assigned)) != len(assigned) or set(assigned) - set(discovered):
        raise ValueError("Duplicate or unknown launcher test in worker plan")
    # New tests (and platform-specific skips) always run in the package job.
    plans["desktop"][-1].extend(name[5:] for name in discovered if name not in assigned)
    if suite:
        groups = plans[suite]
    else:
        groups = [[], [], []]
        for plan in plans.values():
            for i, group in enumerate(plan):
                groups[i].extend(group)
    return [["Launcher.test_" + name for name in group] for group in groups]


def run_parallel(suite):
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def run_group(group):
        return subprocess.run([sys.executable, "-B", __file__, "-v", *group],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    groups = worker_groups(suite)
    failed = False
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        tasks = [pool.submit(run_group, group) for group in groups]
        for task in as_completed(tasks):
            result = task.result()
            sys.stdout.buffer.write(result.stdout)
            sys.stdout.buffer.flush()
            failed |= result.returncode != 0
    return int(failed)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--parallel"]:
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--parallel", nargs="?", choices=["desktop", "input", "web", "connection"])
        sys.exit(run_parallel(parser.parse_args().parallel))
    unittest.main(verbosity=2)
