# Native Linux entry point. The monitor owns connection validation and the API session.
#requires -Version 7.5
$ErrorActionPreference = 'Stop'
$settingsShortcut = 'app/Settings'

function Get-PiaTool {
    $tool = Get-Command piactl -CommandType Application -ErrorAction SilentlyContinue
    if (!$tool) { throw 'piactl not found. Add the PIA command-line tool to PATH.' }
    return $tool.Source
}

function Get-SettingsPath {
    $folder = $env:XDG_CONFIG_HOME
    if (!$folder -or ![IO.Path]::IsPathFullyQualified($folder)) {
        $folder = [IO.Path]::Combine($HOME, '.config')
    }
    return [IO.Path]::Combine($folder, 'PIA to qB Port', 'settings.id')
}

# Only exchange settings through anonymous pipes. Never pass credentials on a
# command line or echo a child process's error stream into the monitor.
function Start-PrivateProcess([string]$program, [string[]]$arguments) {
    $child = [Diagnostics.Process]::new()
    $info = $child.StartInfo
    $info.FileName = $program
    foreach ($argument in $arguments) { $info.ArgumentList.Add($argument) }
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $info.RedirectStandardOutput = $info.RedirectStandardError = $true
    $info.StandardInputEncoding = $info.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    try {
        if (!$child.Start()) { throw 'Could not start the helper.' }
        [void]$child.StandardError.ReadToEndAsync()
        $child.StandardInput.AutoFlush = $true
        return $child
    } catch {
        $child.Dispose()
        throw
    }
}

function Invoke-Keyring([string]$action, [string]$id, [string]$json) {
    if ($id -cnotmatch '\A[a-f0-9]{32}\z') { throw 'Invalid settings identifier.' }
    $arguments = @($action)
    if ($action -eq 'store') { $arguments += '--label=PIA to qB Port' }
    $arguments += @('application', 'pia-to-qb-port', 'profile', $id)
    $child = Start-PrivateProcess 'secret-tool' $arguments
    try {
        if ($action -eq 'store') { $child.StandardInput.Write($json) }
        $child.StandardInput.Close()
        $output = $child.StandardOutput.ReadToEndAsync()
        if (!$child.WaitForExit(60000)) { throw 'Desktop keyring timed out.' }
        if ($child.ExitCode -ne 0) { throw 'Could not access the desktop keyring.' }
        if ($action -eq 'lookup') { return $output.GetAwaiter().GetResult() }
    } finally {
        if (!$child.HasExited) { $child.Kill() }
        $child.Dispose()
    }
}

function Read-ProtectedProfile([string]$path) {
    try { $id = [IO.File]::ReadAllText($path) }
    catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] { return $null }
    return Invoke-Keyring lookup $id
}

function Write-ProtectedProfile([string]$path, [string]$json) {
    # The marker contains only a random reference. Publish it atomically after
    # the keyring has accepted the whole profile, never a partial connection.
    $id = [guid]::NewGuid().ToString('N')
    $temp = "$path.$id"
    $previous = $null
    $stored = $false
    try {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
        if ([IO.File]::Exists($path)) { $previous = [IO.File]::ReadAllText($path) }
        [IO.File]::WriteAllText($temp, $id)
        Invoke-Keyring store $id $json
        $stored = $true
        [IO.File]::Move($temp, $path, $true)
    } catch {
        if ($stored) { try { Invoke-Keyring clear $id } catch { } }
        throw 'Could not save settings. Check your config folder, install secret-tool and unlock the desktop keyring.'
    } finally {
        if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
    if ($previous) { try { Invoke-Keyring clear $previous } catch { } }
}

function Show-WebUISettings {
    $notice = ''
    try { $initial = Get-WebUISettings }
    catch {
        $initial = Get-DefaultSettings
        $notice = 'Saved settings could not be read. Save to replace them, or cancel to keep the original.'
    }
    $record = ConvertTo-ProfileRecord $initial
    $record.Notice = $notice
    if ($initial.Credential) { $initial.Credential.Password.Dispose() }
    $child = $null
    $saved = $false
    try {
        $child = Start-PrivateProcess '/usr/bin/python3' @('-I', '-B', '-X', 'utf8', "$PSScriptRoot/settings.py")
        $child.StandardInput.WriteLine((ConvertTo-Json -InputObject $record -Compress))
        while ($null -ne ($line = $child.StandardOutput.ReadLine())) {
            $inputRecord = ConvertFrom-Json -InputObject $line -DateKind String
            $notice = ''
            $change = $null
            try {
                $change = ConvertFrom-ProfileRecord $inputRecord
                Save-WebUISettings $change
                $saved = $true
            } catch {
                $notice = 'Could not save this connection. Check your settings and try again.'
                if ($_.FullyQualifiedErrorId -eq $_.Exception.Message) { $notice = $_.Exception.Message }
            } finally {
                if ($change.Credential) { $change.Credential.Password.Dispose() }
            }
            $reply = @{ Saved = $saved; Notice = $notice }
            $child.StandardInput.WriteLine((ConvertTo-Json -InputObject $reply -Compress))
            if ($saved) { break }
        }
        $child.StandardInput.Close()
        $child.WaitForExit()
        if ($child.ExitCode -ne 0) { throw 'Settings window unavailable.' }
        return $saved
    } catch {
        throw 'Cannot open Settings. Check the graphical session, Python 3, PyGObject and GTK 4.'
    } finally {
        if ($child) {
            if (!$child.HasExited) { $child.Kill() }
            $child.Dispose()
        }
    }
}

# Run launcher
& "$PSScriptRoot/monitor.ps1"
exit $LASTEXITCODE
