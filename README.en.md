# Clive Barker's Undying — Simplified Chinese Localization

> A localization engineering case study for a **UE1 (Unreal Engine 1)** game:
> text overrides, bitmap-font atlas rebuilding, a runtime GBK decoder hook, and
> “zero-overwrite” patch packaging.
> This repository has **no releases**. It contains analysis documents, workflow
> scripts and hook source only — no game, no game assets, no full translation data.

**中文说明:** [README.md](README.md)

---

## 1. Overview

*Clive Barker's Undying* (1999) is a classic UE1 horror FPS. The community patch
**Renewal 1.5.3** adds widescreen support, subtitles, Vulkan, controller support and
many quality-of-life fixes. This project builds a **Simplified Chinese language pack**
on top of Renewal and documents a reusable approach to localizing old games.

The hard part is not translation — it is the engine:

> **The game does not support wide characters.**
>
> - The PC text pipeline is single-byte ANSI (`TCHAR == ANSICHAR`).
> - The engine has no `MultiByteToWideChar` / `WideCharToMultiByte` / DBCS / GDI
>   TrueType text path.
> - Fonts are UE1 bitmap `UFont` atlases with `CharactersPerPage = 256`, indexed by
>   one byte; there are at most 256 glyph slots.
> - Therefore GBK/UTF-8 Chinese **cannot** be rendered by simply writing it into
>   `.chs` text files.

The solution used here:

1. **Runtime GBK double-byte decoding** — a `winmm.dll` proxy with MinHook / in-place
   patches rewrites the engine's per-glyph loops to combine a GBK lead byte and trail
   byte into a 16-bit glyph index.
2. **Multi-page UFont atlas** — GBK code points are mapped across 96 pages × 256
   slots, with separate palettes for brown journal text and white subtitle text.
3. **Zero-overwrite distribution** — the CJK font is supplied through Ultimate ASI
   Loader's `update\` virtual file layer; the original `Textures\AeonsFonts.utx` is
   never modified. Language/font configuration is hijacked at runtime.

---

## 2. Repository layout

```
.
├─ README.md / README.en.md     Chinese / English documentation
├─ docs/
│  ├─ 01-workflow.md            Full localization workflow (current working notes)
│  ├─ 02-bug-log.md             60 bug / failure / regression entries
│  ├─ 03-game-formats.md        UE1 package, text layer and font structures
│  ├─ 04-font-cjk.md            CJK atlas and GBK indexing
│  ├─ 05-engine-hook.md         winmm proxy, patch sites, render paths
│  ├─ 06-build.md               MinGW build and smoke tests
│  └─ 07-references.md          Tools, projects and docs
├─ scripts/                     Workflow scripts (Python / PowerShell)
│  ├─ checks/                   Gate self-tests, glossary fixes
│  ├─ ps1/                      ENG/FR reference builders, tool fetch
│  └─ reverse-engineering/      Ghidra analysis scripts
├─ hook/                        winmm.dll proxy and GAS patch source
├─ skills/dialogue-localization/ Translation/proofreading skill
├─ configs/                     Example configs (no game text)
└─ examples/                    Synthetic examples (no copyrighted text)
```

> **Not included:** the game, the Renewal patch, `.u/.utx/.uax/.sac` assets, full
> translation CSVs, font files, compiled binaries or third-party binaries.

---

## 3. A practical localization workflow

### 3.1 Determine engine capabilities first

Before translating, answer three questions:

1. **Does the text layer support multi-byte?** Check imports such as
   `MultiByteToWideChar`, `IsDBCSLeadByte`, `GetCPInfo`, `CreateFont`, `DrawTextA`;
   or whether it is pure single-byte `TCHAR=ANSICHAR`.
2. **Is the font a bitmap or TrueType?** UE1 `UFont` is a bitmap atlas, usually with
   `CharactersPerPage = 256`; `Type=TrueType` is often unsupported in old builds.
3. **Where do text, fonts and textures live?** This decides what can be edited as
   plain text and what must be unpacked/rebuilt.

Conclusion for this game: **single-byte text, bitmap fonts, runtime decoder hook
required**.

### 3.2 Unpack / inspect game resources

| Resource | Notes | Tool |
|---|---|---|
| `.u` / `.utx` / `.uax` / `.ukx` / `.sac` | Same UE1 package format, signature `C1 83 2A 9E` | `UCC.exe` (`BatchExport`/`make`), UModel/UEViewer |
| `.int` / `.frt` / `.chs` | CP1252/ANSI INI text, no BOM + CRLF | Text editor / Python with explicit encoding |
| `.sac` map | 64 KB raw-deflate chunks; no repack needed for localization | Custom zlib chunk reader / UModel |
| `.utx` fonts | UE1 `UFont` bitmap font package | Project scripts + UCC validation |

