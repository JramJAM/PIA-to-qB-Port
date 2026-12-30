# Disposable test data only. Exercise paired and unpaired catalogs independently
# of the names, order, size and colors in the current distribution.
function New-TestPair([string]$name) {
    $roles = @{}
    $keys = 'appBackground navigationBackground surface alternateSurface elevatedSurface ' +
        'primaryText secondaryText navigationText disabledText decorativeBorder ' +
        'controlBorder selectedBorder focusIndicator navigationFocus primaryAction ' +
        'onPrimaryAction primaryHover onPrimaryHover primaryPressed onPrimaryPressed ' +
        'secondaryAction onSecondaryAction inputBackground inputText placeholder ' +
        'inputBorder selectedBackground selectedForeground linkText linkHover ' +
        'modalScrim graphicAccent successBackground successForeground warningBackground ' +
        'warningForeground errorBackground errorForeground informationBackground informationForeground'
    foreach ($key in $keys.Split(' ')) { $roles[$key] = 's' + (1 + $roles.Count % 5) }
    foreach ($mode in 'light', 'dark') {
        $other = if ($mode -eq 'light') { 'dark' } else { 'light' }
        $colors = @{}
        foreach ($i in 1..5) {
            $level = if ($mode -eq 'light') { 6 - $i } else { $i }
            $colors["s$i"] = '#{0:X6}' -f ($level * 0x282828)
        }
        [pscustomobject]@{id="$name-$mode"; name=$name; pairedThemeId="$name-$other"
            appearance=$mode; roles=$roles; swatches=$colors; scrimOpacity=0.34}
    }
}

function New-TestApp([string]$source, [string]$folder) {
    $target = Join-Path $folder 'app'
    [void][IO.Directory]::CreateDirectory((Join-Path $target 'assets'))
    foreach ($file in 'Palettes.cs','Picker.cs','Picker.xaml','Manager.xaml','windows.ps1','monitor.ps1','legacy-theme-ids.sha256') {
        Copy-Item -LiteralPath (Join-Path $source $file) -Destination $target
    }
    $items = @(New-TestPair 'Vanilla') + @(New-TestPair 'Apple')
    $json = ConvertTo-Json @{themes=$items} -Depth 10
    [IO.File]::WriteAllText((Join-Path $target 'assets\JAM Themes.json'), $json)
    return $target
}
