# 工作记录 —— Bug / 故障 / 回归台账

> **记录规则**：本文件**只记录 bug、故障、回归、兼容性问题**；功能、架构、流程、命令见
> `01-workflow.md`。每条包含：现象 → 根因 → 修复 → 验证/状态。
> **状态**：`已修复` / `已规避` / `已知限制` / `待定`。

---

## A. 文本链 / CSV / 编码

### BUG-001 — PowerShell 5.1 读无 BOM UTF-8 脚本中文乱码
- **现象**：`.ps1` 内中文注释/字符串在 `powershell -File` 下变成乱码。
- **根因**：PS 5.1 对无 BOM UTF-8 按 ANSI（CP936）读取。
- **修复**：持久 `.ps1` 一律 **UTF-8 with BOM**；或源码保持纯 ASCII（英文注释）。
- **状态**：已修复（纪律）。

### BUG-002 — `.int`/`.frt` 用 `Get-Content` 隐式编码导致字节变化
- **现象**：读写后 CP1252 标点（`’`/`…`）被替换或丢失。
- **根因**：PowerShell 隐式编码按系统 ANSI/UTF-8 解码。
- **修复**：一律 `ReadAllBytes` + 显式 CP1252 编解码；Python 用 `encoding='cp1252'`。
- **状态**：已修复。

### BUG-003 — 误用 Renewal 的 `Aeons.int` 作翻译母本
- **现象**：`Connor’s` → `Connor s`、`fool’s` → `fool s`，撇号丢失。
- **根因**：Renewal 把 CP1252 标点退化成 ASCII（0x92 被写成 `'`/空格）。
- **修复**：以**原版游戏** `Aeons.int` 为母本，再合并 Renewal 新增 36 节。
- **状态**：已修复。

### BUG-004 — `csv2txt` 静默丢弃 CSV 多出的键
- **现象**：CSV 有译文，`.chs` 里没有对应键，部署后该句仍英文；无报错。
- **根因**：`csv2txt` 按 `[节].键` 原位改写，`.chs` 无落点的键被静默跳过。
- **修复**：新增 `loc_audit.py` 四项对账门禁（键数/落点/回填一致/首 `'`），
  并串入 `update_text.py`，FAIL 即中断。
- **验证**：`tools/negtest_gates.py` 反向自检可复现。
- **状态**：已修复。

### BUG-005 — 译文首字符 `'` 被回填吃掉
- **现象**：译文以 `'` 开头（Excel 公式防护）时，`.chs` 里少一个真字符。
- **根因**：`unguard()` 只能用于原文列；译文列被 unguard 后 `'` 被当防护符剥掉。
- **修复**：`loc_audit` 第 4 项长期检查；回填只对原文列 unguard。
- **状态**：已修复。

### BUG-006 — 512 B 属性值上限导致日记尾部静默截断
- **现象**：长日记最后一段整行消失，可能切在 GBK 双字节中间产生乱码。
- **根因**：UE1 INI 文本层每个属性值硬上限 512 B（原版 `Aeons.int` 自己就按此切词，
  如 `drin|king`）。
- **修复**：翻译按 **≤500 GBK 字节**排；超长拆到连续 `Lines[i+1]`，中间不得留空；
  `validate.py` 的 `rules.bytecap` 报警（>500 warning，>512 error）。
- **状态**：已修复（工程口径）。

### BUG-007 — 中文无空格导致 `GetLine` 不换行 → 书页空白 + 无限翻页
- **现象**：日记正文整页空白，`NumPages` 无限增长，翻页按钮异常。
- **根因**：`JournalEntry.GetLine()` 只认 ASCII 空格与 `&n` 断点；中文无空格，
  `LastGoodEnd` 恒 0，超宽时返回空串。
- **修复**：`journal_wrap.py` 按 `(235-4)//格宽` 插 **` &n `**；先拼整条再注行，
  最后按 `&n` 边界切回 `Lines[]`（每段 ≤500 B）。
- **验证**：`verify_journal_breaks.py` 模拟 GetLine，0 空行才 PASS。
- **状态**：已修复。

