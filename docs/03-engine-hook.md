# 引擎钩子：GBK 解码与字体替换

本文记录 `winmm.dll` 代理的架构、补丁点、渲染路径与构建/验证方法。
源码在 `hook/`，产物在 `Output/winmm.dll`（不在仓库内）。

---

## 1. 为什么选 `winmm.dll`

- 游戏本身**不加载** `winmm.dll`，侧载不会与游戏原有 DLL 冲突；
- Windows 会按“exe 同目录优先”加载 DLL，放在 `System/winmm.dll` 即可注入；
- 同目录的 `dinput8.dll` 由 Ultimate ASI Loader 占用，提供 `update\` 虚拟层；
- 两者可以共存，各司其职。

`winmm.dll` 代理做四件事：

1. **转发 192 个 winmm 导出**（`winmm_thunks.S` + `winmm_slots.c` + `winmm.def`），
   保证任何调用 winmm 的代码仍能正常工作；
2. **等待 `Engine.dll` / `EngineRenewal.dll` 装载**，定位补丁点；
3. **GBK 双字节解码**：改逐字形循环，合成 16 位索引并替换 CJK 字体；
4. **配置强制**：启动时改写 `System.ini Language=chs`、
   `RenewalSettings.ini SmallFont/JournalFont`。

---

## 2. 渲染路径

| 文本面 | 路径 | 模块 | 状态 |
|---|---|---|---|
| 日记/书信/图鉴/任务书 | `UScriptedTexture` | `Engine.dll` | D2 已通 |
| 多人滚动消息 | `UScriptedTexture` | `Engine.dll` | D2 已通 |
| 对白/过场字幕 | `UCanvasNew` | `EngineRenewal.dll` | D3b/D3c 已通 |
| HUD 任务弹窗/屏幕消息/拾取 | `UCanvasNew` | `EngineRenewal.dll` | D3b/D3c 已通 |
| 菜单/设置/控制台/存档 | `execDrawTextClipped` | `EngineRenewal.dll` | 未打（D3b 后评估） |
| 旧 Canvas 路径 | `UCanvas` | `Engine.dll` | D3 已打，对 Renewal 字幕无效 |

**关键结论**：Renewal 用自有 `UCanvasNew` 替换了引擎 Canvas 文本渲染。
打 `Engine.dll` 的 `UCanvas` 对 Renewal 字幕无效；字幕必须打 `EngineRenewal.dll`。

---

## 3. 补丁点

### 3.1 D2 — ScriptedTexture（Engine.dll）

| 站点 | RVA | 作用 |
|---|---|---|
| `UScriptedTexture::execDrawText` 解码块 | `0xD9ED2` | 日记/任务书绘制 |
| `UScriptedTexture::execTextSize` 解码块 | `0xDAD25` | 日记/任务书测长 |

窗口内就地替换，续点紧跟其后；helper 用立即数跳回（Engine.dll 不可重定位）。

### 3.2 D3 — 旧 Canvas（Engine.dll）

| 站点 | RVA | 作用 |
|---|---|---|
| `UCanvas::WrappedPrint` 量宽循环 | `0x64464` | 旧 Canvas 测长 |
| `UCanvas::WrappedPrint` 绘制循环 | `0x64720` | 旧 Canvas 绘制 |
| `UCanvas::execTextSize` | `0x666A0` | 旧 Canvas 测长 |

对 Renewal 字幕无效，保留作兼容/参考。

### 3.3 D3b — UCanvasNew 取字节点（EngineRenewal.dll）

| 项 | 值 |
|---|---|
| 落点 | RVA `0x1FF41`，6 字节 `push -0x2c4(%ebp)` |
| 入口契约 | `AL=b1`、`EDI=&str[i]`、`ESI=font`、`EBX=栈帧基址` |
| GBK 分支续点 | `0x1FFB5`（`mov 0x28(%esi),%edi; idiv`） |
| 单字节分支续点 | `0x1FF47`（复刻被覆盖的 `push`） |
| 覆盖率 | 一处拦截 = 主循环 + 下划线 + `&` 换行/热键全部 4 个分支 |

**为什么不是 `0x1FF0B`**：`0x1FF0B` 只在函数初始化后执行一次；循环回边在 `0x20441`，
从第二个字起跳回 `0x1FF41`。打 `0x1FF0B` 只能让每句第一个字解 GBK。

**ASLR**：`EngineRenewal.dll` 的 `DllCharacteristics=0x0140`，DYNAMIC_BASE 置位。
helper 不能持有绝对 VA；运行时用 `GetModuleHandleA("EngineRenewal.dll")` 取基址 + RVA，
写进 `_g_gbk_ren_j_1ffb5` / `_g_gbk_ren_j_1ff47` 数据槽。

### 3.4 D3c — UCanvasNew 测长（EngineRenewal.dll）

| 项 | 值 |
|---|---|
| 落点 | RVA `0x20C80` 起 11 字节 |
| 入口 | `ESI=strdata`、`EDI=i`、`EBX=帧基址`、`[EBX+0x18]=font` |
| CJK 分支 | 内联 page/chr 查表拿真实 `SizeU/SizeV`，写 `-0x30`/`-0x40` |
| 关键 | 必须跳过 `0x20CA7` 的小写回退分支（尾随字节 0x61..0x7A 会被误判） |
| 单字节/终止 | 复刻被覆盖的 3 条指令后跳 `0x20C8B` / `0x20D85` |

---

## 4. GBK 解码 helper

### 4.1 判定

- 读取 `str[i]`；
- 若 `0x81 ≤ b1 ≤ 0xFE` 且 `i+1` 存在且 `b2` 在 GBK 尾随域（`0x40..0xFE`，排除 `0x7F`）：
  - 计算 `idx16`；
  - 写入索引槽；
  - `i += 2`；
  - 若捕获到 CJK 字体（`NumPages>4`），替换字体指针；
- 否则走原单字节路径（保留 `RemapChar`）。

### 4.2 索引槽差异

| 模块 | 字体槽 | 索引槽 | 字符游标 |
|---|---|---|---|
| `Engine.dll` `WrappedPrint` | EDI / `0x18` | EAX | EBX / `[EBP-0x38]` |
| `EngineRenewal.dll` `WrappedPrintNew` | `[EBP-0x294]` | `[EBP-0x290]` | EDI 自走 |

**UFont 字段偏移不变**（`+0x28/+0x2c/+0x30/+0x38/+0x4c`）。

### 4.3 字体捕获

- `Engine.dll` 无导出表（实际有 3060 个导出，但按名找字体不可靠）；
- 采用 **D2 日记路径抓字体**：ST 侧首次解出 GBK 对时把
  `Dauphin16_Skinny` 的指针存进 `_g_gbk_cjk_font`；
- Canvas helper 遇到 GBK 对且 `NumPages>4` 时整体替换字体；
- **必须先开一次日记**，否则字幕中文可能不显示（只不显示，不崩）。

---

## 5. 配置强制

### 5.1 Language

`System.ini [Engine.Engine] Language=int → chs`。

### 5.2 SmallFont / JournalFont

重装/重置会把 `RenewalSettings.ini` 复位：

- `SmallFont=Comic.Comic10` → 标题消失；
- `JournalFont=Dauphin16_Skinny` → 日记字体。

钩子在启动时改写这两个键（不携带完整 `RenewalSettings.ini`，避免覆盖玩家设置）：

```c
lang_force_rewrite_cfg(path, sec, keylen, key, want, want_len);
lang_force_rewrite_smallfont();   // SmallFont=CJKSmall
lang_force_rewrite_journalfont(); // JournalFont=AeonsFonts.Dauphin16_Skinny
```

变长改写必须输出到独立 out 缓冲，避免原地重叠；单测 `wmm_langtest.exe` T1–T11。

---

## 6. Hook 定位分层

`aob_sig` 支持：

- **VA 表**（未改动时零扫描，最优先）；
- **L1 精确特征码**（必须恰好 1 命中）；
- **L2 放宽特征码**（只通配可推导的 rel32 区间，仍须唯一）；
- **L3 换代构建特征码**（仍须唯一）。

每层命中后还要过“入口特征码校验”才允许装钩。

### 6.1 位移纪律

| 模块 | 续点实现 | 窗口整体移位 |
|---|---|---|
| `Engine.dll` | helper 内立即数 | **无法跟随 → 拒绝补丁并落盘** |
| `EngineRenewal.dll` | 数据槽 | 按 `delta` 平移，允许通过 |

`aob_sig.delta_ok` 是开关：Engine 的 5 个站点 `delta_ok=0`，
Renewal 的 2 个站点 `delta_ok=1`。

---

## 7. 构建

见 `04-build.md`。要点：

- 唯一工具链：MinGW i686（GAS 汇编）；
- MinHook 静态库：`package/minhook/build-x86/minhook.x32.a`；
- `.S` 符号带前导下划线；
- `winmm_ptrs.c` 只由 `winmm_proxy.c` `#include`，不要重复入命令行；
- `winmm.def` 导出 192 项。

---

## 8. 冒烟与验收

| 检查 | 命令 | 期望 |
|---|---|---|
| 补丁字节校验 | `Output/smoke/wmm_smoke8.exe` | `PATCH READBACK OK` |
| 配置改写 | `Output/wmm_langtest.exe` | T1–T11 PASS |
| 游戏内日志 | `<System>/CBU_Hide0n0cean_CHS.log` | `[D2] ... patched`、`[D3bP] ren.calls>0`、`pairs>0` |
| 英文回归 | `Language=int` 启动 | 菜单/字幕英文正常 |
| 中文验收 | `Language=chs` | 日记/字幕/标题各一处中文 |

> `pairs=0` 不代表路径不通：必须先确认本轮真的渲染了中文。
