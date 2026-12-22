@echo off
setlocal

set "PIACTL=%ProgramFiles%\Private Internet Access\piactl.exe"
set "QBTURL=http://127.0.0.1:8080"

echo Getting forwarded port from PIA...

if not exist "%PIACTL%" (
    echo ERROR: piactl.exe not found:
    echo %PIACTL%
    pause
    exit /b 1
)

for /f "delims=" %%P in ('"%PIACTL%" get portforward') do set "PORT=%%P"

echo PIA port: %PORT%

echo %PORT% | findstr /r "^[0-9][0-9]*$" >nul
)

echo Updating qBittorrent listening port...

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$port = %PORT%; $json = '{' + [char]34 + 'listen_port' + [char]34 + ':' + $port + '}'; try { Invoke-RestMethod -Uri '%QBTURL%/api/v2/app/setPreferences' -Method Post -Body @{json=$json} -ErrorAction Stop; Write-Host ('Successfully set qBittorrent port to ' + $port); exit 0 } catch { Write-Host ('ERROR: ' + $_.Exception.Message); exit 1 }"

if errorlevel 1 (
    echo Failed to update qBittorrent.
    echo Check that qBittorrent is running and its Web UI is enabled.
    pause
    exit /b 1
)

echo.
echo Done.
endlocal