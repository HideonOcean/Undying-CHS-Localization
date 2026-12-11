# Clive Barker's Undying — 简体中文本地化 / Simplified Chinese Localization

> 一个面向 **UE1（Unreal Engine 1）** 老游戏的本地化工程样本：
> 文本覆盖、位图字体重建、运行时 GBK 解码钩子，以及“零覆盖”补丁打包。
> 本项目**不发布 Release**，仓库只包含分析文档、工作流脚本与钩子源码；
> 不包含游戏本体、游戏资源或完整译文。

**English README:** [README.en.md](README.en.md)

---

## 1. 项目简介

《克莱夫·巴克：不死之灵》（Clive Barker's Undying，1999）是 UE1 时代的经典恐怖 FPS。
社区补丁 **Renewal 1.5.3** 为它带来了宽屏、字幕、Vulkan、手柄等现代化改进。
本项目的目标是以 Renewal 为运行基座，制作 **简体中文语言包**，并记录一套可复用的
老游戏本地化方法。

核心难点不在翻译，而在引擎：

> **这个游戏不支持宽字符。**
>
> - PC 版文本管线是单字节 ANSI（`TCHAR == ANSICHAR`）；
> - 引擎没有 `MultiByteToWideChar` / `WideCharToMultiByte` / DBCS / GDI TrueType 文本路径；
> - 字体是 UE1 位图 `UFont`，`CharactersPerPage = 256`，字形按单字节索引，天然只有 ≤256 槽；
> - 因此 GBK/UTF-8 中文**不能**直接写进 `.chs` 文本层显示。

本项目的解决办法：

1. **运行时 GBK 双字节解码**：`winmm.dll` 代理 + MinHook/就地补丁，把引擎逐字形循环
   改成“识别 GBK 引导字节 + 尾随字节，合成 16 位索引”；
2. **多页 UFont 图集**：把 GBK 码位映射到 96 页 × 256 槽的 CJK 图集，按字体对象/调色板
   分成日记棕字与字幕白字；
3. **零覆盖分发**：字体经 Ultimate ASI Loader 的 `update\` 虚拟文件层供给，
   游戏原 `Textures\AeonsFonts.utx` 一字不改；语言/字体配置由钩子启动时劫持。

---

## 2. 仓库内容

```
.
├─ README.md / README.en.md     中英说明
├─ docs/
│  ├─ 01-workflow.md            完整汉化工作链路（现行工作要点）
│  ├─ 02-bug-log.md             Bug/故障/回归台账（60 条）
│  ├─ 03-game-formats.md        UE1 包格式、文本层、字体结构分析
│  ├─ 04-font-cjk.md            CJK 字体图集与 GBK 索引
│  ├─ 05-engine-hook.md         winmm 代理、补丁点、渲染路径
│  ├─ 06-build.md               MinGW 构建与冒烟
│  └─ 07-references.md          工具、项目、文档参考
├─ scripts/                     工作流脚本（Python / PowerShell）
│  ├─ checks/                   门禁反向自检、术语修正
│  ├─ ps1/                      英文/法文参考包生成、工具获取
│  └─ reverse-engineering/      Ghidra 分析脚本
├─ hook/                        winmm.dll 代理与 GAS 补丁源码
├─ skills/dialogue-localization/ 翻译/一校/二校 Skill
├─ configs/                     配置样例（不含游戏文本）
└─ examples/                    合成示例（不含版权文本）
```

> 本仓库**不包含**：游戏本体、`Renewal_1.5.3` 补丁、`.u/.utx/.uax/.sac` 资源、
> 完整翻译 CSV、字体文件、编译产物或第三方二进制。

---

## 3. 本地化可行流程（通用）

### 3.1 先判断引擎能力

在动手翻译前，先回答三个问题：

1. **文本层是否支持多字节？** 查引擎/DLL 是否导入 `MultiByteToWideChar`、`IsDBCSLeadByte`、
   `GetCPInfo`、`CreateFont`、`DrawTextA` 等；还是纯单字节 `TCHAR=ANSICHAR`。
2. **字体是位图还是 TrueType？** UE1 的 `UFont` 是位图图集，`CharactersPerPage` 通常 256；
   `Type=TrueType` 在很多老版本里不可用。
3. **文本/字体/贴图分别在哪个包？** 决定哪些只需改文本、哪些必须解包重建。

本项目的结论：**文本层单字节、字体位图、必须打运行时解码补丁**。

### 3.2 解包 / 查看游戏资源

| 资源 | 说明 | 工具 |
|---|---|---|
| `.u` / `.utx` / `.uax` / `.ukx` / `.sac` | 同一套 UE1 包，签名 `C1 83 2A 9E` | `UCC.exe`（`BatchExport`/`make`）、UModel/UEViewer |
| `.int` / `.frt` / `.chs` | CP1252/ANSI INI 文本，无 BOM + CRLF | 文本编辑器 / Python 显式编码 |
| `.sac` map | 64KB 分块 raw-deflate；本地化覆盖不需要重打包 | 自写 zlib 分块解压 / UModel |
| `.utx` 字体 | UE1 `UFont` 位图字体包 | 本项目脚本 + UCC 验证 |

`UCC.exe` 的关键命令：

```bash
# 导出 UI 贴图（BMP）
UCC.exe BatchExport UndyingShellPC.u Texture bmp .\out
UCC.exe BatchExport ShellTextures.utx Texture bmp .\out