### BUG-008 — `&n` 前没有 ASCII 空格 → 行末半个 GBK 字/乱码
- **现象**：断行后每行最后一个汉字变成乱码或半字。
- **根因**：`FillQuad` 绘制 `Left(Line, token-1)`，会吃掉 `&` 前一个字节；
  中文无空格时正好切断 GBK 双字节。
- **修复**：断点强制写成 `空格&n`（` &n `）；原版英文本来就这样写。
- **状态**：已修复（纪律）。

### BUG-009 — `FillQuad` 每块静默丢 1 行
- **现象**：46 行只画 44 行，每页固定少一行。
- **根因**：`while (y <= Height)` 在 `y == Height` 时多迭代一次，该行既不绘制也不进
  `QuadString`。
- **修复**：按“每页 20 行正文”排版，或在 21 行结尾插一个 ASCII 空格占位行承接损耗。
- **状态**：已规避（排版规则）。

### BUG-010 — 日记节判据用 `JE_` 前缀，漏掉 JEONE*/JEMAN*/PAPMAN*/CONMAN*
- **现象**：部分日记空白 + 无限翻页，校验却 PASS。
- **根因**：旧 `journal_wrap.py` / 校验脚本只认 `JE_` 前缀；实际日记节还有
  `JEONE01HISTORY`、`JEMAN04PLAYROOM`、`PAPMAN01AARON`、`CONMAN01INTRO` 等。
- **修复**：判据改为 **有 `Title=` 且有 `Lines[`**（92 个日记页全中）。
- **状态**：已修复。

### BUG-011 — Objectives 页长目标无断点 → 全空白
- **现象**：Objectives 页在某个长目标后整页空白。
- **根因**：与 BUG-007 同源；`objectives` 通道未注 `&n`。
- **修复**：`journal_wrap.py` 增加 objectives 通道，按同一行宽公式注行。
- **状态**：已修复。

### BUG-012 — CSV 建表遗漏 3 个键
- **现象**：Objectives 修复后复查发现 `.chs` 有键、CSV 没有，英文残留。
- **根因**：`loc_csv_bridge.py` 的纯净过滤把某些键误删。
- **修复**：补齐键并加入对账门禁（键数必须与 ENG 对齐）。
- **状态**：已修复。

### BUG-013 — 术语漏译：Undying / Renewal / `~ P`
- **现象**：启动器仍显示“运行 Undying”，日记结尾显示字面量 `~ P`。
- **根因**：专名被当合法英文放行；一校扫描没有硬门禁。
- **修复**：`scan_first_proof.py --strict` 把术语表必译词设为硬门禁；
  `tools/csv_glossary_fix.py` 批量修 109 行译文；`~ 帕仔` 登记为受保护标记并做 token 等价。
- **状态**：已修复。

### BUG-014 — 术语扫描把 `journalart.*`/URL 误报为 Invoke/Lightning
- **现象**：一校大量假阳性，无法判断真实漏译。
- **根因**：术语匹配未剥离插图引用/URL；短词优先于长词。
- **修复**：扫描前剥 `journalart.*`/URL；长词优先（“Undying King”已译则不再索命 Undying）。
- **状态**：已修复。

### BUG-015 — 儿化/北方口音混入译文
- **现象**：`哪儿`、`这儿`、`自个儿`、`甭`、`俺` 等出现在译文。
- **根因**：人工翻译/模型输出带入地域口音。
- **修复**：`validate.py` 的 `forbidden` 36 条 + `scan_second_proof.py` 儿化/方言正则；
  写前守卫 + 交付前全库校验。
- **状态**：已修复（纪律）。

### BUG-016 — 反向语音行（ScaryVoice01-04）按字符倒序存储
- **现象**：源文是倒序英文，直接翻译会得到乱码语义。
- **根因**：引擎倒放音频，文本按字符倒序存储。
- **修复**：译文按正常中文书写，由脚本反转存回；与贝瑟尼正序台词逐字一致。
- **状态**：已规避。

### BUG-017 — `ObjectivesText` 数字 ID 被误改
- **现象**：任务目标 ID 变化，任务链错乱。
- **根因**：`ObjectivesText[N]=<id>,<文本>` 的 `<id>,` 是数据，不是文本。
- **修复**：validate 的 `objectives` 守卫；翻译只改逗号后文本；标点检查豁免该键。
- **状态**：已修复。

