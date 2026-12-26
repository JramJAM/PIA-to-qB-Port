$ErrorActionPreference = 'Stop'

# The console and all requests belong to this process. No scheduled jobs.
$once = $env:PIA_QB_ONCE -eq '1'
$interval = [TimeSpan]::FromMinutes(10)
$control = @{ Stop = $false; Settings = $false; Input = $null; Read = $null; Byte = [byte[]]::new(1) }

function Check-Stop {
    if ($once) { return }
    if ($control.Input) {
        # Read a single byte at a time when a caller supplies a pipe.
        if (!$control.Read) {
            $control.Read = $control.Input.ReadAsync($control.Byte, 0, 1)
        }
        if (!$control.Read.IsCompleted) { return }
        $control.Stop = $control.Read.Result -eq 0 -or $control.Byte[0] -in 67,99
        $control.Read = $null
    } else {
        while ([Console]::KeyAvailable) {
            $key = [Console]::ReadKey($true).KeyChar
            if ($key -in 'S','s' -and !$override) { $control.Settings = $true }
            if ($key -in 'C','c') {
                $control.Stop = $true
                break
            }
        }
    }
    if ($control.Stop) { throw [OperationCanceledException]::new() }
}

function Convert-PortNumber([string]$text, [string]$message) {
    if ($text -cnotmatch '\A[0-9]{1,5}\z' -or [int]$text -lt 1 -or [int]$text -gt 65535) {
        throw $message
    }
    return [int]$text
}