Key `UCC.exe` commands:

```bash
# Export UI textures (BMP)
UCC.exe BatchExport UndyingShellPC.u Texture bmp .\out
UCC.exe BatchExport ShellTextures.utx Texture bmp .\out

# Extract fonts from Aeons.u (Renewal engine, not the original UCC)
ucc EngineRenewal.ExtractFonts Aeons.u

# Rebuild ShellTextures with ImportTextures.uc
ucc make
```

> **Gotcha:** UCC splits its command line on spaces. A game path containing spaces
> corrupts argv. Run it from a space-free path (`subst`, or copy `System` to
> `tool/UCC`).

### 3.3 Text analysis

- Find the language-token mechanism: `System.ini [Engine.Engine] Language=<3-letter>`;
  override files are loaded by `.<token>` suffix (French `frt`, Chinese `chs`).
- Main text: `System/Aeons.int` (journal/items/objectives), `Subtitles.int`,
  `undyingshellpc.int`, and `MapsLocalized/<lang>/*`.
- Preserve control codes exactly: `&n` (newline), `~P` (page/signature),
  `&i journalart.x &i` (illustration), `&d=<seconds>` (subtitle duration).
- **Hard limits:** each INI value is capped at 512 bytes; the journal line width is
  235 px; Chinese has no spaces, so ` &n ` breakpoints must be inserted manually
  (see `docs/01-workflow.md`).

Text pipeline:

```
.csv (key,source,translation)
  → validation (glossary/tags/IDs/byte cap)
  → .chs (GBK)
  → wrapping (journal_wrap)
  → reconciliation (loc_audit)
  → GetLine self-test (verify_journal_breaks)
  → packaging
```

### 3.4 Font analysis

Key UE1 `UFont` fields:

| Offset | Field |
|---|---|
| `+0x28` | `CharactersPerPage` (CPP, power of two, usually 256) |
| `+0x2c` | `Pages` (`FFontPage`, stride 0x10) |
| `+0x30` | `NumPages` |
| `+0x38` | `CharacterMap` |
| `+0x4c` | CharacterMap-present flag |

`FFontCharacter` (stride 0x10): `StartU, StartV, SizeU, SizeV`.

Font blob serialization:

```
00 + NumPages(fci) + per page[ texref(fci) + NumChars(fci) + N×16B ] + CPP(int32=256) + 5B
```

**Hard constraints:**

- `U*V ≤ 1048575` (`fci(USize*VSize)` at `+0x37` must remain 3 bytes; 512×1024 works).
- Palette byte order is **RGBA** (byte0 = R), not BGRA.
- Object identity is **`(Outer, Name)`**; duplicate identity is silently merged.
- New names must be globally unique; do not rename existing ones (`Texture`/`Palette`
  are referenced by index by the import table).

GBK index formula:

```
idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
page  = idx16 / 256
chr   = idx16 % 256
```

`汉 = BA BA` → `idx16 = 0x2C3A` → page 44, chr 58.

### 3.5 Runtime hook

The project's `winmm.dll` does four things:

1. Forwards 192 winmm exports (`winmm_thunks.S`).
2. Uses MinHook + in-place patches to rewrite the engine's per-glyph loops.
3. Detects GBK double-byte pairs, builds a 16-bit index and swaps in the CJK font.
4. Forces `Language=chs`, `SmallFont=CJKSmall`, `JournalFont=Dauphin16_Skinny`
   at startup.

Patch sites (RVA):

| Path | Module | Patch |
|---|---|---|
| Journal/objectives `UScriptedTexture` | `Engine.dll` | `execDrawText` `0xD9ED2`, `execTextSize` `0xDAD25` |
| Renewal subtitles `UCanvasNew` | `EngineRenewal.dll` | `WrappedPrintNew` loop back-edge `0x1FF41` |
| Renewal subtitle measuring | `EngineRenewal.dll` | `execTextSize` `0x20C80` |
| Legacy Canvas path | `Engine.dll` | `WrappedPrint` `0x64464/0x64720`, `execTextSize` `0x666A0` |

> Renewal replaces the engine Canvas renderer with its own `UCanvasNew`, so patching
> `Engine.dll`'s Canvas has no effect on Renewal subtitles; the `EngineRenewal.dll`
> sites are required.

