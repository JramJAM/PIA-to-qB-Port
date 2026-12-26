@echo off
setlocal DisableDelayedExpansion
rem Optional environment settings: PIA_QB_WEB_PORT, PIA_QB_LOGIN=1, PIA_QB_ONCE=1.
set "PIA_QB_SELF=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -STA -Command "$ErrorActionPreference = 'Stop'; $app = [IO.Path]::Combine([IO.Path]::GetDirectoryName($env:PIA_QB_SELF), 'app'); . ([scriptblock]::Create([IO.File]::ReadAllText([IO.Path]::Combine($app, 'windows.ps1')))); & ([scriptblock]::Create([IO.File]::ReadAllText([IO.Path]::Combine($app, 'monitor.ps1'))))" || goto failed
exit /b 0

:failed
if not defined PIA_QB_SETTINGS echo Port not confirmed. Check the message above.
pause
exit /b 1
