# 工具、项目与参考

本文列出本项目用到的工具、参考项目与文档。链接可能随社区变化，使用前请核对版本与许可证。

---

## 1. 游戏与社区补丁

| 资源 | 说明 | 链接 |
|---|---|---|
| Clive Barker's Undying | GOG GOY 版，UE1 引擎 | GOG / 官方发行渠道 |
| Renewal 1.5.3 | 社区现代化补丁：宽屏、字幕、Vulkan、手柄、多人 | https://www.moddb.com/mods/undying-renewal |
| `Localizations for Undying Renewal.txt` | Renewal 本地化机制说明：语言令牌、`MapsLocalized`、`ExtractFonts`、`BatchExport` | 随 Renewal 包分发 |

**Renewal 本地化机制要点**：

- 语言包解压到游戏目录，通过启动器或 `System.ini` 切换；
- 创建 `Core.[lang]` 让语言出现在启动器；
- 字体在 `AeonsFonts.utx`，可用 `ucc EngineRenewal.ExtractFonts Aeons.u` 提取；
- UI 贴图在 `ShellTextures.utx`，可用 `ucc BatchExport` 导出；
- 关卡文本在 `MapsLocalized`；
- `ShellTextures` 源码随包分发，`ucc make` 后改名为 `ShellTextures.utx`。

---

## 2. 工具

### 2.1 UE1 工具

| 工具 | 用途 | 说明 |
|---|---|---|
| `UCC.exe` | UE1 commandlet：`BatchExport` / `make` / `conform` | 原版游戏 System 自带；按空格分词，需无空格路径 |
| `EngineRenewal.ExtractFonts` | 从 `Aeons.u` 提取字体 | `EngineRenewal.dll` 原生命令；原版 UCC 没有 |
| [UModel / UEViewer](https://www.gildor.org/projects/umodel) | UE 包查看/导出 | 需自行获取二进制 |
| UnrealEd | UE1 编辑器 | 本项目未使用 |

### 2.2 逆向/调试

| 工具 | 用途 | 链接 |
|---|---|---|
| [Ghidra](https://ghidra-sre.org/) | 反汇编/反编译，定位 UFont/渲染函数 | https://github.com/NationalSecurityAgency/ghidra |
| [x64dbg](https://x64dbg.com/) | 32 位调试器 | https://github.com/x64dbg/x64dbg |
| [CFF Explorer](https://ntcore.com/?page_id=388) | PE 头查看 | NTCore Explorer Suite |
| `objdump` / `nm` | MinGW 自带，查节偏移/符号 | MSYS2 |

> 本仓库不附带上述二进制；`scripts/ps1/fetch-tools.ps1` 记录了获取方式。

### 2.3 注入/hook

| 工具 | 用途 | 链接 |
|---|---|---|
| [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) | 侧载 DLL + `update\` 虚拟文件层 | 本项目用 `dinput8.dll` |
| [MinHook](https://github.com/TsudaKageyu/minhook) | x86 函数级 hook | 静态库 `minhook.x32.a` |
| MinGW-w64 i686 | 编译 `winmm.dll` / ASI | MSYS2 `mingw-w64-i686-gcc` |

### 2.4 字体/文本

| 工具 | 用途 |
|---|---|
| Python 3.11+ | 工作流脚本 |
| Pillow | 字形渲染/图集烘焙 |
| Source Han Sans SC | 中文字形来源（SIL OFL） |
| 思源黑体 / 宋体 | 正文/小号字库 |

---

## 3. 参考项目

### 3.1 Undying Wiki

<https://undying.fandom.com/>

用于专名/剧情考据：

- `Journal Entries.wiki` 的章节目录对应游戏日记节名；
- `Enemies.wiki` 用于生物 `MenuName` 定名；
- 剧情核对（Aaron 被拔下颌、Bethany 弑弟、Ambrose 杀父等）。

> Wiki 是 CC-BY-SA 研究副本，只作参订；游戏源码/文件优先。

### 3.2 OldUnreal / 社区文档

- OldUnreal 论坛的 UE1 字体/本地化指南；
- `Localizations for Undying Renewal.txt` 的官方说明；
- ModDB 的 Renewal 页面。

---

## 4. 许可证与合规

| 内容 | 许可证/归属 |
|---|---|
| 本项目代码（`scripts/`、`hook/`） | MIT |
| 本文档 | CC BY-SA 4.0 |
| Clive Barker's Undying | 版权归原权利人/发行商 |
| Renewal | 遵循其自身许可证 |
| Ultimate ASI Loader | 遵循其自身许可证 |
| MinHook | BSD 2-Clause |
| Ghidra | Apache 2.0 |
| x64dbg | GPLv3 |
| Source Han Sans | SIL Open Font License 1.1 |
| Undying Wiki 内容 | CC BY-SA |

**本仓库不包含游戏本体、游戏资源、完整译文、字体文件或第三方二进制。**
