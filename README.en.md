# Clive Barker's Undying — UE1 CJK Rendering Toolkit

> A UE1 (Unreal Engine 1) engineering record:
> package format analysis, bitmap-font atlas rebuilding, a runtime GBK decoder hook,
> and zero-overwrite patch packaging.
>
> **Scope:** this repository provides **program/tooling only** — unpacking/repacking,
> fonts, engine hook and build. **Text translation, proofreading, glossaries and the
> translation, proofreading and glossaries are out of scope**; localization text is
> handled elsewhere.
> **No releases**, no game, no game assets, no full translation, no compiled binaries.

**中文说明:** [README.md](README.md)

---

## 1. Key finding: the game does not support wide characters

*Clive Barker's Undying* (1999) is a UE1 game. Its PC text pipeline is **single-byte ANSI**:

- `TCHAR == ANSICHAR`, glyphs are fetched one byte at a time;
- `Engine.dll` / `Render.dll` have no `MultiByteToWideChar` / `WideCharToMultiByte` /
  `IsDBCSLeadByte` / `CreateFont` / `DrawTextA` text rendering path;
- fonts are UE1 bitmap `UFont` atlases with `CharactersPerPage = 256` (power-of-two
  assertion), indexed by one byte; at most 256 glyph slots;
- therefore GBK/UTF-8 Chinese **cannot** be rendered by writing it into `.chs` text files.

The program-side solution in this repository:

1. **Runtime GBK double-byte decoding** — a `winmm.dll` proxy with MinHook / in-place
   patches rewrites the engine's per-glyph loops to combine a GBK lead byte and trail
   byte into a 16-bit glyph index;
2. **Multi-page UFont atlas** — GBK code points mapped across 96 pages × 256 slots,
   with separate palettes for brown journal text and white subtitles;
3. **Zero-overwrite distribution** — the CJK font is supplied through Ultimate ASI
   Loader's `update\` virtual file layer; the original `Textures\AeonsFonts.utx` is
   never modified. Language/font configuration is hijacked at runtime.

---

## 2. Repository layout

```
.
├─ README.md / README.en.md
├─ docs/
│  ├─ 01-game-formats.md     UE1 package, text layer and font-package structures
│  ├─ 02-font-cjk.md         CJK atlas, GBK indexing, glyph baking
│  ├─ 03-engine-hook.md      winmm proxy, patch sites, render paths
│  ├─ 04-build.md            MinGW build and smoke tests
│  └─ 05-references.md       Tools, projects and docs
├─ scripts/
│  ├─ font_charset.py        character scan, atlas coverage, charlist
│  ├─ font_rebuild_12x18.py  body multi-page UFont atlas rebuild
│  ├─ font_small.py          SmallFont 12×16 atlas
│  ├─ font_audit.py          UFont package audit
│  ├─ atlas_cov.py           atlas coverage check
│  ├─ pack_chs.py            language-file packaging helper
│  ├─ ps1/                   text/resource extraction, tool fetch, cleanup
│  └─ reverse-engineering/   Ghidra analysis scripts
├─ hook/                     winmm.dll proxy and GAS patch source
├─ package/                  MinHook source (third-party dependency)
└─ configs/                  hook config examples
```

> **Not included:** the game, the Renewal patch, `.u/.utx/.uax/.sac` assets,
> translation tables, glossaries, font files, compiled binaries or third-party
> binaries. **Text translation, the CSV translation pipeline and proofreading
> tools are not part of this repository.**

---

## 3. Program workflow

### 3.1 Unpack / inspect resources

| Resource | Notes | Tool |
|---|---|---|
| `.u` / `.utx` / `.uax` / `.ukx` / `.sac` | Same UE1 package format, signature `C1 83 2A 9E` | `UCC.exe` (`BatchExport`/`make`), UModel/UEViewer |
| `.int` / `.frt` / `.chs` | CP1252/ANSI INI text, no BOM + CRLF | Text editor / explicit-encoding scripts |
| `.sac` map | 64 KB raw-deflate chunks; no repack needed for localization | zlib chunk reader / UModel |
| `.utx` fonts | UE1 `UFont` bitmap font package | project font scripts + UCC validation |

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
> corrupts argv. Run it from a space-free path (`subst`, or copy `System` to `tool/UCC`).

### 3.2 Font analysis / CJK atlas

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

Hard constraints:

- `U*V ≤ 1048575` (`fci(USize*VSize)` at `+0x37` must remain 3 bytes; 512×1024 works);
- palette byte order is **RGBA** (byte0 = R), not BGRA;
- object identity is **`(Outer, Name)`**; duplicate identity is silently merged;
- new names must be globally unique; do not rename existing ones (`Texture`/`Palette`
  are referenced by index by the import table).

GBK index formula:

```
idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
page  = idx16 / 256
chr   = idx16 % 256
```

`汉 = BA BA` → `idx16 = 0x2C3A` → page 44, chr 58.

### 3.3 Runtime hook

The project's `winmm.dll` does four things:

1. Forwards 192 winmm exports (`winmm_thunks.S`);
2. Uses MinHook + in-place patches to rewrite the engine's per-glyph loops;
3. Detects GBK double-byte pairs, builds a 16-bit index and swaps in the CJK font;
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

### 3.4 Packaging / deployment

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

## 4. Tools

### 4.1 Font chain

```bash
python -B -I scripts/font_charset.py scan
python -B -I scripts/font_charset.py charlist
python -B -I scripts/font_rebuild_12x18.py --utx <AeonsFonts.utx>
python -B -I scripts/font_small.py --utx <AeonsFonts.utx>
python -B -I scripts/font_audit.py --utx <AeonsFonts.utx> --pages 51
```

### 4.2 Packaging helper

```bash
python -B -I scripts/pack_chs.py
```

### 4.3 Text/resource extraction (analysis)

`scripts/ps1/` contains helpers to extract English references from the game/Renewal,
decompile `UWindow.u`, fetch reverse-engineering tools and clean temp files. They do
**resource extraction/analysis only**, not translation or proofreading.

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

See [docs/04-build.md](docs/04-build.md).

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
- [Undying Wiki](https://undying.fandom.com/) — lore/name reference

**Font**

- Source Han Sans SC (SIL Open Font License)

See [docs/05-references.md](docs/05-references.md).

---

## 7. Legal

- This is a personal study/research record. It does **not** distribute the game,
  game assets or translations.
- *Clive Barker's Undying* and related assets belong to their respective owners.
- Renewal, Ultimate ASI Loader, MinHook and other third-party components follow
  their own licenses.
- Code in `scripts/` and `hook/` is MIT-licensed; documents are CC BY-SA 4.0.
- Please support the official release.

---

## 8. Known limitations

- Five journal entries remain blank due to a class-level engine quirk
  (`Book_Entry` without explicit Icon / `Pap_Entry`); fixing it requires
  recompiling `Aeons.u`, which crosses the “do not modify the game” red line.
- Main-menu/button text is baked into `ShellTextures` bitmaps and has not been
  repainted.
- Voice-over is not localized.
- **No releases** — this repository is a program/tooling reference only.
