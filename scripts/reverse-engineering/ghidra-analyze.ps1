# ghidra-analyze.ps1 -- Headless Ghidra import+analyze of Undying engine binaries
#
# Usage (Windows PowerShell 5.1+):
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1 -Smoke
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1 -Clean
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1 -Import Undying.exe Engine.dll
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1 -Process Engine.dll Render.dll -Script ghidra_find_strings.java -NoTargets
#   powershell -ExecutionPolicy Bypass -File script\ghidra-analyze.ps1 -Targets DrawTextA TextOutA
#
# -Smoke analyzes only Window.dll (small) to validate the pipeline in ~1 min.
# -Clean deletes the Ghidra project and starts from scratch.
# -Process <names> runs the postscript against programs ALREADY in the project
#   (no re-import, no re-analysis); used with a non-default -Script value.
#
# Requires JDK 21+ on PATH or JAVA_HOME set (Ghidra 12.x requirement).
# ASCII-only source on purpose: PS 5.1 reads BOM-less UTF-8 .ps1 as ANSI.

param(
    [switch]$Clean,
    [switch]$Smoke,
    [string[]]$Import,
    [string[]]$Process,
    [string[]]$Targets,
    [string]$Script = 'ghidra_import_dump.java',
    [string[]]$ScriptArgs,           # extra script args appended after -postScript $Script
    [switch]$NoTargets
)

$ErrorActionPreference = 'Continue'
$Root      = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # <project-root>
$GhidraRel = Join-Path $Root 'tool\ghidra_release'
$Ghidra    = Join-Path $GhidraRel 'ghidra_12.1.4_PUBLIC'
$Zip       = Join-Path $GhidraRel 'ghidra_12.1.4_PUBLIC_20260921.zip'

$SystemDir = if ($env:CBU_GAME_SYSTEM) { $env:CBU_GAME_SYSTEM } else { 'E:\Games\Clive Barkers Undying\System' }
$Tmp       = Join-Path $Root 'temp'
$ProjDir   = Join-Path $Tmp 'ghidra_proj'
$ProjName  = 'UndyingEngine'
$ScriptDir = $PSScriptRoot
$Log       = Join-Path $Tmp 'ghidra_analyze.log'

# ---------------------------------------------------------------- 0. prep
# Ghidra needs $ProjDir to EXIST before it can create the project inside it.
New-Item -ItemType Directory -Force -Path $ProjDir | Out-Null
Set-Location $Root

Write-Host "=== Ghidra headless analysis ===" -ForegroundColor Cyan

# ---------------------------------------------------------------- 1. JDK check
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'C:\Program Files\Java\jdk-21' }
$java = Join-Path $env:JAVA_HOME 'bin\java.exe'
if (-not (Test-Path $java)) {
    Write-Host "[!] JAVA_HOME=$env:JAVA_HOME has no bin\java.exe -- Ghidra cannot start." -ForegroundColor Red
    Write-Host "    Install JDK 21+ or set JAVA_HOME correctly."
    exit 1
}
& $java -version 2>&1 | ForEach-Object { Write-Host "    $_" }

