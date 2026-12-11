# =============================================================================
# aggregate-txt.ps1  --  Build the translation workbench under localization\
#
#   Layout produced (textures / audio / config / docs are always skipped):
#
#     localization\strings\*.strings.txt        RAW recovered English pool (one canonical copy)
#
#     localization\txt\ENG\System\*.int         English native UI/class text (baseline)
#     localization\txt\ENG\MapsLocalized\*.int  ENGLISH BASELINE units per map (cleaned from pool)
#     localization\txt\FR\System\*.frt          French reference (UI/class)
#     localization\txt\FR\MapsLocalized\*.frt   French reference (level text, keyed schema)
#     localization\txt\CHS\System\*.chs         Chinese target (English-seeded placeholder)
#     localization\txt\CHS\MapsLocalized\*.chs  "<English unit> =>" lines; fill Chinese after =>
#
#   NOTE: The FR-key SCHEMA needed to build a loadable patch still lives in the
#   patch folders (Renewal_1.5.3_ENG\MapsLocalized\int, Renewal_1.5.3_CHS\MapsLocalized\chs).
#   There is NO reliable per-key English (the .sac carries no FR key names), so the
#   workbench is re-baselined onto ENGLISH translation UNITS, not FR keys.
#
#   READ-ONLY w.r.t. game / base / FR / ENG / CHS.  WRITES only under localization\.
# =============================================================================
. (Join-Path $PSScriptRoot 'undying_lib.ps1')

$ErrorActionPreference = 'Stop'
$txtRoot   = $script:LocTxt
$locStrings = Join-Path $script:LocRoot 'strings'
$log = Join-Path $txtRoot '_MANIFEST.txt'
function M($s){ Write-Host $s; Add-Content -Path $log -Value $s -Encoding ASCII }

# reset
New-Item -ItemType Directory -Force -Path $txtRoot | Out-Null
Set-Content -Path $log -Value ("CBU localization workbench (ENGLISH baseline)  " + (Get-Date -Format 's')) -Encoding ASCII
foreach ($lang in 'ENG','FR','CHS') {
    $p = Join-Path $txtRoot $lang
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $p | Out-Null
}
if (Test-Path $locStrings) { Remove-Item $locStrings -Recurse -Force }
New-Item -ItemType Directory -Force -Path $locStrings | Out-Null

function CopySet($srcGlob, $dstDir, [ref]$cnt) {
    if (-not (Test-Path $srcGlob)) { return }
    New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
    $items = @(Get-ChildItem $srcGlob)
    foreach ($it in $items) { Copy-Item $it.FullName $dstDir -Force }
    $cnt.Value += $items.Count
}

# Cleaned English translation units from a raw pool file (drops noise like 'D8nnD OhC').
function Get-EnglishUnits($poolPath) {
    $out = @()
    if (-not (Test-Path $poolPath)) { return ,$out }
    $seen = @{}
    foreach ($ln in (Get-Content -LiteralPath $poolPath -Encoding ASCII)) {
        if ($ln -match '^\s*#') { continue }
        $s = $ln.Trim()
        if ($s.Length -lt 4 -or $s.Length -gt 240) { continue }
        if ($s -notmatch ' ') { continue }                 # multi-word only
        if ($s -match '[^\x20-\x7E]') { continue }         # pure printable ASCII
        if ($s -cnotmatch '[a-z]{3,}') { continue }        # must contain a real lowercase word (case-sensitive)
        $k = $s.ToLower()
        if ($seen.ContainsKey($k)) { continue }
        $seen[$k] = 1
        $out += $s
    }
    return ,$out
}

# -----------------------------------------------------------------------------
# localization\strings  = RAW pool (canonical single copy, from ENG build output)
# -----------------------------------------------------------------------------
$rs = 0
CopySet (Join-Path $script:RootENG 'MapsLocalized\strings\*.strings.txt') $locStrings ([ref]$rs)
M ("[strings] raw recovered English pool -> localization\strings  ({0} files)" -f $rs)

# canonical map name set = FR level files
$frMapDir = Join-Path $script:RootFR 'MapsLocalized\frt'
$mapNames = @(Get-ChildItem $frMapDir -Filter *.frt -EA SilentlyContinue | %{ $_.BaseName })

