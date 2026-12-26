# Native Windows integration for Windows PowerShell 5.1.
$settingsShortcut = 'Settings.bat'

function Get-PiaTool {
    $tool = Join-Path $env:ProgramFiles 'Private Internet Access\piactl.exe'
    if (![IO.File]::Exists($tool)) {
        throw 'piactl.exe not found. Check your Private Internet Access installation.'
    }
    return $tool
}

# Connection profiles stay in the current Windows account, outside the launcher.
function Get-SettingsPath {
    if (!$env:LOCALAPPDATA) { throw 'Local application data is unavailable.' }
    return [IO.Path]::Combine($env:LOCALAPPDATA, 'PIA to qB Port', 'settings.dat')
}

function Write-ProtectedProfile([string]$path, [string]$json) {
    $temp = $null
    $bytes = $null
    try {
        Add-Type -AssemblyName System.Security
        $bytes = [Text.Encoding]::UTF8.GetBytes($json)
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

function Read-ProtectedProfile([string]$path) {
    $bytes = $null
    try {
        try { $protected = [IO.File]::ReadAllBytes($path) }
        catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] { return $null }
        Add-Type -AssemblyName System.Security
        $bytes = [Security.Cryptography.ProtectedData]::Unprotect($protected, $null, 'CurrentUser')
        return [Text.Encoding]::UTF8.GetString($bytes)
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
