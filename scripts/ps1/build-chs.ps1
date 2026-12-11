# =============================================================================
# build-chs.ps1  -  Generate the Simplified-Chinese (chs) community patch
# skeleton at Renewal_1.5.3_CHS, mirroring the structure of the French pack
# (Renewal_1.5.3_FR) and seeded from the English reference (Renewal_1.5.3_ENG).
#
# It produces a LOADABLE, TRANSLATABLE scaffold:
#   System\*.chs                (English seed; Core.chs [Language] -> zh-Hans)
#   MapsLocalized\chs\*.chs     (FR-key skeletons; English pool copied alongside)
#   Textures\*.chs_utx          (English placeholder; CJK font must replace)
#   Sounds\*.chs_uax            (English placeholder voice/sfx)
#   Source\chs\ShellTextures\   (ImportTextures.uc template for UI rebuild)
#   _README_CHS.txt             (install + encoding / font caveats)
#
# READ-ONLY w.r.t. game / base / FR / ENG. WRITES only under Renewal_1.5.3_CHS.
# It NEVER touches the installed game folder or System.ini (see _README_CHS.txt).
#
# Usage:  powershell -File script\build-chs.ps1
# =============================================================================
param(
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'undying_lib.ps1')

$manifest = New-Object System.Text.StringBuilder
function M($s){ [void]$manifest.AppendLine($s); Write-Host $s }

# ---- reset CHS --------------------------------------------------------------
if (Test-Path $script:RootCHS) {
    if ($Force) { Remove-Item $script:RootCHS -Recurse -Force }
    else {
        # idempotent: clear known subfolders only
        foreach($d in 'System','MapsLocalized','Textures','Sounds','Source'){
            $p = Join-Path $script:RootCHS $d
            if (Test-Path $p) { Remove-Item $p -Recurse -Force }
        }
    }
}
New-Item -ItemType Directory -Force -Path $script:RootCHS | Out-Null

$engSys   = Join-Path $script:RootENG 'System'
$engMapSk = Join-Path $script:RootENG 'MapsLocalized\int'
$engMapSt = Join-Path $script:RootENG 'MapsLocalized\strings'
if (-not (Test-Path $engSys) -or -not (Test-Path $engMapSk)) {
    throw "ENG reference not built yet. Run build-eng.ps1 first (missing $engSys or $engMapSk)."
}

# -----------------------------------------------------------------------------
# 1) System layer: FR defines the file set; ENG seeds the text (Chinese TODO).
#    Core.chs gets its [Language] block rewritten for zh-Hans.
# -----------------------------------------------------------------------------
M "=== [1] System (.frt set -> .chs, English seed; Core.chs patched) ==="
$chsSys = Join-Path $script:RootCHS 'System'
New-Item -ItemType Directory -Force -Path $chsSys | Out-Null
$sOK=0; $sFromFR=@()
Get-ChildItem (Join-Path $script:RootFR 'System') -File -Filter *.frt | ForEach-Object {
    $name = $_.BaseName
    $dst  = Join-Path $chsSys ($name + '.chs')
    $engSrc = Resolve-FirstFile -Name $name -Ext 'int' -Dirs @($engSys)
    if ($engSrc) {
        Write-Bytes $dst (Read-Bytes $engSrc)              # verbatim English seed
        $sOK++
        M ("  [OK]  {0}.chs  <- ENG seed" -f $name)
    } else {
        # no English .int available (e.g. unded2/uwindow): blank-key skeleton from FR
        $frLines = ((Read-CpText $_.FullName) -split "`r`n|`n")
        $sb = New-Object System.Text.StringBuilder
        foreach ($ln in $frLines) {
            if ($ln -match '^\s*\[.*\]\s*$') { [void]$sb.AppendLine($ln) }
            elseif ($ln -match '^([^=]+)=(.*)$') { [void]$sb.AppendLine(("{0}=" -f $matches[1])) }
            elseif ($ln.Trim() -eq '') { [void]$sb.AppendLine('') }
            else { [void]$sb.AppendLine($ln) }
        }
        Write-CpText $dst $sb.ToString()
        $sFromFR += $name
        M ("  [FR]  {0}.chs  (no English .int; FR-key skeleton)" -f $name)
    }
}
M ("  System: seeded={0} frSkeleton={1}" -f $sOK, $sFromFR.Count)
if ($sFromFR.Count){ M ("   fr-skeleton: " + ($sFromFR -join ', ')) }

