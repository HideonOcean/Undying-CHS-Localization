# CJK 字体图集与 GBK 索引

本文记录 UE1 `UFont` 的结构、CJK 图集重建方法与硬约束。
相关脚本：`scripts/font_rebuild_12x18.py`、`scripts/font_small.py`、`scripts/font_audit.py`、
`scripts/font_charset.py`。

---

## 1. 为什么必须重建字体

UE1 `UFont` 是**位图字体**：

- `CharactersPerPage`（CPP）通常是 256，且 `UFont::Serialize` 断言它是 2 的幂；
- 字形按**单字节索引**（≤256 槽）；
- 字体页是 8-bit 调色板纹理（原版 256×128 / 256×256）；
- `Type=TrueType` 在旧引擎里通常不可用（`Failed factoring`）；
- 引擎逐字形循环取 `str[i]` 一个字节，`idx = byte & 0xff`，`page = idx / CPP`，
  `chr = idx % CPP`，越界则跳过。

因此，要显示数千个汉字，必须：

1. 把字形索引扩成 **16 位**（运行时钩子做 GBK 解码）；
2. 把字体页表扩到 **96 页**（每页 256 槽）；
3. 重建纹理/调色板，并保证包结构合法。

---

## 2. UFont 结构

### 2.1 字段偏移

| 偏移 | 字段 | 说明 |
|---|---|---|
| `+0x28` | `CharactersPerPage` | CPP；本项目恒 256 |
| `+0x2c` | `Pages` | `FFontPage` 数组，步长 0x10 |
| `+0x30` | `NumPages` | 页数 |
| `+0x38` | `CharacterMap` | 重映射哈希表 |
| `+0x4c` | CharacterMap 存在标志 | 非 0 时走 `RemapChar` |

`FFontPage`：

| 偏移 | 字段 |
|---|---|
| `+0x0` | 贴图指针（vtable `+0x54` 为绘制槽） |
| `+0x4` | `Characters` 数组 |
| `+0x8` | `NumCharacters` |

`FFontCharacter`（步长 0x10）：

| 偏移 | 字段 |
|---|---|
| `+0x0` | `StartU` |
| `+0x4` | `StartV` |
| `+0x8` | `SizeU` |
| `+0xc` | `SizeV` |

### 2.2 字体 blob 序列化

```
00 + NumPages(fci) + 每页[ texref(fci) + NumChars(fci) + N×16B 记录 ]
   + CPP(int32=256) + 5B 保留
```

- `fci` 是 UE1 的 compact index；
- 记录表偏移：`.utx` 为 blob+5，`Aeons.u` 为 blob+7；
- 锚点：导出 `DauphinFont` 的 size = 4110（= 5 + 256×16 + 9）。

### 2.3 纹理

- 像素起点 `HDR = 0x3A`（当 `USize*VSize` 的 fci 为 3 字节时）；
- 像素结束绝对偏移写在纹理头 `+0x33`，搬移后必须重算；
- `U*V ≤ 1048575` 才能保持 3 字节 fci；**512×1024 = 524288 是可用上限**；
- 1024×1024 会让 fci 变 4 字节，头从 0x3A 撑到 0x3B，所有硬编码偏移失效。

### 2.4 调色板

- 调色板是 256×4 字节；
- 字节序 = **RGBA**（byte0 = R）；
- 颜色 100% 由调色板决定；引擎的 `FColor::Plane` 不会覆盖纹理调色板；
- 克隆纹理头后必须改 `+0x05` 指向新的调色板，否则仍用旧板。

---

## 3. GBK 索引

### 3.1 公式

```
b2 ∈ 0x40..0x7E : off = b2 - 0x40
b2 ∈ 0x80..0xFE : off = b2 - 0x41      (0x7F 按单字节处理)
idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
page  = idx16 / CPP(256)
chr   = idx16 % 256
```

示例：`汉 = BA BA` → `off = 0xBA - 0x41 = 0x79`，
`idx16 = 0x101 + 0x39*0xC0 + 0x79 = 0x2C3A` → page 44, chr 58。

### 3.2 页域

- GBK 双字节码位约 23940 个，页号域 1..95；
- 页 0 保留给 ASCII；
- 图集只需覆盖**译文实际用字**，不必烘满 95 页；
- 每页一张 512×1024 P8 纹理约 131 KB；填满 94 页约 12.3 MB。

