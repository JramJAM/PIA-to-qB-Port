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

function Test-ExternalCatalog($root) {
    # Run every restart against the same portable folder and compiled reader.
    $library = Join-Path $root 'appearance-v1\color-themes.json'
    $pref = Join-Path $root 'appearance-v1\appearance.dat'
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $library))
    $old = New-TestPair 'Old'
    # Original Strawberry IDs with generated test colors, including a missing half.
    $old[0].id = $old[1].pairedThemeId = '421d13b7-38d0-4e08-b97b-f294af775769'
    $old[1].id = $old[0].pairedThemeId = 'c4fe5895-fa42-44d0-bf1d-f25469ddeae5'
    $edited = $old[0].PSObject.Copy()
    $edited.name = 'Personal edit'
    $custom = (New-TestPair 'Personal')[0]
    Save-TestJson $library @{themes=@($edited,$custom); note=@{Source='local'}}
    [IO.File]::WriteAllText($pref, 'theme:Personal-light')
    $collision = $custom.PSObject.Copy()
    $collision.id = 'PERSONAL-LIGHT'
    $collision.name = 'Do not replace'
    $new = New-TestPair 'New'
    $expanded = @{themes=($old + @($collision) + $new); note='foreign'; piaOfferedThemeIds=@('invalid')}
    Save-TestJson $bundle $expanded
    $lib = Open-TestLibrary
    Assert-ThemeResult (!$lib.Warning -and ($lib.Themes.Name -join ',') -ceq 'Personal edit,Personal,New,New') 'Unmarked upgrade, edits or collision'
    Assert-ThemeResult ($lib.Selected.Id -ceq 'Personal-light' -and !$lib.Partner($lib.Themes[0])) 'Selection or partial pair'
    Assert-ThemeResult ($lib.Partner($lib.Themes[2]).Id -ceq 'New-dark') 'New pair not linked'
    $saved = Read-TestJson $library
    Assert-ThemeResult ($saved.note.Source -ceq 'local' -and $saved.piaOfferedThemeIds -and
        $saved.Source -ceq 'https://github.com/JramJAM') 'Missing history or metadata'
    $stamp = [IO.File]::GetLastWriteTimeUtc($library)
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Themes.Length -eq 4 -and [IO.File]::GetLastWriteTimeUtc($library) -eq $stamp) 'Unexpected rewrite on restart'

    $null = $lib.Remove('New-light')
    Save-TestJson $bundle @{themes=@()}
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Themes.Length -eq 3) 'Catalog shrink removed installed themes'
    $new[0].id = 'NEW-LIGHT'
    Save-TestJson $bundle $expanded
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Themes.Length -eq 3 -and !$lib.Partner($lib.Themes[2])) 'Removed half returned'
    $before = [IO.File]::ReadAllText($library)
    [IO.File]::Delete($bundle)
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Warning -and $lib.Selected.Name -eq 'Personal' -and
        [IO.File]::ReadAllText($library) -ceq $before) 'Missing catalog lost personal library'
    [IO.File]::WriteAllText($bundle, '{"themes":[{}]}')
    $lib = Open-TestLibrary
    Assert-ThemeResult ($lib.Warning -and $lib.Themes.Length -eq 3 -and
        [IO.File]::ReadAllText($library) -ceq $before) 'Malformed catalog changed profile'
    foreach ($theme in $lib.Themes) { $null = $lib.Remove($theme.Id) }
    Save-TestJson $bundle $expanded
    $lib = Open-TestLibrary
    Assert-ThemeResult (!$lib.Warning -and !$lib.Themes.Length) 'Cleared library repopulated'
    $expanded.themes += @(New-TestPair 'Later')
    Save-TestJson $bundle $expanded
    $lib = Open-TestLibrary
    Assert-ThemeResult (($lib.Themes.Id -join ',') -ceq 'Later-light,Later-dark') 'Restored catalog failed'

    Save-TestJson $library @{themes=@()}
    $lib = Open-TestLibrary
    Assert-ThemeResult (($lib.Themes.Id -join ',') -ceq 'PERSONAL-LIGHT,NEW-LIGHT,New-dark,Later-light,Later-dark') 'Unmarked empty migration'
    [IO.File]::WriteAllText($library, '{"themes":[],"piaOfferedThemeIds":[1]}')
    $lib = Open-TestLibrary
    $null = $lib.Import($bundle)
    Assert-ThemeResult ($lib.Warning -and [IO.File]::ReadAllText($library) -ceq '{"themes":[],"piaOfferedThemeIds":[1]}') 'Invalid history overwritten'
    $fresh = Join-Path $root 'fresh'
    [IO.File]::Delete($bundle)
    $lib = [Pia.PaletteLibrary]::new($fresh, $bundle)
    Assert-ThemeResult ($lib.Warning -and !$lib.Themes.Length) 'Embedded fallback used'
    Save-TestJson $bundle @{themes=$old}
    $lib = [Pia.PaletteLibrary]::new($fresh, $bundle)
    Assert-ThemeResult (!$lib.Warning -and $lib.Themes.Length -eq $old.Count) 'Fresh profile treated as legacy'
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
    $library = Join-Path $root 'appearance-v1\color-themes.json'
    $preference = Join-Path $root 'appearance-v1\appearance.dat'
    Assert-ThemeResult (!$lib.Warning -and $lib.SelectionLabel -ceq 'System Default') 'Legacy choice retained'
    Assert-ThemeResult ((($lib.Themes.Id) -join ',') -ceq ($defaults.id -join ',')) 'Wrong first library'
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
    Assert-ThemeResult ($lib.Themes.Length -eq $defaults.Count -and $lib.Selected.Id -ceq 'custom' -and $other -notin $lib.Themes.Id) 'Upgrade ran twice'
    $item = (Read-TestJson $library).themes[-1]
    Assert-ThemeResult ($item.treatments.other -ceq 'keep' -and !$item.treatments.hover -and !$item.schemaVersion -and !$item.sourceOrder) 'Legacy treatment normalization'
    Assert-ThemeResult ([IO.File]::ReadAllText($library).Contains('1.1234567890123456789')) 'Metadata precision lost'
    $partner = $lib.Themes[0]
    Assert-ThemeResult (!$lib.Partner($partner)) 'Dangling link incorrectly paired'
    Assert-ThemeResult ($lib.Import($bundle) -eq "Added 1 theme. Skipped $($defaults.Count - 1) existing IDs.") 'Restore removed variant'
    Assert-ThemeResult ($lib.Partner($partner).Id -eq $other) 'Reciprocal pair not restored'
    $null = $lib.Export('custom','single',(Join-Path $Exports 'single.json'))
    $null = $lib.Export($partner.Id,'pair',(Join-Path $Exports 'pair.json'))
    $null = $lib.Export($partner.Id,'split',$Exports)
    $null = $lib.Export($null,'all',(Join-Path $Exports 'whole.json'))
    $files = @(Get-ChildItem -LiteralPath $Exports -Filter '*.json')
    Assert-ThemeResult ($files.Count -eq 5) 'Expected five files'
    foreach ($file in $files) {
        $json = Read-TestJson $file.FullName
        Assert-ThemeResult (!$json.PSObject.Properties['piaOfferedThemeIds']) 'Private history exported'
        Assert-ThemeResult ($json.Source -ceq 'https://github.com/JramJAM' -and $json.extra.Source -ceq 'keep') 'Source or metadata missing'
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
    Test-ExternalCatalog (Join-Path $root 'upgrade')
    Write-Output 'Windows external catalog, storage, migration, preview, management and export passed.'
} finally {
    if ((Split-Path -Parent $root) -eq [IO.Path]::GetTempPath().TrimEnd('\') -and
        (Split-Path -Leaf $root) -match '^[a-f0-9-]{36}$') {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
