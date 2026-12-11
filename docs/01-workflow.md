# 工作要点 —— 《克莱夫·巴克：不死之灵》简中本地化

> **目标**：以社区补丁 **Renewal 1.5.3** 为运行基座，制作 `Renewal_1.5.3_CHS` 简体中文包。
> **状态**：文本可译行全部有译文（历史口径 1865/1866）、13/13 文件 0 错 0 警；地图 504/504 行已译；
> CJK 字体与引擎钩子已实机跑通；零覆盖补丁包已整理（2026-11-04，2026-12-11 复核）。
> **配套**：`02-bug-log.md` 只记 bug/故障/回归；本文件记架构、链路、命令、硬约束。
> **路径说明**：本文按原项目根目录书写；公开仓库中脚本位于 `scripts/`，
> 翻译 Skill 位于 `skills/dialogue-localization/`。

---

## 0. 结论先行（最重要）

### 0.1 游戏不支持宽字符

《不死之灵》是 1999 年的 **UE1（Unreal Engine 1）** 游戏，PC 版文本管线是
**单字节 ANSI**：

- `TCHAR == ANSICHAR`，逐字节取字形；
- `Engine.dll` / `Render.dll` 没有任何 `MultiByteToWideChar`、`WideCharToMultiByte`、
  `IsDBCSLeadByte`、`CreateFont`/`DrawTextA` 文本渲染路径；
- 字体是 UE1 位图 `UFont`：`CharactersPerPage = 256`（2 的幂断言），字形按
  单字节索引，天然只有 ≤256 个槽位；
- 因此 **GBK/UTF-8 中文不能直接写进 `.chs` 文本层显示**——这是本项目所有
  字体/钩子工作的出发点。

**解决方案（已实机验证）**：

1. **运行时 GBK 双字节解码**：`winmm.dll` 代理 + MinHook/就地补丁，把
   `Engine.dll` 与 `EngineRenewal.dll` 的逐字形循环改成“识别 GBK 引导字节 +
   尾随字节，合成 16 位字形索引”；
2. **多页 UFont 图集**：把 GBK 码位映射到 96 页、每页 256 槽的 CJK 图集，
   按字体对象/调色板分成日记棕字与字幕白字；
