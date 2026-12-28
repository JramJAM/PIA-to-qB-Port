#!/usr/bin/env bash
# Source this file on a fresh Linux runner before running any PowerShell commands.
set -euo pipefail
version=7.6.11
digest=8c0150127a24e1d2058b725d205fde9c64217934f9ff7bb1b5e14ccc68a2d798
runtime="$RUNNER_TEMP/runtime"
mkdir "$runtime"
curl -fsSL --retry 3 "https://github.com/PowerShell/PowerShell/releases/download/v$version/powershell-$version-linux-x64.tar.gz" -o "$RUNNER_TEMP/runtime.tar.gz"
echo "$digest  $RUNNER_TEMP/runtime.tar.gz" | sha256sum -c -
tar -xzf "$RUNNER_TEMP/runtime.tar.gz" -C "$runtime"
chmod +x "$runtime/pwsh"
export PATH="$runtime:$PATH"
echo "$runtime" >> "$GITHUB_PATH"