function Get-ForwardedPort {
    $tool = Get-PiaTool
    $pia = [Diagnostics.Process]::new()
    $pia.StartInfo.FileName = $tool
    $pia.StartInfo.Arguments = 'get portforward'
    $pia.StartInfo.UseShellExecute = $false
    $pia.StartInfo.RedirectStandardOutput = $true
    $pia.StartInfo.RedirectStandardError = $true
    $pia.StartInfo.CreateNoWindow = $true
    try {
        if (!$pia.Start()) { throw 'Could not start piactl.' }
        $output = $pia.StandardOutput.ReadToEndAsync()
        $errors = $pia.StandardError.ReadToEndAsync()
        $timer = [Diagnostics.Stopwatch]::StartNew()
        try {
            while (!$pia.HasExited -or !$output.IsCompleted -or !$errors.IsCompleted) {
                Check-Stop
                if ($timer.ElapsedMilliseconds -ge 8000) {
                    throw 'PIA timed out. Check the VPN connection and try again.'
                }
                [Threading.Thread]::Sleep(100)
            }
        } finally {
            # Only stop the short-lived query that this script launched.
            if (!$pia.HasExited) {
                $pia.Kill()
                [void]$pia.WaitForExit(1000)
            }
        }
        Check-Stop
        if ($pia.ExitCode -ne 0 -or $output.IsFaulted -or $errors.IsFaulted) {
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
    Check-Stop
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
        while (!$task.IsCompleted) {
            Check-Stop
            [Threading.Thread]::Sleep(100)
        }
        Check-Stop
        try {
            $response = $task.GetAwaiter().GetResult()
        } catch {
            if ($task.IsCanceled) { throw 'The qBittorrent Web UI timed out. Check it before retrying.' }
            throw "Cannot reach the Web UI at $base. Check qBittorrent and the Web UI address and port."
        }
        $status = [int]$response.StatusCode
        if ($status -in 401,403) {
            if ($login) {
                if ($path -eq 'auth/login') { $session.Rejected = $true }
                $session.SignedIn = $false
                throw "Web UI access denied (HTTP $status). Check credentials and access restrictions."
            }
            if ($override) { throw "Web UI access denied (HTTP $status). Check access or set PIA_QB_LOGIN=1 to sign in." }
            throw "Web UI access denied (HTTP $status). Check access or enter your sign-in details in $settingsShortcut."
        }
        if ($status -notin 200,204) { throw "Web UI returned HTTP $status. Check the Web UI port." }
        return $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    } finally {
        if ($response) { $response.Dispose() }
        if ($content) { $content.Dispose() }
    }
}

function Read-WebUICredential {
    Write-Host "Sign in only if $base is your qBittorrent Web UI. Press Ctrl+C to cancel."
    $name = Read-Host 'Web UI username'
    if ([string]::IsNullOrWhiteSpace($name)) { throw 'Sign-in cancelled.' }
    $secret = Read-Host 'Web UI password' -AsSecureString
    if (!$secret.Length) { $secret.Dispose(); throw 'Sign-in cancelled.' }
    return [PSCredential]::new($name, $secret)
}

function Connect-WebUI {
    $reply = Invoke-WebUI 'auth/login' @{
        username = $credential.UserName
        password = $credential.GetNetworkCredential().Password
    }
    if ($reply.Trim() -notin '', 'Ok.' -or !$handler.CookieContainer.GetCookies($base).Count) {
        $session.Rejected = $true
        throw 'Web UI login failed. Check your username and password before retrying.'
    }
    $session.SignedIn = $true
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

function Sync-Port($result) {
    Write-Host 'Getting forwarded port from PIA...'
    $port = Get-ForwardedPort
    $result.Forwarded = $port
    Write-Host "PIA forwarded port: $port"

    if ($login -and !$session.SignedIn) { Connect-WebUI }
    $current = Get-ListeningPort
    if ($current -ne $port) {
        Write-Host 'Updating qBittorrent and checking the saved port...'
        $json = ConvertTo-Json -Compress -InputObject @{ listen_port = $port }
        $reply = Invoke-WebUI 'app/setPreferences' @{ json = $json }
        if ($reply.Trim() -notin '', 'Ok.') { throw 'Unexpected Web UI update response. Check the listening port manually.' }
        $current = Get-ListeningPort
    }
    $result.Listening = $current
    if ($current -ne $port) { throw "qBittorrent reports $current instead of $port. Check its connection settings." }
    if (!$interactive) { Write-Host "Verified qBittorrent listening port: $current" }
}

function Clear-Report {
    try { [Console]::Clear() } catch [IO.IOException] { }
}

function Show-CheckReport([datetime]$Started, [datetime]$Next, $Forwarded, $Listening, $Failure) {
    # Use the host palette. Legacy console fonts may not contain the check mark.
    $width = [Math]::Min(60, [Math]::Max(1, [Console]::WindowWidth - 1))
    $unicode = $env:WT_SESSION -or [Console]::OutputEncoding.CodePage -eq 65001
    $mark = if ($unicode) { [char]0x2713 } else { '[OK]' }
    $rule = if ($unicode) { [string][char]0x2500 } else { '-' }
    $verified = !$Failure -and $Forwarded -and $Listening -eq $Forwarded
    $color = @{}
    if ($verified -and [Console]::BackgroundColor -in 'Black','DarkBlue','DarkMagenta','DarkGray') {
        $color.ForegroundColor = 'Green'
    }

    Clear-Report
    if ($verified) {
        Write-Host "$mark Listening port verified" @color
    } else {
        Write-Host 'Listening port not verified'
        if ($Failure) { Show-Failure $Failure }
        Write-Host 'Will retry at the next check.'
    }
    Write-Host ''
    $ports = [ordered]@{ 'PIA forwarded port' = $Forwarded; 'qBittorrent listening port' = $Listening }
    foreach ($label in $ports.Keys) {
        $value = $ports[$label]
        if (!$value) { $value = '--' }
        if ($width -ge 34) {
            Write-Host $label.PadRight(29) -NoNewline
        } else {
            Write-Host $label
        }
        Write-Host $value @color
    }
    Write-Host ($rule * $width)
    $lastTime = 'Last check  {0:HH:mm:ss}' -f $Started
    $nextTime = 'Next check  {0:HH:mm:ss}' -f $Next
    $secondColumn = if ($width -ge 47) { 27 } else { 0 }
    if ($secondColumn) { Write-Host $lastTime.PadRight($secondColumn) -NoNewline }
    else { Write-Host $lastTime }
    Write-Host $nextTime
    Write-Host 'Checks every 10 minutes'
    Write-Host ''
    if (!$override -and !$control.Input) {
        if ($secondColumn) { Write-Host '[S] Settings'.PadRight($secondColumn) -NoNewline }
        else { Write-Host '[S] Settings' }
    }
    Write-Host '[C] Stop and close'
}

function Show-Failure($failure) {
    if ($failure.Exception -is [Management.Automation.RuntimeException] -and $failure.FullyQualifiedErrorId -eq $failure.Exception.Message) {
        Write-Host "ERROR: $($failure.Exception.Message)"
    } else {
        Write-Host 'ERROR: Could not complete the check. Verify PIA, PowerShell and the Web UI.'
    }
}

function New-WebUISettings([string]$url, [string]$port, [string]$username, [Security.SecureString]$password) {
    $number = Convert-PortNumber $port.Trim() 'Enter a Web UI port from 1 to 65535.'
    $url = $url.Trim()
    # Parse the authority separately so an explicit default port cannot be lost by System.Uri.
    if ($url -notmatch '\Ahttps?://(?:\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::(?<port>[0-9]+))?(?:/[^\s\\?#]*)?\z') {
        throw 'Enter an HTTP or HTTPS URL without a login, query or fragment.'
    }
    $inlinePort = $Matches.port
    $uri = $null
    if (![uri]::TryCreate($url, [UriKind]::Absolute, [ref]$uri) -or
        $uri.HostNameType -notin 'Dns','IPv4','IPv6' -or !$uri.IsWellFormedOriginalString()) {
        throw 'Enter a valid Web UI URL, such as http://127.0.0.1.'
    }
    if ($inlinePort -and $uri.Port -ne $number) {
        throw 'The ports differ. Remove the port from the URL and enter it in Port.'
    }
    if ($uri.Scheme -eq 'http' -and $uri.Host -notin 'localhost','127.0.0.1','[::1]') {
        throw 'Use HTTPS for a Web UI outside localhost.'
    }
    $builder = [UriBuilder]::new($uri)
    $builder.Port = -1
    $builder.Path = $uri.AbsolutePath.TrimEnd('/') + '/'
    $address = $builder.Uri.AbsoluteUri.TrimEnd('/')
    $builder.Port = $number
    $credential = $null
    $username = $username.Trim()
    if ($username -or $password.Length) {
        if (!$username -or !$password.Length) {
            throw 'Enter both a username and password, or leave both blank.'
        }
        $credential = [PSCredential]::new($username, $password)
    }
    return [pscustomobject]@{ Url = $address; Port = $number; Base = $builder.Uri; Credential = $credential }
}

function Get-DefaultSettings {
    return New-WebUISettings 'http://127.0.0.1' '8080' '' $null
}

function ConvertTo-ProfileRecord($settings) {
    $record = @{ Url = $settings.Url; Port = $settings.Port; Username = ''; Password = '' }
    if ($settings.Credential) {
        $record.Username = $settings.Credential.UserName
        $record.Password = $settings.Credential.GetNetworkCredential().Password
    }
    return $record
}

function Save-WebUISettings($settings) {
    $record = ConvertTo-ProfileRecord $settings
    Write-ProtectedProfile (Get-SettingsPath) (ConvertTo-Json -InputObject $record -Compress)
}

function ConvertFrom-ProfileRecord($record) {
    $secret = $null
    if ($record.Password) { $secret = ConvertTo-SecureString $record.Password -AsPlainText -Force }
    return New-WebUISettings $record.Url $record.Port $record.Username $secret
}

function Get-WebUISettings {
    try {
        $json = Read-ProtectedProfile (Get-SettingsPath)
        if ($null -eq $json) { return Get-DefaultSettings }
        # Newer PowerShell versions otherwise parse ISO-shaped passwords as dates.
        $options = @{}
        if ($IsLinux) { $options.DateKind = 'String' }
        return ConvertFrom-ProfileRecord (ConvertFrom-Json -InputObject $json @options)
    } catch {
        throw "Could not read saved settings. Open $settingsShortcut and save the connection again."
    }
}

function Close-WebUI {
    if ($client) { $client.Dispose() }
    elseif ($handler) { $handler.Dispose() }
    if ($credential) { $credential.Password.Dispose() }
}

# Run launcher
$credential = $null
$client = $null
$handler = $null
$oldTitle = $null
try {
    if ($env:PIA_QB_SETTINGS -eq '1') {
        [void](Show-WebUISettings)
        exit 0
    }

    # Legacy command-line options always describe an independent local connection.
    # A port override must never direct saved credentials to a different service.
    $override = $env:PIA_QB_WEB_PORT -or $env:PIA_QB_LOGIN
    if ($override) {
        $webPort = 8080
        if ($env:PIA_QB_WEB_PORT) {
            $webPort = Convert-PortNumber $env:PIA_QB_WEB_PORT 'Set PIA_QB_WEB_PORT to a number from 1 to 65535.'
        }
        if ($env:PIA_QB_LOGIN -and $env:PIA_QB_LOGIN -notin '0','1') { throw 'Set PIA_QB_LOGIN to 0 or 1.' }
        $base = [uri]"http://127.0.0.1:$webPort/"
        if ($env:PIA_QB_LOGIN -eq '1') { $credential = Read-WebUICredential }
    } else {
        $settingsPath = Get-SettingsPath
    }
    Add-Type -AssemblyName System.Net.Http
    $interactive = !$once -and ![Console]::IsOutputRedirected
    if ($interactive -and !$IsLinux) {
        try {
            $oldTitle = [Console]::Title
            [Console]::Title = 'PIA to qB Port'
        } catch [IO.IOException] { }
    }
    if (!$once) {
        $banner = 'Monitoring every 10 minutes. Press C to stop and close.'
        if ([Console]::IsInputRedirected) { $control.Input = [Console]::OpenStandardInput() }
        elseif (!$override) { $banner += ' Press S for settings.' }
    }

    $firstCheck = $true
    do {
        if ($interactive) { Clear-Report }
        # Reopen the connection only when necessary. Never carry a cookie across a settings change.
        if (!$override) { $stamp = [IO.File]::GetLastWriteTimeUtc($settingsPath) }
        if (!$client -or $stamp -ne $loadedStamp) {
            if ($client) {
                Close-WebUI
                $client = $handler = $credential = $null
            }
            if (!$override) {
                $profileSettings = Get-WebUISettings
                $base = $profileSettings.Base
                $credential = $profileSettings.Credential
                $loadedStamp = $stamp
            }
            $login = $null -ne $credential
            $session = @{ SignedIn = $false; Rejected = $false }
            $handler = [Net.Http.HttpClientHandler]::new()
            $handler.UseProxy = $false
            $handler.AllowAutoRedirect = $false
            $client = [Net.Http.HttpClient]::new($handler)
            $client.BaseAddress = [uri]::new($base, 'api/v2/')
            $client.DefaultRequestHeaders.Referrer = $base
            $client.Timeout = [TimeSpan]::FromSeconds(5)
            $client.MaxResponseContentBufferSize = 1048576
        }

        Check-Stop
        if (!$once -and ($firstCheck -or $interactive)) { Write-Host $banner }
        $firstCheck = $false
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $started = Get-Date
        Write-Host ($started.ToString('yyyy-MM-dd HH:mm:ss'))
        $result = @{ Forwarded = $null; Listening = $null; Failure = $null }
        try {
            Sync-Port $result
        } catch {
            if ($control.Stop -or $once -or $session.Rejected) { throw }
            $result.Failure = $_
            if (!$interactive) {
                Show-Failure $_
                Write-Host 'Will retry at the next check.'
            }
        }
        if ($once) { break }

        $next = (Get-Date).Add($interval - $clock.Elapsed)
        if ($interactive) {
            Show-CheckReport -Started $started -Next $next @result
        } else {
            Write-Host ("Next check at {0:HH:mm:ss}. Press C to stop and close." -f $next)
        }
        while ($clock.Elapsed -lt $interval) {
            Check-Stop
            # Finish an in-flight check before showing a modal dialog.
            if ($control.Settings) {
                $control.Settings = $false
                if (Show-WebUISettings) {
                    $loadedStamp = $null
                    break
                }
            }
            [Threading.Thread]::Sleep(150)
        }
    } while ($true)
} catch {
    if (!$control.Stop) {
        Show-Failure $_
        if (!$override -and $session.Rejected) {
            Write-Host "Open $settingsShortcut to correct your sign-in, then restart the monitor."
        }
        exit 1
    }
    Write-Host 'Monitoring stopped.'
} finally {
    if ($null -ne $oldTitle) {
        try { [Console]::Title = $oldTitle } catch [IO.IOException] { }
    }
    Close-WebUI
    if ($control.Input) { $control.Input.Dispose() }
}
exit 0
