# =============================================================================
# build-eng.ps1  -  Build Renewal_1.5.3_ENG aligned to the French pack (FR).
# For every file FR localizes, locate the ENGLISH original from Renewal base
# (preferred) or the original game, and mirror it into ENG with the FR basename.
# MapsLocalized English is recovered by zlib-decompressing each .sac and pulling
# multi-word strings (the maps are compressed packages).
# READ-ONLY w.r.t. game/base/FR; WRITES only under Renewal_1.5.3_ENG.
# Usage:
#   powershell -File script\build-eng.ps1 [-SkipMaps] [-ExportBmp]
# =============================================================================
param(
    [switch]$SkipMaps,
    [switch]$ExportBmp
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'undying_lib.ps1')

$manifest = New-Object System.Text.StringBuilder
function M($s){ [void]$manifest.AppendLine($s); Write-Host $s }

# reset ENG
if (Test-Path $script:RootENG) { Remove-Item $script:RootENG -Recurse -Force }
New-Item -ItemType Directory -Force -Path $script:RootENG | Out-Null

# -----------------------------------------------------------------------------
# 1) System layer: FR\System\*.frt  ->  ENG\System\<basename>.int (English verbatim)
# -----------------------------------------------------------------------------
M "=== [1] System (.frt -> English .int) ==="
$sysOK=0; $sysMiss=@()
Get-ChildItem (Join-Path $script:RootFR 'System') -File -Filter *.frt | ForEach-Object {
    $name = $_.BaseName                 # e.g. Aeons, undyingshellpc
    $src  = Resolve-FirstFile -Name $name -Ext 'int' -Dirs $script:SysSearchDirs
    if ($src) {
        $dstPath = Join-Path (Join-Path $script:RootENG 'System') ($name + '.int')
        Write-Bytes $dstPath (Read-Bytes $src)
        $sysOK++
        M ("  [OK]  {0}.frt  <-  {1}" -f $name, ($src -replace [regex]::Escape($script:RootBase),'~BASE' -replace [regex]::Escape($script:RootGame),'~GAME'))
    } else {
        $sysMiss += $name
        M ("  [MISS]{0}.frt  (no English .int in base/game)" -f $name)
    }
}
M ("  System: matched={0} missing={1}" -f $sysOK, $sysMiss.Count)

# -----------------------------------------------------------------------------
# 2) Textures layer: FR\Textures\*.frt_utx  ->  ENG\Textures\<name>.utx (English base)
# -----------------------------------------------------------------------------
M "=== [2] Textures (.frt_utx -> English .utx) ==="
Get-ChildItem (Join-Path $script:RootFR 'Textures') -File -Filter *.frt_utx -EA SilentlyContinue | ForEach-Object {
    $name = ($_.Name -replace '\.frt_utx$','')
    $src = Resolve-FirstFile -Name $name -Ext 'utx' -Dirs $script:TexSearchDirs
    if ($src) {
        Write-Bytes (Join-Path (Join-Path $script:RootENG 'Textures') ($name + '.utx')) (Read-Bytes $src)
        M ("  [OK]  {0}.frt_utx  <-  {1}" -f $name, (Split-Path -Leaf $src))
    } else { M ("  [MISS]{0}.frt_utx" -f $name) }
}

# -----------------------------------------------------------------------------
# 3) Sounds layer: FR\Sounds\*.frt_uax  ->  ENG\Sounds\<name>.uax (English base)
# -----------------------------------------------------------------------------
M "=== [3] Sounds (.frt_uax -> English .uax) ==="
Get-ChildItem (Join-Path $script:RootFR 'Sounds') -File -Filter *.frt_uax -EA SilentlyContinue | ForEach-Object {
    $name = ($_.Name -replace '\.frt_uax$','')
    $src = Resolve-FirstFile -Name $name -Ext 'uax' -Dirs $script:SndSearchDirs
    if ($src) {
        Write-Bytes (Join-Path (Join-Path $script:RootENG 'Sounds') ($name + '.uax')) (Read-Bytes $src)
        M ("  [OK]  {0}.frt_uax  <-  {1}" -f $name, (Split-Path -Leaf $src))
    } else { M ("  [MISS]{0}.frt_uax" -f $name) }
}

