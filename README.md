# PIA to qB Port

## Overview

PIA to qB Port is a Windows batch file that asks Private Internet Access (PIA) for its forwarded port and sends that number to qBittorrent as its listening port. Run it again whenever PIA assigns a different port.

**Check the port before running the script.** It uses PIA's output directly in commands without enforcing a numeric check. Unexpected text could be interpreted as a command. Use only a trusted PIA installation. If the port is missing or unclear, wait or set it manually.

## Getting Started

1. [Download and extract the Windows ZIP](#installation).
2. Connect PIA with port forwarding enabled. Wait until PIA displays a port number.
3. Start qBittorrent and check that its Web UI is enabled at `http://127.0.0.1:8080`. Keep your existing authentication protections in place.

## How to Use

1. Double-click `PIA to qB Port.bat` in the extracted folder.
2. Check the listening port in qBittorrent's connection settings against the forwarded port shown by PIA. The script does not read the setting back.
3. Repeat these steps if the port changes. The script exits after each run.

## System Requirements

- Windows with Command Prompt and Windows PowerShell
- PIA with its command-line tool at `%ProgramFiles%\Private Internet Access\piactl.exe`
- qBittorrent with the Web UI at `http://127.0.0.1:8080`

## Installation

1. Open the [latest GitHub release](https://github.com/JramJAM/PIA-to-qB-Port/releases/latest).
2. Under **Assets**, download the **PIA to qB Port** ZIP for Windows. Skip the source code archives.
3. Choose **Extract All** in Windows. Keep `PIA to qB Port.bat` beside the `app` folder. The folder contains this manual and the license.

## Troubleshooting

- If PIA reports no port, check the forwarded port in PIA before changing qBittorrent.
- If the script cannot find `piactl.exe`, check the installation path under System Requirements.
- If the window closes too quickly, open Command Prompt in the extracted folder and enter `"PIA to qB Port.bat"` to keep the messages visible.
- The script sends no login credentials. If the Web UI requires authentication, keep your protections enabled and enter the forwarded port manually in qBittorrent's connection settings.

## License

PIA to qB Port is source-available under the [MIT License with Commons Clause v1.0](LICENSE).
