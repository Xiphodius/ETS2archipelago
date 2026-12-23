# Installs the ETS2 Archipelago world, the telemetry plugin and a settings file. Plain ASCII on purpose.
param([string]$ArchipelagoDir, [string]$GameDir, [switch]$KeepPlugin, [switch]$ReplacePlugin)
$ErrorActionPreference = 'Stop'
$files = $PSScriptRoot
$yamlName = 'Euro Truck Simulator 2.yaml'
$warnings = 0

function Write-Good($text) { Write-Host "  [OK] $text" -ForegroundColor Green }
function Write-Note($text) { Write-Host "  [!]  $text" -ForegroundColor Yellow; $script:warnings++ }
function Stop-Install($text) { Write-Host "  [X]  $text" -ForegroundColor Red; exit 1 }

function Find-Archipelago {
    $keys = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
            'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
            'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
    $found = @(Get-ItemProperty $keys -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like 'Archipelago*' -and $_.InstallLocation } |
        ForEach-Object { $_.InstallLocation })
    foreach ($dir in $found + "$env:ProgramData\Archipelago") {
        if (Test-Path -LiteralPath (Join-Path $dir 'ArchipelagoLauncher.exe')) { return $dir }
    }
}

function Find-Game {
    $steam = @()
    try { $steam += (Get-ItemProperty 'HKCU:\Software\Valve\Steam').SteamPath } catch {}
    try { $steam += (Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam').InstallPath } catch {}
    $steam += "${env:ProgramFiles(x86)}\Steam"
    $libraries = @($steam | Where-Object { $_ })
    foreach ($dir in $steam) {
        if (-not $dir) { continue }
        $vdf = Join-Path $dir 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches([IO.File]::ReadAllText($vdf), '"path"\s+"([^"]+)"')) {
                $libraries += $m.Groups[1].Value.Replace('\\', '\')
            }
        }
    }
    foreach ($dir in $libraries) {
        # Combine, not Join-Path: Join-Path fails on drives that are not connected.
        $game = [IO.Path]::Combine($dir, 'steamapps\common\Euro Truck Simulator 2')
        if ([IO.File]::Exists([IO.Path]::Combine($game, 'def.scs'))) { return $game }
    }
}

function Read-Folder($question, $mustContain) {
    while ($true) {
        $answer = "$(Read-Host "  $question (or press Enter to skip)")".Trim().Trim('"')
        if (-not $answer) { return $null }
        if ([IO.File]::Exists([IO.Path]::Combine($answer, $mustContain))) { return $answer }
        Write-Host "  That folder does not contain $mustContain, try again."
    }
}

Write-Host "`nETS2 Archipelago installer`n" -ForegroundColor Cyan
foreach ($name in 'ets2.apworld', 'scs-telemetry.dll', $yamlName) {
    if (-not (Test-Path -LiteralPath (Join-Path $files $name))) {
        Stop-Install "$name is missing. Extract the whole zip first, then run Install.bat from the extracted folder."
    }
}
if (Get-Process eurotrucks2 -ErrorAction SilentlyContinue) { Stop-Install 'Close Euro Truck Simulator 2 first, then run this again.' }
if (Get-Process Archipelago* -ErrorAction SilentlyContinue) { Stop-Install 'Close Archipelago (Launcher and clients) first, then run this again.' }

Write-Host 'Step 1: Archipelago'
if (-not $ArchipelagoDir) { $ArchipelagoDir = Find-Archipelago }
if (-not $ArchipelagoDir) {
    Write-Host '  Archipelago was not found. Get it from https://github.com/ArchipelagoMW/Archipelago/releases'
    $ArchipelagoDir = Read-Folder 'Already installed? Paste its folder' 'ArchipelagoLauncher.exe'
    if (-not $ArchipelagoDir) { Stop-Install 'Install Archipelago first, then run this again.' }
}
Write-Good "Found in $ArchipelagoDir"
# Archipelago keeps user files in the home folder when its own folder is read-only; do the same.
$target = $ArchipelagoDir
try {
    $probe = Join-Path $target 'ets2_write_test.tmp'
    [IO.File]::WriteAllText($probe, ''); [IO.File]::Delete($probe)
} catch { $target = Join-Path $env:USERPROFILE 'Archipelago' }
foreach ($dir in 'custom_worlds', 'Players') { New-Item -ItemType Directory -Force (Join-Path $target $dir) | Out-Null }
Copy-Item -LiteralPath (Join-Path $files 'ets2.apworld') (Join-Path $target 'custom_worlds\ets2.apworld') -Force
Write-Good 'ETS2 world installed'

Write-Host "`nStep 2: Euro Truck Simulator 2"
if (-not $GameDir) { $GameDir = Find-Game }
if (-not $GameDir) {
    Write-Host '  The game was not found through Steam.'
    $GameDir = Read-Folder 'Paste the folder of Euro Truck Simulator 2' 'def.scs'
}
if ($GameDir) {
    Write-Good "Found in $GameDir"
    $plugins = Join-Path $GameDir 'bin\win_x64\plugins'
    $new = Join-Path $files 'scs-telemetry.dll'
    $old = Join-Path $plugins 'scs-telemetry.dll'
    $copy = $true
    if (Test-Path -LiteralPath $old) {
        if ((Get-FileHash -LiteralPath $old).Hash -eq (Get-FileHash -LiteralPath $new).Hash) {
            $copy = $false
            Write-Good 'Telemetry plugin was already installed'
        } else {
            Write-Host '  Another version of the telemetry plugin is already installed, maybe by a different tool.'
            if ($KeepPlugin) { $copy = $false }
            elseif (-not $ReplacePlugin) { $copy = "$(Read-Host '  Replace it? A backup is kept. (y/n)')" -match '^\s*y' }
            if ($copy) { Copy-Item -LiteralPath $old "$old.backup" -Force }
            else { Write-Note 'Kept the existing plugin. If the client does not see your deliveries, run this again and replace it.' }
        }
    }
    if ($copy) {
        try {
            New-Item -ItemType Directory -Force $plugins | Out-Null
            Copy-Item -LiteralPath $new $old -Force
            Write-Good 'Telemetry plugin installed'
        } catch { Write-Note "Could not write to $plugins. Right-click Install.bat, choose 'Run as administrator' and try again." }
    }
} else { Write-Note 'Game skipped: copy scs-telemetry.dll by hand (see the manual).' }

Write-Host "`nStep 3: Your settings file"
$yaml = Join-Path $target "Players\$yamlName"
if (Test-Path -LiteralPath $yaml) { Write-Good 'You already have a settings file, so it was left alone' }
else {
    $text = [IO.File]::ReadAllText((Join-Path $files $yamlName))
    if ($GameDir) {
        # A map DLC only counts when its archive is in the game folder.
        $dlcs = [ordered]@{
            'Going East!' = 'east'; 'Scandinavia' = 'north'; 'Vive la France!' = 'fr'; 'Italia' = 'it'
            'Beyond the Baltic Sea' = 'balt'; 'Road to the Black Sea' = 'balkan_e'; 'Iberia' = 'iberia'
            'West Balkans' = 'balkan_w'; 'Greece' = 'greece'; 'Nordic Horizons' = 'polar'; 'Iceland' = 'iceland'
            'Krone Trailer Pack' = 'krone'; 'Feldbinder Trailer Pack' = 'feldbinder'
        }
        $have = @()
        foreach ($name in $dlcs.Keys) {
            if (Test-Path -LiteralPath (Join-Path $GameDir "dlc_$($dlcs[$name]).scs")) { $have += $name }
            else { $text = [regex]::Replace($text, "(?m)^    - $([regex]::Escape($name))[^\r\n]*\r?\n", '') }
        }
        if (-not $have) { $text = [regex]::Replace($text, '(?m)^  map_dlcs:', '  map_dlcs: []') }
        Write-Good ('Map DLCs found: ' + $(if ($have) { $have -join ', ' } else { 'none' }))
    } else { Write-Note 'Open the settings file and remove the map DLCs you do not own.' }
    [IO.File]::WriteAllText($yaml, $text)
    Write-Good "Created $yaml"
}

Write-Host "`nDone$(if ($warnings) { ", but read the yellow lines above" })." -ForegroundColor Cyan
Write-Host @"

What to do next (details in "Installation manual.html"):
  1. Open the settings file above in Notepad and change "name" to your own name.
  2. Archipelago Launcher -> Generate, then host the game.
  3. Archipelago Launcher -> Euro Truck Simulator 2 Client -> connect.
  4. Start ETS2 and turn on the "Archipelago Permits" mod in the Mod Manager.
"@
exit 0
