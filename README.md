# PIA to qB Port

## Overview

PIA to qB Port keeps qBittorrent's listening port in sync with the port that Private Internet Access (PIA) forwards to your Windows PC. It checks immediately and then every ten minutes while the window stays open.

**Upgrading from a version that ran once?** If another program or a scheduled task starts the batch file, [set it to run a single check](#run-a-single-check) before using the new copy.

## Getting Started

1. [Download and extract the Windows ZIP](#installation).
2. Connect PIA with port forwarding enabled. Wait until PIA displays a port number.
3. Start qBittorrent and make sure its Web UI is enabled. If it already accepts connections from this PC at `http://127.0.0.1:8080` without a login, you can use the defaults. Otherwise, open the `app` folder and double-click `Settings.bat` to [set up the connection](#set-up-the-web-ui-connection).
4. In the main `PIA to qB Port` folder, double-click `PIA to qB Port.bat`. Look for **Verified qBittorrent listening port** followed by the port number shown in PIA.

## How to Use

### Monitor the port

Leave the window open. Each check reads PIA's forwarded port and compares it with qBittorrent's listening port. If they differ, the script updates qBittorrent and reads the setting back to confirm the change. The window shows the result and the next check time. It refreshes when the next check starts.

Press **C** once to stop monitoring. You don't need to press Enter. A change already sent to qBittorrent may still take effect.

### Set up the Web UI connection

Press **S** in the monitor. The settings window opens when the current check finishes. To change settings without starting the monitor, open `app\Settings.bat`.

![Dark settings window showing the local Web UI address, port 8080 and blank username and password fields](docs/screenshots/settings.png)

| Field | What to enter |
|---|---|
| **Web UI URL** | Enter the address you use to reach qBittorrent, starting with `http://` or `https://`. The default, `http://127.0.0.1`, means this PC. Include any path before the Web UI, such as `/qb`. Use HTTPS for a different computer. |
| **Port** | Enter the Web UI port separately. For example, for `http://localhost:9090`, use `http://localhost` and `9090`. The default is `8080`. PIA supplies the separate **listening port** automatically. |
| **Username** and **Password** | Leave both blank if qBittorrent already allows local access without signing in. Otherwise, confirm the address belongs to your Web UI and enter both fields. You can keep your existing authentication settings. |

Choose **Save** to apply the settings. If you opened the window with **S**, the monitor checks the port immediately. Changes made through `Settings.bat` take effect at the next check. **Cancel** or **Esc** discards your edits. Choose **Restore defaults** and then **Save** to return to the local address and clear the login.

Windows encrypts the settings for your account. Copies of this version on the same PC share them when you use the same account. Changing the address, port or username clears the password in the form. Enter it again if you still need to sign in.

### Use temporary settings in Command Prompt

For a temporary connection to `127.0.0.1`, open the main folder in File Explorer, type `cmd` in the address bar and press Enter. Use either or both of the first two lines below. Setting either option skips the saved connection and disables the **S** shortcut for that run.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"PIA to qB Port.bat"
```

- Replace `9090` with qBittorrent's **Web UI port**. This is separate from the listening port assigned by PIA. Omit the first line if the Web UI uses port `8080`.
- Use the second line to sign in at the prompt. Confirm the displayed address belongs to your local qBittorrent Web UI. The script masks the password and keeps details entered at the prompt in memory for this run. Press **Ctrl+C** to cancel sign-in.
- These settings apply to launches from that Command Prompt window. Close it to discard them.

### Run a single check

In Command Prompt, open the main folder and run these commands. Single checks use your saved connection unless you set one of the temporary options above.

```bat
set "PIA_QB_ONCE=1"
"PIA to qB Port.bat"
set "PIA_QB_ONCE="
```

The first line selects a single check. The last line restores monitoring for future runs. For a scheduled task or another script, set `PIA_QB_ONCE=1` in the environment that starts the batch file. Run it under the Windows account that saved the connection. A failed single check pauses for a keypress. The `PIA_QB_LOGIN=1` option requires someone to enter the credentials.

## System Requirements

- Windows with Command Prompt and Windows PowerShell 5.1
- PIA with port forwarding and its command-line tool at `%ProgramFiles%\Private Internet Access\piactl.exe`
- qBittorrent with the Web UI and its v2 API enabled. Use HTTP or HTTPS on localhost. Other addresses require HTTPS with a certificate Windows trusts. The monitor reads PIA's port on the PC where you run it, so make sure that port applies to your qBittorrent connection.

## Installation

1. Open the [latest GitHub release](https://github.com/JramJAM/PIA-to-qB-Port/releases/latest).
2. Under **Assets**, download the **PIA to qB Port** ZIP for Windows. Skip the source code archives.
3. Choose **Extract All** in Windows and extract the entire ZIP to a new folder. Open `PIA to qB Port` and keep `PIA to qB Port.bat` beside the `app` folder. Inside `app` you'll find `Settings.bat`, this manual and its screenshots, and the license.
4. If upgrading, press **C** in the old monitor to stop it. Keep the old folder until the new copy verifies the port. Update any shortcuts or scheduled tasks to use the new batch file. Existing Command Prompt options still work.

## Troubleshooting

- **No valid PIA port** — Check the VPN connection and wait for PIA to show a port. The script accepts one number from 1 to 65535. If it cannot find `piactl.exe`, check the installation path above.
- **Cannot reach the Web UI** — Check that qBittorrent is running. Open the address and port in a browser and enter the final address in Settings. The monitor connects directly and does not follow redirects. It retries temporary connection failures at the next check.
- **Access denied or login failed** — If qBittorrent rejects your login, the monitor stops. Open `app\Settings.bat`, check your address and sign-in details, save and restart the monitor.
- **Settings cannot be read** — Open `app\Settings.bat` and save the connection again to replace the unreadable file. Choose **Cancel** to leave the file alone.
- **The S shortcut is missing** — Start the monitor directly by double-clicking the main batch file. Single checks, redirected input and temporary Command Prompt connection options skip this shortcut.
- **Port not confirmed** — Check the listening port in qBittorrent's connection settings. A change may have succeeded even if the reply timed out. Verification confirms the saved setting only. It does not test whether the port is reachable from the internet.

## License

PIA to qB Port is source-available under the [MIT License with Commons Clause v1.0](LICENSE).
