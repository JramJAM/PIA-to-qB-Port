# PIA to qB Port

## Overview

PIA to qB Port keeps qBittorrent's listening port in sync with the port that Private Internet Access (PIA) forwards to your Windows PC. It checks immediately and then every ten minutes while the window stays open.

**Upgrading from a version that ran once?** If another program or a scheduled task starts the batch file, [set it to run a single check](#run-a-single-check) before using the new copy.

## Getting Started

1. [Download and extract the Windows ZIP](#installation).
2. Connect PIA with port forwarding enabled. Wait until PIA displays a port number.
3. Start qBittorrent and check its Web UI settings. The script uses `http://127.0.0.1:8080` by default. If you use a different local port or need to sign in, follow [the Web UI instructions](#use-a-different-web-ui-port-or-sign-in) below. Keep authentication enabled if you use it.
4. For the default setup, double-click `PIA to qB Port.bat`. Look for **Verified qBittorrent listening port** followed by the port number shown in PIA.

## How to Use

### Monitor the port

Leave the window open. Each check reads PIA's forwarded port and compares it with qBittorrent's listening port. If they differ, the script updates qBittorrent and reads the setting back to confirm the change. The window shows the result and the next check time. It refreshes when the next check starts.

Press **C** once to stop monitoring. You don't need to press Enter. A change already sent to qBittorrent may still take effect.

### Use a different Web UI port or sign in

Open the extracted folder containing the batch file in File Explorer. Type `cmd` in the address bar and press Enter. In Command Prompt, use only the settings you need, then run the batch file.

```bat
set "PIA_QB_WEB_PORT=9090"
set "PIA_QB_LOGIN=1"
"PIA to qB Port.bat"
```

- Replace `9090` with qBittorrent's **Web UI port**. This is separate from the listening port assigned by PIA. Omit the first line if the Web UI uses port `8080`.
- Use the second line if the Web UI requires a login. Confirm the displayed address belongs to your local qBittorrent Web UI before entering your username and password. The script hides the password as you type and keeps the login details in memory for this run. Press **Ctrl+C** to cancel at a sign-in prompt.
- These settings apply to launches from that Command Prompt window. Close it to discard them.

### Run a single check

In Command Prompt, open the folder containing the batch file. Set any Web UI options you need, then run these commands.

```bat
set "PIA_QB_ONCE=1"
"PIA to qB Port.bat"
set "PIA_QB_ONCE="
```

The first line selects a single check. The last line restores monitoring for future runs. For a scheduled task or another script, set `PIA_QB_ONCE=1` in the environment that starts the batch file. A failed single check pauses for a keypress, and optional sign-in requires interactive input.

## System Requirements

- Windows with Command Prompt and Windows PowerShell 5.1
- PIA with port forwarding and its command-line tool at `%ProgramFiles%\Private Internet Access\piactl.exe`
- qBittorrent on the same PC with the Web UI enabled and its v2 API available over HTTP on `127.0.0.1`. HTTPS and remote servers are unsupported.

## Installation

1. Open the [latest GitHub release](https://github.com/JramJAM/PIA-to-qB-Port/releases/latest).
2. Under **Assets**, download the **PIA to qB Port** ZIP for Windows. Skip the source code archives.
3. Choose **Extract All** in Windows and extract the entire ZIP to a new folder. Open `PIA to qB Port` and keep `PIA to qB Port.bat` beside the `app` folder. The manual is in `app/README.md` and the license is in `app/LICENSE`.
4. If upgrading, keep your old folder until the new copy verifies the port. Update any shortcuts or scheduled tasks to use the new file. You can keep your existing PIA and qBittorrent settings.

## Troubleshooting

- **No valid PIA port** — Check the VPN connection and wait for PIA to show a port. The script accepts one number from 1 to 65535. If it cannot find `piactl.exe`, check the installation path above.
- **Cannot reach the Web UI** — Check that qBittorrent is running and that the local Web UI port matches your settings. The monitor retries temporary connection failures at the next check.
- **Access denied or login failed** — Check the local address and use the sign-in option above. If qBittorrent rejects your login, the monitor stops. Check your credentials before restarting it.
- **Port not confirmed** — Check the listening port in qBittorrent's connection settings. A change may have succeeded even if the reply timed out. Verification confirms the saved setting only. It does not test whether the port is reachable from the internet.

## License

PIA to qB Port is source-available under the [MIT License with Commons Clause v1.0](LICENSE).
