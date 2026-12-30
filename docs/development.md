# Development launchers

Both launchers run `src/app/monitor.ps1`. This shared script handles PIA output, account and URL validation, the console display, timing, cancellation, Web UI sessions and port verification. Platform adapters provide the settings window, protected storage and the location of the PIA command. Keep the lowercase `app` folder beside the launcher. Windows PowerShell loads the WPF helpers with Add-Type when Settings opens. Neither platform requires a separate compilation step.

## Run from a checkout

- On Windows, launch `src\PIA to qB Port.bat` with Command Prompt and Windows PowerShell 5.1. The launcher still uses `%ProgramFiles%\Private Internet Access\piactl.exe`. Open `src\Settings.bat` to configure the connection separately.
- On Linux, use a native PowerShell 7.5 or newer (`pwsh`) and the PIA Linux client with `piactl` on your PATH. Start `"./src/PIA to qB Port"` from a terminal. Run `./src/app/Settings` to configure the connection separately. Both commands use the current Linux account. In a runnable folder, omit `src/` from both paths.

The Linux settings window uses the system Python 3 at `/usr/bin/python3` with PyGObject and GTK 4. For example, on Ubuntu use `python3-gi`, `gir1.2-gtk-4.0` and `libsecret-tools`. Saving requires a running, unlocked Secret Service keyring such as GNOME Keyring. GTK selects the desktop display. Set `GDK_BACKEND=wayland` to require native Wayland. The window uses local key and pointer events, with no global shortcuts or screen capture.

The console works without a display using defaults or temporary overrides. A previously saved Linux connection needs access to the same keyring. For example, `PIA_QB_ONCE=1 PIA_QB_WEB_PORT=9090 "./src/PIA to qB Port"` performs a single local check without loading a saved login. The Linux launcher returns status 1 on failure without pausing. For continuous monitoring, keep the terminal open. Closing a redirected input pipe stops the monitor.

## Connection settings

Open the platform's settings shortcut to configure the connection without starting a check. You can also press **S** in the monitor. The window opens when the current check finishes. Saving from the monitor starts a new check immediately. Changes saved from the shortcut take effect on the next check. **Cancel** or **Esc** leaves the profile unchanged.

- **Web UI URL** defaults to `http://127.0.0.1`. Include the scheme and any base path, such as `https://example.invalid/qb`. Use HTTPS outside localhost. The launcher uses normal certificate checks and does not follow redirects or use a proxy.
- **Port** defaults to `8080`. Enter qBittorrent's Web UI port (1 to 65535). PIA supplies the separate listening port.
- **Username** and **Password** start blank. Leave both empty if the Web UI already permits local access without signing in. Otherwise enter both. Changing the URL, port or username clears the saved password from the form. Enter it again before saving if you still need to sign in.

**Restore defaults** resets all four fields. Select **Save** to apply them. Saving does not change qBittorrent's authentication rules. Both monitoring and single checks use the saved connection.

Windows keeps the existing Windows Data Protection format and location at `%LOCALAPPDATA%\PIA to qB Port\settings.dat`. Linux stores the entire record using `secret-tool`. Only a random reference goes in `$XDG_CONFIG_HOME/PIA to qB Port/settings.id` (by default under `~/.config`). The Linux window and keyring helper exchange private data with the monitor over pipes. There is no plaintext fallback. If a profile cannot be read, restore access to it or use the settings shortcut to save a replacement. The launcher keeps session cookies in memory and discards them when it reloads a connection.

## Monitoring

Leave the console open to check immediately and every ten minutes. Each check reads PIA's forwarded port and compares it with the current qBittorrent listening port. The console shows the result and the next check time. If PIA is disconnected or the Web UI is unavailable, the monitor tries again at the next check.

**Press C to stop and close** while monitoring. Either case works without Enter. This stops the current check and cancels future checks. A change already sent to qBittorrent may still take effect. If you launched from an existing Command Prompt, you return to that prompt.

For a single check, set `PIA_QB_ONCE=1` in the launching environment. In Command Prompt, run `set "PIA_QB_ONCE=1"` before launching the file and `set "PIA_QB_ONCE="` to restore monitoring.

## Appearance and compatibility

The Windows and Linux pickers read two independent Theme Builder collections when Settings starts and whenever Color themes opens. The only installed defaults are in the editable portable file `app/assets/JAM Themes.json`. Replacing this file replaces all defaults. The first successful import creates `appearance-v1/User Themes.json` beside the appearance preference in the app's per-user settings directory. The app ignores older combined libraries.

The list is alphabetical. A personal theme wins if both files contain the same ID, ignoring case. Removing a variant edits the file shown in the confirmation dialog. Removing a personal override reveals the installed variant again. Removing a default requires write access to the installed file and its directory. A missing or invalid file leaves the other collection usable. Neither file is regenerated on startup.

`appearance.dat` contains System, Light, Dark or `theme:` followed by a theme ID. The monitor only reads these files for an interactive report in Windows Terminal or a terminal advertising 24-bit color. Set `NO_COLOR=1` to suppress monitor colors. Do not package either profile file. The two Settings implementations validate the complete input before adding any themes. Export writes new files only.

