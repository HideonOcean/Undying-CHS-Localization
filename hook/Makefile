# Makefile — Undying CHS 引擎补丁插件构建（mingw32 i686）
# 用法：MSYS2 外以 Git Bash 调用时需先 PATH 含 mingw32/bin：
#   export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"; make -f hook/Makefile cjk_d1.asi
#
# 产物纪律：所有成品进 ../Output/（绝不写入游戏目录）

MINGW    := /d/Software/MMSYS2/mingw32
CC       := $(MINGW)/bin/i686-w64-mingw32-gcc
AR       := $(MINGW)/bin/ar
CFLAGS   := -Os -g0 -m32 -fno-ident -ffunction-sections -fno-asynchronous-unwind-tables \
            -fno-stack-protector -Wall -I../package/minhook/include \
            -D_CJK_HOOK_STATIC=1
LDFLAGS  := -static -Wl,--enable-stdcall-fixup,--gc-sections
MH       := ../package/minhook/build-x86/minhook.x32.a

MINHOOK_BUILD := $(shell test -f $(MH) && echo yes || echo no)

OUT := ../Output

# ★ 恒定产物名：不随日期/里程碑变化
ASI := $(OUT)/CBU_Hide0n0cean_CHS.asi
IMPLIB := $(OUT)/libCBU_Hide0n0cean_CHS.a

# 构建链固定为 MinGW：
#   * hook/gbk_patch.S 是 GAS 语法汇编，只有 MinGW 能汇编；
#   * winmm.dll 代理也依赖同一套 GAS 汇编（winmm_thunks.S）；
#   * 全项目只保留一条工具链，避免"两套产物谁是真的"的歧义。
all: cjk_d1.asi

# MinHook 静态库（首次构建）
# 注意：进入 package/minhook，用 mingw32 cmake/ninja 配置 -G Ninja
minhook:
	@if [ ! -f $(MH) ]; then \
	  cd ../package/minhook && \
	  export PATH="$(MINGW)/bin:$$PATH" && \
	  $(MINGW)/bin/cmake.exe -S . -B build-x86 -G Ninja \
	    -DCMAKE_MAKE_PROGRAM="$(MINGW)/bin/ninja.exe" \
	    -DCMAKE_C_COMPILER="$(MINGW)/bin/i686-w64-mingw32-gcc.exe" \
	    -DCMAKE_CXX_COMPILER="$(MINGW)/bin/i686-w64-mingw32-g++.exe" \
	    -DHOOK_BUILD_TESTS=OFF -DHOOK_BUILD_SAMPLES=OFF -DBUILD_SHARED_LIBS=OFF \
	    -DCMAKE_BUILD_TYPE=Release && \
	  $(MINGW)/bin/cmake.exe --build build-x86; \
	fi

cjk_d1.asi: cjk_d1.c minhook Makefile
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -shared cjk_d1.c $(MH) $(LDFLAGS) \
	    -Wl,--out-implib,$(IMPLIB) \
	    -o $(ASI)
	@echo "==> built: $(ASI)"

clean:
	rm -f $(ASI) $(IMPLIB) $(OUT)/CJKD1.asi $(OUT)/libcjkd1.a

.PHONY: all minhook clean