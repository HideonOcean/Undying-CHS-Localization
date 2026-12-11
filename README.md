# Clive Barker's Undying — UE1 中文渲染工具链

> 面向 **UE1（Unreal Engine 1）** 老游戏的 CJK 渲染工程记录：
> UE1 包格式分析、位图字体图集重建、运行时 GBK 解码钩子、零覆盖补丁打包。
>
> **范围声明**：本仓库只提供**程序/工具链**（解包/打包、字体、引擎钩子、构建）。
> **文本翻译、校对、术语表不在本仓库范围**——本地化文本由他者负责。
> 本仓库**不发布 Release**，不包含游戏本体、游戏资源、完整译文或编译产物。

**English README:** [README.en.md](README.en.md)

---

## 1. 结论先行：游戏不支持宽字符

《克莱夫·巴克：不死之灵》（Clive Barker's Undying，1999）是 UE1 游戏，PC 版文本管线是
**单字节 ANSI**：

- `TCHAR == ANSICHAR`，逐字节取字形；
- `Engine.dll` / `Render.dll` 没有 `MultiByteToWideChar` / `WideCharToMultiByte` /
  `IsDBCSLeadByte` / `CreateFont` / `DrawTextA` 文本渲染路径；
- 字体是 UE1 位图 `UFont`：`CharactersPerPage = 256`（2 的幂断言），字形按单字节索引，
  天然只有 ≤256 个槽位；
- 所以 **GBK/UTF-8 中文不能直接写进 `.chs` 文本层显示**。

本仓库提供的程序侧解法：

1. **运行时 GBK 双字节解码**：`winmm.dll` 代理 + MinHook/就地补丁，把
   `Engine.dll` / `EngineRenewal.dll` 的逐字形循环改成“GBK 引导字节 + 尾随字节 →
   16 位字形索引”；
2. **多页 UFont 图集**：把 GBK 码位映射到 96 页 × 256 槽，按字体对象/调色板分成
   日记棕字与字幕白字；
