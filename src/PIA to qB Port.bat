@echo off
setlocal DisableDelayedExpansion
rem Optional: set PIA_QB_WEB_PORT or PIA_QB_LOGIN=1 in the launching environment.
set "PIA_QB_SELF=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command "$source = [IO.File]::ReadAllText($env:PIA_QB_SELF); & ([scriptblock]::Create(($source -split '(?m)^# PowerShell entry', 2)[1]))" || goto failed
exit /b 0

:failed
echo Port not confirmed. Check the message above.
pause
exit /b 1

# PowerShell entry
$ErrorActionPreference = 'Stop'

function Convert-PortNumber([string]$text, [string]$message) {
    if ($text -cnotmatch '\A[0-9]{1,5}\z' -or [int]$text -lt 1 -or [int]$text -gt 65535) {
        throw $message
    }
    return [int]$text
}

function Get-ForwardedPort {
    $tool = Join-Path $env:ProgramFiles 'Private Internet Access\piactl.exe'
    if (![IO.File]::Exists($tool)) {
        throw 'piactl.exe not found. Check your Private Internet Access installation.'
    }
    $pia = [Diagnostics.Process]::new()
    $pia.StartInfo.FileName = $tool
    $pia.StartInfo.Arguments = 'get portforward'
    $pia.StartInfo.UseShellExecute = $false
    $pia.StartInfo.RedirectStandardOutput = $true
    $pia.StartInfo.RedirectStandardError = $true
    $pia.StartInfo.CreateNoWindow = $true
    try {
        if (!$pia.Start()) { throw 'Could not start piactl.exe.' }
        $output = $pia.StandardOutput.ReadToEndAsync()
        $errors = $pia.StandardError.ReadToEndAsync()
        if (!$pia.WaitForExit(8000)) {
            $pia.Kill()
            throw 'PIA timed out. Check the VPN connection and try again.'
        }
        if ($pia.ExitCode -ne 0 -or !$output.Wait(1000) -or !$errors.Wait(1000)) {
            throw 'PIA could not return the forwarded port. Check the VPN connection.'
        }
        # Accept at most one final line break. Never run or display PIA output.
        $value = $output.Result -replace '\r?\n\z', ''
        if (!$value) { throw 'PIA returned no port. Wait for port forwarding to be ready.' }
        return Convert-PortNumber $value 'PIA must return one port from 1 to 65535. Check port forwarding.'
    } finally {
        $pia.Dispose()
    }
}

function Invoke-WebUI([string]$path, [hashtable]$fields) {
    $content = $null
    $response = $null
    try {
        if ($fields) {
            $form = [Collections.Generic.Dictionary[string,string]]::new()
            foreach ($key in $fields.Keys) { $form.Add($key, $fields[$key]) }
            $content = [Net.Http.FormUrlEncodedContent]::new($form)
            $task = $client.PostAsync($path, $content)
        } else {
            $task = $client.GetAsync($path)
        }
        try {
            $response = $task.GetAwaiter().GetResult()
        } catch {
            if ($task.IsCanceled) { throw 'The qBittorrent Web UI timed out. Check it before retrying.' }
            throw "Cannot reach the Web UI at $base. Check qBittorrent and PIA_QB_WEB_PORT."
        }
        $status = [int]$response.StatusCode
        if ($status -in 401,403) {
            if ($login) { throw "Web UI access denied (HTTP $status). Check credentials and access restrictions." }
            throw "Web UI access denied (HTTP $status). Check access or set PIA_QB_LOGIN=1 to sign in."
        }
        if ($status -notin 200,204) { throw "Web UI returned HTTP $status. Check the local Web UI port." }
        return $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    } finally {
        if ($response) { $response.Dispose() }
        if ($content) { $content.Dispose() }
    }
}

function Connect-WebUI {
    Write-Host "Sign in only if $base is your qBittorrent Web UI. Press Ctrl+C to cancel."
    $name = Read-Host 'Web UI username'
    if ([string]::IsNullOrWhiteSpace($name)) { throw 'Sign-in cancelled.' }
    $secret = Read-Host 'Web UI password' -AsSecureString
    try {
        if (!$secret.Length) { throw 'Sign-in cancelled.' }
        $credentials = [Net.NetworkCredential]::new($name, $secret)
        $reply = Invoke-WebUI 'auth/login' @{ username = $name; password = $credentials.Password }
        if ($reply.Trim() -notin '', 'Ok.' -or !$handler.CookieContainer.GetCookies($base).Count) {
            throw 'Web UI login failed. Check the username and password before retrying.'
        }
    } finally {
        $secret.Dispose()
    }
}

function Get-ListeningPort {
    $raw = Invoke-WebUI 'app/preferences'
    $invalid = 'Cannot verify listen_port. Check the Web UI port, API access and login settings.'
    if ($raw -notmatch '^\s*\{') { throw $invalid }
    try { $settings = ConvertFrom-Json -InputObject $raw } catch { throw $invalid }
    $number = $settings.listen_port
    if (($number -isnot [int] -and $number -isnot [long]) -or $number -lt 1 -or $number -gt 65535) {
        throw $invalid
    }
    return $number
}

$client = $null
$handler = $null
try {
    $webPort = 8080
    if ($env:PIA_QB_WEB_PORT) {
        $webPort = Convert-PortNumber $env:PIA_QB_WEB_PORT 'Set PIA_QB_WEB_PORT to a number from 1 to 65535.'
    }
    $login = $env:PIA_QB_LOGIN -eq '1'
    if ($env:PIA_QB_LOGIN -and $env:PIA_QB_LOGIN -notin '0','1') { throw 'Set PIA_QB_LOGIN to 0 or 1.' }
    Write-Host 'Getting forwarded port from PIA...'
    $port = Get-ForwardedPort
    Write-Host "PIA forwarded port: $port"

    Add-Type -AssemblyName System.Net.Http
    $base = [uri]"http://127.0.0.1:$webPort/"
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.BaseAddress = [uri]::new($base, 'api/v2/')
    $client.DefaultRequestHeaders.Referrer = $base
    $client.Timeout = [TimeSpan]::FromSeconds(5)
    $client.MaxResponseContentBufferSize = 1048576
    if ($login) { Connect-WebUI }

    $current = Get-ListeningPort
    if ($current -ne $port) {
        Write-Host 'Updating qBittorrent and checking the saved port...'
        $json = ConvertTo-Json -Compress -InputObject @{ listen_port = $port }
        $reply = Invoke-WebUI 'app/setPreferences' @{ json = $json }
        if ($reply.Trim() -notin '', 'Ok.') { throw 'Unexpected Web UI update response. Check the listening port manually.' }
        $current = Get-ListeningPort
        if ($current -ne $port) { throw "qBittorrent reports $current instead of $port. Check its connection settings." }
    }
    Write-Host "Verified qBittorrent listening port: $current"
} catch {
    if ($_.Exception -is [Management.Automation.RuntimeException] -and $_.FullyQualifiedErrorId -eq $_.Exception.Message) {
        Write-Host "ERROR: $($_.Exception.Message)"
    } else {
        Write-Host 'ERROR: Could not complete the check. Verify PIA, Windows PowerShell and the local Web UI.'
    }
    exit 1
} finally {
    if ($client) { $client.Dispose() }
    elseif ($handler) { $handler.Dispose() }
}
exit 0