### BUG-018 — 配置树被翻译成中英两套，设置树分裂
- **现象**：`[Public].Preferences/Object/Property` 等共享分类被译后，设置树出现中英两个文件夹。
- **根因**：这些 Caption/Parent 与未译的驱动/编辑器包共享。
- **修复**：Core/Engine/undyingshellpc 的 9 行改回英文恒等，并加标点豁免。
- **状态**：已修复。

### BUG-019 — MapsLocalized `.chs` 整文件 GBK 重编码破坏 `#fr=` 注释
- **现象**：地图文本回填后 `#fr=` 行乱码或文件结构变化。
- **根因**：`.chs` 里 `#fr=` 是 CP1252 注释，不能按 GBK 整体重编码。
- **修复**：`maps_bridge.py apply` 按字节级原位改写，只替换值部分。
- **状态**：已修复。

### BUG-020 — `.sac` 英文池抽取有损
- **现象**：部分地图英文原文抽不到（如长度前缀 FString `October 1923`）。
- **根因**：`.sac` 是 64KB 分块 raw-deflate 的序列化二进制；NUL 切串漏掉长度前缀 FString，
  且大量 ASCII 是 FName 标识符噪声。
- **修复**：英文池定位为“有损参考池”；逐键翻译以 FR keyed schema + 游戏内实测为准。
- **状态**：已知限制（不影响翻译落点）。

---

## B. 字体 / 图集

### BUG-021 — 5 条日记正文空白（类级问题，未解决）
- **现象**：`JEONE01HISTORY` / `PAPMAN05KIEDOCS` / `JEMAN04PLAYROOM` /
  `PAPMAN01AARON` / `JEMAN02MOONDOOR` 的 `Title` 能加载，正文整页空白 + 无限翻页。
- **已排除**：正文内容（交换实验 + ASCII `TEST123` 双证伪）、无 Icon、`.chs` 结构、
  `Lines` 索引、512 B 上限、字形、语言、断行、节名匹配。
- **判定**：特定类（`Book_Entry` 无显式 Icon / `Pap_Entry`）的类级问题；
  `Lines→Text→页` 在运行时以空对待。
- **修复**：未修；修它需重编译 `Aeons.u`，触及“不改游戏原程序”红线。
- **状态**：已知限制（文档化，待用户授权）。

### BUG-022 — 字体签名假阳性，偏移全错
- **现象**：改字体 blob 后游戏毫无变化，多轮实验无效。
- **根因**：用 `00 01 02 40 04` 当字体头签名，实际命中名字表内部；
  真头是 `00 01 <texref> 40 04`。`Aeons.u` 记录表在 blob+7，`.utx` 在 blob+5。
- **修复**：以导出表 `DauphinFont size=4110` 为锚点重新定位。
- **状态**：已修复。

### BUG-023 — 把字体来源误判为 `Aeons.u`
- **现象**：S6 标记实验得出“日记字体来自 Aeons.u”，后续改 `AeonsFonts.utx` 无效。
- **根因**：三源标记时记录表都被改过，标记本身不可靠；记录表指纹才是跨文件铁证。
- **修复**：用原始字形记录 `(40,91,16,22)` 反查：`.utx` 命中 1 次，`Aeons.u` 命中 0 次
  → 字体图集真身 = `Textures/AeonsFonts.utx` 的 Texture2..5。
- **状态**：已修复（结论纠正）。

### BUG-024 — 像素基址用 `导出偏移+68`，整体右移 10 列
- **现象**：画墨后汉字不可见/实心方块，A/B 取样窗错位。
- **根因**：真实像素基址 = **导出偏移 + 58**，不是 +68。
- **修复**：按 BMP 指纹反查四张纹理基址；画墨前用“四图全零 + 不与所有记录相交”的空矩形。
- **状态**：已修复。

### BUG-025 — `(Outer, Name)` 重复导致导出被静默合并
- **现象**：日记与字幕永远同色；只清 exp18 像素中文仍在；颜色总等于 exp21。
- **根因**：UE1 导出身份 = `(Outer, Name)` 二元组；exp18/exp20 都叫 `Texture` 且 Outer 同为 1，
  exp19/exp21 都叫 `Palette` 且 Outer 同为 1 → 各只剩一个。
