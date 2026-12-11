# 构建与冒烟

本文记录 `winmm.dll` 代理与备用 ASI 的构建方法、依赖与常见失败。

---

## 1. 依赖

| 项 | 版本/位置 | 说明 |
|---|---|---|
| MinGW i686 | `D:\Software\MMSYS2\mingw32` | `i686-w64-mingw32-gcc`，32 位目标 |
| MinHook | `package/minhook/` | 源码 + `build-x86/minhook.x32.a` |
| Python 3.11+ | 系统 PATH | 工作流脚本 |
| Pillow | `python -m pip install pillow` | 字体烘焙 |
| UCC.exe | `tool/UCC/System/` | UE1 包验证 |

> **必须用 MinGW**：`hook/gbk_patch.S` 与 `hook/winmm_thunks.S` 是 GAS 语法，
> MSVC 不能汇编。全项目只保留这一条工具链。

---

## 2. 构建 MinHook（首次）

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"
cd package/minhook
cmake -S . -B build-x86 -G Ninja \
  -DCMAKE_MAKE_PROGRAM="$PWD/../../../../Software/MMSYS2/mingw32/bin/ninja.exe" \
  -DCMAKE_C_COMPILER=i686-w64-mingw32-gcc \
  -DCMAKE_CXX_COMPILER=i686-w64-mingw32-g++ \
  -DHOOK_BUILD_TESTS=OFF -DHOOK_BUILD_SAMPLES=OFF -DBUILD_SHARED_LIBS=OFF \
  -DCMAKE_BUILD_TYPE=Release
cmake --build build-x86
```

产物：`package/minhook/build-x86/minhook.x32.a`（注意不是 `libMinHook.a`）。

也可以用 `make -C hook minhook`。

---

## 3. 构建 winmm.dll

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"
cd <project-root>

gcc -m32 -Os -g0 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -shared \
    hook/winmm_proxy.c hook/winmm_slots.c hook/winmm_thunks.S hook/gbk_patch.S \
    package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libwinmm.a hook/winmm.def -o Output/winmm.dll
```

> `hook/winmm_ptrs.c` **不要**出现在命令行：它由 `winmm_proxy.c` `#include`，
> 重复入命令行会 `multiple definition of wmm_entries`。

---

## 4. 构建备用 ASI

```bash
gcc -Os -g0 -m32 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
    -fno-stack-protector -Wall -Ipackage/minhook/include -D_CJK_HOOK_STATIC=1 \
    -shared hook/cjk_d1.c package/minhook/build-x86/minhook.x32.a -static \
    -Wl,--enable-stdcall-fixup,--gc-sections \
    -Wl,--out-implib,Output/libCBU_Hide0n0cean_CHS.a \
    -o Output/CBU_Hide0n0cean_CHS.asi
```

---

## 5. 冒烟

### 5.1 假引擎字节校验

```bash
python -B -I Output/smoke/mkfake_d3b.py     # 生成假 EngineRenewal.dll
cd Output/smoke
cp ../winmm.dll winmm.dll                   # 必须同步最新代理
./wmm_smoke8.exe
```

期望输出：

```
UCanvasNew/takechar @... n= 6: E9 ...
jump slots: gbk=... want ... | 1b=... want ...
PATCH READBACK OK
```

### 5.2 配置改写

```bash
cd Output
./wmm_langtest.exe
```

期望 T1–T11 全部 PASS（Language / SmallFont / JournalFont 改写、幂等、已是目标值）。

### 5.3 游戏内

日志：`<游戏>/System/CBU_Hide0n0cean_CHS.log`

关键行：

```
[D2] execDrawText/execTextSize patched
[D2] FIRST GBK pair decoded: lead=BA trail=BA idx16=2C3A
[D3bP] ren.calls=... pairs=... swap=...
```

---

## 6. 常见失败

| 现象 | 根因 | 处理 |
|---|---|---|
| `undefined reference to _pfn_X` | `.S` 符号缺少前导下划线 | 按 MinGW C 修饰规则加 `_` |
| `multiple definition of wmm_entries` | `winmm_ptrs.c` 重复入命令行 | 只由 `winmm_proxy.c` `#include` |
| `cannot find -lMinHook` | 库名/路径错 | 用 `package/minhook/build-x86/minhook.x32.a` |
| 补丁 `MISMATCH SKIP` | expect 字节与真实 DLL 不一致 | 逐字节 dump 核对（含 rel32/操作码） |
| 假引擎加载 `err=193` | PE 头/节表非法 | 用 `shift_fake.py` 模板移位 |
| 冒烟读到旧代理 | smoke 目录 `winmm.dll` 未更新 | 冒烟前复制最新产物 |
| 游戏内无 `[D3b]` 日志 | 字幕未渲染/未触发 | 先确认本轮真的出现过中文；`pairs=0` 不等于路径不通 |
| EngineRenewal 补丁跳飞 | 绝对 VA + ASLR | 用运行时基址 + RVA 写数据槽 |

---

## 7. 产物纪律

- 成品只写 `Output/`，**绝不自动写入游戏目录**；
- 部署前先备份到 `backup/<日期>/`；
- 交付包只包含新增文件（零覆盖），不覆盖 `Textures/AeonsFonts.utx`；
- 每次发布做逐文件 sha1 核对。
