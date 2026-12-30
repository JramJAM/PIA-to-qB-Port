# Offline, offscreen WPF integration checks. Run with Windows PowerShell 5.1 -STA.
param([switch]$Capture)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$distribution = if ($env:PIA_QB_TEST_DIST) { $env:PIA_QB_TEST_DIST } else { Join-Path $projectRoot 'src' }
$appFolder = Join-Path $distribution 'app'
$captures = Join-Path $projectRoot 'build\windows-captures'
$originalLocal = $env:LOCALAPPDATA
$originalLauncher = $env:PIA_QB_SELF
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('pia-picker-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($fixture)

function Test-Condition($value, $message) {
    if (!$value) { throw $message }
}

function Invoke-Click($button) {
    $button.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
}

function Send-Key($target, $key) {
    $eventArgs = [Windows.Input.KeyEventArgs]::new([Windows.Input.Keyboard]::PrimaryDevice,
        [Windows.PresentationSource]::FromVisual($target), 0, $key)
    $eventArgs.RoutedEvent = [Windows.Input.Keyboard]::PreviewKeyDownEvent
    $target.RaiseEvent($eventArgs)
    Test-Condition $eventArgs.Handled "Unhandled $key"
}

function Invoke-Dialog($owner, $open, $inspect) {
    # ShowDialog runs a nested dispatcher. Always close the owned window even if a check fails.
    $result = @{ Failure = $null; Ran = $false }
    [void]$owner.Dispatcher.BeginInvoke([Windows.Threading.DispatcherPriority]::ApplicationIdle, [Action]{
        $result.Ran = $true
        $child = $owner.OwnedWindows[0]
        try { & $inspect $child }
        catch { $result.Failure = $_ }
        finally { if ($child.IsVisible) { $child.Close() } }
    })
    Invoke-Click $open
    if ($result.Failure) { throw $result.Failure }
    Test-Condition $result.Ran 'Dialog did not open'
}

function Wait-Layout($target) {
    $frame = [Windows.Threading.DispatcherFrame]::new()
    $wait = [Windows.Threading.DispatcherTimer]::new()
    $wait.Interval = [TimeSpan]::FromMilliseconds(360)
    $wait.Add_Tick({ $wait.Stop(); $frame.Continue = $false })
    $wait.Start()
    [Windows.Threading.Dispatcher]::PushFrame($frame)
    $target.UpdateLayout()
}

function Save-Capture($target, $name) {
    if (!$Capture) { return }
    if ([Windows.SystemParameters]::HighContrast) { throw 'Captures require normal contrast' }
    [void][IO.Directory]::CreateDirectory($captures)
    Wait-Layout $target
    $root = $target.Content
    $image = [Windows.Media.Imaging.RenderTargetBitmap]::new([Math]::Ceiling($root.ActualWidth),
        [Math]::Ceiling($root.ActualHeight), 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
    $image.Render($root)
    $png = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($image))
    $file = [IO.File]::Create((Join-Path $captures "$name.png"))
    try { $png.Save($file) } finally { $file.Dispose() }
}

function Inspect-Settings {
    $window.WindowStartupLocation = 'Manual'
    $window.Left = -8000
    $window.Top = 0
    $window.ShowInTaskbar = $false
    $window.ShowActivated = $false
    $window.Show()
    try {
        $library = $appearance.Library
        $open = $window.FindName('PaletteButton')
        $toggle = $window.FindName('AppearanceButton')
        Test-Condition ([Windows.Automation.AutomationProperties]::GetName($open) -eq 'Color themes') 'Palette button'
        if ($Capture) {
            # Capture the real installed catalog, whatever its contents.
            $darkTheme = $library.Themes | Where-Object Dark | Sort-Object Name | Select-Object -First 1
            if ($darkTheme) { $library.Select($darkTheme.Id) } else { $library.Switch('Dark') }
            $appearance.Refresh()
            Save-Capture $window 'settings'
            Invoke-Dialog $window $open {
                param($picker)
                Save-Capture $picker 'picker'
                Invoke-Dialog $picker $picker.FindName('Manage') {
                    param($manager)
                    Save-Capture $manager 'manager'
                }
            }
            return
        }
        if ($reopen) {
            Test-Condition ($library.Themes.Length -eq $variantCount -and !$library.Selected) 'Restored default missing'
            Test-Condition ($library.Themes[-1].Id -eq 'Willow-dark' -and 'Apple-dark' -in $library.Themes.Id) 'Catalog replacement'
            Invoke-Dialog $window $open {
                param($picker)
                $newCard = $picker.FindName('Choices').Children | Where-Object { $_.DataContext.Name -eq 'Willow' }
                $before = $newCard.DataContext.Mode
                Invoke-Click $newCard.FindName('Switch')
                Test-Condition ($before -ne $newCard.DataContext.Mode -and !$library.Selected) 'Updated pair preview'
            }
            $jsonPath = Join-Path $appFolder 'assets\JAM Themes.json'
            $replacement = @(New-TestPair 'Orchid')
            [IO.File]::WriteAllText($jsonPath, (ConvertTo-Json @{themes=$replacement} -Depth 10))
            Invoke-Dialog $window $open {
                param($picker)
                $cards = $picker.FindName('Choices').Children
                Test-Condition ($cards.Count -eq 2 -and $cards[1].DataContext.Name -eq 'Orchid') 'Picker did not reload'
                Invoke-Click $cards[1].FindName('Option')
            }
            $name = $library.Selected.Id
            foreach ($item in $replacement) { $item.name = 'New name'; $item.swatches.s1 = '#13579B' }
            [IO.File]::WriteAllText($jsonPath, (ConvertTo-Json @{themes=$replacement} -Depth 10))
            Invoke-Dialog $window $open {
                param($picker)
                Test-Condition ($library.Selected.Id -eq $name -and $library.Selected.Name -eq 'New name') 'Selected name stale'
                if (![Windows.SystemParameters]::HighContrast) {
                    # Reopening applies the new colors with a 200 ms transition.
                    Wait-Layout $picker
                    Test-Condition ($window.Background.ToString() -eq '#FF13579B') 'Selected color stale'
                }
                Invoke-Click $picker.FindName('Choices').Children[0].FindName('Option')
            }
            # Exercise a pair whose preview changes alphabetical position.
            # A deliberately monochrome variant must not hide the reset control.
            $bundle = [IO.File]::ReadAllText((Join-Path $appFolder 'assets\JAM Themes.json')) | ConvertFrom-Json
            $light, $dark = $bundle.themes[0..1]
            $light.name = 'AAA'
            $dark.name = 'ZZZ'
            $light.id = $dark.pairedThemeId = 'sample-light'
            $dark.id = $light.pairedThemeId = 'sample-dark'
            foreach ($key in 's1','s2','s3','s4','s5') { $dark.swatches.$key = '#101010' }
            $sample = Join-Path $fixture 'custom.json'
            [IO.File]::WriteAllText($sample, (ConvertTo-Json @{ themes = @($light,$dark) } -Depth 10))
            Test-Condition ($library.Import($sample) -like 'Added 2*') 'Add custom pair'
            Invoke-Dialog $window $open {
                param($picker)
                $cards = $picker.FindName('Choices').Children
                $first = if ($appearance.Dark) { $cards.Count - 1 } else { 1 }
                $custom = $cards[$first]
                Invoke-Click $custom.FindName('Switch')
                Test-Condition ($cards[$cards.Count - $first] -eq $custom -and !$library.Selected) 'Renamed preview order'
                if ($custom.DataContext.Mode -ne 'Dark') { Invoke-Click $custom.FindName('Switch') }
                Invoke-Click $custom.FindName('Option')
                Wait-Layout $picker
                Test-Condition ($library.Selected.Id -eq 'sample-dark') 'Apply custom theme'
                Test-Condition ($picker.Background.ToString() -ne $picker.Foreground.ToString()) 'Unreadable reset'
                Send-Key $picker Escape
            }
            return
        }
        Test-Condition ($library.Themes.Length -eq $variantCount -and !$library.Selected -and $library.Mode -eq 'System') 'Defaults'
        $urlBox.Text = 'http://127.0.0.1'
        $portBox.Text = '8080'
        Invoke-Dialog $window $open {
            param($picker)
            $grid = $picker.FindName('Choices')
            $cards = $grid.Children
            Test-Condition ($cards.Count -eq (1 + $library.CreatePreviews($false, $null).Length) -and $cards[0].FindName('Option').IsChecked) 'Expected System Default and all paired cards'
            Test-Condition ($cards[1].DataContext.Name -eq 'Apple' -and $cards[$cards.Count - 1].DataContext.Name -eq 'Vanilla') 'Card order'
            $apple = $cards[1]
            $preview = $apple.FindName('Switch')
            $apply = $apple.FindName('Option')
            Test-Condition ($preview.IsVisible -and $preview.Focusable -and $apply.Focusable) 'Preview keyboard focus'
            $before = $apple.DataContext.Mode
            $report = $apple.DataContext.Sample.Children[0]
            $labels = @($report.Child.Child.Children | Where-Object { $_ -is [Windows.Controls.TextBlock] } |
                ForEach-Object { $_.Text })
            Test-Condition ($labels -contains 'PIA forwarded port' -and $labels -contains 'qBittorrent listening port' -and
                @($labels | Where-Object { $_ -eq '48123' }).Count -eq 2) 'Expected a fixed port report'
            Invoke-Click $preview
            $newReport = $apple.DataContext.Sample.Children[0]
            Test-Condition ($newReport.Resources['appBackground'].Color -ne $report.Resources['appBackground'].Color) 'Preview colors unchanged'
            Test-Condition ($before -ne $apple.DataContext.Mode -and !$library.Selected) 'Preview applied'
            if ($apple.DataContext.Mode -ne 'Dark') { Invoke-Click $preview }
            Send-Key $apply Enter
            Wait-Layout $picker
            Test-Condition ($library.Selected.Dark -and $apply.IsChecked) 'Apply Apple Dark'
            if (![Windows.SystemParameters]::HighContrast) {
                $expected = '#FF' + $library.Selected.Color('appBackground').Substring(1)
                Test-Condition ($window.Background.ToString() -eq $expected -and $picker.Background.ToString() -eq $expected) 'Window colors'
                Test-Condition ($window.FindName('Scrim').Opacity -eq $library.Selected.ScrimOpacity) 'Dialog dimming'
                Test-Condition ($cards[2].DataContext.Mode -eq 'Dark') 'Peer preview did not follow mode'
            }
            Invoke-Click $preview
            Test-Condition (!$apply.IsChecked -and $library.Selected.Dark -and $picker.FindName('Selection').Text.Contains('Apple (Dark)')) 'Incorrect preview check'
            foreach ($width in 380,745,1056) {
                $picker.Width = $width
                $picker.UpdateLayout()
                $viewport = $picker.FindName('Viewport')
                $columns = [Math]::Max(1,[Math]::Min(3,[int][Math]::Floor($viewport.ViewportWidth*14/$picker.FontSize/300)))
                Test-Condition ($grid.ColumnDefinitions.Count -eq $columns -and [Windows.Controls.Grid]::GetColumnSpan($cards[0]) -eq $columns) "Reflow $width"
            }
            Send-Key $picker Escape
        }
        $userBox.Text = 'example'
        $passwordBox.Password = 'fixture'
        Test-Condition ([Windows.Automation.AutomationProperties]::GetHelpText($toggle).Contains('Apple (Light)')) 'Toggle instructions'
        Invoke-Click $toggle
        Test-Condition ($library.Selected.Name -eq 'Apple' -and !$library.Selected.Dark) 'Toggle linked pair'
        Invoke-Click $toggle
        $right = [Windows.Input.MouseButtonEventArgs]::new([Windows.Input.Mouse]::PrimaryDevice, 0, 'Right')
        $right.RoutedEvent = [Windows.UIElement]::PreviewMouseRightButtonDownEvent
        $toggle.RaiseEvent($right)
        Test-Condition ($right.Handled -and !$library.Selected -and $library.Mode -eq 'System') 'Right click reset'
        Invoke-Click $toggle
        Test-Condition ($library.Mode -ne 'System') 'Manual switch'
        $library.Switch('Dark')
        $appearance.Refresh()
        Invoke-Dialog $window $open {
            param($picker)
            $cards = $picker.FindName('Choices').Children
            $system = $cards[0].FindName('Option')
            Test-Condition (!$system.IsChecked) 'Manual mode marked System'
            Send-Key $system End
            Test-Condition ($library.Selected.Name -eq 'Vanilla') 'End'
            Send-Key $cards[$cards.Count - 1].FindName('Option') Home
            Test-Condition ($system.IsChecked -and !$library.Selected) 'Home'
            Send-Key $system Down
            Test-Condition ($library.Selected.Name -eq 'Apple') 'Down'
            $apple = $cards[1]
            if ($apple.DataContext.Mode -ne 'Dark') { Invoke-Click $apple.FindName('Switch') }
            Invoke-Click $apple.FindName('Option')
            $selected = $library.Selected.Id
            $reloaded = [Pia.PaletteLibrary]::new($profileFolder, (Join-Path $appFolder 'assets\JAM Themes.json'))
            Test-Condition ($reloaded.Selected.Id -eq $selected) 'Saved selection'
            Invoke-Dialog $picker $picker.FindName('Manage') {
                param($manager)
                $rows = $manager.FindName('Rows')
                Test-Condition ($rows.Children.Count -eq $variantCount) 'Manager variants'
                $row = $rows.Children[[Array]::IndexOf($library.Themes, $library.Selected)]
                Invoke-Click $row.FindName('Export')
                foreach ($name in 'Single','Together','Split') {
                    Test-Condition $manager.FindName($name).IsVisible "Missing $name export"
                }
                Send-Key $manager Escape
                Invoke-Click $row.FindName('Request')
                Test-Condition (!$rows.IsEnabled -and $manager.FindName('Prompt').Text.Contains('JAM Themes.json') -and $manager.FindName('Prompt').Text.Contains('System Default')) 'Removal confirmation'
                Send-Key $manager Escape
                Test-Condition ($rows.IsEnabled -and $library.Themes.Length -eq $variantCount) 'Cancel removal'
                Invoke-Click $row.FindName('Request')
                Invoke-Click $manager.FindName('Remove')
                Test-Condition (!$library.Selected -and $rows.Children.Count -eq ($variantCount - 1)) 'Remove active'
                Invoke-Click $manager.FindName('Dismiss')
            }
            Wait-Layout $picker
            Test-Condition (!$cards[1].FindName('Switch').IsVisible -and $system.IsChecked) 'Unpaired card'
            Invoke-Click $cards[1].FindName('Option')
            Test-Condition ($library.SelectionLabel -eq 'Apple') 'Unpaired label'
            Invoke-Click $picker.FindName('Done')
        }
        Invoke-Click $toggle
        Test-Condition (!$library.Selected -and $library.Mode -ne 'System') 'Unpaired toggle'
        $toggle.RaiseEvent($right)
        Test-Condition ($passwordBox.Password -eq 'fixture' -and $userBox.Text -eq 'example' -and !(Test-Path -LiteralPath (Get-SettingsPath))) 'Connection changed'
    } finally { $window.Close() }
}

try {
    $env:LOCALAPPDATA = $fixture
    if (!$Capture) {
        . (Join-Path $PSScriptRoot 'theme_fixture.ps1')
        $distribution = Join-Path $fixture 'portable'
        $appFolder = New-TestApp $appFolder $distribution
    }
    $sourceCatalog = [IO.File]::ReadAllText((Join-Path $appFolder 'assets\JAM Themes.json')) | ConvertFrom-Json
    $variantCount = $sourceCatalog.themes.Count
    $env:PIA_QB_SELF = Join-Path $distribution 'PIA to qB Port.bat'
    $platformSource = [IO.File]::ReadAllText((Join-Path $appFolder 'windows.ps1'))
    $core = [IO.File]::ReadAllText((Join-Path $appFolder 'monitor.ps1'))
    $marker = $core.IndexOf('# Run launcher')
    Test-Condition ($marker -gt 0 -and $platformSource.Contains('[void]$window.ShowDialog()')) 'Missing fixture entry point'
    . ([scriptblock]::Create($platformSource.Replace('[void]$window.ShowDialog()', 'Inspect-Settings')))
    . ([scriptblock]::Create($core.Substring(0, $marker)))
    $reopen = $false
    [void](Show-WebUISettings)
    if (!$Capture) {
        # Change just the external JSON between openings in the same PowerShell process.
        $sourceCatalog.themes += @(New-TestPair 'Willow')
        $variantCount = $sourceCatalog.themes.Count
        [IO.File]::WriteAllText((Join-Path $appFolder 'assets\JAM Themes.json'), (ConvertTo-Json $sourceCatalog -Depth 10))
        $reopen = $true
        [void](Show-WebUISettings)
    }
    Write-Output 'Offline WPF settings, picker and manager checks passed.'
} finally {
    $env:LOCALAPPDATA = $originalLocal
    $env:PIA_QB_SELF = $originalLauncher
    if ((Split-Path -Parent $fixture) -eq [IO.Path]::GetTempPath().TrimEnd('\') -and
        (Split-Path -Leaf $fixture) -match '^pia-picker-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
