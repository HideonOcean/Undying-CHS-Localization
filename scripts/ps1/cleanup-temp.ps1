# cleanup-temp.ps1 -- Clean up project temp/junk
# Usage: powershell -ExecutionPolicy Bypass -File script\cleanup-temp.ps1 [-Deep] [-WhatIf]
#   default: clean pure junk (failed downloads, logs, superseded BMP dump)
#   -Deep  : also remove big rebuildable items (temp\ucc2 105MB, fontpoc 52MB Aeons.u, etc)
#   -WhatIf: list only, do not delete

param([switch]$Deep, [switch]$WhatIf)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Purge($path, $why) {
    if (Test-Path $path) {
        $sz = (Get-ChildItem $path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
        $mb = if ($sz) { [math]::Round($sz/1MB,1) } else { 0 }
        Write-Host ("  DEL  {0,-42} {1,8} MB   ({2})" -f $path, $mb, $why)
        if (-not $WhatIf) { Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

Write-Host "=== Cleanup ($root) ==="
if ($WhatIf) { Write-Host "(WhatIf: list only)`n" } else { Write-Host "" }

Write-Host "[Junk]"
Purge 'tool\umodel'          'failed umodel downloads'
Get-ChildItem 'temp' -File -Filter '*.log' -ErrorAction SilentlyContinue | ForEach-Object { Purge $_.FullName 'temp log' }
Remove-Item 'temp\ucc2\make*.log','temp\ucc2\extract.log','temp\ucc2\be*.log' -Force -ErrorAction SilentlyContinue
Purge 'temp\ucc_shell'       'early 231 BMP dump, superseded by texture\ENG'
Purge 'temp\ucc_export'      'early empty verify dir'
Purge 'temp\fexp'            'empty font export dir'
Purge 'temp\csvtest'         'csv smoke test leftover'

if ($Deep) {
    Write-Host "`n[-Deep big rebuildable]"
    Purge 'temp\ucc2'        'nospace compile env 105MB, rebuild from CBU System'
    Purge 'temp\fontpoc'    'CJK PoC test pkg incl 52MB Aeons.u, conclusion done'
    Purge 'temp\fonttex'    'font page exports + PNG, rebuildable'
    Purge 'temp\renewal_probe' 'early zip probe output'
}

Write-Host "`n=== Done." -NoNewline
if ($WhatIf) { Write-Host " (nothing deleted)" } else { Write-Host "" }
Write-Host "Kept: script\ tool\UCC\ backup\ localization\ texture\ Renewal_1.5.3*\ and other formal dirs."
