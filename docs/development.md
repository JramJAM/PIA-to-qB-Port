# Development launcher

The development copy is `src/PIA to qB Port.bat`. It runs directly on Windows with Windows PowerShell 5.1. No build or companion script is needed. The published manual describes the released copy.

## Local Web UI options

By default the launcher uses HTTP on 127.0.0.1, port 8080, without prompting for credentials. Keep your existing authentication settings. For a different local Web UI port or an account that requires login, open Command Prompt at the repository root. Use only the settings you need in this example.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"src\PIA to qB Port.bat"
```

These settings last for that Command Prompt session. The Web UI port is separate from the forwarded port. Only sign in after confirming that the displayed local address belongs to qBittorrent. Enter the username and password at the prompts. The script masks the password and keeps the session cookie in memory for this run. It does not follow redirects or support remote servers or HTTPS.

The launcher waits up to eight seconds for PIA and five seconds per Web UI request. It checks the listening port first and skips the update if it already matches. After a change it reads the setting again. If verification fails, check qBittorrent before retrying. A request may have taken effect even if the reply was lost. A verified setting does not guarantee that the port is reachable from the internet.

## Offline tests

Run `python -B tests/test_launcher.py` from the project root on Windows with Python 3.9 or later and the .NET Framework 4 C# compiler. The tests use a temporary copy, a simulated PIA executable, and a loopback HTTP fixture. Login tests substitute scripted input for the interactive prompts. No installed PIA or qBittorrent instance is needed.
