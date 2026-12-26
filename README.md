# PIA to qB Port

## Overview

PIA to qB Port keeps qBittorrent’s listening port in sync with the port forwarded by Private Internet Access (PIA). It works on Windows and Linux. Leave the monitor open to check immediately and then every ten minutes.

PIA can assign a different port when you reconnect. The monitor reads the new number, changes qBittorrent only when needed and checks the saved value. You can also [run a single check](#run-a-single-check) from a script or scheduled task.

## Getting Started

1. [Download and extract the package for your operating system](#installation).
2. Connect PIA with port forwarding enabled. Wait for PIA to display a port number.
3. Start qBittorrent and enable its Web UI. If it already allows access from this computer at `http://127.0.0.1:8080` without signing in, you can use the defaults. Otherwise, [set up the Web UI connection](#set-up-the-web-ui-connection) first.
4. Open the extracted **PIA to qB Port** folder and start the monitor.

| System | Start the monitor | Open Settings without starting a check |
|---|---|---|
| Windows | Double-click `PIA to qB Port.bat`. | Open the `app` folder and double-click `Settings.bat`. |
| Linux | Open a terminal in the extracted folder and run `"./PIA to qB Port"`. | From the same folder, run `./app/Settings`. |

Look for **Listening port verified**. Both numbers on the screen should match the port in PIA.

## How to Use

### Monitor the port

The monitor shows the current result and the times of the last and next checks. It refreshes the display when a new check starts. If PIA is disconnected or the Web UI is temporarily unavailable, the monitor tries again at the next check.

![Dark terminal showing both ports verified at 48123, the check times and the keyboard shortcuts](docs/screenshots/monitor.png)

Press **C** once to stop monitoring. You don’t need to press Enter. A change already sent to qBittorrent may still take effect. Closing the terminal also stops monitoring.

### Set up the Web UI connection

Press **S** in the monitor. Settings opens after the current check finishes. You can also use the separate Settings shortcut in the table above.

**Windows**

![Windows Settings in dark mode with the Web UI address and port beside the optional sign-in fields](docs/screenshots/settings.png)

**Linux**

![Linux Settings in dark mode showing the default local connection, empty sign-in fields and desktop keyring notice](docs/screenshots/linux-settings.png)

| Field | What to enter |
|---|---|
| **Web UI URL** | Start with `http://` or `https://`. The default, `http://127.0.0.1`, means this computer. Include any path before the Web UI, such as `/qb`. Use HTTPS for another computer. |
| **Port** | Enter qBittorrent’s Web UI port separately. For `http://localhost:9090`, enter `http://localhost` and `9090`. PIA supplies the separate **listening port**. |
| **Username** and **Password** | Leave both blank if the Web UI already allows local access without signing in. Otherwise, confirm the address belongs to your Web UI and enter both fields. You can keep your existing authentication rules. |

Choose **Save** to apply your settings. Saving from **S** starts a new check immediately. Changes made through the separate shortcut take effect at the next check. **Cancel** or **Esc** discards edits. Choose **Restore defaults** and then **Save** to return to the local address and clear the saved sign-in.

Windows encrypts the saved connection for your account. Linux stores the connection in your desktop keyring. Copies on the same system share the connection when you use the same account and profile. Changing the address, port or username clears the password in the form. Enter it again if you still need to sign in.

### Use a temporary local connection

Set either option below to connect to `127.0.0.1` for that run. This skips the saved connection and the **S** shortcut. Without a port override, the temporary connection uses port `8080`. Without the login option, it skips sign-in.

- `PIA_QB_WEB_PORT=9090` selects a Web UI port. Replace `9090` with your own.
- `PIA_QB_LOGIN=1` prompts for your username and password. Confirm the displayed address belongs to qBittorrent first. The monitor masks the password and keeps the details in memory for that run. Press **Ctrl+C** to cancel sign-in.

**Windows** — In File Explorer, open the extracted folder, type `cmd` in the address bar and press Enter. Run the commands below, omitting either of the first two lines if you don’t need it. Close that Command Prompt window to clear the options.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"PIA to qB Port.bat"
```

**Linux** — In a terminal in the extracted folder, run this command. Omit either option if you don’t need it.

```sh
PIA_QB_WEB_PORT=9090 PIA_QB_LOGIN=1 "./PIA to qB Port"
```

### Run a single check

Use `PIA_QB_ONCE=1` to check the port and exit. A successful check prints **Verified qBittorrent listening port** and the port number. A failed check returns exit code 1. On Windows, a failed check pauses for a keypress.

**Windows Command Prompt**

```bat
set "PIA_QB_ONCE=1"
"PIA to qB Port.bat"
set "PIA_QB_ONCE="
```

**Linux terminal**

```sh
PIA_QB_ONCE=1 "./PIA to qB Port"
```

If another program or a scheduled task starts the monitor, set `PIA_QB_ONCE=1` in its launch environment for a single check. Run it under the account that saved the connection. On Linux, a saved connection also needs access to that account’s unlocked keyring. The temporary login option requires someone to enter credentials.

## System Requirements

Both systems need the PIA desktop client with port forwarding and qBittorrent with its Web UI and v2 API enabled. The monitor reads PIA’s port on the computer where it runs. Make sure that port applies to your qBittorrent connection. Connections outside localhost require HTTPS with a trusted certificate.

- **Windows** needs Command Prompt, Windows PowerShell 5.1 and PIA’s command-line tool at `%ProgramFiles%\Private Internet Access\piactl.exe`.
- **Linux** needs a 64-bit Intel or AMD system with glibc, the system libraries for PowerShell 7.6 and the Linux `piactl` command on your PATH. The Linux download includes PowerShell. The Settings window uses a Wayland or X11 desktop, `/usr/bin/python3`, PyGObject and GTK 4. Saving settings requires `secret-tool` and an unlocked Secret Service keyring such as GNOME Keyring.

On Ubuntu, the Settings packages are `python3-gi`, `gir1.2-gtk-4.0` and `libsecret-tools`. The Linux monitor can run without a graphical desktop using the default connection or temporary options.

## Installation

1. Open the [latest GitHub release](https://github.com/JramJAM/PIA-to-qB-Port/releases/latest).
2. Under **Assets**, download the **PIA to qB Port** Windows ZIP or Linux `.tar.gz` archive. Skip the source code archives.
3. Extract the whole archive into a new location. On Windows, choose **Extract All**. On Linux, use your archive manager or run `tar -xzf "download.tar.gz"` in the download folder, replacing `download.tar.gz` with the actual filename.
4. Open **PIA to qB Port**. Keep the launcher beside the lowercase `app` folder. It contains the supporting files, Settings shortcut, offline manual, images and license.

**Upgrading** — Press **C** in the old monitor first. Extract the new version into a separate folder, start it and confirm it verifies your port. Update shortcuts and scheduled tasks to use the new launcher. Keep the old folder until the new copy works. Windows can reuse your existing saved connection. Configure Linux separately when moving between systems.

## Troubleshooting

- **No valid PIA port** — Check that PIA is connected and displays a port from 1 to 65535. On Windows, check the installation path above. On Linux, run `command -v piactl` to see whether the terminal can find the command.
- **Cannot reach the Web UI** — Start qBittorrent and open the Web UI in a browser. Enter its final address and port in Settings. The monitor connects directly and does not follow redirects or use a proxy.
- **Access denied or login failed** — A rejected login stops the monitor to avoid repeated attempts. Open the separate Settings shortcut, check the address and credentials, save and restart the monitor.
- **Settings cannot be read or saved** — On Linux, first check that `secret-tool` is installed and the keyring is unlocked. To replace an unreadable connection, open Settings and save it again. Choose **Cancel** to leave the original intact.
- **Linux Settings won’t open** — Use a graphical desktop and check the Python and GTK packages listed above. If the launcher gives a permission error, extract the original archive on a Linux filesystem that allows programs to run.
- **The S shortcut is missing** — Start the monitor directly with keyboard input. Single checks, redirected input and temporary connection options skip this shortcut.
- **Port not confirmed** — Check qBittorrent’s listening port before retrying. An update may have succeeded even if its reply timed out. Verification confirms the saved setting only. It does not test whether the port is reachable from the internet.

## License

PIA to qB Port is source-available under the [MIT License with Commons Clause v1.0](LICENSE). The bundled Linux PowerShell runtime includes its own license and third-party notices in `app/pwsh`.
