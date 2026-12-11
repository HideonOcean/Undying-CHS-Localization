# UE1 游戏资源与文本层分析

本文记录《不死之灵》/ Renewal 的资源格式、文本载体与解包/打包边界。
所有结论来自实际文件与反汇编；与游戏版本相关，换版本需重新核对。

---

## 1. UE1 包格式

### 1.1 签名与版本

读取文件头 8 字节：

| 文件 | 头 8 字节 | 说明 |
|---|---|---|
| `Core.u` | `C1 83 2A 9E 55 00 00 00` | UE1 包 |
| `Maps\start.sac` | `C1 83 2A 9E 53 00 00 00` | 同一格式，扩展名改名 |
| `Textures\AeonsFonts.utx` | `C1 83 2A 9E 44 00 00 00` | 同一格式 |

`PKG_SIG = 0x9E2A83C1`。`.u` / `.utx` / `.uax` / `.ukx` / `.sac` 都是同一套
UE1 包，只是扩展名不同；可以用同一套工具处理。

### 1.2 包内结构（本项目的关注点）

```
header
  Tag / Version / Flags / NameCount / NameOffset
  ExportCount / ExportOffset / ImportCount / ImportOffset
name table
  1 字节长度（含尾部 NUL） + 字符串 + 4 字节 flags
export table
  cls(FCI) sup(FCI) Outer(uint32) Name(FCI) Flags(uint32) Size(FCI) Offset(FCI)
  ...
blobs
  ...
```

**关键**：UE1 对象身份 = **`(Outer, Name)`**。同名同 Outer 的导出会在加载时静默合并，
后注册者胜出。这是本项目最隐蔽的 bug 来源之一（见 `02-bug-log.md` BUG-025）。

### 1.3 `.sac` map 包

- `.sac` 是 UE1 map 包，关卡几何/actor/脚本都在里面；
- 正文以 **64 KB 分块 raw-deflate** 存储（每块前有 zlib magic `0x78 0x9C/01/DA`）；
- **本地化不需要重打包 `.sac`**：Renewal 的 `MapsLocalized/<lang>/*.chs` 是文本覆盖层；
- 但英文原文（actor 默认属性）确实在 `.sac` 内，取母本需要逐块 inflate 后抽串；
- 抽取是有损的：NUL 切串会漏掉长度前缀 FString，且大量 ASCII 是 FName 噪声。

---

## 2. 文本层

### 2.1 文件类型

| 文件 | 编码 | 角色 |
|---|---|---|
| `System/*.int` | CP1252/ANSI，无 BOM，CRLF | 原版英文文本 |
| `System/*.frt` | CP1252/ANSI，无 BOM，CRLF | 法语参考 |
| `System/*.chs` | GBK/ANSI，无 BOM，CRLF | 简中覆盖 |
| `MapsLocalized/<lang>/*` | CP1252/ANSI 或 GBK | 关卡专属文本 |

> `.frt` / `.chs` 与 `.int` **同格式**，只是语言令牌不同。

### 2.2 语言令牌机制

- `System.ini [Engine.Engine] Language=<3字母>`；
- 引擎按 `.<令牌>` 后缀加载覆盖文件；
- 令牌必须在所有位置一致：`System.ini`、`*.{令牌}`、`MapsLocalized/{令牌}/`；
- 法语用 `frt`（非标准 `fre`），说明令牌可自定义；
- 简中用 `chs`；
- `Core.chs [Language]` 写 `LangId=4`、`SubLangId=2`（不是合成 LCID 2052）。

### 2.3 控制码

| 控制码 | 含义 | 处理 |
|---|---|---|
| `&n` | 换行 | 原样保留；前面必须有 ASCII 空格 |
| `~P` / `~ P` | 分页/署名 | 原样保留；术语表定译 `~ 帕仔` 时做 token 等价 |
| `&i journalart.x &i` | 日记插图 | 成对保留，插图名不译 |
| `&d=<秒>` | 字幕显示时长 | 原样保留 |
| `&File` 等 | 菜单快捷键 | `&` 必须保留，后面的字母可译 |

