# package — third-party source

This directory holds third-party source needed to build the hook.

| Directory | Contents | License |
|---|---|---|
| `minhook/` | MinHook source (headers + src + CMake) | BSD 2-Clause |

Not included (download separately):

- Ultimate ASI Loader (`dinput8.dll`) — https://github.com/ThirteenAG/Ultimate-ASI-Loader
- UCC.exe — shipped with the game / Renewal environment
- Ghidra / x64dbg — see `docs/07-references.md`

Build MinHook with MinGW:

```bash
export PATH="/d/Software/MMSYS2/mingw32/bin:$PATH"
cd package/minhook
cmake -S . -B build-x86 -G Ninja \
  -DCMAKE_C_COMPILER=i686-w64-mingw32-gcc \
  -DCMAKE_CXX_COMPILER=i686-w64-mingw32-g++ \
  -DHOOK_BUILD_TESTS=OFF -DHOOK_BUILD_SAMPLES=OFF -DBUILD_SHARED_LIBS=OFF
cmake --build build-x86
```

The resulting static library is `build-x86/minhook.x32.a`.
