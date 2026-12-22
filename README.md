# PIA to qB Port

## Overview

This Windows batch file is intended to copy the port forwarded by Private Internet Access (PIA) into qBittorrent's listening port setting.

**Avoid running this initial copy against a live setup.** The port check has an unmatched closing parenthesis and never checks whether the numeric test passed. The script inserts the returned text directly into commands. It may fail or interpret unexpected output as a command.

## Getting Started

Open [PIA to qB Port.bat](src/PIA%20to%20qB%20Port.bat) in a text editor to review it. Double-clicking the file runs it.

## How to Use

The intended workflow is to connect PIA with port forwarding enabled, start qBittorrent, then run the batch file once. It asks PIA for the forwarded port and sends a request to the local qBittorrent Web UI. It does not monitor later port changes or read the setting back to verify success.

## System Requirements

- Windows with Command Prompt and Windows PowerShell
- PIA with its command-line tool at `%ProgramFiles%\Private Internet Access\piactl.exe`
- qBittorrent with the Web UI at `http://127.0.0.1:8080`

## Installation

Choose **Code** and **Download ZIP** on GitHub. Extract the archive and look in the `src` folder. No build is needed.

## Troubleshooting

- If PIA reports no port, check the forwarded port in PIA before changing qBittorrent.
- The script sends no login credentials. If the Web UI requires authentication, keep your protections enabled and enter the forwarded port manually in qBittorrent's connection settings.

## License

PIA to qB Port is source-available under the [MIT License with Commons Clause v1.0](LICENSE).
