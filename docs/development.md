# Development launcher

The development copy is `src/PIA to qB Port.bat`. It runs directly on Windows with Windows PowerShell 5.1. Keep `src/Settings.bat` beside it for a shortcut to the built-in settings window. No build is needed. The published manual describes the released copy.

In the Windows ZIP, place the main batch file at the top of the `PIA to qB Port` folder. Put the shortcut in `app/Settings.bat` and change its target from `%~dp0PIA to qB Port.bat` to `%~dp0..\PIA to qB Port.bat`. Keep `README.md`, `LICENSE` and `docs/screenshots/` under `app/` so the relative links work offline.

## Connection settings

Double-click **Settings.bat** to configure the connection without starting a check. You can also press **S** in the monitor. The window opens when the current check finishes. Saving from the monitor starts a new check immediately. Changes saved from the shortcut take effect on the next check. **Cancel** or **Esc** leaves the file unchanged.

- **Web UI URL** defaults to `http://127.0.0.1`. Include the scheme and any base path, such as `https://example.invalid/qb`. Use HTTPS outside localhost. The launcher uses normal certificate checks and does not follow redirects or use a proxy.
- **Port** defaults to `8080`. Enter qBittorrent's Web UI port (1 to 65535). PIA supplies the separate listening port.
- **Username** and **Password** start blank. Leave both empty if the Web UI already permits local access without signing in. Otherwise enter both. Changing the URL, port or username clears the saved password from the form. Enter it again before saving if you still need to sign in.

**Restore defaults** resets all four fields. Select **Save** to apply them. Saving does not change qBittorrent's authentication rules. Both monitoring and single checks use the saved connection.

The launcher encrypts the complete settings file with Windows Data Protection for the current user and stores it at `%LOCALAPPDATA%\PIA to qB Port\settings.dat`. Copies of this launcher running under the same account share that file. If it cannot be read, open **Settings.bat** and save a replacement. The launcher keeps session cookies in memory and discards them when it reloads a connection.

## Monitoring

Double-click the batch file. Leave its console open to check immediately and every ten minutes. Each check reads PIA's forwarded port and compares it with the current qBittorrent listening port. The console shows the result and the next check time. If PIA is disconnected or the Web UI is unavailable, the monitor tries again at the next check.

**Press C to stop and close** while monitoring. Either case works without Enter. This stops the current check and cancels future checks. A change already sent to qBittorrent may still take effect. If you launched from an existing Command Prompt, you return to that prompt.

For a single check, set `PIA_QB_ONCE=1` in the launching environment. In Command Prompt, run `set "PIA_QB_ONCE=1"` before launching the file and `set "PIA_QB_ONCE="` to restore monitoring.

## Command Prompt overrides

Setting either of these options selects an independent connection to `http://127.0.0.1` for that Command Prompt session. This skips the saved connection and the **S** shortcut, keeping existing scripts independent of saved credentials. The default port for this mode is `8080` and login is off. Use only the options you need.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"src\PIA to qB Port.bat"
```

Only sign in after confirming that the displayed local address belongs to qBittorrent. The optional sign-in prompts appear once before monitoring starts. During those prompts C is ordinary text. Use Ctrl+C to cancel sign-in. Credentials entered in the console stay in memory for that run. Close the Command Prompt to clear its overrides.

## Connection checks

If the session expires, the launcher signs in again at the next check. A rejected login stops the monitor to avoid repeated login attempts. Correct the credentials and relaunch.

The launcher waits up to eight seconds for PIA and five seconds per Web UI request. It checks the listening port first and skips the update if it already matches. After a change it reads the setting again. If verification fails, check qBittorrent before retrying. A request may have taken effect even if the reply was lost. A verified setting does not guarantee that the port is reachable from the internet.

## Offline tests

Run `python -B tests/test_launcher.py` from the project root on Windows with Python 3.9 or later and the .NET Framework 4 C# compiler. The tests use temporary launcher copies and a separate settings directory, a simulated PIA executable and a loopback HTTP fixture. They exercise WPF controls without showing the window and substitute scripted input for console prompts. Multi-cycle tests can shorten the interval to two seconds in the temporary copy. No installed PIA or qBittorrent instance is needed.
