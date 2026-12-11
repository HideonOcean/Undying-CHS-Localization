# fetch-tools.ps1 -- Fetch engine RE/patch tools into tool\
# Usage: powershell -ExecutionPolicy Bypass -File script\fetch-tools.ps1 [-Heavy] [-Mingw]
#   -Heavy  also download release archives (Ghidra ~400MB, x64dbg snapshot, CFF Explorer)
#   -Mingw  print MSYS2/mingw-w64-i686 install steps (interactive, not a clone)
# git repos cloned with --depth 1 (source); release zips via GitHub API.

param([switch]$Heavy, [switch]$Mingw)
$ErrorActionPreference = 'Continue'
$root  = Split-Path -Parent $PSScriptRoot
$tool  = Join-Path $root 'tool'
New-Item -ItemType Directory -Force -Path $tool | Out-Null
Set-Location $tool

function Have($exe) { return [bool](Get-Command $exe -ErrorAction SilentlyContinue) }

Write-Host "=== tool dir: $tool ==="

# ---------- 1. MinHook (source = the deliverable; compiled into our patch DLL) ----------
# Vendored at <root>/package/minhook so the build does not depend on tool/.
$mh = Join-Path $root 'package\minhook'
if (Have 'git') {
    if (-not (Test-Path $mh)) {
        Write-Host "[1] clone MinHook -> $mh ..."
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $mh) | Out-Null
        git clone --depth 1 https://github.com/TsudaKageyu/minhook.git $mh
    } else { Write-Host "[1] package/minhook exists, skip" }

    # ---------- 2. x64dbg (source) ----------
    if (-not (Test-Path 'x64dbg')) {
        Write-Host "[2] clone x64dbg (source, --depth 1) ..."
        git clone --depth 1 https://github.com/x64dbg/x64dbg.git x64dbg
    } else { Write-Host "[2] x64dbg exists, skip" }

    # ---------- 3. Ghidra (source; runnable release see -Heavy) ----------
    if (-not (Test-Path 'ghidra')) {
        Write-Host "[3] clone Ghidra (source, --depth 1; large) ..."
        git clone --depth 1 https://github.com/NationalSecurityAgency/ghidra.git ghidra
    } else { Write-Host "[3] ghidra exists, skip" }
} else {
    Write-Host "[!] git not found, skipping all clones. Install git first."
}

# ---------- 4. Release archives (runnable) ----------
if ($Heavy) {
    # Ghidra release zip (find latest via API)
    if (-not (Test-Path 'ghidra_release')) {
        Write-Host "[4a] resolve Ghidra latest release ..."
        try {
            $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/latest' -Headers @{ 'User-Agent'='cbu-fetch' }
            $asset = $rel.assets | Where-Object { $_.name -like 'ghidra_*_PUBLIC_*.zip' } | Select-Object -First 1
            if ($asset) {
                New-Item -ItemType Directory -Force -Path 'ghidra_release' | Out-Null
                Write-Host ("     download " + $asset.name + " (" + [math]::Round($asset.size/1MB) + " MB) ...")
                curl.exe -L -o (Join-Path 'ghidra_release' $asset.name) $asset.browser_download_url
            } else { Write-Host "     [!] no PUBLIC zip asset in latest" }
        } catch { Write-Host ("     [!] Ghidra release resolve failed: " + $_.Exception.Message) }
    } else { Write-Host "[4a] ghidra_release exists, skip" }

    # x64dbg snapshot
    if (-not (Test-Path 'x64dbg_release')) {
        Write-Host "[4b] download x64dbg snapshot ..."
        New-Item -ItemType Directory -Force -Path 'x64dbg_release' | Out-Null
        try {
            $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/x64dbg/x64dbg/releases/tags/snapshot' -Headers @{ 'User-Agent'='cbu-fetch' }
            $asset = $rel.assets | Where-Object { $_.name -like '*.zip' } | Select-Object -First 1
            if ($asset) {
                Write-Host ("     download " + $asset.name + " (" + [math]::Round($asset.size/1MB) + " MB) ...")
                curl.exe -L -o (Join-Path 'x64dbg_release' $asset.name) $asset.browser_download_url
            } else { Write-Host "     [!] snapshot has no zip asset" }
        } catch { Write-Host ("     [!] x64dbg snapshot failed: " + $_.Exception.Message) }
    } else { Write-Host "[4b] x64dbg_release exists, skip" }
}

# ---------- 5. CFF Explorer (NTCore; SourceForge link often stale) ----------
if ($Heavy) {
    if (-not (Test-Path 'CFFExplorer')) {
        Write-Host "[5] try download CFF Explorer (NTCore) ..."
        New-Item -ItemType Directory -Force -Path 'CFFExplorer' | Out-Null
        try {
            curl.exe -L -o 'CFFExplorer\ExplorerSuite.exe' 'https://ntcore.com/files/ExplorerSuite.exe'
            Write-Host "     if failed, get Explorer Suite manually from https://ntcore.com/?page_id=388"
        } catch { Write-Host "     [!] CFF Explorer download failed (see manual link)" }
    } else { Write-Host "[5] CFFExplorer exists, skip" }
}

# ---------- 6. MSYS2 / mingw-w64-i686 ----------
if ($Mingw) {
    Write-Host @"
[6] MSYS2 / mingw-w64-i686-gcc install (interactive, not a clone):
    1) Download and install MSYS2: https://www.msys2.org/  (default C:\msys64)
    2) In "MSYS2 MSYS" terminal, run:
         pacman -Syu
         pacman -S --needed mingw-w64-i686-gcc mingw-w64-i686-cmake mingw-w64-i686-ninja make
    3) Then use "MSYS2 MINGW32" terminal for i686 gcc/g++/cmake to build 32-bit patch DLL.
    4) Or use Visual Studio (MSVC x86): install "Desktop development with C++" + x86 toolset.
"@
}

Write-Host "`n=== Done. tool\ contents: ==="
Get-ChildItem $tool | Select-Object Name, @{n='MB';e={[math]::Round($_.Length/1MB,1)}} | Format-Table -AutoSize
