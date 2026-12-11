# hook — winmm.dll 代理与 GBK 补丁

本目录是《不死之灵》CJK 引擎钩子的源码。产物是 `Output/winmm.dll`，
**不在仓库内**；构建方法见 `docs/06-build.md`。

---

## 文件

| 文件 | 作用 |
|---|---|
| `winmm_proxy.c` | 主逻辑：DllMain、装载真实 winmm、MinHook、就地补丁、日志、配置强制 |
| `winmm_ptrs.c` | `extern void *pfn_X` + `wmm_entries[]`；**被 `winmm_proxy.c` `#include`，不要入命令行** |
| `winmm_slots.c` | 192 个 `void *pfn_X = 0;` 全局定义；**必须入链接** |
| `winmm_thunks.S` | 192 条 `jmp *_pfn_X` 转发桩；符号带前导下划线 |
| `gbk_patch.S` | GBK helper 裸函数 + 数据槽（`_g_gbk_*`） |
| `winmm.def` | `LIBRARY winmm` + 192 项 EXPORTS |
| `gen_winmm.py` | 解析 `SysWOW64/winmm.dll` 导出表，生成 thunks/slots/ptrs/def |
| `lang_force.h` | Language / SmallFont / JournalFont 配置改写 |
| `cjk_d1.c` | 备用 ASI 载体（与 winmm 代理共用 helper/日志名） |
| `wmm_langtest.c` | 配置改写单测 T1–T11 |
| `wmm_smoke8.c` | 假引擎补丁冒烟 |
| `Makefile` | MinGW 构建入口 |

---

## 构建要点

- **必须 MinGW i686**：`.S` 是 GAS 语法，MSVC 不能汇编；
- MinHook 静态库：`package/minhook/build-x86/minhook.x32.a`；
- `.S` 符号带前导下划线（MinGW C 修饰）；
- `winmm_ptrs.c` 只由 `#include` 引入，不要重复入命令行；
- `winmm.def` 必须导出 192 项，否则游戏/系统调用会失败。

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"

gcc -m32 -Os -g0 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -I../package/minhook/include -shared \
    winmm_proxy.c winmm_slots.c winmm_thunks.S gbk_patch.S \
    ../package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,../Output/libwinmm.a winmm.def -o ../Output/winmm.dll
```

---

## 补丁点（详见 `docs/05-engine-hook.md`）

| 模块 | 站点 | RVA |
|---|---|---|
| `Engine.dll` | `UScriptedTexture::execDrawText` | `0xD9ED2` |
| `Engine.dll` | `UScriptedTexture::execTextSize` | `0xDAD25` |
| `Engine.dll` | `UCanvas::WrappedPrint` measure/draw | `0x64464` / `0x64720` |
| `Engine.dll` | `UCanvas::execTextSize` | `0x666A0` |
| `EngineRenewal.dll` | `UCanvasNew::WrappedPrintNew` loop | `0x1FF41` |
| `EngineRenewal.dll` | `UCanvasNew::execTextSize` | `0x20C80` |

> `EngineRenewal.dll` 可重定位；helper 不持有绝对 VA，运行时按模块基址 + RVA
> 写数据槽。

---

## 日志

- `<游戏>/System/CBU_Hide0n0cean_CHS.log`（恒定名）；
- 关键行：`[D2] ... patched`、`[D2] FIRST GBK pair ...`、
  `[D3bP] ren.calls=... pairs=... swap=...`。

---

## 安全

- 钩子只新增 `System/winmm.dll`，不覆盖游戏原文件；
- 补丁前做 expect 字节校验，不匹配则 **SKIP 安全失败**（英文照跑，不崩）；
- 字体经 Ultimate ASI Loader `update\` 虚拟层供给，原 `Textures/AeonsFonts.utx` 不动。
