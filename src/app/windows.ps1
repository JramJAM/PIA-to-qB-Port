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
    $appearance.Refresh()
    $appearance.StyleWindow($window)
    if ($window.FindName('Sections')) { Update-SettingsLayout }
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
            Tag="Primary"/>
    <TextBox x:Name="LicenseText" AutomationProperties.Name="License text" IsReadOnly="True"
             TextWrapping="Wrap" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled"
             Padding="14,12" Background="{DynamicResource Panel}" Foreground="{DynamicResource Text}"
             BorderBrush="{DynamicResource Edge}"/>
  </DockPanel>
</Window>
'@)
    $dialog.Owner = $owner
    $appearance.ShareStyles($dialog)
    $box = $dialog.FindName('LicenseText')
    $box.Text = $license
    $dialog.Add_SourceInitialized({ Update-WindowTheme $dialog })
    $dialog.Add_ContentRendered({ $box.ScrollToHome(); [void]$box.Focus() })
    $state.License = $dialog
    $appearance.SetDimmed($owner, $true)
    try { [void]$dialog.ShowDialog() }
    finally { $state.License = $null; $appearance.SetDimmed($owner, $false) }
}

function Show-WebUISettings {
    Add-Type -AssemblyName PresentationFramework
    $support = [IO.Path]::Combine([IO.Path]::GetDirectoryName($env:PIA_QB_SELF), 'app')
    if (!('Pia.Appearance' -as [type])) {
        $assemblies = @('System.dll', 'System.Core.dll', 'System.Xaml.dll',
            'System.Windows.Forms.dll', [Windows.Window].Assembly.Location, [Windows.Media.Color].Assembly.Location,
            [Windows.DependencyObject].Assembly.Location, [Windows.Automation.AutomationProperties].Assembly.Location)
        $sources = foreach ($file in 'Palettes.cs','Picker.cs') { [IO.Path]::Combine($support, $file) }
        Add-Type -LiteralPath $sources -ReferencedAssemblies $assemblies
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
      <Setter Property="Foreground" Value="{DynamicResource InputText}"/>
      <Setter Property="Padding" Value="8,7"/>
      <Setter Property="Margin" Value="0,6,0,0"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Control">
            <Border x:Name="Frame" Background="{TemplateBinding Background}"
                    BorderBrush="{DynamicResource InputEdge}" BorderThickness="1" CornerRadius="5">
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
                <Setter TargetName="Line" Property="Background" Value="{DynamicResource InputFocus}"/>
                <Setter TargetName="Frame" Property="BorderBrush" Value="{DynamicResource InputFocus}"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="Button">
      <Setter Property="Padding" Value="15,7"/>
      <Setter Property="Foreground" Value="{DynamicResource SecondaryText}"/>
      <Setter Property="Background" Value="{DynamicResource Secondary}"/>
      <Setter Property="BorderBrush" Value="{DynamicResource Edge}"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="ButtonFrame" CornerRadius="5" BorderThickness="1"
                    BorderBrush="{TemplateBinding BorderBrush}" Background="{TemplateBinding Background}">
              <Grid>
                <Border x:Name="FocusRing" CornerRadius="4" BorderBrush="{DynamicResource Focus}" Margin="-3" BorderThickness="2" Opacity="0"/>
                <ContentPresenter Margin="{TemplateBinding Padding}" HorizontalAlignment="Center"
                                  VerticalAlignment="Center" RecognizesAccessKey="True"/>
              </Grid>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsKeyboardFocused" Value="True">
                <Setter TargetName="FocusRing" Property="Opacity" Value="1"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
      <Style.Triggers>
        <Trigger Property="Tag" Value="Primary">
          <Setter Property="Background" Value="{DynamicResource Accent}"/>
          <Setter Property="BorderBrush" Value="{DynamicResource Accent}"/>
          <Setter Property="Foreground" Value="{DynamicResource OnAccent}"/>
        </Trigger>
        <Trigger Property="Tag" Value="Link">
          <Setter Property="Background" Value="Transparent"/>
          <Setter Property="BorderBrush" Value="Transparent"/>
          <Setter Property="Foreground" Value="{DynamicResource Link}"/>
        </Trigger>
        <Trigger Property="IsMouseOver" Value="True">
          <Setter Property="Background" Value="{DynamicResource Hover}"/>
          <Setter Property="Foreground" Value="{DynamicResource HoverText}"/>
          <Setter Property="BorderBrush" Value="{DynamicResource Focus}"/>
        </Trigger>
        <MultiTrigger>
          <MultiTrigger.Conditions>
            <Condition Property="Tag" Value="Primary"/><Condition Property="IsMouseOver" Value="True"/>
          </MultiTrigger.Conditions>
          <Setter Property="Background" Value="{DynamicResource PrimaryHover}"/>
          <Setter Property="Foreground" Value="{DynamicResource PrimaryHoverText}"/>
        </MultiTrigger>
        <MultiTrigger>
          <MultiTrigger.Conditions>
            <Condition Property="Tag" Value="Link"/><Condition Property="IsMouseOver" Value="True"/>
          </MultiTrigger.Conditions>
          <Setter Property="Background" Value="Transparent"/>
          <Setter Property="Foreground" Value="{DynamicResource LinkHover}"/>
        </MultiTrigger>
        <Trigger Property="IsPressed" Value="True">
          <Setter Property="Background" Value="{DynamicResource Pressed}"/>
          <Setter Property="Foreground" Value="{DynamicResource PressedText}"/>
        </Trigger>
        <Trigger Property="IsEnabled" Value="False">
          <Setter Property="Background" Value="{DynamicResource Panel}"/>
          <Setter Property="Foreground" Value="{DynamicResource Disabled}"/>
        </Trigger>
      </Style.Triggers>
    </Style>
    <!-- All application scroll viewers scroll vertically. Keep thumb dragging,
         page clicks, wheel scrolling and repeat arrows available in each mode. -->
    <Style x:Key="ScrollAction" TargetType="RepeatButton">
      <Setter Property="Focusable" Value="False"/>
      <Setter Property="Foreground" Value="{DynamicResource Muted}"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="RepeatButton">
            <Border Background="Transparent">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
      <Style.Triggers>
        <Trigger Property="IsMouseOver" Value="True">
          <Setter Property="Foreground" Value="{DynamicResource Text}"/>
        </Trigger>
      </Style.Triggers>
    </Style>
    <Style TargetType="ScrollBar">
      <Setter Property="Width" Value="16"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="ScrollBar">
            <Grid Background="{DynamicResource Canvas}">
              <Grid.RowDefinitions>
                <RowDefinition Height="16"/><RowDefinition/><RowDefinition Height="16"/>
              </Grid.RowDefinitions>
              <RepeatButton Command="ScrollBar.LineUpCommand" Style="{StaticResource ScrollAction}"
                            Content="&#x25B4;" FontSize="14"/>
              <Track x:Name="PART_Track" Grid.Row="1" IsDirectionReversed="True" Orientation="Vertical">
                <Track.DecreaseRepeatButton>
                  <RepeatButton Command="ScrollBar.PageUpCommand" Style="{StaticResource ScrollAction}"/>
                </Track.DecreaseRepeatButton>
                <Track.Thumb>
                  <Thumb>
                    <Thumb.Template>
                      <ControlTemplate TargetType="Thumb">
                        <Border Background="Transparent">
                          <Border Name="Grip" Margin="5,1" CornerRadius="3" Background="{DynamicResource Muted}"/>
                        </Border>
                        <ControlTemplate.Triggers>
                          <Trigger Property="IsMouseOver" Value="True">
                            <Setter TargetName="Grip" Property="Margin" Value="3,1"/>
                            <Setter TargetName="Grip" Property="Background" Value="{DynamicResource Text}"/>
                          </Trigger>
                        </ControlTemplate.Triggers>
                      </ControlTemplate>
                    </Thumb.Template>
                  </Thumb>
                </Track.Thumb>
                <Track.IncreaseRepeatButton>
                  <RepeatButton Command="ScrollBar.PageDownCommand" Style="{StaticResource ScrollAction}"/>
                </Track.IncreaseRepeatButton>
              </Track>
              <RepeatButton Grid.Row="2" Command="ScrollBar.LineDownCommand" Style="{StaticResource ScrollAction}"
                            Content="&#x25BE;" FontSize="14"/>
            </Grid>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="ToolTip">
      <Setter Property="Background" Value="{DynamicResource Floating}"/>
      <Setter Property="Foreground" Value="{DynamicResource FloatingText}"/>
      <Setter Property="BorderBrush" Value="{DynamicResource Edge}"/>
    </Style>
  </Window.Resources>
  <Grid Background="{DynamicResource Canvas}">
  <ScrollViewer VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled" Focusable="False">
    <StackPanel Margin="22,22,22,18">
      <DockPanel Margin="0,0,0,16">
        <StackPanel Orientation="Horizontal" DockPanel.Dock="Left" Height="32">
        <Button x:Name="AppearanceButton"
              FontFamily="Segoe Fluent Icons, Segoe MDL2 Assets"
              FontSize="16" Width="32" Margin="0" Padding="0" AutomationProperties.Name="App appearance"/>
      <Button x:Name="PaletteButton" Width="32" Margin="5,0,0,0" Padding="0"
              ToolTip="Color themes" AutomationProperties.Name="Color themes" AutomationProperties.HelpText="Choose a theme or return to System Default.">
       <Viewbox Width="19" Height="19" IsHitTestVisible="False">
        <Canvas Width="24" Height="24">
         <Path Stroke="{Binding Path=(TextElement.Foreground), RelativeSource={RelativeSource Self}}" StrokeThickness="1.8" StrokeLineJoin="Round"
               Data="M12,2 C6,2 2,6 2,12 C2,18 7,22 12,22 C15,22 15,20 14,18 C13,16 14,15 16,15 L18,15 C21,15 22,13 22,11 C22,6 17,2 12,2 Z"/>
         <Path Fill="{Binding Path=(TextElement.Foreground), RelativeSource={RelativeSource Self}}">
          <Path.Data>
           <GeometryGroup>
            <EllipseGeometry Center="6.5,12" RadiusX="1.6" RadiusY="1.6"/>
            <EllipseGeometry Center="9,7.5" RadiusX="1.6" RadiusY="1.6"/>
            <EllipseGeometry Center="14,6.8" RadiusX="1.6" RadiusY="1.6"/>
            <EllipseGeometry Center="18,10" RadiusX="1.6" RadiusY="1.6"/>
           </GeometryGroup>
          </Path.Data>
         </Path>
        </Canvas>
       </Viewbox>
      </Button>
        </StackPanel>
        <TextBlock x:Name="AppearanceStatus" Margin="10,0,0,0" Style="{StaticResource Hint}" VerticalAlignment="Center" TextTrimming="CharacterEllipsis" MaxHeight="60" AutomationProperties.LiveSetting="Polite"/>
      </DockPanel>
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
              <TextBox x:Name="Url" AutomationProperties.Name="Web UI URL" SelectionBrush="{DynamicResource SelectionBrush}" Style="{StaticResource Field}" MaxLength="2048"/>
            </StackPanel>
            <StackPanel Grid.Column="2" x:Name="PortGroup">
              <TextBlock Text="Port" FontWeight="SemiBold"/>
              <TextBox x:Name="Port" AutomationProperties.Name="Web UI port" SelectionBrush="{DynamicResource SelectionBrush}" Style="{StaticResource Field}"/>
            </StackPanel>
          </Grid>
          <TextBlock Style="{StaticResource Hint}" Margin="0,16,0,0"
                     Text="Use the Web UI port here. PIA supplies the listening port."/>
        </StackPanel>
        <Border x:Name="Divider" Grid.Column="1" Background="{DynamicResource DividerBrush}" Margin="18,0" Width="1"/>
        <StackPanel x:Name="SignIn" Grid.Column="2">
          <TextBlock FontSize="{Binding FontSize, ElementName=Heading}" FontWeight="SemiBold"
                     TextWrapping="Wrap" Text="Sign-in (optional)"/>
          <TextBlock Style="{StaticResource Hint}" Margin="0,8,0,12"
                     Text="Leave both blank if local access requires no sign-in."/>
          <TextBlock Text="Username" FontWeight="SemiBold"/>
          <TextBox x:Name="Username" AutomationProperties.Name="Username" SelectionBrush="{DynamicResource SelectionBrush}" Style="{StaticResource Field}"/>
          <TextBlock Text="Password" Margin="0,10,0,0" FontWeight="SemiBold"/>
          <PasswordBox x:Name="Password" AutomationProperties.Name="Password" SelectionBrush="{DynamicResource SelectionBrush}" Style="{StaticResource Field}"/>
        </StackPanel>
      </Grid>
      <DockPanel Margin="2,18,0,0">
        <Path Stroke="{DynamicResource Text}" StrokeThickness="1.2" StrokeLineJoin="Round"
              Margin="1,2,12,0" VerticalAlignment="Top" Data="M1,6 H15 V17 H1 Z M4,6 V4 A4,4 0 0 1 12,4 V6"/>
        <TextBlock TextWrapping="Wrap" Text="Windows encrypts saved settings for your account."/>
      </DockPanel>
      <TextBlock x:Name="Notice" Visibility="Collapsed" Margin="0,12,0,0" TextWrapping="Wrap"
                 Foreground="{DynamicResource ErrorText}" AutomationProperties.LiveSetting="Assertive"/>
      <Border Height="1" Background="{DynamicResource DividerBrush}" Margin="0,20,0,10"/>
      <Grid>
        <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
        <Button x:Name="Reset" Tag="Link" HorizontalAlignment="Left"
                Padding="1,7" Margin="0,6,0,0">
          <AccessText Text="_Restore defaults" TextDecorations="Underline"/>
        </Button>
        <WrapPanel x:Name="Actions" HorizontalAlignment="Right">
          <Button x:Name="Cancel" IsCancel="True" Content="Cancel" MinWidth="108" Margin="0,6,12,0"/>
          <Button x:Name="Save" IsDefault="True" Content="_Save" FontWeight="SemiBold" MinWidth="108" Margin="0,6,0,0"
                  Tag="Primary"/>
        </WrapPanel>
      </Grid>
    </StackPanel>
  </ScrollViewer>
  <Border x:Name="Scrim" IsHitTestVisible="False"/>
  </Grid>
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
    $profileFolder = [IO.Path]::GetDirectoryName((Get-SettingsPath))
    $systemAccent = [Func[bool,Windows.Media.Color]]{
        param($dark)
        try {
            $ui = [Windows.UI.ViewManagement.UISettings,Windows.UI.ViewManagement,ContentType=WindowsRuntime]::new()
            $accent = $ui.GetColorValue($(if ($dark) { 'AccentLight2' } else { 'AccentDark1' }))
            return [Windows.Media.Color]::FromRgb($accent.R, $accent.G, $accent.B)
        } catch { return [Windows.SystemParameters]::WindowGlassColor }
    }
    $appearance = [Pia.Appearance]::new($window, $profileFolder, $support, $systemAccent)
    $window.Add_SourceInitialized({ Update-WindowTheme $window })
    $window.Add_ContentRendered({ [void]$urlBox.Focus() })
    $timer = [Windows.Threading.DispatcherTimer]::new()
    $timer.Interval = [TimeSpan]::FromSeconds(2)
    $timer.Add_Tick({
        $before = $window.FontSize
        $appearance.Refresh()
        if ($window.FontSize -ne $before) { Update-SettingsLayout }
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
