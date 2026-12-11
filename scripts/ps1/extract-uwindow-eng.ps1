# =============================================================================
# extract-uwindow-eng.ps1
#
#   'uwindow' has NO loose English .int anywhere (base/game/ENG all lack it), yet
#   the FR patch needs uwindow.frt keys localized.  The English strings for those
#   keys are compiled into UWindow.u as each class's `defaultproperties`.
#
#   This script asks UCC to decompile the package and recovers that English:
#     1. UCC batchexport UWindow.u Class uc  -> localization\cache\UWindow_uc\*.uc
#     2. parse every `defaultproperties { Key="Value" }` -> English map
#     3. persist localization\cache\uwindow.eng  ([Class] / Key=Value)
#     4. rebuild the workbench uwindow files using the FR key SCHEMA, substituting
#        English values:
#          localization\txt\ENG\System\uwindow.int   (English baseline)
#          localization\txt\CHS\System\uwindow.chs   (English seed -> translator fills CHS)
#
#   unded2 is intentionally NOT handled: it maps to the editor EXEs (UndEd/UndEd2),
#   has no .u package to batchexport, and its single token 'FrameWindow=EdUnd' is
#   editor chrome, not player-facing text.  It keeps the FR-skeleton NOTE.
#
#   READ-ONLY w.r.t. game / base / FR / ENG / CHS install folders.  WRITES only
#   under localization\ (cache + txt).
# =============================================================================
. (Join-Path $PSScriptRoot 'undying_lib.ps1')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

# ---- 1. decompile UWindow.u via UCC (needs tool/UCC set up) -----------------
New-Item -ItemType Directory -Force -Path $script:LocCache | Out-Null
if (Test-Path $script:UWindowUcDir) { Remove-Item $script:UWindowUcDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $script:UWindowUcDir | Out-Null
$ucDir = (Resolve-Path $script:UWindowUcDir).Path          # UCC needs an ABSOLUTE out dir
$log   = Join-Path $script:LocCache 'ucc_batchexport_uwindow.log'
if (Test-Path $script:UWindowU) {
    $code = Invoke-Ucc -UccArgs @('batchexport', $script:UWindowU, 'Class', 'uc', $ucDir) -LogFile $log
    Write-Host ("[uwindow] UCC batchexport exit={0}" -f $code)
} else {
    Write-Warning "UWindow.u not found at $($script:UWindowU); will reuse existing .uc cache if present."
}

# ---- 2. parse defaultproperties -> English map "Class|Key" => Value ---------
$enMap = @{}
$ucFiles = @(Get-ChildItem $script:UWindowUcDir -Filter *.uc -Recurse -EA SilentlyContinue)
foreach ($f in $ucFiles) {
    $cls   = $f.BaseName
    $inDef = $false
    foreach ($ln in (Get-Content -LiteralPath $f.FullName)) {
        $t = $ln.Trim()
        if (-not $inDef) {
            if ($t -match '^defaultproperties') { $inDef = $true }
            continue
        }
        if ($t -eq '}') { $inDef = $false; continue }
        $m = [regex]::Match($t, '^([A-Za-z_]\w*)\s*=\s*"(.*)"$')
        if ($m.Success) { $enMap["$cls|$($m.Groups[1].Value)"] = $m.Groups[2].Value }
    }
}
Write-Host ("[uwindow] parsed {0} defaultproperties string values from {1} .uc files" -f $enMap.Count, $ucFiles.Count)

# ---- 3. persist the recovered English cache ---------------------------------
$cache = New-Object Text.StringBuilder
[void]$cache.AppendLine('# English strings recovered from UWindow.u defaultproperties via UCC.')
[void]$cache.AppendLine('# key format below mirrors the FR uwindow.frt schema consumed by the patch builder.')
$byClass = $enMap.Keys | Sort-Object
$lastCls = ''
foreach ($k in $byClass) {
    $cls, $key = $k.Split('|')
    if ($cls -ne $lastCls) { if ($lastCls) { [void]$cache.AppendLine('') }; [void]$cache.AppendLine("[$cls]"); $lastCls = $cls }
    [void]$cache.AppendLine("$key=$($enMap[$k])")
}
Write-CpText $script:UWindowEngIni $cache.ToString()
Write-Host ("[uwindow] wrote English cache -> " + $script:UWindowEngIni)

# ---- 4. rebuild workbench uwindow ENG + CHS from the FR key schema ----------
$frPath = Join-Path $script:RootFR 'System\uwindow.frt'
if (-not (Test-Path $frPath)) { throw "FR schema not found: $frPath" }
$sb = New-Object Text.StringBuilder
$cur  = ''
$filled = 0; $blank = 0
foreach ($ln in (Read-CpText $frPath) -split "`r?`n") {
    if ($ln -match '^\s*\[(.+)\]\s*$') { $cur = $Matches[1].Trim(); [void]$sb.AppendLine("[$cur]"); continue }
    $km = [regex]::Match($ln, '^([A-Za-z_]\w*)\s*=')
    if ($km.Success) {
        $key = $km.Groups[1].Value
        $en  = $enMap["$cur|$key"]
        if ($en) { [void]$sb.AppendLine("$key=$en"); $filled++ }
        else     { [void]$sb.AppendLine("$key=");     $blank++; Write-Warning "no English for [$cur] $key" }
        continue
    }
    [void]$sb.AppendLine($ln)   # blank lines / anything else preserved
}
$body = $sb.ToString()
foreach ($dst in (Join-Path $script:LocTxt 'ENG\System\uwindow.int'),
                  (Join-Path $script:LocTxt 'CHS\System\uwindow.chs')) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Write-CpText $dst $body
}
Write-Host ("[uwindow] rebuilt ENG+CHS from FR schema: filled={0} blank={1}" -f $filled, $blank)
Write-Host 'DONE extract-uwindow-eng'