- **修复**：文件末尾追加全新名字 `CJKTexB`/`CJKPalB`，复制名字表并改 header；
  exp20/exp21 指向新名；校验 `{(Outer,Name)}` 去重后等于导出总数。
- **状态**：已修复。

### BUG-026 — 调色板字节序按 BGRA 处理，颜色全反
- **现象**：想要的棕色变成蓝色/红色。
- **根因**：UE1 调色板字节序是 **RGBA**（byte0=R），不是 BGRA。
- **修复**：用已知正确色（英文日记棕色）反推，两个独立观测同时对上。
- **状态**：已修复。

### BUG-027 — 改名撞已有 `(Outer, Name)`，吃掉 ASCII 页
- **现象**：把 exp20 改名为 `Texture5` 后英文乱码。
- **根因**：`Texture5` 是 exp1 的名字且 Outer 同为 1 → 直接覆盖 ASCII 页纹理。
- **修复**：新名字必须全文唯一；不能改旧名。
- **状态**：已修复。

### BUG-028 — 字体 blob 尾部 9 字节漏写，触发 CPP 断言
- **现象**：游戏报 `Assertion failed: !(CharactersPerPage&(CharactersPerPage-1)) [UnFont.cpp:34]`。
- **根因**：UFont 尾部 `CharactersPerPage=256` + 5 字节保留被漏掉。
- **修复**：blob 结构严格按 `... + CPP(int32) + 5B` 写。
- **状态**：已修复。

### BUG-029 — 图集重建丢 name table → 全场文字空白
- **现象**：12×18 单图集两次“文字全空白”，UCC 报 `Export.ObjectName!=NAME_None`。
- **根因**：重建只重写导出表后的 blob，没有把 name table 搬到文件末尾。
- **修复**：name table 原样搬移；新增名字插在流水表内部（不能追加到文件末尾，
  末尾 3 个 `00` 是文件结束标记）。
- **状态**：已修复。

### BUG-030 — 6482 个 GBK 码位落到镜像页，显示错字
- **现象**：部分汉字显示成完全不相干的字（比空白更糟）。
- **根因**：旧架构页 67–97 是 36–66 的逐字节镜像；自然页落在 67–97 的字取到镜像里别人的字形。
- **修复**：现行架构取消镜像，页 0..95 全部真实页；A/B 页段分两张纹理承载双色。
- **状态**：已修复（架构变更）。

### BUG-031 — 中文按 bbox 底对齐，`一`/`-`/`·` 沉到底部
- **现象**：`一` 像下划线、`·` 像句点。
- **根因**：`y0 = GH-1-oh` 把墨迹底边压到格子底。
- **修复**：按字体基线对齐：
  `base_tmp = PAD + asc; base_cell = max(0, GH-desc-1); gy = (y-base_tmp)+base_cell`。
- **状态**：已修复。

### BUG-032 — ASCII 用格宽当步进，英文间距被拉宽
- **现象**：英文单词/字母间距异常宽。
- **根因**：`FFontCharacter.SizeU` 同时是取样宽度和字符步进。
- **修复**：汉字 `SizeU=格宽`；ASCII `SizeU=font.getlength(ch)`（比例宽度）。
- **状态**：已修复。

### BUG-033 — SmallFont 字形集太窄，日记归属/标题缺失
- **现象**：日记标题消失、部分书页归属丢失。
- **根因**：`SmallFont` 被指到只覆盖设置界面用字的字库；书窗 `F_Normal` 也用它。
- **修复**：SmallFont 图集覆盖**全部 13 个 `.chs` 用字**（System + MapsLocalized 并集），
  12×16 单张 512×1024。
- **状态**：已修复。

### BUG-034 — UCC 实际读取 `tool/UCC/System/AeonsFonts.utx`
- **现象**：改了 `Textures/` 下的字体，UCC 验证却始终测到旧文件。
- **根因**：`Core.System.Paths` 里 `..\System\*.u` 排在 `..\Textures\*.utx` 之前。
- **修复**：验证时把字体放到 `tool/UCC/System/AeonsFonts.utx`，或明确路径。
- **状态**：已规避。

