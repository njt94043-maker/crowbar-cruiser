# Puts a new Crowbar Cruiser release on the PUBLIC releases repository named in public\config.js.
# The landing page picks it up by itself; nothing on the page needs editing.
#
#   release.ps1 -Apk <file.apk> -NotesFile <notes.txt> -Videos <folder>             dry run: says what it would do
#   release.ps1 -Apk <file.apk> -NotesFile <notes.txt> -Videos <folder> -Publish    really creates the release
#
# -Videos         folder with promo-60s, promo-30s, spoiler-1 to 8, credits and credits-shimmer-drop (.mp4), made from this very version
#
# -Version        only needed if it cannot be read from the APK
# -Sdk            Android SDK folder, if ANDROID_HOME is not set
# -AllowDebugKey  publish an APK signed with the Android debug key (see README before using it)
# Never logs in anywhere: it uses whatever "gh auth status" already has, and only with -Publish.
param(
    [Parameter(Mandatory = $true)][string]$Apk,
    [string]$NotesFile = '',
    [string]$Videos = '',
    [string]$Version = '',
    [string]$Sdk = '',
    [switch]$AllowDebugKey,
    [switch]$Publish
)
$ErrorActionPreference = 'Stop'
$site = Split-Path $PSScriptRoot -Parent
$problems = @()

if (-not (Test-Path -LiteralPath $Apk -PathType Leaf)) { Write-Host "FAILED: no file at $Apk"; exit 1 }
if ($Apk -notmatch '\.apk$') { Write-Host 'FAILED: that is not an .apk file'; exit 1 }
$Apk = (Resolve-Path -LiteralPath $Apk).Path

$repo = ''
$config = Get-Content -Raw -LiteralPath (Join-Path $site 'public\config.js')
if ($config -match "(?m)^\s*repo:\s*'([\w-]+/[\w.-]+)'") { $repo = $Matches[1] }
else { $problems += 'no repo set in public\config.js' }