### 2.4 文本硬约束

| 约束 | 值 | 来源 |
|---|---|---|
| 单个 INI 属性值 | 512 B | 原版 `Aeons.int` 自己按此切词（`drin|king`） |
| 书页有效行宽 | 235 px | `FillQuad` 的 `Width -= LeftMargin*2`（245 − 2×5） |
| 每行字数 | `(235 − 4) // 格宽` | 18px→12、16px→14、20px→11 |
| 换行标记 | ` &n ` | `GetLine` 只认 ASCII 空格与 `&n` |
| quad 边界 | 每块丢 1 行 | `while (y <= Height)` 多迭代一次 |

### 2.5 文本载体分层

| 层 | 实例 | 是否需解包 |
|---|---|---|
| 语言开关 | `System.ini Language=` | 否 |
| 语言注册 | `Core.chs [Language]` | 否 |
| 主文本 | `Aeons.chs` | 否 |
| 外壳/按键 | `undyingshellpc.chs` | 否 |
| 字幕 | `Subtitles.chs` | 否 |
| 引擎/窗口串 | `Engine/Window/UMenu/Startup/uwindow/undying/...` | 否 |
| 关卡文本 | `MapsLocalized/chs/*.chs` | 否（覆盖层） |
| 菜单按钮图 | `ShellTextures.utx` | **是**（位图重绘） |
| 字体图集 | `AeonsFonts.utx` | **是**（CJK 重建） |
| 过场/loading 图 | `Transitions.utx` | 可选 |
| 配音 | `Voiceover.uax` / `LevelMechanics.uax` | 暂缓 |

**一句话**：需要“解包/重建”的只有 **字体图集** 与 **含烧字的 UI 贴图**；
其余文本层直接编辑，`.sac`/`.uax` 为本地化不必重打包。

---

## 3. 字体包

见 `04-font-cjk.md`。要点：

- `AeonsFonts.utx` 是 UE1 `UFont` 位图字体包；
- 字体 blob 头不是 `00 01 02 40 04`（这是名字表内的假阳性），
  而是 `00 01 <texref> 40 04`；
- 记录表偏移：`.utx` 为 blob+5，`Aeons.u` 为 blob+7；
- 纹理像素基址 = 导出偏移 + **58**（不是 +68）；
- 调色板字节序 = **RGBA**；
- 导出身份 = `(Outer, Name)`。

---

## 4. 工具边界

| 能力 | 宿主 | 命令 |
|---|---|---|
| 导出 UI 贴图 BMP | 原版 `UCC.exe`（Editor.dll） | `ucc BatchExport <pkg> Texture bmp <out>` |
| 编译脚本/重建 `ShellTextures` | `UCC.exe` | `ucc make`（配 `ImportTextures.uc`） |
| 提取字体 | **Renewal 引擎** | `ucc EngineRenewal.ExtractFonts Aeons.u` |
| 包查看 | UModel / UEViewer | GUI |
| 反汇编 | Ghidra / x64dbg | 见 `05-engine-hook.md` |

> 原版 `UCC.exe` 没有 `EngineRenewal.ExtractFonts`；Renewal 也不带 `ucc.exe`。
> 字体提取需要能加载 `EngineRenewal.dll` 的宿主。

---

## 5. 版本差异

- 原版 `Aeons.int` 用 CP1252 标点（`’`/`…`）；
- Renewal 的 `Aeons.int` 把部分 CP1252 标点退化成 ASCII（`Connor’s` → `Connor s`）；
- 因此翻译母本应使用**原版** `Aeons.int`，再合并 Renewal 新增的 36 节；
- Renewal 新增：多人/合作文本、生物图鉴 `MenuName`、`CreatureDeathVerb`、
  `DeathMessage` 等；
- `.u` 版本差异：CBU 纯净副本是 Renewal 部分应用态（13 个 `.u`）；
  `E:\Games` 曾全量 `ucc make`（15 个 `.u`）；部署/实测以实际运行目录为准。