Use Windows PowerShell 5.1 to run `tests/test_palettes.ps1` and `tests/test_picker.ps1` in separate STA processes. Add `-Capture` to the picker test to save synthetic screenshots to `build/windows-captures`. On Linux run `python3 -I -B tests/test_palettes.py` and the GTK test below. Check compatibility by exporting one variant, a linked pair, two separate files and the whole collection. Open each with Theme Builder and confirm the single files relink when imported together.

## Temporary connection overrides

Setting either of these options selects an independent connection to `http://127.0.0.1` for that run. This skips the saved connection and the **S** shortcut, keeping existing scripts independent of saved credentials. The default port for this mode is `8080` and login is off. Use only the options you need.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"src\PIA to qB Port.bat"
```

Only sign in after confirming that the displayed local address belongs to qBittorrent. The optional sign-in prompts appear once before monitoring starts. During those prompts C is ordinary text. Use Ctrl+C to cancel sign-in. Credentials entered in the console stay in memory for that run. Close the Command Prompt to clear its overrides.

## Connection checks

If the session expires, the launcher signs in again at the next check. A rejected login stops the monitor to avoid repeated login attempts. Correct the credentials and relaunch.

The launcher waits up to eight seconds for PIA and five seconds per Web UI request. It checks the listening port first and skips the update if it already matches. After a change it reads the setting again. If verification fails, check qBittorrent before retrying. A request may have taken effect even if the reply was lost. A verified setting does not guarantee that the port is reachable from the internet.

## Runnable folders

From the repository root, run `python -B scripts/build.py` on Windows or `python3 -B scripts/build.py` on Linux. The script stages `dist/windows/PIA to qB Port` or `dist/linux/PIA to qB Port`. Use `--output` to select a fresh parent directory. Existing builds are left intact. Copy the entire folder, including the launcher and the lowercase `app` directory. On Linux, preserve executable permissions on the launcher and `app/Settings`.

The Linux build normally uses `pwsh` from PATH. To include it in the runnable folder, supply `--pwsh-home /path/to/runtime`. Use only a fresh extraction of a verified PowerShell distribution for the target architecture, including its license and third-party notices. The script copies this directory into `app/pwsh`. Never use a personal installation with extra modules or user data.

## Offline tests

Use Python 3.9 or later. Run `python -B tests/test_launcher.py` on Windows with the .NET Framework 4 C# compiler, or `python3 -B tests/test_launcher.py` on Linux with `pwsh` on PATH. The tests use temporary profiles, simulated PIA commands, a Linux keyring fixture and a loopback HTTP server. They exercise WPF controls without showing a window and substitute scripted input for console prompts. Multi-cycle tests shorten the interval in a temporary copy. No installed PIA or qBittorrent instance is needed.

The suite launches a staged build outside the checkout. To exercise a specific build, set `PIA_QB_TEST_DIST` to the absolute path of its main folder, then run the same test command with `Launcher.test_distribution` appended.

On a Linux desktop, run `GDK_BACKEND=wayland python3 -I -B tests/test_settings_gtk.py` to check the settings window and confirm a native Wayland surface. These tests open and close the window programmatically with synthetic data. They do not use the desktop keyring.

## GitHub Actions

**Portable builds** runs for pull requests to main, pushes to main, new date tags, weekly maintenance and manual runs. Each job requires this repository's numeric ID, explicit public visibility and a false private flag. A missing field skips the job. Only standard Windows and Ubuntu runners are used. No Actions cache or artifact uploads are configured.

Windows divides launcher checks across four standard runners. The package job runs the desktop group with the extracted ZIP and the separate WPF and palette checks. Input, Web UI and connection tests run on three more runners. Each group runs three isolated workers, balanced by the number of PowerShell launches. New tests run in the desktop group unless assigned elsewhere in `worker_groups`. Publication requires every group and both native package checks on the tagged revision.

Run `python -B tests/test_launcher.py --parallel` to exercise all groups locally with three workers. Append `desktop`, `input`, `web` or `connection` to reproduce a single Windows group. The serial command still runs the entire suite.

Use **Actions → Portable builds → Run workflow** for a development build. Both runners extract and test their packages outside the checkout and report SHA-256 hashes. The files expire with the runners. For a local ZIP, run `python -B scripts/package.py Windows`. For a Linux archive, run `python3 -B scripts/package.py Linux --runtime /path/to/clean/runtime` on Linux. Use the exact x64 PowerShell archive and SHA-256 in `scripts/runtime.sh`. The output goes in `dist/packages`. Choose an empty output folder for each build.

The guarded weekly run checks the checkout action pin, PowerShell 7.6 patches and actionlint releases. It reports stale pins without starting separate Dependabot runners or granting write access. Review the upstream release and update the version and SHA-256 together. The Linux checks include headless Weston, ShellCheck, actionlint, high-severity Bandit checks and a limited scan for common credential formats. Review new screenshots and release contents for private data before tagging.

Only an explicitly requested release should create a new YYYYMMDD tag at the reviewed main tip. The release job rebuilds both packages, checks their hashes against the native jobs, verifies draft downloads, publishes and checks downloads again. GitHub uses periods in place of spaces in asset names. Existing releases, drafts, moved tags and mismatched revisions require review. A failed final download check can leave an already published release visible. Manual builds never publish.