function Find-BuildTool([string]$name) {
    $roots = @($Sdk, $env:ANDROID_HOME, $env:ANDROID_SDK_ROOT)
    if ($env:LOCALAPPDATA) { $roots += Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
    foreach ($root in $roots) {
        if (-not $root -or -not (Test-Path (Join-Path $root 'build-tools'))) { continue }
        $hit = Get-ChildItem (Join-Path $root 'build-tools') -Directory |
            Sort-Object { [version]($_.Name -replace '[^\d.].*$', '') } -Descending |
            ForEach-Object { Join-Path $_.FullName $name } | Where-Object { Test-Path $_ } | Select-Object -First 1
        if ($hit) { return $hit }
    }
    return $null
}

if (-not $Version) {
    $aapt = Find-BuildTool 'aapt2.exe'
    if ($aapt) {
        $ErrorActionPreference = 'Continue'
        $badging = (& $aapt dump badging $Apk 2>$null) -join "`n"
        $ErrorActionPreference = 'Stop'
        if ($badging -match "versionName='([^']+)'") { $Version = $Matches[1] }
    }
}
if ($Version -notmatch '^\d+(\.\d+){1,3}$') { Write-Host 'FAILED: give the version, for example -Version 2.7.0'; exit 1 }

# Updates only install over the top if every release is signed with the same key.
$signer = ''; $signerName = ''
$apksigner = Find-BuildTool 'apksigner.bat'
if ($apksigner) {
    $ErrorActionPreference = 'Continue'
    $certs = (& $apksigner verify --min-sdk-version 26 --print-certs $Apk 2>$null) -join "`n"
    $verified = $LASTEXITCODE -eq 0
    $ErrorActionPreference = 'Stop'
    if ($verified -and $certs -match 'SHA-256 digest:\s*([0-9a-f]{64})') { $signer = $Matches[1] }
    if ($verified -and $certs -match 'certificate DN:\s*(.+)') { $signerName = $Matches[1].Trim() }
}
$pinFile = Join-Path $PSScriptRoot 'signer.sha256'
if (-not $signer) { $problems += 'the APK signature could not be checked (no apksigner, or not signed)' }
elseif (Test-Path $pinFile) {
    if ((Get-Content -Raw $pinFile).Trim() -ne $signer) { $problems += 'signed with a DIFFERENT key from the last release: it would not install over it' }
}
if ($signerName -match 'CN=Android Debug' -and -not $AllowDebugKey) { $problems += 'signed with the Android debug key (-AllowDebugKey if that is meant)' }

$notes = ''
if ($NotesFile -and (Test-Path -LiteralPath $NotesFile)) { $notes = [string](Get-Content -Raw -Encoding UTF8 -LiteralPath $NotesFile) }
if (-not $notes.Trim()) { $problems += 'no release notes (-NotesFile)' }

# The videos belong to the release: all of them, or it does not go out.
$films = @()
foreach ($name in @('promo-60s', 'promo-30s') + (1..8 | ForEach-Object { "spoiler-$_" }) + @('credits', 'credits-shimmer-drop')) {
    $film = if ($Videos) { Join-Path $Videos "$name.mp4" } else { '' }
    if (-not $film -or -not (Test-Path -LiteralPath $film -PathType Leaf)) { $problems += "no video $name.mp4 (-Videos)" }
    elseif ((Get-Item -LiteralPath $film).Length -lt 100000) { $problems += "$name.mp4 is empty or broken" }
    else { $films += (Resolve-Path -LiteralPath $film).Path }
}
$promo = if ($films) { $films | Where-Object { (Split-Path $_ -Leaf) -eq 'promo-60s.mp4' } } else { $null }
if ($promo -and (Get-Item -LiteralPath $promo).Length -gt 90MB) { $problems += 'promo-60s.mp4 is too big for the page (90 MB at most)' }

$hash = (Get-FileHash -LiteralPath $Apk -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item -LiteralPath $Apk).Length
$asset = "CrowbarCruiser-$Version.apk"
$about = @(
    'A hobby experiment, made with AI for fun: the code, 3D models, music, pictures and sounds.',
    'Not made with AI: Adam Thomas''s guitar on the song Shimmer Drop (remixed with Google Flow Music), the lettering (Big Shoulders fonts, SIL Open Font Licence) and two free Pixabay samples in the skid sounds.',
    'Skid sound samples from Pixabay: "Rubber Tire Screech 7" by floraphonic and "Wet Squelch Impact" by Universfield.',
    'I wanted to see what would come out, and carried on because it was fun. It is free and there is nothing to sell. The ideas are inspired by a handful of games I enjoy. It is not meant to be a copy of anyone''s work. If something here looks too close to something of yours, tell me with the feedback form on the download page.'
) -join "`n"
$body = "$($notes.Trim())`n`n$about`n`nSHA-256: $hash`n"

Write-Host "Repository : $(if ($repo) { $repo } else { '(not set)' })"
Write-Host "Release    : v$Version, titled 'Crowbar Cruiser $Version', marked latest"
Write-Host "File       : $asset ($([math]::Round($size / 1e6)) MB)"
Write-Host "SHA-256    : $hash"
Write-Host "Signer     : $(if ($signer) { "$signer ($signerName)" } else { '(unknown)' })"
Write-Host "Videos     : $($films.Count) of 12, $([math]::Round((($films | ForEach-Object { (Get-Item -LiteralPath $_).Length }) | Measure-Object -Sum).Sum / 1e6)) MB"
Write-Host '--- notes ---'
Write-Host $body

if (-not $Publish) {
    Write-Host 'DRY RUN: nothing was created or uploaded.'
    foreach ($p in $problems) { Write-Host "Would refuse to publish: $p" }
    exit 0
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { $problems += 'the GitHub CLI (gh) is not installed' }
if ($problems.Count) { foreach ($p in $problems) { Write-Host "REFUSED: $p" }; exit 2 }
$visibility = (& gh repo view $repo --json visibility --jq .visibility)
if ($LASTEXITCODE -ne 0 -or "$visibility".Trim() -ne 'PUBLIC') { Write-Host "REFUSED: $repo cannot be seen or is not public"; exit 2 }

$stage = Join-Path ([IO.Path]::GetTempPath()) ('rr-release-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    Copy-Item -LiteralPath $Apk -Destination (Join-Path $stage $asset)
    [IO.File]::WriteAllText((Join-Path $stage 'notes.txt'), $body, (New-Object Text.UTF8Encoding $false))
    & gh release create "v$Version" (Join-Path $stage $asset) @films --repo $repo --title "Crowbar Cruiser $Version" --notes-file (Join-Path $stage 'notes.txt') --latest
    if ($LASTEXITCODE -ne 0) { Write-Host 'FAILED: gh did not create the release'; exit 1 }
    $pageVideo = Join-Path $site 'public\video'
    New-Item -ItemType Directory -Force -Path $pageVideo | Out-Null
    Copy-Item -LiteralPath $promo -Destination (Join-Path $pageVideo "promo-$Version.mp4")
    Set-Content -LiteralPath $pinFile -Value $signer -Encoding ascii
    Write-Host "Published. Commit public\video\promo-$Version.mp4 so the page shows the promo, and $pinFile so the next release is checked against this key."
}
finally { Remove-Item -Recurse -Force -LiteralPath $stage }