### BUG-035 — `tool/UCC/Textures` 用 Git Bash `ln -s` 退化为复制
- **现象**：junction/符号链接变成真实目录，占空间且不同步。
- **根因**：Git Bash 的 `ln -s` 在 Windows 上复制而非链接。
- **修复**：用 PowerShell `New-Item -ItemType Junction` 建目录联接。
- **状态**：已修复。

---

## C. 引擎钩子 / 补丁

### BUG-036 — UCC 命令行按空格分词，游戏目录含空格导致参数错位
- **现象**：`ucc BatchExport UndyingShellPC.u ...` 报 `Failed to find object 'Class Any.BatchExport'`。
- **根因**：UE1 UCC 按空格分词；游戏目录 `Clive Barkers Undying` 含空格，argv 错位。
- **修复**：在无空格路径运行（`subst` 或 `tool/UCC` 副本）；`undying_lib.ps1` 固化 `Invoke-Ucc`。
- **状态**：已修复。

### BUG-037 — 反复启动新复制的 UCC.exe 偶发 `Access is denied`
- **现象**：`Start-Process: Access is denied`。
- **根因**：杀软实时扫描新 exe / 上一实例未退。
- **修复**：等待/重试；不是路径问题。
- **状态**：已规避。

### BUG-038 — `EngineRenewal.ExtractFonts` 在原版 UCC 不存在
- **现象**：原版 `UCC.exe` 无法执行 `ExtractFonts`。
- **根因**：它是 `EngineRenewal.dll` 的原生命令；Renewal 不带 `ucc.exe`。
- **修复**：用能加载 `EngineRenewal.dll` 的 Renewal 引擎宿主（或 `ucc make` 环境）。
- **状态**：已解决（工具链）。

### BUG-039 — `ucc make` GPF：`System.ini` 的 EditPackages 含无源码包
- **现象**：全量编译 GPF。
- **根因**：`System.ini` 的 EditPackages 含无源码的 `Editor/Fire/UWeb`。
- **修复**：改用 `UccSystem.ini`（12 个包全部有源码）；配套 `DWIUnreal` Junction + `touch` 全部 `.uc`。
- **状态**：已修复。

### BUG-040 — `ucc make` 版本错配（Scripts 源码新于发布 `.u`）
- **现象**：UBrowser `AddRecentServer` / UWindow `ScaleY` 级联编译错误。
- **根因**：CBU 的 `Scripts` 源码比 `Renewal_1.5.3` 发布的 `.u` 新。
- **修复**：用与发布包匹配的源码/编译环境；或直接使用 `E:\Games` 已编译产物。
- **状态**：已规避。

### BUG-041 — MinGW GAS 符号带前导下划线
- **现象**：`gbk_patch.S` / `winmm_thunks.S` 链接报 `undefined reference`。
- **根因**：MinGW C 符号修饰为 `_g_gbk_flag` / `_pfn_X`；`.S` 里写裸名。
- **修复**：汇编符号统一加前导下划线；`nm` 对比 `.o` 可定位。
- **状态**：已修复。

### BUG-042 — `winmm_ptrs.c` 被 `#include` 又入命令行 → multiple definition
- **现象**：链接报 `multiple definition of wmm_entries`。
- **根因**：`winmm_proxy.c` 已 `#include "winmm_ptrs.c"`，命令行又传了一次。
- **修复**：只由 `#include` 引入，命令行不再列 `winmm_ptrs.c`。
- **状态**：已修复。

### BUG-043 — MinHook 库名/路径错误
- **现象**：链接找不到 MinHook。
- **根因**：实际库是 `package/minhook/build-x86/minhook.x32.a`，不是 `libMinHook.a`。
- **修复**：Makefile/命令固定该路径。
- **状态**：已修复。

### BUG-044 — 补丁 expect 数组用占位字节，memcmp 永远 MISMATCH
- **现象**：补丁日志 `expect ... got ...` 前 3 字节一致，但一直 `MISMATCH SKIP`。
- **根因**：expect 必须逐字节等于真实 `Engine.dll` 原文，包括 `JZ rel32`、`CALL rel32`、
  `CMP` 操作码；首版填了 `00` 占位、`CMP` 误写。