### 3.3 双色分流

- 日记中文 = 棕色；字幕中文 = 米白；
- 颜色由“字体对象 → 页表 texref → 纹理 → 调色板”承载；
- 当前架构：4 张纹理（A/B 页段 × 棕/白）+ 4 个调色板；
- 字体对象 `exp0`（JournalFont）与 `exp12`（MediumFont）各自指向对应页段；
- **不要靠运行时返回地址/调用者区分**，在数据层按字体对象分流更稳。

---

## 4. 当前字库规格

### 4.1 正文

| 项 | 值 |
|---|---|
| 格子 | 18×26 |
| 字号 | 18px |
| 图集 | 512×1024 |
| 每色张数 | 2（A/B 页段） |
| 纹理总数 | 4（棕 A/B、白 A/B） |
| 切分点 | 页 51（页 1..51 = A，52..95 = B） |

回退方案：12×18 单图集（42×56 = 2352 格），或 16×22 双图集。

### 4.2 SmallFont

| 项 | 值 |
|---|---|
| 格子 | 12×16 |
| 字号 | 12px |
| 图集 | 512×1024 单张 |
| 容量 | 42×64 = 2688 格 |
| 覆盖 | **全部 13 个 `.chs` 用字**（System + MapsLocalized 并集） |

> SmallFont 不能只覆盖设置界面用字：书窗 `F_Normal` 也用它，漏字会导致日记归属/标题消失。

### 4.3 每行字数

```
每行字数 = (235 - 4) // 格子宽
```

235 = `FillQuad` 有效行宽（245 − LeftMargin×2）；4 = `&n` 前那个空格。
18px→12、16px→14、20px→11。**不扣这 4px 会立刻让日记变空白。**

---

## 5. 字形烘焙要点

1. **按字体基线对齐，不按 bbox 底对齐**：
   ```python
   asc, desc = font.getmetrics()
   base_tmp  = PAD + asc
   base_cell = max(0, GH - desc - 1)
   gy = (y - base_tmp) + base_cell
   ```
   否则 `一`/`-`/`·` 会沉到格子底部，像下划线/句点。
2. **ASCII 的 `SizeU` 用比例宽度**（`font.getlength(ch)`），不能用格宽，
   否则英文间距被拉宽。
3. 字号与字重：16px 宋体不要 3×3 膨胀；18px 正文用 Regular，Light 太细。
4. 墨色索引按图取该图 A 单元的众数，不要用全局常量。
5. 空矩形必须“四张图全零 + 不与所有 `FFontCharacter` 记录（含 1px 余量）相交”。
6. 改记录后不要再用旧记录值当搜索指纹；改用 blob 偏移直接重解析。

---

## 6. 包重建的坑

### 6.1 name table

重建导出表后的 blob 时，必须把 **name table 原样搬到文件末尾**。
漏搬会导致 `UCC` 断言 `Export.ObjectName!=NAME_None [UnLinker.cpp:845]`，
游戏内表现为**全场文字空白**。

新增名字必须插在流水表内部（现有名字的 flags 之后），不能追加到文件末尾：
末尾 3 个 `00` 字节是文件结束标记，追加会破坏它。

### 6.2 导出身份

`(Outer, Name)` 必须全局唯一。同名同 Outer 会静默合并；
新名字必须全文唯一，不能改旧名（`Texture`/`Palette` 被 import 表按索引引用）。

### 6.3 UCC 读取路径

`tool/UCC` 的 `Core.System.Paths` 里 `..\System\*.u` 排在 `..\Textures\*.utx` 之前，
所以 UCC 实际读取 `tool/UCC/System/AeonsFonts.utx`。放错目录会静默测到旧文件。

### 6.4 `batchexport` 的导出名

`batchexport` 导出的 `Texture` 是 exp1（ASCII），不是 exp18；
CJK 纹理的导出名是 `Dauphin16_Skinny.Texture` / `CJKTexB` / `CJKTexC` / `CJKTexD`。

---

## 7. 验证清单

每次重建后：

1. `python -B -I scripts/font_audit.py --utx <pkg> --pages 51`：结构自洽；
2. `(Outer, Name)` 去重后等于导出总数；
3. 纹理 `+0x33` pixelEnd 正确；
4. UCC `batchexport` 能完整加载；
5. 进游戏：日记中文、字幕中文、SmallFont 标题各验一处；
6. 英文不受影响。
