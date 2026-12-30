# Isolated Windows PowerShell 5.1 tests. No connection settings or live services.
param([string]$Exports)
$ErrorActionPreference = 'Stop'
$base = if ($env:PIA_QB_TEST_DIST) { $env:PIA_QB_TEST_DIST } else { Join-Path $PSScriptRoot '..\src' }
$app = Join-Path $base app
. (Join-Path $PSScriptRoot 'theme_fixture.ps1')
$root = [IO.Directory]::CreateDirectory((Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid()))).FullName
function Assert-ThemeResult($value, [string]$message) {
    if (!$value) { throw $message }
}
function Open-TestLibrary { [Pia.PaletteLibrary]::new($root, $bundle) }
function Read-TestJson($file) { [IO.File]::ReadAllText($file) | ConvertFrom-Json }
function Save-TestJson($file, $data) {
    [IO.File]::WriteAllText($file, (ConvertTo-Json -InputObject $data -Compress -Depth 15))
}

function Test-IndependentFiles($root) {
    $folder = [IO.Directory]::CreateDirectory((Join-Path $root 'appearance-v1')).FullName
    $personal = Join-Path $folder 'User Themes.json'
    $obsolete = Join-Path $folder 'color-themes.json'
    $incoming = Join-Path $root 'import.json'
    Save-TestJson $obsolete @{themes=@(New-TestPair 'Obsolete')}
    $old = (Get-FileHash $obsolete).Hash
    $defaults = @(foreach ($name in 'E','B','A','C','D') { New-TestPair $name })
    $catalog = @{themes=$defaults; vendor='default'}
    Save-TestJson $bundle $catalog
    $baseline = (Get-FileHash $bundle).Hash
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Themes.Length -eq 10 -and $lib.Themes[0].Name -eq 'A') 'Fresh catalog'
    Assert-ThemeResult ($lib.Import($bundle) -like 'Skipped 10*' -and !(Test-Path $personal)) 'Copied defaults'
    [IO.File]::WriteAllText($incoming, 'invalid')
    Assert-ThemeResult ($lib.Import($incoming) -like 'Could not*' -and !(Test-Path $personal)) 'Early creation'
    $mine = @(New-TestPair 'Private') + @((New-TestPair 'Solo')[0])
    $mine[2].name = 'A'
    Save-TestJson $incoming @{themes=$mine}
    $stale = Open-TestLibrary
    Assert-ThemeResult ($lib.Import($incoming) -like 'Added 3*' -and $lib.Themes.Length -eq 13) 'Ten plus three'
    Assert-ThemeResult ($stale.Import($incoming) -like '*changed on disk*') 'Concurrent creation'
    Assert-ThemeResult ((Get-FileHash $bundle).Hash -eq $baseline -and (Read-TestJson $personal).themes.Count -eq 3) 'Import changed defaults'
    $lib.Select('PRIVATE-DARK')
    $unchanged = (Get-FileHash $personal).Hash
    $stale = Open-TestLibrary
    foreach ($id in 'A-light','A-dark') {
        Assert-ThemeResult ($lib.Remove($id) -eq 'Theme removed.') 'Default removal'
    }
    Assert-ThemeResult ($stale.Remove('B-dark') -like '*changed on disk*') 'Stale default removal'
    $saved = Read-TestJson $bundle
    Assert-ThemeResult ($saved.themes.Count -eq 8 -and $saved.vendor -eq 'default' -and
        $saved.Source -ceq 'https://github.com/JramJAM' -and (Get-FileHash $personal).Hash -eq $unchanged) 'Wrong owner'
    Save-TestJson $bundle @{themes=(@(New-TestPair 'Y') + @(New-TestPair 'Z'))}
    $lib.Reload()
    Assert-ThemeResult ($lib.Themes.Length -eq 7 -and 'A-light' -notin $lib.Themes.Id -and $lib.Selected.Id -eq 'Private-dark') 'Four plus three'
    Save-TestJson $bundle $catalog
    $lib.Reload()
    Assert-ThemeResult ($lib.Themes.Length -eq 13 -and 'A-dark' -in $lib.Themes.Id) 'Restored file'
    $defaults[0].name = 'Changed'
    $defaults[0].swatches.s1 = '#abcdef'
    Save-TestJson $bundle $catalog
    $lib.Reload()
    $renamed = $lib.Themes | Where-Object Name -eq 'Changed'
    Assert-ThemeResult ($renamed.Swatch('s1') -ceq '#abcdef') 'Changed name and color'
    [IO.File]::SetAttributes($bundle, [IO.FileAttributes]::ReadOnly)
    try {
        Assert-ThemeResult ($lib.Remove('E-light') -like '*read-only*' -and $lib.Themes.Length -eq 13) 'Read-only default removed'
    } finally { [IO.File]::SetAttributes($bundle, [IO.FileAttributes]::Normal) }

    $stale = Open-TestLibrary
    $override = (New-TestPair 'A')[0]
    $override.id = 'a-LIGHT'
    $override.name = 'Personal override'
    Save-TestJson $incoming $override
    Assert-ThemeResult ($lib.Import($incoming) -like 'Added 1*' -and $lib.Themes.Length -eq 13) 'Personal collision'
    Assert-ThemeResult ($stale.Remove('A-light') -like '*changed on disk*') 'Stale ownership'
    Assert-ThemeResult ($lib.Remove('a-light') -eq 'Theme removed.' -and 'A-light' -cin $lib.Themes.Id) 'Hidden default not restored'
    foreach ($state in 'empty','corrupt','missing') {
        if ($state -eq 'empty') { Save-TestJson $bundle @{themes=@()} }
        if ($state -eq 'corrupt') { [IO.File]::WriteAllText($bundle,'invalid') }
        if ($state -eq 'missing') { [IO.File]::Delete($bundle) }
        $lib.Reload()
        Assert-ThemeResult ($lib.Themes.Length -eq 3 -and $lib.Selected.Id -eq 'Private-dark') 'Personal selection lost'
    }
    Assert-ThemeResult ($lib.Export($null,'all',$bundle) -like 'Could not*') 'Missing default file recreated by export'
    Assert-ThemeResult ($lib.Import($incoming) -like 'Added 1*' -and !(Test-Path $bundle)) 'Import without JAM'
    foreach ($theme in $lib.Themes) { $null = $lib.Remove($theme.Id) }
    Assert-ThemeResult ((Read-TestJson $personal).themes.Count -eq 0) 'Empty personal file'
    [IO.File]::WriteAllText($personal,'invalid')
    Save-TestJson $bundle @{themes=@(New-TestPair 'Last')}
    $lib.Reload()
    Assert-ThemeResult ($lib.Warning -and $lib.Themes.Length -eq 2) 'Broken personal file hid defaults'
    foreach ($theme in $lib.Themes) { $null = $lib.Remove($theme.Id) }
    Assert-ThemeResult ((Read-TestJson $bundle).themes.Count -eq 0 -and [IO.File]::ReadAllText($personal) -ceq 'invalid') 'Empty JAM file'
    [IO.File]::Delete($bundle)
    [IO.File]::Delete($personal)
    $lib.Reload()
    $lib.Switch('Light')
    Assert-ThemeResult (!$lib.Themes.Length -and (Open-TestLibrary).Mode -eq 'Light' -and !(Test-Path $personal) -and
        !(Test-Path $bundle) -and (Get-FileHash $obsolete).Hash -eq $old) 'Missing sources or obsolete storage'
}
try {
    $shipped = Join-Path $app 'assets\JAM Themes.json'
    $testApp = New-TestApp $app (Join-Path $root 'portable')
    Add-Type -LiteralPath (Join-Path $testApp 'Palettes.cs')
    $live = [Pia.PaletteLibrary]::new((Join-Path $root 'distribution'), $shipped)
    Assert-ThemeResult (!$live.Warning -and $live.Themes.Length -eq (Read-TestJson $shipped).themes.Count) 'Packaged collection'
    $bundle = Join-Path $testApp 'assets\JAM Themes.json'
    $defaults = (Read-TestJson $bundle).themes
    if (!$Exports) { $Exports = Join-Path $root 'exports' }
    $Exports = [IO.Directory]::CreateDirectory($Exports).FullName
    $legacy = Join-Path $root 'color-themes.json'
    $oldChoice = Join-Path $root 'appearance.dat'
    $connection = Join-Path $root 'settings.dat'
    $legacyTheme = (Read-TestJson $bundle).themes[0]
    $legacyTheme.id = 'before'
    $legacyTheme.name = 'Previous import'
    Save-TestJson $legacy @{themes=@($legacyTheme)}
    $saved = [IO.File]::ReadAllText($legacy)
    [IO.File]::WriteAllText($oldChoice, 'theme:before')
    [IO.File]::WriteAllText($connection, 'unrelated fixture')
    $lib = Open-TestLibrary
    $library = Join-Path $root 'appearance-v1\User Themes.json'
    $preference = Join-Path $root 'appearance-v1\appearance.dat'
    Assert-ThemeResult (!$lib.Warning -and $lib.SelectionLabel -ceq 'System Default') 'Legacy choice retained'
    Assert-ThemeResult (!(Test-Path $library) -and !(Compare-Object $lib.Themes.Id $defaults.id)) 'Wrong first library'
    $cards = $lib.CreatePreviews($false, $null)
    Assert-ThemeResult ($lib.Themes.Length -eq $defaults.Count -and $cards.Length -eq ($defaults.Count / 2) -and $cards[0].Current.Name -eq 'Apple') 'Pair count or sort'
    foreach ($card in $cards) {
        Assert-ThemeResult (!$card.Current.Dark -and $card.Alternate.Dark) 'Missing light/dark partner'
    }
    $cards[0].Toggle()
    Assert-ThemeResult ($cards[0].Current.Dark -and !$lib.Selected) 'Preview applied a theme'
    Assert-ThemeResult ($lib.CreatePreviews($false, $cards)[0].Current.Dark) 'Preview lost on refresh'
    Assert-ThemeResult (!$lib.CreatePreviews($false, $null)[0].Current.Dark) 'Preview survived closing picker'
    $lib.Select($cards[0].Current.Id)
    Assert-ThemeResult ((Open-TestLibrary).SelectionLabel -ceq 'Apple (Dark)') 'Selection did not persist'
    $lib.ToggleAppearance($true, $false)
    Assert-ThemeResult ($lib.SelectionLabel -ceq 'Apple (Light)') 'Did not switch to linked theme'
    $lib.ToggleAppearance($false, $true)
    $lib.ToggleAppearance($false, $false)
    Assert-ThemeResult ((Open-TestLibrary).Mode -ceq 'Dark') 'Manual mode did not persist'
    $lib.ToggleAppearance($true, $true)
    Assert-ThemeResult ((Open-TestLibrary).Mode -ceq 'System') 'Reset did not persist'

    # Collection extensions belong to the destination. Theme extensions travel with a theme.
    $original = Join-Path $root 'original.json'
    Copy-Item -LiteralPath $bundle -Destination $original
    Save-TestJson $library @{themes=@()}
    $raw = [IO.File]::ReadAllText($library).Replace('"themes":', '"extra":{"Source":"keep","value":1.1234567890123456789},"themes":')
    [IO.File]::WriteAllText($library, $raw)
    $lib = Open-TestLibrary
    $stale = Open-TestLibrary
    $single = Join-Path $root 'input.json'
    $legacyTheme.id = 'custom'
    $legacyTheme.name = 'Test theme'
    $legacyTheme.PSObject.Properties.Remove('scrimOpacity')
    $legacyTheme.pairedThemeId = 'Missing'
    $legacyTheme | Add-Member -NotePropertyMembers @{schemaVersion=2; sourceOrder=3; treatments=@{hover='old'; other='keep'; scrimOpacity=0}}
    Save-TestJson $single $legacyTheme
    $inputHash = (Get-FileHash $single).Hash
    Assert-ThemeResult ($lib.Import($single) -like 'Added 1 theme*') 'Standalone import failed'
    Assert-ThemeResult ($lib.Import($single) -like 'Skipped 1*') 'Duplicate import changed library'
    Assert-ThemeResult ((Get-FileHash $single).Hash -eq $inputHash) 'Import altered the input'
    Assert-ThemeResult ($stale.Remove($stale.Themes[0].Id) -like '*changed on disk*') 'Conflict undetected'
    $lib.Select('CUSTOM')
    Assert-ThemeResult ($lib.Selected.Id -ceq 'custom' -and !$lib.Partner($lib.Selected) -and $lib.Selected.ScrimOpacity -eq 0) 'Unpaired theme'
    $lib.ToggleAppearance($false, $false)
    Assert-ThemeResult ($lib.Mode -ceq 'Dark' -and !$lib.Selected) 'Unpaired toggle failed'
    $lib.Select('custom')
    $other = $lib.Themes[0].Id
    $null = $lib.Remove($other)
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Themes.Length -eq $defaults.Count -and $lib.Selected.Id -ceq 'custom' -and $other -notin $lib.Themes.Id) 'Personal choice lost after removing a default'
    $item = (Read-TestJson $library).themes[-1]
    Assert-ThemeResult ($item.treatments.other -ceq 'keep' -and !$item.treatments.hover -and !$item.schemaVersion -and !$item.sourceOrder) 'Legacy treatment normalization'
    Assert-ThemeResult ([IO.File]::ReadAllText($library).Contains('1.1234567890123456789')) 'Metadata precision lost'
    $partner = $lib.Themes[0]
    Assert-ThemeResult (!$lib.Partner($partner)) 'Dangling link incorrectly paired'
    Assert-ThemeResult ($lib.Import($original) -eq "Added 1 theme. Skipped $($defaults.Count - 1) existing IDs.") 'Restore removed variant'
    Assert-ThemeResult ($lib.Partner($partner).Id -eq $other) 'Reciprocal pair not restored'
    $null = $lib.Export('custom','single',(Join-Path $Exports 'single.json'))
    $null = $lib.Export($partner.Id,'pair',(Join-Path $Exports 'pair.json'))
    $null = $lib.Export($partner.Id,'split',$Exports)
    $null = $lib.Export($null,'all',(Join-Path $Exports 'whole.json'))
    $files = @(Get-ChildItem -LiteralPath $Exports -Filter '*.json')
    Assert-ThemeResult ($files.Count -eq 5) 'Expected five files'
    foreach ($file in $files) {
        $json = Read-TestJson $file.FullName
        Assert-ThemeResult ($json.Source -ceq 'https://github.com/JramJAM') 'Missing source'
        if ($file.Name -ne 'Apple Dark.json') { Assert-ThemeResult ($json.extra.Source -ceq 'keep') 'Missing personal metadata' }
        else { Assert-ThemeResult (!$json.extra) 'Unrelated metadata in default export' }
    }
    $pair = Read-TestJson (Join-Path $Exports 'pair.json')
    Assert-ThemeResult (($pair.themes.appearance -join ',') -ceq 'light,dark') 'Pair order'
    $whole = Read-TestJson (Join-Path $Exports 'whole.json')
    Assert-ThemeResult (($whole.themes.id -join ',') -ceq ($lib.Themes.Id -join ',')) 'Whole collection was reordered'
    Assert-ThemeResult ($lib.Export($partner.Id,'split',$Exports) -like 'Could not*') 'Split overwrote files'
    Assert-ThemeResult ($lib.Export($partner.Id,'pair',$bundle) -like 'Could not*') 'Bundled themes overwritten'
    Assert-ThemeResult ($lib.Remove('custom') -like '*System Default*') 'Removal did not reset active theme'
    Assert-ThemeResult ((Open-TestLibrary).SelectionLabel -eq 'System Default') 'Removal did not persist'
    $good = [IO.File]::ReadAllText($single)
    $before = (Get-FileHash $library).Hash
    foreach ($invalid in @(
        '{"themes":[],"th\u0065mes":[]}', '{"extra":"\uD800","themes":[]}', '{"themes":[],"schemaVersion":"2"}',
        ('{"themes":[' + $good + ',' + $good.Replace('custom','CUSTOM') + ']}'),
        ('{"themes":[' + $good + ',{}]}'), $good.Replace('"light"', '"sepia"'),
        $good.Replace('"scrimOpacity":0','"scrimOpacity":1.0000000000000000001'),
        $good.Replace('"scrimOpacity":0','"scrimOpacity":-1e-500'),
        $good.Replace('"primaryText"', '"notPrimaryText"'), $good.Replace('#','?'), $good.Replace('"custom"','" custom"')
    )) {
        [IO.File]::WriteAllText($single, $invalid)
        Assert-ThemeResult ($lib.Import($single) -like 'Could not*') 'Accepted invalid theme'
    }
    Assert-ThemeResult ((Get-FileHash $library).Hash -eq $before) 'Failed import altered library'
    [IO.File]::WriteAllText($preference, 'theme:missing')
    $lib.Switch('Light')
    Assert-ThemeResult ($lib.Warning -and [IO.File]::ReadAllText($preference) -ceq 'theme:missing') 'Overwrote concurrent choice'
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Warning -and $lib.SelectionLabel -eq 'System Default') 'Missing selection fallback'
    [IO.File]::WriteAllText($library, 'unreadable')
    $lib = Open-TestLibrary
    $null = $lib.Import($bundle)
    Assert-ThemeResult ($lib.Warning -and [IO.File]::ReadAllText($library) -ceq 'unreadable') 'Damaged library overwritten'
    Assert-ThemeResult ([IO.File]::ReadAllText($legacy) -ceq $saved -and [IO.File]::ReadAllText($oldChoice) -ceq 'theme:before' -and
        [IO.File]::ReadAllText($connection) -ceq 'unrelated fixture') 'Original data changed'
    Test-IndependentFiles (Join-Path $root 'independent')
    Write-Output 'Windows external catalog, independent storage, preview, management and export passed.'
} finally {
    if ((Split-Path -Parent $root) -eq [IO.Path]::GetTempPath().TrimEnd('\') -and
        (Split-Path -Leaf $root) -match '^[a-f0-9-]{36}$') {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
