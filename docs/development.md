# Development launcher

The development copy is `src/PIA to qB Port.bat`. It runs directly on Windows with Windows PowerShell 5.1. No build or companion script is needed. The published manual describes the released copy.

## Monitoring

Double-click the batch file. Leave its console open to check immediately and every ten minutes. Each check reads PIA's forwarded port and compares it with the current qBittorrent listening port. The console shows the result and the next check time. If PIA is disconnected or the Web UI is unavailable, the monitor tries again at the next check.

**Press C to stop and close** while monitoring. Either case works without Enter. This stops the current check and cancels future checks. A change already sent to qBittorrent may still take effect. If you launched from an existing Command Prompt, you return to that prompt.

For a single check, set `PIA_QB_ONCE=1` in the launching environment. In Command Prompt, run `set "PIA_QB_ONCE=1"` before launching the file and `set "PIA_QB_ONCE="` to restore monitoring.

## Local Web UI options

By default the launcher uses HTTP on 127.0.0.1, port 8080, without prompting for credentials. Keep your existing authentication settings. For a different local Web UI port or an account that requires login, open Command Prompt at the repository root. Use only the settings you need in this example.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"src\PIA to qB Port.bat"
```

These settings last for that Command Prompt session. The Web UI port is separate from the forwarded port. Only sign in after confirming that the displayed local address belongs to qBittorrent. The optional sign-in prompts appear once before monitoring starts. During those prompts C is ordinary text. Use Ctrl+C to cancel sign-in.

The script masks the password and keeps the credential and session cookie in memory for this run. If the session expires, it signs in again at the next check. A rejected login stops the monitor to avoid repeated login attempts. Correct the credentials and relaunch. The script does not save credentials to disk, follow redirects or support remote servers or HTTPS.

The launcher waits up to eight seconds for PIA and five seconds per Web UI request. It checks the listening port first and skips the update if it already matches. After a change it reads the setting again. If verification fails, check qBittorrent before retrying. A request may have taken effect even if the reply was lost. A verified setting does not guarantee that the port is reachable from the internet.

## Offline tests

Run `python -B tests/test_launcher.py` from the project root on Windows with Python 3.9 or later and the .NET Framework 4 C# compiler. The tests use a temporary copy, a simulated PIA executable, and a loopback HTTP fixture. Login tests substitute scripted input for the interactive prompts. Multi-cycle tests shorten the interval to two seconds in the temporary copy. No installed PIA or qBittorrent instance is needed.