# ---------------------------------------------------------------- 2. unzip
$HeadlessBat = Join-Path $Ghidra 'support\analyzeHeadless.bat'
if (-not (Test-Path $HeadlessBat)) {
    if (-not (Test-Path $Zip)) {
        Write-Host "[!] Ghidra release zip not found: $Zip" -ForegroundColor Red
        exit 1
    }
    Write-Host "[1] extracting Ghidra (~1.4 GB, may take a couple of minutes) ..." -ForegroundColor Cyan
    Expand-Archive -LiteralPath $Zip -DestinationPath $GhidraRel -Force
    if (-not (Test-Path $HeadlessBat)) {
        Write-Host "[!] extraction failed -- analyzeHeadless.bat still missing." -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "[1] Ghidra already extracted, skip unzip."
}

# ---------------------------------------------------------------- 3. pick inputs
if ($Smoke) {
    $Import = @('Window.dll')
} elseif (-not $Import) {
    $Import = @('Undying.exe', 'Engine.dll', 'EngineRenewal.dll', 'Window.dll', 'Render.dll')
}
$importArgs = @()
foreach ($f in $Import) {
    $p = Join-Path $SystemDir $f
    if (Test-Path $p) {
        $sz = [math]::Round((Get-Item $p).Length / 1MB, 2)
        Write-Host "    import: $f ($sz MB)"
        $importArgs += @('-import', $p)
    } else {
        Write-Host "    [skip] $f -- not found at $p" -ForegroundColor Yellow
    }
}
if ($importArgs.Count -eq 0) {
    Write-Host "[!] nothing to import -- aborting." -ForegroundColor Red
    exit 1
}

if (-not $Targets) {
    $Targets = @(
        'DrawTextA','DrawTextW','TextOutA','TextOutW',
        'GetTextExtentPoint32A','GetTextExtentPoint32W',
        'CreateFontA','CreateFontIndirectA','CreateFontIndirectExA',
        'SelectObject','SetTextColor','SetBkMode','GetStockObject',
        'BitBlt','CreateCompatibleDC',
        'MultiByteToWideChar','WideCharToMultiByte','IsDBCSLeadByte',
        'GetCPInfo','GetOEMCP','GetACP'
    )
}

# ---------------------------------------------------------------- 4. fresh project
if ($Clean) {
    if (Test-Path $ProjDir) {
        Write-Host "[2] removing previous project $ProjDir"
        Remove-Item -LiteralPath $ProjDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    # Ghidra requires the project parent dir to already exist.
    New-Item -ItemType Directory -Force -Path $ProjDir | Out-Null
} elseif (Test-Path (Join-Path $ProjDir ($ProjName + '.gpr'))) {
    Write-Host "[2] project exists (use -Clean to rebuild). Appending to it." -ForegroundColor Yellow
} else {
    Write-Host "[2] new project at $ProjDir\$ProjName.ghidra"
}

# ---------------------------------------------------------------- 5. run
# IMPORTANT: invoke support\analyzeHeadless.bat DIRECTLY. Going through
# ghidraRun.bat drops the argument list (Ghidra reports "not a project file:
# <last arg>" and opens the interactive GUI) and refuses stdin redirection.
if ($Process) {
    # -process mode: run the postscript against ALREADY-IMPORTED programs.
    # Skipping re-analysis (-noanalysis) is correct: the strings/references
    # live in the stored program from the original import+analyze run.
    $cmd = @($ProjDir, $ProjName, '-log', $Log, '-noanalysis')
    foreach ($t in $Process) { $cmd += @('-process', $t) }
    $cmd += @(
        '-scriptPath', $ScriptDir,
        '-postScript', $Script
    )
    foreach ($a in $ScriptArgs) { $cmd += $a }
} else {
    $cmd = @(
        $ProjDir, $ProjName,
        # NOTE: do NOT pass -processor here. Modern Ghidra rejects the old "x86"
        # shorthand ("Unsupported language: x86") and auto-detects x86:LE:32:default
        # from the PE header without it.
        '-log', $Log,
        '-analysisTimeoutPerFile', '600'
    ) + $importArgs + @(
        '-scriptPath', $ScriptDir,
        '-postScript', $Script
    )
}
if (-not $NoTargets) { $cmd += $Targets }

$StdoutOut = Join-Path $Tmp 'ghidra_stdout.txt'
$StderrOut = Join-Path $Tmp 'ghidra_stderr.txt'
Remove-Item -LiteralPath $StdoutOut, $StderrOut -ErrorAction SilentlyContinue

# Start-Process -ArgumentList joins array elements with a bare space and does NOT
# re-quote, so paths containing spaces (E:\Games\Clive Barkers Undying\System\...)
# get split into separate argv entries. Quote each element explicitly.
$q = { param($s) if ([string]::IsNullOrWhiteSpace($s)) { '' } elseif ($s -match '\s') { '"' + $s + '"' } else { $s } }
$argString = (($cmd | ForEach-Object { & $q $_ }) -join ' ')

Write-Host ""
Write-Host "[3] running analyzeHeadless.bat ..." -ForegroundColor Cyan
Write-Host "    (first analysis of 3-4 MB engine DLLs may take several minutes)"
Write-Host "    args: $argString"
Write-Host ""

$p = Start-Process -FilePath $HeadlessBat -ArgumentList $argString -NoNewWindow -Wait -PassThru `
    -RedirectStandardOutput $StdoutOut -RedirectStandardError $StderrOut
$rc = $p.ExitCode

Write-Host ""
Write-Host "=== analyzeHeadless exited with $rc ===" -ForegroundColor Cyan
Write-Host "Postscript stdout : $StdoutOut"
Write-Host "Launcher log      : $Log"
foreach ($f in @($StdoutOut, $Log)) {
    if (Test-Path $f) {
        Write-Host ("    {0,-42} {1,8} KB" -f $f, [math]::Round((Get-Item $f).Length/1KB,1))
    }
}
exit $rc