# 从 Aeons.u 提取字体（Renewal 引擎，非原版 UCC）
ucc EngineRenewal.ExtractFonts Aeons.u

# 用 ImportTextures.uc 重建 ShellTextures
ucc make
```

> **坑**：UCC 按空格分词；游戏目录含空格会导致 argv 错位。
> 必须在无空格路径运行（`subst` 或把 System 复制到 `tool/UCC`）。

### 3.3 文本分析

- 找出语言令牌机制：`System.ini [Engine.Engine] Language=<3字母>`；
  覆盖文件按 `.<令牌>` 后缀加载（法语 `frt`、简中 `chs`）。
- 主文本：`System/Aeons.int`（日记/物品/目标）、`Subtitles.int`（字幕）、
  `undyingshellpc.int`（外壳/设置）、`MapsLocalized/<lang>/*`（地图专属）。
- 控制码必须原样保留：`&n`（换行）、`~P`（分页/署名）、`&i journalart.x &i`（插图）、
  `&d=<秒>`（字幕时长）。
- **硬约束**：单个 INI 属性值 512 B 上限；书页有效行宽 235 px；
  中文没有空格，必须手动插 ` &n ` 断点（详见 `docs/01-workflow.md`）。

文本流水线：

```
.csv（键值,原文,译文）
  → 校验（术语/标签/ID/字节上限）
  → .chs（GBK）
  → 断行（journal_wrap）
  → 对账（loc_audit）
  → 自检（verify_journal_breaks）
  → 打包
```

### 3.4 字体分析

UE1 `UFont` 的关键字段：

| 偏移 | 字段 |
|---|---|
| `+0x28` | `CharactersPerPage`（CPP，2 的幂，通常 256） |
| `+0x2c` | `Pages`（`FFontPage`，步长 0x10） |
| `+0x30` | `NumPages` |
| `+0x38` | `CharacterMap` |
| `+0x4c` | CharacterMap 存在标志 |

`FFontCharacter`（步长 0x10）：`StartU, StartV, SizeU, SizeV`。

字体 blob 序列化：

```
00 + NumPages(fci) + 每页[ texref(fci) + NumChars(fci) + N×16B ] + CPP(int32=256) + 5B
```

**硬约束**：

- `U*V ≤ 1048575`（`+0x37` 的 `fci(USize*VSize)` 必须 3 字节；512×1024 可用）；
- 调色板字节序 **RGBA**（byte0=R），不是 BGRA；
- 导出身份 = **`(Outer, Name)`**，同名同 Outer 会静默合并；
- 新名字必须全文唯一，不能改旧名（`Texture`/`Palette` 被 import 表按索引引用）。

GBK 索引公式：

```
idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
page  = idx16 / 256
chr   = idx16 % 256
```

`汉 = BA BA` → `idx16 = 0x2C3A` → page 44, chr 58。

### 3.5 运行时钩子

本项目的 `winmm.dll` 做四件事：

1. 转发 192 个 winmm 导出（`winmm_thunks.S`）；
2. MinHook + 就地补丁，改引擎逐字形循环；
3. 识别 GBK 双字节对，合成 16 位索引并替换为 CJK 字体；
4. 启动时强制 `Language=chs`、`SmallFont=CJKSmall`、`JournalFont=Dauphin16_Skinny`。

补丁点（相对 RVA）：

| 路径 | 模块 | 补丁 |
|---|---|---|
| 日记/任务书 `UScriptedTexture` | `Engine.dll` | `execDrawText` `0xD9ED2`、`execTextSize` `0xDAD25` |
| Renewal 字幕 `UCanvasNew` | `EngineRenewal.dll` | `WrappedPrintNew` 循环回边 `0x1FF41` |
| Renewal 字幕测长 | `EngineRenewal.dll` | `execTextSize` `0x20C80` |
| 旧 Canvas 路径 | `Engine.dll` | `WrappedPrint` `0x64464/0x64720`、`execTextSize` `0x666A0` |

> Renewal 用自有 `UCanvasNew` 替换了引擎 Canvas 渲染，所以打 `Engine.dll` 的 Canvas 补丁
> 对 Renewal 字幕无效；字幕必须打 `EngineRenewal.dll`。

### 3.6 打包 / 部署

**零覆盖**目录结构（镜像游戏根目录）：

```
Renewal_1.5.3_CHS/
├─ System/
│  ├─ *.chs                      语言文本（新增）
│  ├─ winmm.dll                  引擎钩子（新增）
│  ├─ dinput8.dll                Ultimate ASI Loader（新增）
│  └─ update/Textures/AeonsFonts.utx   CJK 字体（虚拟层）
├─ MapsLocalized/chs/*.chs       地图文本（新增）
├─ 安装到游戏目录.bat
└─ 部署说明.txt
```

安装 = 把 `System`（含 `update`）与 `MapsLocalized` 复制到游戏根目录；
**不要覆盖** `Textures/AeonsFonts.utx`。卸载 = 删除新增文件即可还原。

---

## 4. 工作流工具使用

### 4.1 文本链

```bash
# CSV → .chs（GBK）
python -B -I scripts/loc_csv_bridge.py csv2txt --encoding gbk

# 日记/Objectives 断行
python -B -I scripts/journal_wrap.py

# 对账门禁
python -B -I scripts/loc_audit.py

# GetLine 断行自检
python -B -I scripts/verify_journal_breaks.py --chs <Aeons.chs> --glyph-w 18

# 打包
python -B -I scripts/pack_chs.py
```

### 4.2 地图链

```bash
python -B -I scripts/maps_bridge.py build    # FR schema + 英文池 → CSV
python -B -I scripts/maps_bridge.py apply    # CSV → 包 .chs（字节级原位）
python -B -I scripts/maps_bridge.py deploy   # 包 → 游戏
python -B -I scripts/maps_bridge.py stat     # 三处一致性
```

### 4.3 字体链

```bash
python -B -I scripts/font_charset.py scan
python -B -I scripts/font_charset.py charlist
python -B -I scripts/font_rebuild_12x18.py --utx <AeonsFonts.utx>
python -B -I scripts/font_small.py --utx <AeonsFonts.utx>
python -B -I scripts/font_audit.py --utx <AeonsFonts.utx> --pages 51
```

### 4.4 翻译 Skill

`skills/dialogue-localization/` 是 EN→FR→ZH 三阶段翻译/一校/二校流水线：

```bash
python skills/dialogue-localization/scripts/extract.py <csv>
python skills/dialogue-localization/scripts/apply.py <csv> <workbook.json>
python skills/dialogue-localization/scripts/validate.py <csv>
python skills/dialogue-localization/scripts/scan_first_proof.py <csv> --strict
python skills/dialogue-localization/scripts/scan_second_proof.py <csv>
python skills/dialogue-localization/scripts/ledger.py --all
```

---

## 5. 构建

**唯一工具链：MinGW i686**（GAS 汇编必需）。

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"

gcc -m32 -Os -g0 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -shared \
    hook/winmm_proxy.c hook/winmm_slots.c hook/winmm_thunks.S hook/gbk_patch.S \
    package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libwinmm.a hook/winmm.def -o Output/winmm.dll
```

详见 `docs/06-build.md`。

---

## 6. 参考与致谢

**游戏 / 社区补丁**

- Clive Barker's Undying（GOG GOY 版）
- [Renewal 1.5.3](https://www.moddb.com/mods/undying-renewal) — 社区现代化补丁
- `Localizations for Undying Renewal.txt` — 官方本地化机制说明

**工具 / 项目**

- [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) — `update\` 虚拟文件层
- [MinHook](https://github.com/TsudaKageyu/minhook) — 函数级 hook
- [Ghidra](https://ghidra-sre.org/) / [x64dbg](https://x64dbg.com/) — 反汇编/调试
- [UModel / UEViewer](https://www.gildor.org/projects/umodel) — UE 包查看
- [SR_GAME_CHINESE](https://github.com/HaoJun0823/SR_GAME_CHINESE) — 运行时汉化工程参考
- NOLF / NOLF2 汉化笔记 — GDI 代理与逐字形渲染参考
- [Undying Wiki](https://undying.fandom.com/) — 专名/剧情考据

**字体**

- 思源黑体 Source Han Sans SC（SIL Open Font License）

详见 `docs/07-references.md`。

---

## 7. 法律声明

- 本项目为**个人学习/研究性质**的本地化工程记录，**不提供游戏本体、游戏资源或完整译文**。
- 《Clive Barker's Undying》及其相关素材版权归原权利人与发行商所有。
- Renewal 补丁、Ultimate ASI Loader、MinHook 等第三方组件遵循各自许可证。
- 仓库中的代码（`scripts/`、`hook/`）以 MIT License 提供；文档以 CC BY-SA 4.0 提供。
- 请支持正版游戏。

---

## 8. 已知限制

- 5 条日记正文因特定类的类级问题仍空白（详见 `docs/02-bug-log.md` BUG-021）。
- 主菜单/按钮文字烧在 `ShellTextures` 位图里，暂未重绘。
- 配音未本地化，先做字幕。
- 本项目**不发布 Release**；仓库只作技术记录与工具参考。
