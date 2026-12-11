# 工作流脚本

这些脚本来自一个实际的 UE1 游戏汉化项目。它们默认以**项目根目录**为工作目录，
并假定存在以下目录（脚本不会写入游戏本体）：

```
localization/csv/CHS/          翻译表（键值,原文,译文）
localization/txt/CHS/System/   回写后的 .chs
localization/txt/FR/           法语参考
localization/txt/ENG/          英文参考
localization/csv/terms-21153.csv  术语表（只读）
Renewal_1.5.3_CHS/             补丁包输出
Output/                        构建产物
```

> 路径可通过环境变量覆盖：
> `CBU_UTX`（字体包）、`CBU_CHS_DIR`（.chs 目录）、`CBU_FONT`（TTF 字体）、
> `CBU_FONT_MANIFEST`（字库清单）、`CBU_GAME_DIR`（游戏根目录）、
> `CBU_GAME_SYSTEM`（游戏 System 目录，供 Ghidra 脚本使用）。

---

## 文本链

| 脚本 | 说明 |
|---|---|
| `loc_csv_bridge.py` | `.chs` ↔ 三列 CSV；`txt2csv` / `csv2txt` |
| `journal_wrap.py` | 日记/Objectives 断行（` &n `） |
| `loc_audit.py` | csv↔txt 对账门禁 |
| `verify_journal_breaks.py` | 模拟 `GetLine`，检查书页 0 空行 |
| `update_text.py` | 一键链：csv2txt → journal_wrap → loc_audit → verify |
| `pack_chs.py` | 打包 System `.chs` 到补丁包 |
| `maps_bridge.py` | MapsLocalized `build/apply/deploy/stat` |
| `checks/csv_glossary_fix.py` | 术语漏译批量修正（只改译文列） |
| `checks/negtest_gates.py` | 反向自检：故意制造错误，确认门禁拦住 |

常用命令：

```bash
python -B -I scripts/loc_csv_bridge.py csv2txt --encoding gbk
python -B -I scripts/journal_wrap.py
python -B -I scripts/loc_audit.py
python -B -I scripts/verify_journal_breaks.py --chs <Aeons.chs> --glyph-w 18
python -B -I scripts/update_text.py
python -B -I scripts/pack_chs.py
python -B -I scripts/maps_bridge.py build
python -B -I scripts/maps_bridge.py apply
python -B -I scripts/maps_bridge.py deploy
python -B -I scripts/maps_bridge.py stat
```

---

## 字体链

| 脚本 | 说明 |
|---|---|
| `font_charset.py` | 扫用字、报告图集覆盖、`charlist`；`bake` 为历史实现 |
| `font_rebuild_12x18.py` | 正文多页图集重建（默认 18×26 双图集） |
| `font_small.py` | SmallFont 12×16 图集 |
| `font_audit.py` | 包结构审计 |
| `_chs_chars.py` | 收集 `.chs` + MapsLocalized 用字 |
| `atlas_cov.py` | 图集覆盖检查（早期工具） |

常用命令：

```bash
python -B -I scripts/font_charset.py scan
python -B -I scripts/font_charset.py charlist
python -B -I scripts/font_rebuild_12x18.py --utx <AeonsFonts.utx>
python -B -I scripts/font_small.py --utx <AeonsFonts.utx>
python -B -I scripts/font_audit.py --utx <AeonsFonts.utx> --pages 51
```

> `font_charset.py` 的常量/文档仍保留早期 12×18 口径；正式烘焙以
> `font_rebuild_12x18.py` 为准。

---

## PowerShell 参考链

`ps1/` 下的脚本用于生成英文/法文参考包、获取工具、清理临时目录：

| 脚本 | 说明 |
|---|---|
| `undying_lib.ps1` | 公共库：路径、CP1252 读写、`.sac` 解压、UCC 调用 |
| `build-eng.ps1` | 按 FR 文件集生成 `Renewal_1.5.3_ENG/` |
| `build-chs.ps1` | 由 ENG+FR 生成 `Renewal_1.5.3_CHS/` 骨架 |
| `aggregate-txt.ps1` | 聚合需翻译文本到 `localization/txt/` |
| `extract-uwindow-eng.ps1` | 从 `UWindow.u` 抽取英文默认值 |
| `fetch-tools.ps1` | 获取 Ghidra/x64dbg/MinHook 等 |
| `cleanup-temp.ps1` | 清理临时/失败产物 |

> PowerShell 5.1 读无 BOM UTF-8 会按 ANSI 解码；含中文的 `.ps1` 必须存为
> UTF-8 with BOM，或保持纯 ASCII。

---

## 逆向脚本

`reverse-engineering/` 下的 Ghidra 脚本用于定位 UFont 绘制/测长函数与补丁点：

- `ghidra-analyze.ps1`：headless 分析入口；
- `ghidra_find_strings.java`：字符串 → 地址 → XREF；
- `ghidra_dump_exec.java`：按函数名/地址批量反汇编；
- `ghidra_re_font.java`：字体序列化格式；
- 其余为辅助 dump/decompile 脚本。

> 这些脚本依赖 Ghidra 12 + JDK 21；本仓库不附带 Ghidra。
