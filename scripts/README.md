# 程序工具脚本

这些脚本来自一个 UE1 游戏 CJK 渲染工程。它们只做**资源提取、字体图集、打包辅助**；
**文本翻译、校对、术语表不在本仓库范围**。

> 路径可通过环境变量覆盖：
> `CBU_UTX`（字体包）、`CBU_CHS_DIR`（.chs 目录）、`CBU_FONT`（TTF 字体）、
> `CBU_FONT_MANIFEST`（字库清单）、`CBU_GAME_DIR`（游戏根目录）、
> `CBU_GAME_SYSTEM`（游戏 System 目录，供 Ghidra 脚本使用）。

---

## 字体链

| 脚本 | 说明 |
|---|---|
| `font_charset.py` | 扫用字、报告图集覆盖、`charlist`；`bake` 为历史实现 |
| `font_rebuild_12x18.py` | 正文多页图集重建（默认 18×26 双图集） |
| `font_small.py` | SmallFont 12×16 图集 |
| `font_audit.py` | 包结构审计 |
| `_chs_chars.py` | 收集 `.chs` + MapsLocalized 用字 |
| `atlas_cov.py` | 图集覆盖检查 |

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

## 打包辅助

| 脚本 | 说明 |
|---|---|
| `pack_chs.py` | 把 `.chs` 语言文件收进补丁包（打包辅助，不含翻译流程） |

```bash
python -B -I scripts/pack_chs.py
```

---

## PowerShell 资源提取/维护

`ps1/` 下的脚本用于从游戏/Renewal 提取英文参考、反编译 `UWindow.u`、获取工具、
清理临时目录：

| 脚本 | 说明 |
|---|---|
| `undying_lib.ps1` | 公共库：路径、CP1252 读写、`.sac` 解压、UCC 调用 |
| `build-eng.ps1` | 按 FR 文件集提取/生成英文参考包（分析用） |
| `extract-uwindow-eng.ps1` | 从 `UWindow.u` 抽取英文默认值（分析用） |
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