### 3.6 Packaging / deployment

**Zero-overwrite** layout (mirrors the game root):

```
Renewal_1.5.3_CHS/
├─ System/
│  ├─ *.chs                      Language text (new)
│  ├─ winmm.dll                  Engine hook (new)
│  ├─ dinput8.dll                Ultimate ASI Loader (new)
│  └─ update/Textures/AeonsFonts.utx   CJK font (virtual layer)
├─ MapsLocalized/chs/*.chs       Map text (new)
├─ install.bat
└─ README.txt
```

Install = copy `System` (including `update`) and `MapsLocalized` into the game root.
**Do not overwrite** `Textures/AeonsFonts.utx`. Uninstall = delete the added files.

---

## 4. Workflow tools

### 4.1 Text chain

```bash
python -B -I scripts/loc_csv_bridge.py csv2txt --encoding gbk
python -B -I scripts/journal_wrap.py
python -B -I scripts/loc_audit.py
python -B -I scripts/verify_journal_breaks.py --chs <Aeons.chs> --glyph-w 18
python -B -I scripts/pack_chs.py
```

### 4.2 Map chain

```bash
python -B -I scripts/maps_bridge.py build
python -B -I scripts/maps_bridge.py apply
python -B -I scripts/maps_bridge.py deploy
python -B -I scripts/maps_bridge.py stat
```

### 4.3 Font chain

```bash
python -B -I scripts/font_charset.py scan
python -B -I scripts/font_charset.py charlist
python -B -I scripts/font_rebuild_12x18.py --utx <AeonsFonts.utx>
python -B -I scripts/font_small.py --utx <AeonsFonts.utx>
python -B -I scripts/font_audit.py --utx <AeonsFonts.utx> --pages 51
```

### 4.4 Translation skill

`skills/dialogue-localization/` implements the EN→FR→ZH three-stage
translate/proofread pipeline:

```bash
python skills/dialogue-localization/scripts/extract.py <csv>
python skills/dialogue-localization/scripts/apply.py <csv> <workbook.json>
python skills/dialogue-localization/scripts/validate.py <csv>
python skills/dialogue-localization/scripts/scan_first_proof.py <csv> --strict
python skills/dialogue-localization/scripts/scan_second_proof.py <csv>
python skills/dialogue-localization/scripts/ledger.py --all
```

---

## 5. Build

**Single toolchain: MinGW i686** (required for GAS assembly).

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"

gcc -m32 -Os -g0 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -shared \
    hook/winmm_proxy.c hook/winmm_slots.c hook/winmm_thunks.S hook/gbk_patch.S \
    package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libwinmm.a hook/winmm.def -o Output/winmm.dll
```

See `docs/06-build.md`.

---

## 6. References & acknowledgements

**Game / mod**

- Clive Barker's Undying (GOG GOY edition)
- [Renewal 1.5.3](https://www.moddb.com/mods/undying-renewal)
- `Localizations for Undying Renewal.txt` — official localization notes

**Tools / projects**

- [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) — `update\` virtual layer
- [MinHook](https://github.com/TsudaKageyu/minhook) — function hooking
- [Ghidra](https://ghidra-sre.org/) / [x64dbg](https://x64dbg.com/) — reverse engineering
- [UModel / UEViewer](https://www.gildor.org/projects/umodel) — UE package viewer
- [SR_GAME_CHINESE](https://github.com/HaoJun0823/SR_GAME_CHINESE) — runtime localization reference
- NOLF / NOLF2 localization notes — GDI proxy and per-glyph rendering reference
- [Undying Wiki](https://undying.fandom.com/) — lore/name reference

**Font**

- Source Han Sans SC (SIL Open Font License)

See `docs/07-references.md`.

---

## 7. Legal

- This is a personal study/research record. It does **not** distribute the game,
  game assets or the full translation.
- *Clive Barker's Undying* and related assets belong to their respective owners.
- Renewal, Ultimate ASI Loader, MinHook and other third-party components follow
  their own licenses.
- Code in `scripts/` and `hook/` is MIT-licensed; documents are CC BY-SA 4.0.
- Please support the official release.

---

## 8. Known limitations

- Five journal entries remain blank due to a class-level engine quirk
  (see `docs/02-bug-log.md`, BUG-021).
- Main-menu/button text is baked into `ShellTextures` bitmaps and has not been
  repainted.
- Voice-over is not localized; subtitles are done first.
- **No releases** — this repository is a technical record and tool reference.