3. **零覆盖分发**：字体经 Ultimate ASI Loader 的 `update\` 虚拟层供给，
   游戏原 `Textures\AeonsFonts.utx` 不改；语言/字体配置由钩子启动时劫持。

---

## 2. 仓库内容

```
.
├─ README.md / README.en.md
├─ docs/
│  ├─ 01-game-formats.md     UE1 包格式、文本层、字体包结构
│  ├─ 02-font-cjk.md         CJK 字体图集、GBK 索引、字形烘焙
│  ├─ 03-engine-hook.md      winmm 代理、补丁点、渲染路径
│  ├─ 04-build.md            MinGW 构建与冒烟
│  └─ 05-references.md       工具、项目、文档参考
├─ scripts/
│  ├─ font_charset.py        扫用字、图集覆盖、字符清单
│  ├─ font_rebuild_12x18.py  正文多页 UFont 图集重建
│  ├─ font_small.py          SmallFont 12×16 图集
│  ├─ font_audit.py          UFont 包结构审计
│  ├─ atlas_cov.py           图集覆盖检查
│  ├─ pack_chs.py            语言文件打包辅助
│  ├─ ps1/                   文本/资源提取、工具获取、清理
│  └─ reverse-engineering/   Ghidra 分析脚本
├─ hook/                     winmm.dll 代理与 GAS 补丁源码
├─ package/                  MinHook 源码（第三方依赖）
└─ configs/                  钩子配置样例
```

> 本仓库**不包含**：游戏本体、`Renewal_1.5.3` 补丁、`.u/.utx/.uax/.sac` 资源、
> 翻译表、术语表、字体文件、编译产物或第三方二进制。
> **文本翻译、CSV 翻译流水线、一校/二校工具不在本仓库范围。**

---

## 3. 程序工作链

### 3.1 解包 / 查看资源

| 资源 | 说明 | 工具 |
|---|---|---|
| `.u` / `.utx` / `.uax` / `.ukx` / `.sac` | 同一套 UE1 包，签名 `C1 83 2A 9E` | `UCC.exe`（`BatchExport`/`make`）、UModel/UEViewer |
| `.int` / `.frt` / `.chs` | CP1252/ANSI INI 文本，无 BOM + CRLF | 文本编辑器 / 显式编码脚本 |
| `.sac` map | 64 KB 分块 raw-deflate；本地化覆盖不需要重打包 | zlib 分块解压 / UModel |
| `.utx` 字体 | UE1 `UFont` 位图字体包 | 本项目字体脚本 + UCC 验证 |

`UCC.exe` 关键命令：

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

### 3.2 字体分析 / CJK 图集

UE1 `UFont` 关键字段：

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

硬约束：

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

### 3.3 运行时钩子

`winmm.dll` 做四件事：

1. 转发 192 个 winmm 导出（`winmm_thunks.S`）；
2. MinHook + 就地补丁，改引擎逐字形循环；
3. 识别 GBK 双字节对，合成 16 位索引并替换为 CJK 字体；
4. 启动时强制 `Language=chs`、`SmallFont=CJKSmall`、`JournalFont=Dauphin16_Skinny`。

补丁点（RVA）：

| 路径 | 模块 | 补丁 |
|---|---|---|
| 日记/任务书 `UScriptedTexture` | `Engine.dll` | `execDrawText` `0xD9ED2`、`execTextSize` `0xDAD25` |
| Renewal 字幕 `UCanvasNew` | `EngineRenewal.dll` | `WrappedPrintNew` 循环回边 `0x1FF41` |
| Renewal 字幕测长 | `EngineRenewal.dll` | `execTextSize` `0x20C80` |
| 旧 Canvas 路径 | `Engine.dll` | `WrappedPrint` `0x64464/0x64720`、`execTextSize` `0x666A0` |

> Renewal 用自有 `UCanvasNew` 替换了引擎 Canvas 渲染，所以打 `Engine.dll` 的 Canvas 补丁
> 对 Renewal 字幕无效；字幕必须打 `EngineRenewal.dll`。

### 3.4 打包 / 部署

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

## 4. 工具使用

### 4.1 字体链

```bash
python -B -I scripts/font_charset.py scan
python -B -I scripts/font_charset.py charlist
python -B -I scripts/font_rebuild_12x18.py --utx <AeonsFonts.utx>
python -B -I scripts/font_small.py --utx <AeonsFonts.utx>
python -B -I scripts/font_audit.py --utx <AeonsFonts.utx> --pages 51
```

### 4.2 打包辅助

```bash
python -B -I scripts/pack_chs.py
```

### 4.3 文本/资源提取（分析用）

`scripts/ps1/` 下的脚本用于从游戏/Renewal 提取英文参考、反编译 `UWindow.u`、
获取逆向工具、清理临时目录。它们只做**资源提取与分析**，不包含翻译/校对流程。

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

详见 [docs/04-build.md](docs/04-build.md)。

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
- [Undying Wiki](https://undying.fandom.com/) — 专名/剧情考据

**字体**

- 思源黑体 Source Han Sans SC（SIL Open Font License）

详见 [docs/05-references.md](docs/05-references.md)。

---

## 7. 法律声明

- 本项目为**个人学习/研究性质**的工程记录，不提供游戏本体、游戏资源或译文。
- 《Clive Barker's Undying》及相关素材版权归原权利人与发行商所有。
- Renewal、Ultimate ASI Loader、MinHook 等第三方组件遵循各自许可证。
- 仓库中的代码（`scripts/`、`hook/`）以 MIT License 提供；文档以 CC BY-SA 4.0 提供。
- 请支持正版游戏。

---

## 8. 已知限制

- 5 条日记正文因特定类的类级问题仍空白（`Book_Entry` 无显式 Icon / `Pap_Entry`）；
  修复需重编译 `Aeons.u`，触及“不改游戏原程序”红线。
- 主菜单/按钮文字烧在 `ShellTextures` 位图里，暂未重绘。
- 配音未本地化。
- **本仓库不发布 Release**；只作程序/工具链参考。