- **修复**：按 `Engine.dll` dump 逐字节填；“内容无关”的 rel32/操作码也必须一致。
- **状态**：已修复。

### BUG-045 — 假引擎 PE 加载失败 `err=193`
- **现象**：手写单节 PE 反复加载失败。
- **根因**：VirtualSize > SizeOfRawData、节虚拟区间重叠等。
- **修复**：用模板移位法（`shift_fake.py`）从可加载小 DLL 出发，扩 `.text`、移后续节、
  改入口、清 import/IAT、清 DYNAMIC_BASE。
- **状态**：已修复。

### BUG-046 — 冒烟目录 `winmm.dll` 没同步，误判 MISMATCH
- **现象**：假引擎冒烟失败，但真实游戏正常。
- **根因**：smoke 从自身 cwd 加载代理，未更新为最新 `winmm.dll`。
- **修复**：冒烟前 `cp ../winmm.dll winmm.dll`。
- **状态**：已修复。

### BUG-047 — D3 打 `Engine.dll` Canvas 对 Renewal 字幕无效
- **现象**：字幕中文不显示，日志 `Canvas.*=0`。
- **根因**：Renewal 用自有 `UCanvasNew`（`EngineRenewal.dll`）替换了引擎 Canvas 文本渲染；
  字幕根本不进 `Engine.dll` 的 `UCanvas` 路径。
- **修复**：改打 `EngineRenewal.dll` 的 D3b/D3c（见 BUG-048/050）。
- **状态**：已修复（补丁面纠正）。

### BUG-048 — D3b 初版落点 `0x1FF0B` 只解每句第一个字
- **现象**：每句首字中文正常，其余字仍单字节。
- **根因**：`0x1FF0B` 只在函数初始化后执行一次；字形循环回边在 `0x20441`，
  从第二个字起跳回 `0x1FF41`，不经 `0x1FF0B`。
- **修复**：落点改 `0x1FF41`（6 字节 `push -0x2c4(%ebp)`），一处拦截覆盖主循环 +
  下划线 + `&` 换行/热键全部 4 个分支。
- **状态**：已修复。

### BUG-049 — `EngineRenewal.dll` 可重定位（ASLR），绝对 VA 跳飞
- **现象**：补丁在基址被挪后跳飞。
- **根因**：`DllCharacteristics=0x0140`，DYNAMIC_BASE 置位。
- **修复**：helper 不持有 `EngineRenewal` VA；运行时用 `GetModuleHandleA` 取基址 + RVA，
  写进 `_g_gbk_ren_j_*` 数据槽。
- **状态**：已修复。

### BUG-050 — D3c 测长仍按单字节，中文偏小不居中
- **现象**：中文字幕总宽偏小、整体偏左。
- **根因**：`UCanvasNew::execTextSize` 逐字调用单字节量宽 helper，每个汉字只按 b1 算一格。
- **修复**：在 RVA `0x20C80` 起 11 字节就地替换，CJK 分支内联 page/chr 查表拿真实
  `SizeU/SizeV`；跳过 `0x20CA7` 的小写回退分支（尾随字节 0x61..0x7A 会被误判）。
- **状态**：已修复。

### BUG-051 — GAS 局部数字标签重复导致英文回归
- **现象**：部分英文变方框/空白，英文字幕只剩黑背景。
- **根因**：`_gbk_helper_wrpnew` 里插入了第二个 `9:`，GAS `9f` 解析到最近的后续标签，
  所有 ASCII 分支跳进 CJK 路径。
- **修复**：helper 全部改用命名标签 `.Lwrp_*`；裸 asm 禁止重复数字局部标签。
- **状态**：已修复。

### BUG-052 — `pairs=0` 误判为“字幕不走 D3b”
- **现象**：下一轮日志 `pairs>0`，此前结论被推翻。
- **根因**：`pairs=0` 只代表该次会话没有渲染中文，不代表路径不通。
- **修复**：判据改为“先确认本轮真的出现过中文”，再看 `ren.calls/pairs/swap`。
- **状态**：已修复（判读纪律）。

