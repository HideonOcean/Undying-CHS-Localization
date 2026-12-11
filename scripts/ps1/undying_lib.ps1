# =============================================================================
# undying_lib.ps1  -  Shared helpers for the Undying CHS localization pipeline.
# Pure-ASCII source (avoids PS 5.1 script-encoding mojibake). All game text is
# handled as raw bytes with explicit encodings (CP1252/ANSI). Dot-source it:
#   . <path>\script\undying_lib.ps1
# =============================================================================

# ---- Roots & tokens ---------------------------------------------------------
# Derive the project root from this script's location (<root>/script/undying_lib.ps1).
# Also supports the public-repo layout (<root>/scripts/ps1/undying_lib.ps1) and an
# explicit CBU_ROOT override.
if ($env:CBU_ROOT) {
    $script:Root = $env:CBU_ROOT
} else {
    $script:Root = Split-Path -Parent $PSScriptRoot
    if ((Split-Path -Leaf $script:Root) -eq 'scripts') {
        $script:Root = Split-Path -Parent $script:Root
    }
}
$script:RootGame = Join-Path $script:Root 'Clive Barkers Undying'   # original install (all .sac, base .int fallback)
$script:RootBase = Join-Path $script:Root 'Renewal_1.5.3'            # Renewal overlay (English master)
$script:RootFR   = Join-Path $script:Root 'Renewal_1.5.3_FR'         # French pack (template / key source)
$script:RootENG  = Join-Path $script:Root 'Renewal_1.5.3_ENG'        # generated English reference (aligned to FR)
$script:RootCHS  = Join-Path $script:Root 'Renewal_1.5.3_CHS'        # generated Simplified-Chinese pack
$script:ToolUcc  = Join-Path $script:Root 'tool\UCC'                  # space-free UCC environment

# ---- Texture redraw workbench (top-level workspace, like Output/) ------------
# Authoritative English UI source is Renewal's ShellTextures.utx (it supersedes
# the vanilla UndyingShellPC.u, which lacks the multiplayer pages + 'renewal' btn).
$script:TexRoot      = Join-Path $script:Root 'texture'               # BMP work area (ENG/ + chs/)
$script:TexENG       = Join-Path $script:TexRoot 'ENG'          # exported English art
$script:TexCHS       = Join-Path $script:TexRoot 'chs'          # redrawn Chinese art (future)
$script:ShellTexUtx  = Join-Path $script:RootBase 'Textures\ShellTextures.utx'

# ---- Localization workbench (aggregated translatable TEXT, textures skipped) --
$script:LocRoot = Join-Path $script:Root 'localization'
$script:LocTxt  = Join-Path $script:LocRoot 'txt'               # raw per-language text files
$script:LocCsv  = Join-Path $script:LocRoot 'csv'               # (future) key/value export
$script:LocCache = Join-Path $script:LocRoot 'cache'            # UCC-derived English caches
# Packages with NO loose .int English anywhere (uwindow) -> English recovered from the
# .u binary's `defaultproperties` via `UCC batchexport <pkg> Class uc`.
$script:UWindowU      = Join-Path $script:ToolUcc 'System\UWindow.u'
$script:UWindowUcDir  = Join-Path $script:LocCache 'UWindow_uc'  # decompiled .uc cache
$script:UWindowEngIni = Join-Path $script:LocCache 'uwindow.eng' # parsed English [Class] Key=Value

$script:TokENG = 'int'
$script:TokFR  = 'frt'
$script:TokCHS = 'chs'

# ---- Byte / text IO (CP1252) -----------------------------------------------
function Get-CP1252 { [System.Text.Encoding]::GetEncoding(1252) }

function Read-Bytes {
    param([string]$Path)
    return [System.IO.File]::ReadAllBytes($Path)
}

function Write-Bytes {
    param([string]$Path, [byte[]]$Bytes)
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [System.IO.File]::WriteAllBytes($Path, $Bytes)
}

# Read a .int/.frt-style text file as CP1252 lines (no BOM, keeps CRLF via join later).
function Read-CpText {
    param([string]$Path)
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    return (Get-CP1252).GetString($bytes)
}

# Write text as CP1252 bytes, normalizing newlines to CRLF, no BOM.
function Write-CpText {
    param([string]$Path, [string]$Text)
    $norm = ($Text -replace "`r`n", "`n") -replace "`n", "`r`n"
    Write-Bytes $Path (Get-CP1252).GetBytes($norm)
}

# ---- Case-insensitive file resolution --------------------------------------
# Return first existing file among <dir>\<name>.<ext> candidates (dirs ordered by priority).
function Resolve-FirstFile {
    param([string]$Name, [string]$Ext, [string[]]$Dirs)
    foreach ($d in $Dirs) {
        if (-not (Test-Path $d)) { continue }
        $hit = Get-ChildItem $d -File -Filter "*.$Ext" -EA SilentlyContinue |
               Where-Object { $_.BaseName -ieq $Name } | Select-Object -First 1
        if ($hit) { return $hit.FullName }
        $hit2 = Get-ChildItem $d -File -EA SilentlyContinue |
                Where-Object { $_.Name -ieq ($Name + "." + $Ext) } | Select-Object -First 1
        if ($hit2) { return $hit2.FullName }
    }
    return $null
}

# Search order for English source of a package file: Renewal base, then original game.
$script:SysSearchDirs = @((Join-Path $script:RootBase 'System'), (Join-Path $script:RootGame 'System'))
$script:TexSearchDirs = @((Join-Path $script:RootBase 'Textures'), (Join-Path $script:RootGame 'Textures'))
$script:SndSearchDirs = @((Join-Path $script:RootBase 'Sounds'), (Join-Path $script:RootGame 'Sounds'))
$script:MapSearchDirs = @((Join-Path $script:RootGame 'Maps'), (Join-Path $script:RootBase 'Maps'))