3. **零覆盖分发**：字体经 Ultimate ASI Loader 的 `update\` 虚拟文件层供给，
   游戏原 `Textures\AeonsFonts.utx` 一字不改；语言/字体配置由钩子在启动时劫持。

### 0.2 一句话架构

```
文本：CSV（唯一可写表）→ .chs（GBK）→ 游戏 System / MapsLocalized
字体：译文用字 → 多页 UFont 图集（AeonsFonts.utx）→ UAL update 虚拟层
引擎：winmm.dll 代理 → GBK 解码 + 字体替换 + Language/SmallFont/JournalFont 强制
打包：Renewal_1.5.3_CHS/ 目录镜像游戏根目录，整体覆盖即安装（零覆盖原文件）
```

---

## 1. 目录与约定

| 目录 | 用途 | 约束 |
|---|---|---|
| `temp/` | 临时文件、解包输出、日志、一次性探针 | 可随时清空；临时脚本只放这里 |
| `script/` | 长期保留的工作流脚本（Python / PowerShell） | 每个脚本在本文件登记 |
| `package/` | 第三方包/源码、参考仓库、依赖 | 不放游戏本体 |
| `backup/` | 原始文件与阶段成果备份 | 只增不删；命名 `backup/<日期>/<相对路径>/` |
| `tool/` | 工具（UCC、CFF Explorer 等） | 可执行文件 + 许可/说明 |
| `Output/` | 构建产物（字体、钩子、ASI、冒烟 exe） | 绝不自动写入游戏目录 |
| `localization/` | 翻译工作台（CSV / txt / strings / wiki / 术语） | CSV 是唯一可写翻译表 |
| `hook/` | 引擎钩子源码（C / GAS） | 产物进 `Output/` |
| `Clive Barkers Undying/` | 游戏本体（GOG GOY + Renewal） | 修改前先备份 |
| `Renewal_1.5.3/` | 社区补丁主体（只读参考） | 运行基座与工具来源 |
| `Renewal_1.5.3_FR/` | 法语本地化包（结构蓝本） | 只读 |
| `Renewal_1.5.3_CHS/` | 简中补丁包（交付物） | 镜像游戏根目录 |
| `Renewal_1.5.3_ENG/` | 英文参考包（对齐 FR 结构） | 按需生成（`build-eng.ps1`），不常驻 |

> 旧版 `ref/`、`vendor/` 已并入 `package/`；过时的 Ghidra/x64dbg 副本已删除，
> 需要时用 `script/fetch-tools.ps1` 重新获取。

---

## 2. 汉化工作链路总览

两条文本子链 + 一条字体链 + 一条钩子/配置链 + 打包验收链。每条链的末端都有门禁，
**门禁 FAIL 不得部署**。

```
┌──────────────────────────── System 文本链 ────────────────────────────┐
│ 术语表 terms-21153.csv（只读）                                        │
│      ↓                                                               │
│ localization/csv/CHS/*.csv（13 文件，键值,原文,译文）                 │
│      ↓ 人工 EN→FR→ZH 逐行翻译/一校/二校                              │
│ scan_first_proof --strict / validate / scan_second_proof              │
│      ↓ loc_csv_bridge.py csv2txt --encoding gbk                       │
│ localization/txt/CHS/System/*.chs                                     │
│      ↓ journal_wrap.py（日记/Objectives 断行）                        │
│      ↓ loc_audit.py（csv↔txt 对账门禁）                               │
│      ↓ verify_journal_breaks.py（GetLine 模拟门禁）                   │
│      ↓ pack_chs.py                                                    │
│ Renewal_1.5.3_CHS/System/*.chs                                        │
└───────────────────────────────────────────────────────────────────────┘

┌────────────────────── MapsLocalized 文本子链 ────────────────────────┐
│ 法语 keyed schema：localization/txt/FR/MapsLocalized/*.frt           │
│ 英文值池：localization/txt/ENG/MapsLocalized/*.int（.sac 解压回收）  │
│      ↓ maps_bridge.py build   → localization/csv/CHS/MapsLocalized/   │
│      ↓ 人工翻译/校验                                                 │
│      ↓ maps_bridge.py apply   → Renewal_1.5.3_CHS/MapsLocalized/chs/  │
│      ↓ maps_bridge.py deploy  → <游戏>/MapsLocalized/chs/             │
└───────────────────────────────────────────────────────────────────────┘

┌────────────────────────── 字体链 ────────────────────────────────────┐
│ 译文用字扫描：font_charset.py scan（System + MapsLocalized 并集）    │
│      ↓ font_rebuild_12x18.py（正文 18×26 双图集 / 12×18 回退）       │
│      ↓ font_small.py（SmallFont 12×16）                              │
│      ↓ font_audit.py（结构校验）                                     │
│      ↓ UCC batchexport（UE1 能否完整加载）                           │
│ Output/AeonsFonts.utx → Renewal_1.5.3_CHS/System/update/Textures/     │
└───────────────────────────────────────────────────────────────────────┘

┌────────────────────── 钩子/配置链 ───────────────────────────────────┐
│ hook/*.c + *.S + package/minhook → MinGW → Output/winmm.dll          │
│      ↓ 冒烟 wmm_smoke8.exe / wmm_langtest.exe                        │
│      ↓ 部署 System/winmm.dll（新增，不覆盖游戏原 winmm）             │
│ 运行时：GBK 解码 + CJK 字体替换 + Language=chs + SmallFont/JournalFont│
└───────────────────────────────────────────────────────────────────────┘

┌────────────────────── 打包/部署/验收 ────────────────────────────────┐
│ pack_chs.py + maps_bridge.py apply + 字体/钩子/UAL 收集               │
│      ↓ Renewal_1.5.3_CHS/（144 文件）                                │
│ 安装：安装到游戏目录.bat（只拷 System 含 update 与 MapsLocalized）    │
│ 验收：逐文件 sha1 对游戏目录核对；游戏原 Textures/AeonsFonts.utx      │
│       必须保持 5ada05cc（未动）                                      │
└───────────────────────────────────────────────────────────────────────┘
```

### 2.1 System 文本链（详细）

| 环节 | 命令/位置 | 作用 |
|---|---|---|
| ① 术语表 | `localization/csv/terms-21153.csv` | **只读**；术语表是唯一裁决源 |
| ② 翻译表 | `localization/csv/CHS/*.csv` | 13 文件 / 1866 行（含表头与短行；可译行 1763 全部有译文）；三列 `键值,原文,译文` |
| ③ 翻译/一校/二校 | `dialogue-localization` Skill | EN 定语义、FR 定语感、ZH 落地；逐行双语 |
| ④ 一校门禁 | `scan_first_proof.py --strict` | 错译/漏译/标签/术语/同文异键 |
| ⑤ 二校 | `scan_second_proof.py` + `normalise_punctuation.py` | 整句质量、禁儿化、禁北方口音 |
| ⑥ 回写 | `loc_csv_bridge.py csv2txt --encoding gbk` | CSV → `.chs`，按 `[节].键` 原位改写 |
| ⑦ 断行 | `journal_wrap.py` | 日记/Objectives 按 `(235-4)//格宽` 插 ` &n ` |
| ⑧ 对账门禁 | `loc_audit.py` | 键数、落点、回填一致、首 `'` 未被吞 |
| ⑨ 自检 | `verify_journal_breaks.py` | 模拟 `GetLine`，书页 0 空行才 PASS |
| ⑩ 打包 | `pack_chs.py` | 13 译 + 10 英文占位 → `Renewal_1.5.3_CHS/System/*.chs` |

一键链：`script/更新文本.bat` → `script/update_text.py`，串起 ⑥⑦⑧⑨，门禁 FAIL 即中断。

### 2.2 MapsLocalized 文本子链（详细）

| 环节 | 命令 | 作用 |
|---|---|---|
| ① 键位参照 | `localization/txt/FR/MapsLocalized/*.frt` | 法语 **keyed schema**，定键位 |
| ② 英文池 | `localization/txt/ENG/MapsLocalized/*.int` | `.sac` 解压回收的无序值池，只作语义核对 |
| ③ 建表 | `maps_bridge.py build` | FR schema + 英文池 → `localization/csv/CHS/MapsLocalized/*.csv` |
| ④ 翻译 | 人工 + 同一套校验 | 只译 `Title` / `Text[n]` / 真实 `Message` / `Pickup/Complete` |
| ⑤ 回填 | `maps_bridge.py apply` | CSV → 包 `.chs`，**字节级原位**改写 |
| ⑥ 部署 | `maps_bridge.py deploy` | 只复制有译文的图到 `<游戏>/MapsLocalized/chs/` |
| ⑦ 对账 | `maps_bridge.py stat` | txt == pkg == game 三处一致 |

**禁止翻译的槽位**：`Message=" "`（空白槽）、`Message=triggered`（引擎默认）、
`Objectives=`（纯数字玩法标志）、空值。`.chs` 里的 `#fr=` 是 CP1252 注释，
apply 必须按字节原位改写，不能整文件 GBK 重编码。

### 2.3 字体链（详细）

| 环节 | 命令 | 作用 |
|---|---|---|
| ① 扫字 | `font_charset.py scan/charlist`、`script/_chs_chars.py` | 扫 **System + MapsLocalized** 用字并集；只扫 System 会漏地图新增字 |
| ② 正文图集 | `font_rebuild_12x18.py` | 默认 18×26，512×1024 双图集（A/B 页段 × 棕/白 = 4 张） |
| ③ 小号图集 | `font_small.py` | SmallFont 12×16，单张 512×1024，覆盖全部用字 |
| ④ 结构校验 | `font_audit.py --utx <pkg> --pages 51` | `(Outer,Name)` 唯一、调色板/页表/偏移自洽 |
| ⑤ UE1 加载 | `tool/UCC/System/UCC.exe batchexport` | 能完整加载 = 包结构合法 |
| ⑥ 文件自检 | pixelEnd + 字形尺寸复核 | `+0x33` 绝对偏移、正文 18×26 / 小号 12×16 |
| ⑦ 部署 | 复制到 `System/update/Textures/AeonsFonts.utx` | 经 UAL 虚拟层供给，不改游戏原字体 |

### 2.4 钩子/配置链（详细）

| 环节 | 作用 |
|---|---|
| `winmm.dll` 代理 | 192 个导出转发 + MinHook + 7 处就地补丁 + 日志 |
| GBK 解码 | 识别引导字节/尾随字节，合成 `idx16`；双字节前进 2 |
| 字体替换 | 捕获 CJK 字体（`NumPages>4`），在 Canvas/ScriptedTexture 路径整体替换 |
| 配置强制 | `System.ini Language=chs`；`RenewalSettings.ini SmallFont=CJKSmall`、`JournalFont=Dauphin16_Skinny` |
| 冒烟 | `Output/smoke/wmm_smoke8.exe`（假引擎字节校验）、`wmm_langtest.exe`（T1–T11 配置改写） |

> 钩子只新增 `System/winmm.dll`，不覆盖游戏原文件；配置改写发生在运行时，
> 补丁包不再携带 `RenewalSettings.ini`，避免覆盖玩家的 `bGore/HudScale` 等设置。

### 2.5 补丁包整理与验收

包结构（`Renewal_1.5.3_CHS/`，镜像游戏根目录）：

```
Renewal_1.5.3_CHS/
├─ System/
│  ├─ *.chs                    13 个语言文本（新增）
│  ├─ winmm.dll                引擎钩子（新增）
│  ├─ CBU_Hide0n0cean_CHS.asi  备用载体（新增）
│  ├─ dinput8.dll              Ultimate ASI Loader（新增，提供 update 虚拟层）
│  └─ update/Textures/AeonsFonts.utx   CJK 字体（虚拟层，不改原文件）
├─ MapsLocalized/chs/*.chs     124 个地图文本（新增）
├─ 安装到游戏目录.bat
└─ 部署说明.txt
```

验收（每次打包后必做）：

1. 包内逐文件 sha1 与游戏目录同名文件核对（补丁件 0 差异）；
2. 游戏原 `Textures/AeonsFonts.utx` 必须保持 **5ada05cc**（未动）；
3. `System/update/Textures/AeonsFonts.utx` 为 **2380efba**（CJK 字体）；
4. `System/winmm.dll` 为 **fa533784**；`System/dinput8.dll` 为 **a51f7775**；
5. 进游戏：日记中文、字幕中文、菜单标题中文、地图提示中文各验一处。

---

## 3. 关键技术事实

### 3.1 UE1 包格式

- 签名 `PKG_SIG = 0x9E2A83C1`（文件头 `C1 83 2A 9E`）；
- `.u` / `.utx` / `.uax` / `.ukx` / `.sac` 都是同一套 UE1 包，只是扩展名不同；
- `.sac` = UE1 map 包，正文以 **64KB 分块 raw-deflate**（zlib magic `0x78 0x9C/01/DA`）存储；
- `.int` / `.frt` / `.chs` 是 **CP1252/ANSI 单字节 + 无 BOM + CRLF** 的 INI 文本，
  不是包，可直接编辑。

### 3.2 Renewal 分层本地化机制

- 语言令牌 = 3 字母 ISO 码（法语 `frt`、英语 `int`、简中 `chs`）；
- `System.ini [Engine.Engine] Language=chs` 切换；
- 引擎按 `.<令牌>` 后缀加载覆盖文件：`System/*.chs`、`MapsLocalized/chs/*.chs`；
- `Core.chs [Language]` 写 `Language=Chinese (Simplified)`、`LangId=4`、`SubLangId=2`
  （LANG_CHINESE / SUBLANG_CHINESE_SIMPLIFIED，不是合成 LCID 2052）；
- 令牌必须在所有位置一致：`System.ini`、`*.chs`、`MapsLocalized/chs/`。

### 3.3 文本硬约束

| 约束 | 真值 | 说明 |
|---|---|---|
| 单个 INI 属性值 | **512 B 硬上限** | 513 B 起截断；翻译按 ≤500 B 排 |
| 日记单条 `Lines[i]` | ≤500 B（工程值） | 超长拆到 `Lines[i+1]`，连续填充、中间不得留空 |
| 书页有效行宽 | **235 px** = 245 − 2×5 | `FillQuad` 的 `Width -= LeftMargin*2` |
| 每行字数 | `(235 − 4) // 格宽` | 18px→12、16px→14、20px→11；4px 是 `&n` 前空格 |
| 换行标记 | **` &n `**（`&` 前必须有 ASCII 空格） | 否则 `GetLine` 吃掉半个 GBK 双字节 |
| 书页 quad 边界 | 每块静默丢 1 行 | `while (y <= Height)` 多迭代一次；按每页 20 行正文预留 |
| Objectives | `ObjectivesText[N]=<id>,<文本>` | **只改逗号后文本，ID 绝不动** |

### 3.4 UFont 与图集

UE1 `UFont` 结构（`Engine.dll` 反汇编确认）：

| 偏移 | 字段 |
|---|---|
| `+0x28` | `CharactersPerPage`（CPP，2 的幂；本项目恒 256） |
| `+0x2c` | `Pages` 数组（`FFontPage`，步长 0x10） |
| `+0x30` | `NumPages` |
| `+0x38` | `CharacterMap`（哈希表） |
| `+0x4c` | CharacterMap 存在标志 |

`FFontPage`：`+0x0` 贴图指针、`+0x4` Characters、`+0x8` NumCharacters。
`FFontCharacter`（步长 0x10）：`+0x0` StartU、`+0x4` StartV、`+0x8` SizeU、`+0xc` SizeV。

字体 blob 序列化：

```
00 + NumPages(fci) + 每页[ texref(fci) + NumChars(fci) + N×16B 记录 ] + CPP(int32=256) + 5B 保留
```

**硬约束**：

- `U*V ≤ 1048575`：`+0x37` 的 `fci(USize*VSize)` 必须保持 3 字节；512×1024 可用，
  1024×1024 会变 4 字节并撑开 0x3A 头；
- 纹理像素起点 `HDR = 0x3A`，像素结束绝对偏移在 `+0x33`，搬移后必须重算；
- 调色板字节序 = **RGBA**（byte0 = R），不是 BGRA；
- 导出身份 = **`(Outer, Name)` 二元组**，同名同 Outer 会静默合并；
- 新名字必须全文唯一；不能改旧名（`Texture`/`Palette` 被 import 表按索引引用）；
- 克隆纹理头后必须改 `+0x05` 调色板索引，否则 B 族纹理仍指向 A 族调色板。

**当前字库规格**：

| 用途 | 格子 | 字号 | 图集 | 每色张数 | 纹理总数 |
|---|---|---|---|---|---|
| 正文（JournalFont / MediumFont） | 18×26 | 18px | 512×1024 | 2 | 4（A/B × 棕/白） |
| SmallFont（书窗/设置） | 12×16 | 12px | 512×1024 | 1 | 1 |

### 3.5 GBK 索引公式

钩子把 GBK 双字节对映射成 16 位索引：

```
b2 ∈ 0x40..0x7E : off = b2 - 0x40
b2 ∈ 0x80..0xFE : off = b2 - 0x41      (0x7F 按单字节处理)
idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
page  = idx16 / CPP(256)
chr   = idx16 % 256
```

`汉 = BA BA` → `off = 0x79`，`idx16 = 0x2C3A` → page 44, chr 58。
GBK 码位域 1..95 页；图集必须覆盖译文实际用字（`font_charset.py` 扫描）。

### 3.6 渲染路径与补丁点

| 文本面 | 路径 | 补丁 |
|---|---|---|
| 日记/书信/图鉴/任务书 | `UScriptedTexture`（Engine.dll） | **D2**：`execDrawText` RVA `0xD9ED2`、`execTextSize` RVA `0xDAD25` |
| 字幕/屏幕消息/HUD（Renewal） | `EngineRenewal.dll` `UCanvasNew` | **D3b**：`WrappedPrintNew` 循环回边 RVA `0x1FF41`；**D3c**：`execTextSize` RVA `0x20C80` |
| 旧 Canvas 路径（非 Renewal 字幕） | `UCanvas`（Engine.dll） | D3：`WrappedPrint` RVA `0x64464`/`0x64720`、`execTextSize` RVA `0x666A0` |
| 菜单/外壳 | `execDrawTextClipped` | 未打（D3b 之后评估） |

**重要**：Renewal 用自有 `UCanvasNew` 替换了引擎 Canvas 文本渲染，
所以打 `Engine.dll` 的 D3 对 Renewal 字幕无效；字幕必须打 `EngineRenewal.dll` 的 D3b/D3c。

### 3.7 零覆盖架构

| 部署物 | 是否覆盖原文件 | 角色 |
|---|---|---|
| `System/dinput8.dll`（UAL） | ❌ 新增 | 侧载器，提供 `update\` 虚拟文件系统 |
| `System/update/Textures/AeonsFonts.utx` | ❌ 虚拟层 | CJK 字体（2380efba） |
| `System/winmm.dll` | ❌ 新增（游戏本无） | CJK 引擎钩子 |
| `System/*.chs`、`MapsLocalized/chs/*.chs` | ❌ 新增 | 语言文本 |
| `System.ini` / `RenewalSettings.ini` | ❌ 运行时改写 | Language / SmallFont / JournalFont 强制 |

字体源证据：游戏 `System.ini` 用 `Paths=..\Textures\*.utx` 相对定位字体；
UAL `update` 按“相对游戏根目录镜像”解析，所以 `update\Textures\AeonsFonts.utx`
会顶在原字体上，而原 `Textures\AeonsFonts.utx` 不动。

---

## 4. 工具与脚本

### 4.1 翻译/文本链

| 脚本 | 用途 |
|---|---|
| `script/loc_csv_bridge.py` | `.chs` ↔ 三列 CSV；`txt2csv` / `csv2txt` |
| `script/journal_wrap.py` | 日记/Objectives 断行（` &n `） |
| `script/loc_audit.py` | csv↔txt 对账门禁 |
| `script/verify_journal_breaks.py` | GetLine 断行自检 |
| `script/update_text.py` / `更新文本.bat` | 一键文本链 |
| `script/pack_chs.py` | 打包 System `.chs` |
| `script/maps_bridge.py` | MapsLocalized `build/apply/deploy/stat` |
| `tools/csv_glossary_fix.py` | 术语漏译批量修正（只改译文列） |
| `tools/negtest_gates.py` | 反向自检：证明门禁真的会拦错 |

### 4.2 字体链

| 脚本 | 用途 |
|---|---|
| `script/font_charset.py` | 扫用字、报告图集覆盖、`charlist` |
| `script/font_rebuild_12x18.py` | 正文多页图集重建（默认 18×26 双图集） |
| `script/font_small.py` | SmallFont 12×16 图集 |
| `script/font_audit.py` | 包结构审计 |
| `script/_chs_chars.py` | 收集 `.chs` + MapsLocalized 用字 |

### 4.3 翻译质量 Skill

`.claude/skills/dialogue-localization/`：

```bash
python .claude/skills/dialogue-localization/scripts/extract.py localization/csv/CHS/Aeons.csv
python .claude/skills/dialogue-localization/scripts/apply.py   localization/csv/CHS/Aeons.csv temp/loc/workbook.json
python .claude/skills/dialogue-localization/scripts/validate.py localization/csv/CHS/Aeons.csv
python .claude/skills/dialogue-localization/scripts/scan_first_proof.py localization/csv/CHS/Aeons.csv --strict
python .claude/skills/dialogue-localization/scripts/scan_second_proof.py localization/csv/CHS/Aeons.csv
python .claude/skills/dialogue-localization/scripts/ledger.py --all
```

### 4.4 引擎/工具

| 工具 | 位置/来源 | 用途 |
|---|---|---|
| UCC.exe | `tool/UCC/System/` | UE1 commandlet：`BatchExport` / `make` / `ExtractFonts` |
| MinHook | `package/minhook/` | 函数级 hook（`build-x86/minhook.x32.a`） |
| MinGW i686 | `D:\Software\MMSYS2\mingw32` | 编译 `winmm.dll` / ASI（GAS 汇编必需） |
| CFF Explorer | `tool/CFFExplorer/` | PE 头查看 |
| Ghidra / x64dbg | 按需获取，`scripts/ps1/fetch-tools.ps1` 有获取步骤 | 反汇编/调试（补丁点定位） |
| Ultimate ASI Loader | `package/external/dinput8-Win32.zip` | `update\` 虚拟文件层 |

### 4.5 构建命令（MinGW，唯一工具链）

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"

# winmm.dll 代理（GAS 汇编 + MinHook）
gcc -m32 -Os -g0 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -shared \
    hook/winmm_proxy.c hook/winmm_slots.c hook/winmm_thunks.S hook/gbk_patch.S \
    package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libwinmm.a hook/winmm.def -o Output/winmm.dll

# ASI 备用载体
gcc -Os -g0 -m32 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -D_CJK_HOOK_STATIC=1 \
    -shared hook/cjk_d1.c package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libCBU_Hide0n0cean_CHS.a \
    -o Output/CBU_Hide0n0cean_CHS.asi
```

---

## 5. 质量门禁

| 门禁 | 命令 | FAIL 后果 |
|---|---|---|
| 一校必译词 | `scan_first_proof.py <csv> --strict` | 漏译专名（Undying/Renewal/~ P）禁止部署 |
| 全库校验 | `validate.py <csv>` | 0 error 才允许回写 |
| 二校 | `scan_second_proof.py <csv>` | 儿化/方言/翻译腔待判 |
| 对账 | `loc_audit.py` | CSV 多键静默丢弃、.chs 缺键保留英文、首 `'` 被吞 |
| 断行 | `verify_journal_breaks.py --chs <file> --glyph-w 18` | 书页空白 + 无限翻页 |
| 字体结构 | `font_audit.py --utx <pkg> --pages 51` | 包结构非法 |
| 补丁冒烟 | `Output/smoke/wmm_smoke8.exe` | 补丁字节不匹配 |
| 交付核对 | 逐文件 sha1 + 原字体 5ada05cc | 覆盖/漏带/旧文件 |

反向自检：`python -B -I tools/negtest_gates.py` 会故意制造三类错误（改 .chs 不回 CSV、
剥掉译文首 `'`、剥掉书页断点），确认门禁全部拦住后自动还原。

---

## 6. 当前交付状态（2026-12-11）

| 项 | 状态 |
|---|---|
| System 文本 | 13 文件；可译行 1763 全部有译文（历史口径 1865/1866），validate 0 错 0 警 |
| MapsLocalized | 126 文件 / 504 行全译；124 个有译文的地图已部署 |
| 字体 | `Output/AeonsFonts.utx` sha1 `2380efba`，约 4.05 MB；18×26 正文 + 12×16 SmallFont |
| 钩子 | `Output/winmm.dll` sha1 `fa533784`；D2/D3b/D3c + Language/SmallFont/JournalFont 强制 |
| ASI | `Output/CBU_Hide0n0cean_CHS.asi` sha1 `58e8b16e`（备用载体） |
| UAL | `System/dinput8.dll` sha1 `a51f7775` |
| 补丁包 | `Renewal_1.5.3_CHS/` 144 文件；零覆盖；游戏原字体保持 `5ada05cc` |

### 已知限制

1. **5 条日记正文空白**（`JEONE01HISTORY` / `PAPMAN05KIEDOCS` / `JEMAN04PLAYROOM` /
   `PAPMAN01AARON` / `JEMAN02MOONDOOR`）：Title 能加载，`Lines→Text→页` 运行时为空；
   已排除文本内容、字形、断行、语言；判定为特定类的类级问题，修它需重编译 `Aeons.u`，
   触及“不改游戏原程序”红线，暂文档化。详见 `02-bug-log.md` BUG-021。
2. **菜单/按钮位图**（`ShellTextures`）暂未重绘：主菜单文字烧在 BMP 里，
   需要逐图重绘 + `ucc make`；当前保留英文原图，不影响文本层。
3. **配音未本地化**：先做字幕；`.chs_uax` 未生成。
4. **`unded2` 无英文源**：对应编辑器 EXE，非玩家可见文本，不译。
5. **`font_charset.py` 的 `bake` 子命令是历史实现**：正式烘焙以
   `font_rebuild_12x18.py` + `font_small.py` 为准；`font_charset.py` 只用于 scan/report。

### 后续工作

- [ ] 5 条类级日记问题的最终方案（重编译 `Aeons.u` 需用户授权）
- [ ] ShellTextures 中文位图重绘（可选）
- [ ] `Subtitles.chs` / 全文本二校精修
- [ ] `AeonsFonts.chs_utx` 独立包化（进一步降低耦合，可选）
- [ ] 崩溃取证（`MiniDumpWriteDump` + 运行时基址日志，可选）

---

## 7. 历史文档

本文件是现行工作要点；遇到与历史文档冲突，以本文件 + `02-bug-log.md` 的 bug 结论为准。