### BUG-053 — 字幕无黑底 / 棕色字 / 偏小
- **现象**：中文字幕无背景框、字是深棕、位置偏左。
- **根因**：① 字幕调用方传入的 ECX flag 未置 bit0，不画底框；② 字库调色板索引 112
  是深棕；③ D3c 未打（测长偏小）。
- **修复**：D3c 测长；CJK 调色板按场景分棕/白；背景 flag 留作可选项。
- **状态**：已修复（颜色/位置）；背景为已知观感项。

### BUG-054 — 重装后日记标题消失（SmallFont 被重置）
- **现象**：原版+Renewal 重装后再部署汉化，正文正常但所有日记标题消失。
- **根因**：重装把 `RenewalSettings.ini SmallFont` 重置为 `Comic.Comic10`（无 CJK）；
  旧补丁包漏带 `RenewalSettings.ini`。
- **修复**：`winmm.dll` 启动时强制 `SmallFont=CJKSmall` + `JournalFont=Dauphin16_Skinny`；
  补丁包不再携带 `RenewalSettings.ini`（避免覆盖玩家设置）。
- **状态**：已修复。

### BUG-055 — 变长配置改写原地覆写越界
- **现象**：`Comic.Comic10`(12B) → `AeonsFonts.CJKSmall`(19B) 改写后文件损坏。
- **根因**：dst 追过 src 的原地覆写产生重叠。
- **修复**：`lang_force_rewrite_cfg` 改为输出到独立 out 缓冲；单测 T9/T10 覆盖。
- **状态**：已修复。

### BUG-056 — 外部重置清空 `Renewal_1.5.3_CHS` / CSV
- **现象**：补丁包或 CSV 被外部回退清空，但“文件在”造成误判。
- **根因**：外部工具/重装覆盖。
- **修复**：重装后必须重跑 ①–⑦ 全链，并做三处 sha 核对；不要只看文件存在。
- **状态**：已规避（纪律）。

### BUG-057 — 游戏原 `AeonsFonts.utx` 被覆盖，卸载无法还原
- **现象**：早期方案直接改游戏 `Textures/AeonsFonts.utx`，删钩子也不能还原。
- **根因**：覆盖了原始资源。
- **修复**：改零覆盖架构 —— 字体放 `System/update/Textures/AeonsFonts.utx`，
  由 UAL 虚拟层供给；游戏原字体保持 `5ada05cc`。
- **状态**：已修复（架构变更）。

---

## D. 发布 / 验收

### BUG-058 — 补丁包漏带 UAL / update 字体层
- **现象**：安装后中文不显示，或只有部分文本中文。
- **根因**：补丁包只带 `winmm.dll` 和 `.chs`，没有 `dinput8.dll` 与 `update\` 字体。
- **修复**：包内固定包含 `dinput8.dll` + `System/update/Textures/AeonsFonts.utx`；
  安装 bat 只拷 `System`（含 `update`）与 `MapsLocalized`。
- **状态**：已修复。

### BUG-059 — 发布门禁只看“文件存在”，不看内容
- **现象**：旧字体/旧钩子混入包内，进游戏表现异常。
- **根因**：没有逐文件 sha 核对。
- **修复**：发布前逐文件 sha1 对游戏目录核对；关键件固定 sha（见工作要点 §2.5）。
- **状态**：已修复。

### BUG-060 — `RenewalSettings.ini` 随包覆盖玩家设置
- **现象**：安装汉化后 `bGore/HudScale` 等玩家设置被重置。
- **根因**：补丁包携带完整 `RenewalSettings.ini`。
- **修复**：删除包内该文件；只由钩子运行时改写 `SmallFont/JournalFont` 两个键。
- **状态**：已修复。

---

## 附：Bug 统计（截至 2026-12-11）

| 类别 | 条数 | 已修复/规避 | 已知限制 |
|---|---:|---:|---:|
| 文本/CSV/编码 | 20 | 19 | 1（`.sac` 值池有损） |
| 字体/图集 | 15 | 14 | 1（5 条类级日记） |
| 引擎钩子/补丁 | 22 | 22 | 0 |
| 发布/验收 | 3 | 3 | 0 |
| **合计** | **60** | **58** | **2** |

> 新增 bug 时按 `BUG-0NN` 续号；修复后补“验证”与“状态”，不要删除历史条目。