# patch Core.chs [Language] -> Simplified Chinese
$coreChs = Join-Path $chsSys 'Core.chs'
if (Test-Path $coreChs) {
    $t = (Read-CpText $coreChs) -split "`r`n|`n"
    $out = New-Object System.Text.StringBuilder
    $inLang = $false
    foreach ($ln in $t) {
        if ($ln -match '^\s*\[(.+)\]\s*$') { $inLang = ($matches[1] -ieq 'Language') }
        if ($inLang -and $ln -match '^\s*Language=') { [void]$out.AppendLine('Language=Chinese (Simplified)'); continue }
        if ($inLang -and $ln -match '^\s*LangId=')   { [void]$out.AppendLine('LangId=4');   continue }  # LANG_CHINESE
        if ($inLang -and $ln -match '^\s*SubLangId='){ [void]$out.AppendLine('SubLangId=2');continue }  # SUBLANG_CHINESE_SIMPLIFIED (LCID 2052)
        [void]$out.AppendLine($ln)
    }
    Write-CpText $coreChs $out.ToString()
    M "  [OK]  Core.chs [Language] set to Chinese (Simplified) LangId=4 SubLangId=2"
}

# -----------------------------------------------------------------------------
# 2) MapsLocalized: copy ENG FR-key skeletons as .chs; ship English pool as ref.
# -----------------------------------------------------------------------------
M "=== [2] MapsLocalized (.chs skeletons + English reference pools) ==="
$chsMapSk = Join-Path $script:RootCHS 'MapsLocalized\chs'
$chsMapSt = Join-Path $script:RootCHS 'MapsLocalized\strings'
New-Item -ItemType Directory -Force -Path $chsMapSk | Out-Null
New-Item -ItemType Directory -Force -Path $chsMapSt | Out-Null
$mk=0; $sk=0
Get-ChildItem $engMapSk -File -Filter *.int | ForEach-Object {
    $name = $_.BaseName
    Write-Bytes (Join-Path $chsMapSk ($name + '.chs')) (Read-Bytes $_.FullName)
    $mk++
    $pool = Join-Path $engMapSt ($name + '.strings.txt')
    if (Test-Path $pool) { Write-Bytes (Join-Path $chsMapSt ($name + '.strings.txt')) (Read-Bytes $pool); $sk++ }
}
M ("  MapsLocalized: chsSkeletons={0} englishPoolsCopied={1}" -f $mk, $sk)

# -----------------------------------------------------------------------------
# 3) Textures: placeholder .chs_utx from English base (AeonsFonts needs CJK).
# -----------------------------------------------------------------------------
M "=== [3] Textures (.chs_utx placeholders) ==="
$chsTex = Join-Path $script:RootCHS 'Textures'
New-Item -ItemType Directory -Force -Path $chsTex | Out-Null
Get-ChildItem (Join-Path $script:RootFR 'Textures') -File -Filter *.frt_utx -EA SilentlyContinue | ForEach-Object {
    $name = ($_.Name -replace '\.frt_utx$','')
    $src = Resolve-FirstFile -Name $name -Ext 'utx' -Dirs $script:TexSearchDirs
    if ($src) {
        Write-Bytes (Join-Path $chsTex ($name + '.chs_utx')) (Read-Bytes $src)
        M ("  [OK]  {0}.chs_utx  (English placeholder)" -f $name)
    } else { M ("  [MISS]{0} (no English .utx)" -f $name) }
}
M "  NOTE: AeonsFonts.chs_utx MUST be rebuilt with a Simplified-Chinese glyph set"
M "        (see _README_CHS.txt) or CJK text will not render."

# -----------------------------------------------------------------------------
# 4) Sounds: placeholder .chs_uax from English base.
# -----------------------------------------------------------------------------
M "=== [4] Sounds (.chs_uax placeholders) ==="
$chsSnd = Join-Path $script:RootCHS 'Sounds'
New-Item -ItemType Directory -Force -Path $chsSnd | Out-Null
Get-ChildItem (Join-Path $script:RootFR 'Sounds') -File -Filter *.frt_uax -EA SilentlyContinue | ForEach-Object {
    $name = ($_.Name -replace '\.frt_uax$','')
    $src = Resolve-FirstFile -Name $name -Ext 'uax' -Dirs $script:SndSearchDirs
    if ($src) {
        Write-Bytes (Join-Path $chsSnd ($name + '.chs_uax')) (Read-Bytes $src)
        M ("  [OK]  {0}.chs_uax  (English placeholder)" -f $name)
    } else { M ("  [MISS]{0} (no English .uax)" -f $name) }
}

# -----------------------------------------------------------------------------
# 5) Source\chs\ShellTextures: ImportTextures.uc template for UI rebuild.
# -----------------------------------------------------------------------------
M "=== [5] Source\chs\ShellTextures ==="
$tpl = Join-Path $script:RootENG 'Source\int\ShellTextures\Classes\ImportTextures.uc'
if (-not (Test-Path $tpl)) { $tpl = Resolve-FirstFile -Name 'ImportTextures' -Ext 'uc' -Dirs @((Join-Path $script:RootFR 'Source\frt\ShellTextures\Classes')) }
if ($tpl -and (Test-Path $tpl)) {
    Write-Bytes (Join-Path $script:RootCHS 'Source\chs\ShellTextures\Classes\ImportTextures.uc') (Read-Bytes $tpl)
    M "  [OK]  ImportTextures.uc template copied"
} else { M "  [MISS] ImportTextures.uc template" }