# ---- .sac zlib decompression -----------------------------------------------
# Undying maps are stored as SEQUENTIAL 64KB-chunked raw-deflate streams (each
# chunk prefixed by a zlib 0x78 magic). We inflate each chunk independently and
# collect strings; no exact package reconstruction is needed for a text pool.
# Returns an array of decompressed chunk [byte[]] objects.
function Get-SacChunks {
    param([string]$Path)
    $b = [System.IO.File]::ReadAllBytes($Path)
    Add-Type -AssemblyName System.IO.Compression
    $chunks = New-Object System.Collections.Generic.List[object]
    $n = $b.Length
    $i = 0
    while ($i -lt $n - 2) {
        if ($b[$i] -eq 0x78 -and ($b[$i+1] -eq 0x9C -or $b[$i+1] -eq 0x01 -or $b[$i+1] -eq 0xDA)) {
            $tmp = $null
            try {
                $ms = New-Object System.IO.MemoryStream(,$b)
                $ms.Position = $i + 2
                $ds = New-Object System.IO.Compression.DeflateStream($ms,[System.IO.Compression.CompressionMode]::Decompress,$true)
                $sink = New-Object System.IO.MemoryStream
                $buf = New-Object byte[] 65536
                while (($r = $ds.Read($buf,0,$buf.Length)) -gt 0) { $sink.Write($buf,0,$r) }
                $tmp = $sink.ToArray()
                $ds.Dispose(); $sink.Dispose(); $ms.Dispose()
            } catch { $tmp = $null }
            if ($tmp -and $tmp.Length -gt 0 -and $tmp.Length -le 65536) {
                $chunks.Add($tmp)
            }
        }
        $i++
    }
    return $chunks
}

# Keep the older name for the first decompressed (name-table) chunk if needed.
function Decompress-Sac {
    param([string]$Path)
    $c = Get-SacChunks $Path
    if ($c.Count -ge 1) { return $c[0] }
    return $null
}

# ---- C-string extraction (split on 0x00) -----------------------------------
# Format-agnostic: pulls printable ASCII/CP1252 runs. Returns list of strings.
function Extract-StringsNul {
    param([byte[]]$Bytes, [int]$MinLen = 5)
    $enc = Get-CP1252
    $res = New-Object System.Collections.Generic.List[string]
    $cur = New-Object System.Text.StringBuilder
    foreach ($x in $Bytes) {
        $printable = ($x -ge 32 -and $x -lt 127) -or ($x -ge 0xA0 -and $x -le 0xFF) -or `
                     ($x -eq 0x27 -or $x -eq 0x2C -or $x -eq 0x2E -or $x -eq 0x21 -or $x -eq 0x3F -or `
                      $x -eq 0x2D -or $x -eq 0x22 -or $x -eq 0x3A -or $x -eq 0x28 -or $x -eq 0x29)
        if ($printable) { [void]$cur.Append([char]$x) }
        else {
            if ($cur.Length -ge $MinLen) { $res.Add($cur.ToString()) }
            [void]$cur.Clear()
        }
    }
    if ($cur.Length -ge $MinLen) { $res.Add($cur.ToString()) }
    return $res
}

# ---- High-level: English prose pool from a .sac ----------------------------
# Returns unique multi-word strings (likely dialog / titles / on-screen msgs).
function Get-SacEnglishPool {
    param([string]$Path)
    $set = New-Object 'System.Collections.Generic.HashSet[string]'
    foreach ($chunk in (Get-SacChunks $Path)) {
        foreach ($s in (Extract-StringsNul $chunk 5)) {
            if ($s -notmatch ' ') { continue }                 # require a space -> prose
            if ($s.Length -lt 4 -or $s.Length -gt 240) { continue }
            # Drop binary noise: require pure printable ASCII, and at least
            # 2 real words to qualify as English prose.
            $nonAscii = ([regex]::Matches($s,'[^\x20-\x7E]')).Count
            if ($nonAscii -gt 0) { continue }
            $words = ([regex]::Matches($s,'[A-Za-z]{2,}')).Count
            if ($words -lt 2) { continue }
            [void]$set.Add($s.Trim())
        }
    }
    $arr = @($set)
    [Array]::Sort($arr)
    return $arr
}


# ---- UCC invoker (space-free, retry on AV lock) ----------------------------
function Invoke-Ucc {
    param([string[]]$UccArgs, [string]$LogFile)
    $sys = Join-Path $script:ToolUcc 'System'
    $exe = Join-Path $sys 'UCC.exe'
    if (-not (Test-Path $exe)) { throw "UCC.exe not found at $exe (set up tool/UCC first)" }
    $log = $LogFile
    $dir = Split-Path -Parent $log
    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $code = $null; $tries = 0
    while ($tries -lt 5) {
        $tries++
        try {
            $p = Start-Process -FilePath $exe -ArgumentList $UccArgs -NoNewWindow -Wait -PassThru `
                    -WorkingDirectory $sys -RedirectStandardOutput $log -RedirectStandardError ($log + '.err')
            $code = $p.ExitCode
            break
        } catch {
            Start-Sleep -Seconds 3
        }
    }
    return $code
}

function Get-UccText {
    param([string]$LogFile)
    if (Test-Path $LogFile) { return [System.IO.File]::ReadAllText($LogFile) }
    return ''
}

Write-Debug 'undying_lib loaded'