# -----------------------------------------------------------------------------
# ENG : System (English native) + MapsLocalized (English baseline units)
# -----------------------------------------------------------------------------
$eSys = 0
CopySet (Join-Path $script:RootENG 'System\*.int') (Join-Path $txtRoot 'ENG\System') ([ref]$eSys)
$have = @{}; Get-ChildItem (Join-Path $txtRoot 'ENG\System') -Filter *.int -EA SilentlyContinue | %{ $have[$_.BaseName.ToLower()] = 1 }
$baseOnly = @()
foreach ($b in (Get-ChildItem (Join-Path $script:RootBase 'System') -Filter *.int -EA SilentlyContinue)) {
    if (-not $have.ContainsKey($b.BaseName.ToLower())) { Copy-Item $b.FullName (Join-Path $txtRoot 'ENG\System') -Force; $baseOnly += $b.Name; $eSys++ }
}
New-Item -ItemType Directory -Force -Path (Join-Path $txtRoot 'ENG\MapsLocalized') | Out-Null
$eMap = 0; $eMapEmpty = @()
foreach ($name in $mapNames) {
    $units = Get-EnglishUnits (Join-Path $locStrings ($name + '.strings.txt'))
    $sb = New-Object Text.StringBuilder
    [void]$sb.AppendLine("# $name - ENGLISH BASELINE (cleaned from recovered .sac pool).")
    [void]$sb.AppendLine("# raw pool: localization\strings\$name.strings.txt | FR reference: txt\FR\MapsLocalized\$name.frt")
    [void]$sb.AppendLine("# loadable FR-key schema kept in: Renewal_1.5.3_ENG\MapsLocalized\int\$name.int")
    if ($units.Count -eq 0) { [void]$sb.AppendLine('# (no multi-word English recovered for this map)'); $eMapEmpty += $name }
    $i = 0
    foreach ($u in $units) { $i++; [void]$sb.AppendLine("[$i] $u") }
    Write-CpText (Join-Path $txtRoot ('ENG\MapsLocalized\' + $name + '.int')) $sb.ToString()
    $eMap++
}
M ("[ENG]  System={0} (base-only added: {1})  MapsLocalized(EN-baseline)={2}  emptyPool={3}" -f $eSys, (($baseOnly) -join ','), $eMap, $eMapEmpty.Count)

# -----------------------------------------------------------------------------
# FR : unchanged reference (System .frt + MapsLocalized .frt keyed)
# -----------------------------------------------------------------------------
$fSys = 0; $fMap = 0
CopySet (Join-Path $script:RootFR 'System\*.frt')            (Join-Path $txtRoot 'FR\System')        ([ref]$fSys)
CopySet (Join-Path $script:RootFR 'MapsLocalized\frt\*.frt') (Join-Path $txtRoot 'FR\MapsLocalized') ([ref]$fMap)
M ("[FR]   System={0}  MapsLocalized={1}" -f $fSys, $fMap)

# -----------------------------------------------------------------------------
# CHS : System (English-seeded placeholder) + MapsLocalized ("<EN unit> =>" to fill)
# -----------------------------------------------------------------------------
$cSys = 0
CopySet (Join-Path $script:RootCHS 'System\*.chs') (Join-Path $txtRoot 'CHS\System') ([ref]$cSys)
foreach ($bn in $baseOnly) {   # seed missing CHS with English base file
    $nm = [IO.Path]::GetFileNameWithoutExtension($bn) + '.chs'
    $dst = Join-Path (Join-Path $txtRoot 'CHS\System') $nm
    if (-not (Test-Path $dst)) { Copy-Item (Join-Path $script:RootBase ('System\' + $bn)) $dst -Force; $cSys++ }
}
New-Item -ItemType Directory -Force -Path (Join-Path $txtRoot 'CHS\MapsLocalized') | Out-Null
$cMap = 0
foreach ($name in $mapNames) {
    $units = Get-EnglishUnits (Join-Path $locStrings ($name + '.strings.txt'))
    $sb = New-Object Text.StringBuilder
    [void]$sb.AppendLine("# $name - CHS target. Type the Chinese translation AFTER '=>' on each line.")
    [void]$sb.AppendLine("# English baseline: txt\ENG\MapsLocalized\$name.int | FR ref: txt\FR\MapsLocalized\$name.frt")
    [void]$sb.AppendLine("# loadable FR-key schema for build: Renewal_1.5.3_CHS\MapsLocalized\chs\$name.chs")
    $i = 0
    foreach ($u in $units) { $i++; [void]$sb.AppendLine("[$i] $u =>") }
    Write-CpText (Join-Path $txtRoot ('CHS\MapsLocalized\' + $name + '.chs')) $sb.ToString()
    $cMap++
}
# note: unded2 has NO English source anywhere (editor-EXE chrome) -> stay FR-key skeleton, flagged.
#       uwindow IS recoverable (see extract-uwindow-eng.ps1) -> handled below, not flagged.
foreach ($noEn in 'unded2') {
    $c = Join-Path (Join-Path $txtRoot 'CHS\System') ($noEn + '.chs')
    if (Test-Path $c) {
        $body = Read-CpText $c
        if ($body -notmatch 'no English source') {
            Write-CpText $c ("# NOTE: no English source exists for '$noEn' (editor EXE chrome, not a .u package; not player-facing). Kept as FR-key skeleton.`r`n" + $body)
        }
    }
}
M ("[CHS]  System={0}  MapsLocalized(fill-after-=>)={1}" -f $cSys, $cMap)

# -----------------------------------------------------------------------------
# uwindow : English is NOT a loose .int anywhere; recover it from UWindow.u
#           defaultproperties via UCC, then rebuild ENG baseline + CHS seed.
# -----------------------------------------------------------------------------
& (Join-Path $PSScriptRoot 'extract-uwindow-eng.ps1')

M ("SKIPPED: *.utx/*.bmp *.uax/*.bik *.ini/*.xml *.pdf doc-*.txt *.u *.dll")
M ("TOTAL placed = strings:{0} ENG:{1}+{2} FR:{3}+{4} CHS:{5}+{6}" -f $rs,$eSys,$eMap,$fSys,$fMap,$cSys,$cMap)
M ("Workbench root: " + $script:LocRoot)