# -----------------------------------------------------------------------------
# 4) Source\ShellTextures: copy ImportTextures.uc template; optionally export English BMPs
# -----------------------------------------------------------------------------
M "=== [4] Source\ShellTextures ==="
$tpl = Resolve-FirstFile -Name 'ImportTextures' -Ext 'uc' -Dirs @((Join-Path $script:RootFR 'Source\frt\ShellTextures\Classes'))
if ($tpl) {
    Write-Bytes (Join-Path (Join-Path $script:RootENG 'Source\int\ShellTextures\Classes') 'ImportTextures.uc') (Read-Bytes $tpl)
    M ("  [OK]  ImportTextures.uc template copied")
} else { M "  [MISS] ImportTextures.uc" }
if ($ExportBmp) {
    M "  exporting English UI textures via UCC BatchExport ShellTextures.utx -> texture\ENG ..."
    $bmpDir = $script:TexENG
    New-Item -ItemType Directory -Force -Path $bmpDir | Out-Null
    $log = Join-Path $script:RootENG '_ucc_batchexport.log'
    # NOTE: source is the Renewal ShellTextures.utx (full path). It supersedes the
    # vanilla UndyingShellPC.u which lacks the multiplayer pages + 'renewal' button.
    $code = Invoke-Ucc -UccArgs @('BatchExport', $script:ShellTexUtx, 'Texture', 'bmp', $bmpDir) -LogFile $log
    M ("  BatchExport exit={0}; bmp={1} (dir={2})" -f $code, (Get-ChildItem $bmpDir -Filter *.bmp -EA SilentlyContinue).Count, $bmpDir)
} else {
    M "  (skip BMP export; rerun with -ExportBmp, or use tool/UCC)"
}
# 4b) Backfill English BMPs (UNMODIFIED - no redraw) into Source\int\ShellTextures so
#     `ucc make` can rebuild an identity-English ShellTextures.int_utx. Mirrors FR layout.
$srcBmp = Join-Path $script:RootENG 'Source\int\ShellTextures'
$engBmp = @(Get-ChildItem $script:TexENG -Filter *.bmp -EA SilentlyContinue)
if ($engBmp.Count -gt 0) {
    New-Item -ItemType Directory -Force -Path $srcBmp | Out-Null
    Copy-Item (Join-Path $script:TexENG '*.bmp') $srcBmp -Force
    M ("  [OK]  backfilled {0} English BMP(s) -> Source\int\ShellTextures" -f $engBmp.Count)
} else { M "  (no BMPs in texture\ENG to backfill; run with -ExportBmp first)" }

# -----------------------------------------------------------------------------
# 5) MapsLocalized: FR\MapsLocalized\frt\*.frt  ->  decompress matching .sac,
#    write English multi-word string pool + an aligned skeleton with FR kept as ref.
# -----------------------------------------------------------------------------
M "=== [5] MapsLocalized (English from compressed .sac) ==="
if ($SkipMaps) {
    M "  (skipped via -SkipMaps)"
} else {
    $mlDir = Join-Path $script:RootFR 'MapsLocalized\frt'
    $strOut = Join-Path $script:RootENG 'MapsLocalized\strings'
    $skelOut = Join-Path $script:RootENG 'MapsLocalized\int'
    New-Item -ItemType Directory -Force -Path $strOut | Out-Null
    New-Item -ItemType Directory -Force -Path $skelOut | Out-Null
    $mOK=0; $mNoSac=@(); $mNoStr=@()
    Get-ChildItem $mlDir -File -Filter *.frt | ForEach-Object {
        $name = $_.BaseName
        $sac = Resolve-FirstFile -Name $name -Ext 'sac' -Dirs $script:MapSearchDirs
        # (a) English reference pool (best-effort; heuristic from compressed .sac).
        $strings = $null
        if ($sac) { $strings = Get-SacEnglishPool $sac }
        if ($strings -and $strings.Count -gt 0) {
            $poolHeader = "# English strings extracted from $name.sac (zlib-decompressed; multi-word only; unordered reference pool)`r`n"
            Write-CpText (Join-Path $strOut ($name + '.strings.txt')) ($poolHeader + (($strings) -join "`r`n") + "`r`n")
        } else {
            if ($sac) { $mNoStr += $name } else { $mNoSac += $name }
        }
        # (b) Skeleton aligned to FR keys ALWAYS: values blank, French preserved as #fr= comment.
        $frLines = ((Read-CpText $_.FullName) -split "`r`n|`n")
        $sbOut = New-Object System.Text.StringBuilder
        foreach ($ln in $frLines) {
            if ($ln -match '^\s*\[.*\]\s*$') { [void]$sbOut.AppendLine($ln) }
            elseif ($ln -match '^([^=]+)=(.*)$') { [void]$sbOut.AppendLine(("{0}=" -f $matches[1])); [void]$sbOut.AppendLine(("#fr={0}" -f $matches[2])) }
            elseif ($ln.Trim() -eq '') { [void]$sbOut.AppendLine('') }
        }
        Write-CpText (Join-Path $skelOut ($name + '.int')) $sbOut.ToString()
        $mOK++
    }
    M ("  MapsLocalized: skeletons={0} with-english-pool={1} no-sac={2} pool-empty={3}" -f $mOK, ($mOK - $mNoSac.Count - $mNoStr.Count), $mNoSac.Count, $mNoStr.Count)
    if ($mNoSac.Count){ M ("   no-sac: " + ($mNoSac -join ', ')) }
    if ($mNoStr.Count){ M ("   pool-empty: " + ($mNoStr -join ', ')) }
}

# ---- manifest ----
[void](New-Item -ItemType Directory -Force -Path $script:RootENG)
Write-CpText (Join-Path $script:RootENG '_manifest.txt') $manifest.ToString()
M "=== ENG build done. See Renewal_1.5.3_ENG\_manifest.txt ==="