# 5b) Backfill English BMPs (UNMODIFIED - no redraw) into Source\chs\ShellTextures so
#     `ucc make` can build an identity-English ShellTextures.chs_utx placeholder.
$chsBmp = @(Get-ChildItem $script:TexENG -Filter *.bmp -EA SilentlyContinue)
if ($chsBmp.Count -gt 0) {
    $dst = Join-Path $script:RootCHS 'Source\chs\ShellTextures'
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item (Join-Path $script:TexENG '*.bmp') $dst -Force
    M ("  [OK]  backfilled {0} English BMP(s) -> Source\chs\ShellTextures (placeholder, no redraw)" -f $chsBmp.Count)
} else { M "  (no BMPs in texture\ENG; run build-eng -ExportBmp first)" }

# -----------------------------------------------------------------------------
# 6) README + System.ini snippet (guidance only; does NOT modify the game).
# -----------------------------------------------------------------------------
M "=== [6] _README_CHS.txt + language snippet ==="
$readme = @'
Clive Barker's Undying - Renewal 1.5.3 Simplified-Chinese (chs) COMMUNITY PATCH
================================================================================
STATUS: translation scaffold (structure complete, text is English placeholder).
Built by script\build-chs.ps1 from Renewal_1.5.3_ENG + Renewal_1.5.3_FR.

LAYOUT (mirrors the French pack)
  System\<pkg>.chs            engine/UI strings (edit values to Chinese)
  System\Core.chs             [Language]=Chinese (Simplified), LangId=4 SubLangId=2
  MapsLocalized\chs\<map>.chs per-map strings (blank value; #fr= keeps French ref)
  MapsLocalized\strings\*.strings.txt  English recovered from the .sac for reference
  Textures\*.chs_utx          fonts/UI (MUST rebuild for CJK - see below)
  Sounds\*.chs_uax            localized voice/sfx (currently English placeholder)
  Source\chs\ShellTextures\   ImportTextures.uc template for the UI package

HOW TO ACTIVATE (manual - this patch never edits the game itself)
  1) Copy these folders into the game directory (Clive Barkers Undying\),
     or extract the finished patch there.
  2) Pick the language via UndyingLauncher.exe, or edit
     System\System.ini  ->  [Engine.Engine]  ->  Language=chs
  3) To make the language appear in the launcher, System\Core.chs must exist
     (it does in this patch).

ENCODING / FONT WARNING (important for Chinese)
  The base game reads localization files as single-byte ANSI (CP1252) and the
  in-engine font only carries Latin glyphs. To display Simplified Chinese you
  must do BOTH:
    (a) Save every edited .chs file in the codepage the patched engine expects.
        For a GBK/GB2312-capable build use ANSI codepage 936; the Renewal
        Vulkan/D3D9 builds may accept UTF-8 (test on one string first).
    (b) Rebuild a CJK font texture so glyphs exist. Per the Renewal docs:
          ucc EngineRenewal.ExtractFonts Aeons.u
        (fonts now live in AeonsFonts.utx), then replace Textures\AeonsFonts.chs_utx
        with a version containing Chinese glyphs. UI bitmap text comes from
        ShellTextures.utx (see Source\chs\ShellTextures + ucc make).

TRANSLATION WORKFLOW
  - System files are pre-seeded with English; replace each value's English with
    Chinese, keep keys/section names and %s / %i / %i tokens intact.
  - Map files: value lines are blank; the matching English candidate is in
    MapsLocalized\strings\<map>.strings.txt, the French original is in the
    adjacent "#fr=" comment. Fill Key=<Chinese>.
  - Preserve the file's line endings and section headers.

NOTHING IN THIS PATCH OVERWRITES THE GAME AUTOMATICALLY.
'@
Write-CpText (Join-Path $script:RootCHS '_README_CHS.txt') $readme

$snippet = @'
; --- Enable the Simplified-Chinese (chs) language ---
; In the GAME folder: System\System.ini, section [Engine.Engine], change:
;     Language=int
; to:
;     Language=chs
; (or select "Chinese (Simplified)" in UndyingLauncher.exe once Core.chs is present)
'@
Write-CpText (Join-Path $script:RootCHS '_System.ini.language-chs.txt') $snippet
M "  [OK]  _README_CHS.txt and _System.ini.language-chs.txt written"

# ---- manifest ----
Write-CpText (Join-Path $script:RootCHS '_manifest.txt') $manifest.ToString()
M "=== CHS build done. See Renewal_1.5.3_CHS\_manifest.txt ==="
