@echo off
setlocal DisableDelayedExpansion
rem Optional environment settings: PIA_QB_WEB_PORT, PIA_QB_LOGIN=1, PIA_QB_ONCE=1.
set "PIA_QB_SELF=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -STA -Command "$source = [IO.File]::ReadAllText($env:PIA_QB_SELF); & ([scriptblock]::Create(($source -split '(?m)^# PowerShell entry', 2)[1]))" || goto failed
exit /b 0

:failed
if not defined PIA_QB_SETTINGS echo Port not confirmed. Check the message above.
pause
exit /b 1

# PowerShell entry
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
            throw "Web UI access denied (HTTP $status). Check access or enter your sign-in details in Settings.bat."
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
        Write-Host 'ERROR: Could not complete the check. Verify PIA, Windows PowerShell and the Web UI.'
    }
}

# Connection profiles stay in the current Windows account, outside the launcher.
function Get-SettingsPath {
    if (!$env:LOCALAPPDATA) { throw 'Local application data is unavailable.' }
    return [IO.Path]::Combine($env:LOCALAPPDATA, 'PIA to qB Port', 'settings.dat')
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

function Save-WebUISettings($settings) {
    # Protect the whole record, including the destination and username, before writing any bytes.
    $temp = $null
    $bytes = $null
    try {
        Add-Type -AssemblyName System.Security
        $path = Get-SettingsPath
        $record = @{ Url = $settings.Url; Port = $settings.Port; Username = ''; Password = '' }
        if ($settings.Credential) {
            $record.Username = $settings.Credential.UserName
            $record.Password = $settings.Credential.GetNetworkCredential().Password
        }
        $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $record -Compress))
        $protected = [Security.Cryptography.ProtectedData]::Protect($bytes, $null, 'CurrentUser')
        $folder = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
        $temp = [IO.Path]::Combine($folder.FullName, [IO.Path]::GetRandomFileName())
        [IO.File]::WriteAllBytes($temp, $protected)
        if ([IO.File]::Exists($path)) { [IO.File]::Replace($temp, $path, [NullString]::Value) }
        else { [IO.File]::Move($temp, $path) }
    } catch {
        throw 'Could not save settings. Check access to your local application data and try again.'
    } finally {
        if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
        if ($temp -and [IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}

function Get-WebUISettings {
    $path = Get-SettingsPath
    $bytes = $null
    try {
        try { $protected = [IO.File]::ReadAllBytes($path) }
        catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] { return Get-DefaultSettings }
        Add-Type -AssemblyName System.Security
        $bytes = [Security.Cryptography.ProtectedData]::Unprotect($protected, $null, 'CurrentUser')
        $record = ConvertFrom-Json -InputObject ([Text.Encoding]::UTF8.GetString($bytes))
        $secret = $null
        if ($record.Password) { $secret = ConvertTo-SecureString $record.Password -AsPlainText -Force }
        return New-WebUISettings $record.Url $record.Port $record.Username $secret
    } catch {
        throw 'Could not read saved settings. Open Settings.bat and save the connection again.'
    } finally {
        if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
    }
}

function Update-SettingsLayout {
    # Move the existing controls so focus, input and password state survive a resize.
    $em = $window.FontSize
    $window.FindName('PortGroup').Width = [Math]::Max(78, 5 * $em)
    $available = if ($sections.ActualWidth) { $sections.ActualWidth } else { $window.Width - 60 }
    $stack = $available -lt 46 * $em
    $grid = [Windows.Controls.Grid]
    $span = if ($stack) { 3 } else { 1 }
    $grid::SetColumnSpan($window.FindName('Connection'), $span)
    $grid::SetRow($signIn, $(if ($stack) { 2 } else { 0 }))
    $grid::SetColumn($signIn, $(if ($stack) { 0 } else { 2 }))
    $grid::SetColumnSpan($signIn, $span)
    $grid::SetRow($divider, [int]$stack)
    $grid::SetColumn($divider, [int](!$stack))
    $grid::SetColumnSpan($divider, $span)
    if ($stack) {
        $divider.Width = [double]::NaN
        $divider.Height = 1
        $divider.Margin = '0,18'
    } else {
        $divider.Width = 1
        $divider.Height = [double]::NaN
        $divider.Margin = '18,0'
    }
    $grid::SetRow($window.FindName('Actions'), [int]($available -lt 27 * $em))
}

function Update-WindowTheme($window) {
    $key = 'HKEY_CURRENT_USER\Software\Microsoft\'
    $dark = [Microsoft.Win32.Registry]::GetValue($key + 'Windows\CurrentVersion\Themes\Personalize', 'AppsUseLightTheme', 1) -eq 0
    $scale = [Math]::Max(100, [int][Microsoft.Win32.Registry]::GetValue($key + 'Accessibility', 'TextScaleFactor', 100)) / 100
    $contrast = [Windows.SystemParameters]::HighContrast
    $accent = [Windows.SystemColors]::HighlightColor
    if (!$contrast) {
        try {
            $ui = [Windows.UI.ViewManagement.UISettings,Windows.UI.ViewManagement,ContentType=WindowsRuntime]::new()
            $accent = $ui.GetColorValue($(if ($dark) { 'AccentLight2' } else { 'AccentDark1' }))
        } catch { }
    }
    $signature = "$dark $contrast $scale $accent $([Windows.SystemColors]::WindowColor) $([Windows.SystemColors]::WindowTextColor)"
    if ($window.Tag -eq $signature) { return }
    $window.Tag = $signature
    if ($contrast) {
        $c = [Windows.SystemColors]
        $colors = @{Canvas=$c::WindowColor; Panel=$c::WindowColor; FieldFill=$c::WindowColor
            Edge=$c::WindowTextColor; Text=$c::WindowTextColor; Muted=$c::WindowTextColor
            Accent=$c::HighlightColor; OnAccent=$c::HighlightTextColor; ErrorText=$c::WindowTextColor}
    } elseif ($dark) {
        $colors = @{Canvas='#202020'; Panel='#2B2B2B'; FieldFill='#373737'; Edge='#858585'
            Text='#FFFFFF'; Muted='#CDCDCD'; Accent='#76B9ED'; OnAccent='#000000'; ErrorText='#FF9999'}
    } else {
        $colors = @{Canvas='#FCFCFC'; Panel='#F3F3F3'; FieldFill='#FFFFFF'; Edge='#888888'
            Text='#191919'; Muted='#575757'; Accent='#005A9E'; OnAccent='#FFFFFF'; ErrorText='#B42318'}
    }
    if (!$contrast) {
        # Keep the user's accent while making the button label and focus underline legible.
        $color = [Windows.Media.Color]::FromRgb($accent.R, $accent.G, $accent.B)
        $limit = if ($dark) { 0.36 } else { 0.18 }
        $target = if ($dark) { 1 } else { 0 }
        while ($true) {
            $light = 0.2126*$color.ScR + 0.7152*$color.ScG + 0.0722*$color.ScB
            if (($dark -and $light -ge $limit) -or (!$dark -and $light -le $limit)) { break }
            $color = [Windows.Media.Color]::FromScRgb(1, 0.8*$color.ScR+0.2*$target,
                0.8*$color.ScG+0.2*$target, 0.8*$color.ScB+0.2*$target)
        }
        $colors.Accent = $color
    }
    foreach ($name in $colors.Keys) {
        $window.Resources[$name] = [Windows.Media.SolidColorBrush]::new([Windows.Media.Color]$colors[$name])
    }
    $window.Resources['HintSize'] = 13.0 * $scale
    $window.FontSize = 14 * $scale
    $window.FindName('Heading').FontSize = 24 * $scale
    if ($window.FindName('Sections')) { Update-SettingsLayout }
    $window.MaxHeight = [Windows.SystemParameters]::WorkArea.Height
    $handle = [Windows.Interop.WindowInteropHelper]::new($window).Handle
    if ($handle -and ('WindowChrome' -as [type])) {
        $flag = [int]($dark -and !$contrast)
        [void][WindowChrome]::DwmSetWindowAttribute($handle, 20, [ref]$flag, 4)
    }
}

function Show-LicenseWindow($owner) {
    $folder = [IO.Path]::GetDirectoryName($env:PIA_QB_SELF)
    $path = [IO.Path]::Combine($folder, 'app', 'LICENSE')
    if (![IO.File]::Exists($path) -and [IO.Path]::GetFileName($folder) -eq 'src') {
        $path = [IO.Path]::Combine($folder, '..', 'LICENSE')
    }
    try { $license = [IO.File]::ReadAllText($path) }
    catch {
        Set-Notice 'Could not read LICENSE. Restore the file from the original download.'
        return
    }
    $dialog = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="PIA to qB Port license" WindowStartupLocation="CenterOwner" ShowInTaskbar="False"
        Width="646" Height="520" MinWidth="380" MinHeight="300" ResizeMode="CanResizeWithGrip"
        FontFamily="Segoe UI" UseLayoutRounding="True" TextOptions.TextFormattingMode="Display"
        Background="{DynamicResource Canvas}" Foreground="{DynamicResource Text}">
  <DockPanel Margin="24,22,24,24">
    <TextBlock x:Name="Heading" DockPanel.Dock="Top" Text="License" FontWeight="SemiBold" Margin="0,0,0,16"/>
    <Button x:Name="CloseButton" DockPanel.Dock="Bottom" Content="Close" IsCancel="True"
            HorizontalAlignment="Right" MinWidth="94" Margin="0,16,0,0"
            Background="{DynamicResource Accent}" BorderBrush="{DynamicResource Accent}"
            Foreground="{DynamicResource OnAccent}"/>
    <TextBox x:Name="LicenseText" AutomationProperties.Name="License text" IsReadOnly="True"
             TextWrapping="Wrap" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled"
             Padding="14,12" Background="{DynamicResource Panel}" Foreground="{DynamicResource Text}"
             BorderBrush="{DynamicResource Edge}"/>
  </DockPanel>
</Window>
'@)
    $dialog.Owner = $owner
    $dialog.Resources[[Windows.Controls.Button]] = $owner.Resources[[Windows.Controls.Button]]
    $box = $dialog.FindName('LicenseText')
    $box.Text = $license
    $dialog.Add_SourceInitialized({ Update-WindowTheme $dialog })
    $dialog.Add_ContentRendered({ $box.ScrollToHome(); [void]$box.Focus() })
    $state.License = $dialog
    try { [void]$dialog.ShowDialog() }
    finally { $state.License = $null }
}

function Show-WebUISettings {
    Add-Type -AssemblyName PresentationFramework
    if (!('WindowChrome' -as [type])) {
        try {
            Add-Type -Name WindowChrome -Namespace '' -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("dwmapi.dll")]
public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
'@
        } catch { } # The native title bar remains available on older systems.
    }
    $window = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="PIA to qB Port settings" WindowStartupLocation="CenterScreen"
        Width="784" MinWidth="360" SizeToContent="Height" ResizeMode="CanResizeWithGrip"
        FontFamily="Segoe UI" FontSize="14" UseLayoutRounding="True"
        TextOptions.TextFormattingMode="Display" Background="{DynamicResource Canvas}"
        Foreground="{DynamicResource Text}">
  <Window.Resources>
    <Style x:Key="Hint" TargetType="TextBlock">
      <Setter Property="FontSize" Value="{DynamicResource HintSize}"/>
      <Setter Property="Foreground" Value="{DynamicResource Muted}"/>
      <Setter Property="TextWrapping" Value="Wrap"/>
    </Style>
    <Style x:Key="Field" TargetType="Control">
      <Setter Property="Background" Value="{DynamicResource FieldFill}"/>
      <Setter Property="Foreground" Value="{DynamicResource Text}"/>
      <Setter Property="Padding" Value="8,7"/>
      <Setter Property="Margin" Value="0,6,0,0"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Control">
            <Border x:Name="Frame" Background="{TemplateBinding Background}"
                    BorderBrush="{DynamicResource Edge}" BorderThickness="1" CornerRadius="5">
              <Grid>
                <ScrollViewer x:Name="PART_ContentHost"
                              Focusable="False" HorizontalScrollBarVisibility="Hidden" VerticalScrollBarVisibility="Hidden"/>
                <Border x:Name="Line" VerticalAlignment="Bottom" Height="0" Margin="1,0"
                        Background="{DynamicResource Muted}" CornerRadius="1"/>
              </Grid>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="Frame" Property="BorderBrush" Value="{DynamicResource Muted}"/>
              </Trigger>
              <Trigger Property="IsKeyboardFocusWithin" Value="True">
                <Setter TargetName="Line" Property="Height" Value="3"/>
                <Setter TargetName="Line" Property="Background" Value="{DynamicResource Accent}"/>
                <Setter TargetName="Frame" Property="BorderBrush" Value="{DynamicResource Accent}"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="Button">
      <Setter Property="Padding" Value="15,7"/>
      <Setter Property="Foreground" Value="{DynamicResource Text}"/>
      <Setter Property="Background" Value="{DynamicResource FieldFill}"/>
      <Setter Property="BorderBrush" Value="{DynamicResource Edge}"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="ButtonFrame" CornerRadius="5" BorderThickness="1"
                    BorderBrush="{TemplateBinding BorderBrush}" Background="{TemplateBinding Background}">
              <Grid>
                <Border x:Name="Hover" CornerRadius="4" Background="{TemplateBinding Foreground}" Opacity="0"/>
                <ContentPresenter Margin="{TemplateBinding Padding}" HorizontalAlignment="Center"
                                  VerticalAlignment="Center" RecognizesAccessKey="True"/>
              </Grid>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="Hover" Property="Opacity" Value="0.08"/></Trigger>
              <Trigger Property="IsPressed" Value="True"><Setter TargetName="Hover" Property="Opacity" Value="0.18"/></Trigger>
              <Trigger Property="IsKeyboardFocused" Value="True">
                <Setter TargetName="ButtonFrame" Property="BorderBrush" Value="{DynamicResource Text}"/>
                <Setter TargetName="ButtonFrame" Property="BorderThickness" Value="2"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>
  <ScrollViewer VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled" Focusable="False">
    <StackPanel Margin="22,22,22,18">
      <Grid x:Name="Sections">
        <Grid.ColumnDefinitions>
          <ColumnDefinition/><ColumnDefinition Width="Auto"/><ColumnDefinition/>
        </Grid.ColumnDefinitions>
        <Grid.RowDefinitions>
          <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>
        <StackPanel x:Name="Connection">
          <TextBlock x:Name="Heading" FontSize="24" FontWeight="SemiBold"
                     TextWrapping="Wrap" Text="qBittorrent Web UI"/>
          <Grid Margin="0,24,0,0">
            <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="12"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
            <StackPanel>
              <TextBlock Text="Web UI URL" TextWrapping="Wrap" FontWeight="SemiBold"/>
              <TextBox x:Name="Url" AutomationProperties.Name="Web UI URL" Style="{StaticResource Field}" MaxLength="2048"/>
            </StackPanel>
            <StackPanel Grid.Column="2" x:Name="PortGroup">
              <TextBlock Text="Port" FontWeight="SemiBold"/>
              <TextBox x:Name="Port" AutomationProperties.Name="Web UI port" Style="{StaticResource Field}"/>
            </StackPanel>
          </Grid>
          <TextBlock Style="{StaticResource Hint}" Margin="0,16,0,0"
                     Text="Use the Web UI port here. PIA supplies the listening port."/>
        </StackPanel>
        <Border x:Name="Divider" Grid.Column="1" Background="{DynamicResource Edge}" Margin="18,0" Width="1"/>
        <StackPanel x:Name="SignIn" Grid.Column="2">
          <TextBlock FontSize="{Binding FontSize, ElementName=Heading}" FontWeight="SemiBold"
                     TextWrapping="Wrap" Text="Sign-in (optional)"/>
          <TextBlock Style="{StaticResource Hint}" Margin="0,8,0,12"
                     Text="Leave both blank if local access requires no sign-in."/>
          <TextBlock Text="Username" FontWeight="SemiBold"/>
          <TextBox x:Name="Username" AutomationProperties.Name="Username" Style="{StaticResource Field}"/>
          <TextBlock Text="Password" Margin="0,10,0,0" FontWeight="SemiBold"/>
          <PasswordBox x:Name="Password" AutomationProperties.Name="Password" Style="{StaticResource Field}"/>
        </StackPanel>
      </Grid>
      <DockPanel Margin="2,18,0,0">
        <Path Stroke="{DynamicResource Text}" StrokeThickness="1.2" StrokeLineJoin="Round"
              Margin="1,2,12,0" VerticalAlignment="Top" Data="M1,6 H15 V17 H1 Z M4,6 V4 A4,4 0 0 1 12,4 V6"/>
        <TextBlock TextWrapping="Wrap" Text="Windows encrypts saved settings for your account."/>
      </DockPanel>
      <TextBlock x:Name="Notice" Visibility="Collapsed" Margin="0,12,0,0" TextWrapping="Wrap"
                 Foreground="{DynamicResource ErrorText}" AutomationProperties.LiveSetting="Assertive"/>
      <Border Height="1" Background="{DynamicResource Edge}" Margin="0,20,0,10"/>
      <Grid>
        <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
        <Button x:Name="Reset" Background="Transparent" BorderBrush="Transparent" HorizontalAlignment="Left"
                Foreground="{DynamicResource Accent}" Padding="1,7" Margin="0,6,0,0">
          <AccessText Text="_Restore defaults" TextDecorations="Underline"/>
        </Button>
        <WrapPanel x:Name="Actions" HorizontalAlignment="Right">
          <Button x:Name="Cancel" IsCancel="True" Content="Cancel" MinWidth="108" Margin="0,6,12,0"/>
          <Button x:Name="Save" IsDefault="True" Content="_Save" FontWeight="SemiBold" MinWidth="108" Margin="0,6,0,0"
                  Background="{DynamicResource Accent}" Foreground="{DynamicResource OnAccent}"
                  BorderBrush="{DynamicResource Accent}"/>
        </WrapPanel>
      </Grid>
    </StackPanel>
  </ScrollViewer>
</Window>
'@)
    $sections = $window.FindName('Sections')
    $divider = $window.FindName('Divider')
    $signIn = $window.FindName('SignIn')
    $sections.Add_SizeChanged({ Update-SettingsLayout })
    $urlBox = $window.FindName('Url')
    $portBox = $window.FindName('Port')
    $userBox = $window.FindName('Username')
    $passwordBox = $window.FindName('Password')
    $notice = $window.FindName('Notice')
    $state = @{ Saved = $false; Press = $null; License = $null }
    function Test-CornerClick($e) {
        if ($e.StylusDevice -or [Windows.Input.Keyboard]::Modifiers -ne [Windows.Input.ModifierKeys]::Shift -or
            $e.RightButton -ne 'Released' -or $e.MiddleButton -ne 'Released' -or
            $e.XButton1 -ne 'Released' -or $e.XButton2 -ne 'Released') { return $false }
        # The window's client origin stays fixed when the form scrolls.
        $p = $e.GetPosition($window)
        if ($p.X -lt 0 -or $p.X -ge 8 -or $p.Y -lt 0 -or $p.Y -ge 8) { return $false }
        if (!$state.Press) { return $true }
        return $window.IsMouseCaptured -and
            [Math]::Abs($p.X - $state.Press.X) -lt [Windows.SystemParameters]::MinimumHorizontalDragDistance -and
            [Math]::Abs($p.Y - $state.Press.Y) -lt [Windows.SystemParameters]::MinimumVerticalDragDistance
    }
    function Reset-CornerClick {
        if ($state.Press) {
            $state.Press = $null
            if ($window.IsMouseCaptured) { $window.ReleaseMouseCapture() }
        }
    }
    $window.Add_PreviewMouseDown({
        param($sender, $e)
        if ($state.Press) { Reset-CornerClick; return }
        if ($state.License -or $e.ChangedButton -ne 'Left' -or [Windows.Input.Mouse]::Captured -or
            !(Test-CornerClick $e)) { return }
        if ($window.CaptureMouse()) {
            $state.Press = $e.GetPosition($window)
            $e.Handled = $true
        }
    })
    $window.Add_PreviewMouseMove({
        param($sender, $e)
        # A last move can already report Released before PreviewMouseUp arrives.
        if ($state.Press -and !(Test-CornerClick $e)) { Reset-CornerClick }
    })
    $window.Add_PreviewMouseUp({
        param($sender, $e)
        if (!$state.Press) { return }
        $open = $e.ChangedButton -eq 'Left' -and (Test-CornerClick $e)
        Reset-CornerClick
        if ($open) {
            $e.Handled = $true
            Show-LicenseWindow $window
        }
    })
    $cancelClick = { if ($state.Press) { Reset-CornerClick } }
    $window.Add_PreviewKeyDown({
        param($sender, $e)
        if (!$state.Press) { return }
        if ($e.Key -in 'LeftShift','RightShift' -and
            [Windows.Input.Keyboard]::Modifiers -eq [Windows.Input.ModifierKeys]::Shift) { return }
        Reset-CornerClick
    })
    $window.Add_PreviewKeyUp($cancelClick)
    $window.Add_PreviewMouseWheel($cancelClick)
    $window.Add_MouseLeave($cancelClick)
    $window.Add_LostMouseCapture($cancelClick)
    $window.Add_LostKeyboardFocus($cancelClick)
    $window.Add_Deactivated($cancelClick)
    function Set-Notice([string]$message) {
        $notice.Text = $message
        $notice.Visibility = if ($message) { 'Visible' } else { 'Collapsed' }
    }
    try { $initial = Get-WebUISettings }
    catch {
        $initial = Get-DefaultSettings
        Set-Notice 'Saved settings could not be read. Save to replace them, or cancel to keep the original file.'
    }
    $urlBox.Text = $initial.Url
    $portBox.Text = $initial.Port
    if ($initial.Credential) {
        $userBox.Text = $initial.Credential.UserName
        $passwordBox.Password = $initial.Credential.GetNetworkCredential().Password
        $initial.Credential.Password.Dispose()
    }
    $identityChanged = {
        $current = $passwordBox.SecurePassword
        try {
            if ($current.Length) {
                $passwordBox.Clear()
                Set-Notice 'The connection changed. Enter the password again or leave both sign-in fields blank.'
            }
            if (!$userBox.Text) { Set-Notice '' }
        } finally { $current.Dispose() }
    }
    $urlBox.Add_TextChanged($identityChanged)
    $portBox.Add_TextChanged($identityChanged)
    $userBox.Add_TextChanged($identityChanged)
    $passwordBox.Add_PasswordChanged({ Set-Notice '' })
    $window.FindName('Reset').Add_Click({
        $defaults = Get-DefaultSettings
        $urlBox.Text = $defaults.Url
        $portBox.Text = $defaults.Port
        $userBox.Clear()
        $passwordBox.Clear()
        Set-Notice ''
    })
    $window.FindName('Save').Add_Click({
        $password = $passwordBox.SecurePassword
        try {
            $change = New-WebUISettings $urlBox.Text $portBox.Text $userBox.Text $password
            Save-WebUISettings $change
            $state.Saved = $true
            $window.Close()
        } catch {
            if ($_.FullyQualifiedErrorId -eq $_.Exception.Message) { Set-Notice $_.Exception.Message }
            else { Set-Notice 'Could not save this connection. Check your settings and try again.' }
        } finally {
            $password.Dispose()
        }
    })
    $window.Add_SourceInitialized({ $window.Tag = $null; Update-WindowTheme $window })
    $window.Add_ContentRendered({ [void]$urlBox.Focus() })
    $timer = [Windows.Threading.DispatcherTimer]::new()
    $timer.Interval = [TimeSpan]::FromSeconds(2)
    $timer.Add_Tick({
        Update-WindowTheme $window
        if ($state.License) { Update-WindowTheme $state.License }
    })
    Update-WindowTheme $window
    $window.Width = [Math]::Min($window.Width, [Windows.SystemParameters]::WorkArea.Width)
    $timer.Start()
    try { [void]$window.ShowDialog() }
    finally {
        $timer.Stop()
        $passwordBox.Clear()
    }
    return $state.Saved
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
    if ($interactive) {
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
            Write-Host 'Open Settings.bat to correct your sign-in, then restart the monitor.'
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
