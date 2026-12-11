/*
 * cjk_d1.c — Undying Renewal CHS 引擎补丁 · 第一里程碑（空窗 PoC）
 *
 * 目标（D1）：
 *   1. 证实 .asi 插件被游戏装载（DllMain 运行、写日志）；
 *   2. 证实 MinHook 在 Engine.dll 上完成 detour 且游戏稳定（钩体纯转发）；
 *   3. 输出可观测日志：模块基址、WrappedPrint 运行时地址、调用计数。
 *
 * 本阶段【不改任何取字节/绘制逻辑】——单变量：只加转发钩 + 日志。
 * 下一里程碑（D2）才接 GBK 双字节解码管线。
 *
 * 钩子目标：UCanvas::WrappedPrint（cdecl，调用方清栈）
 *   image base 0x10300000，函数 VA 0x103642a0 → RVA 0x000642a0
 *   运行时 = GetModuleHandleA("Engine.dll") + RVA（防 ASLR/重定位）。
 *
 * 构建：            见同目录 Makefile（mingw32 i686，静态链接 libMinHook）
 * 输出（产物纪律）：Output/CBU_Hide0n0cean_CHS.asi
 * 运行期日志：      <游戏 System 目录>/CBU_Hide0n0cean_CHS.log（恒定名）
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>     /* malloc/free（force_language_chs） */
#include <string.h>     /* memchr/memmove */
#include <stdarg.h>
#include <stdint.h>
#include "MinHook.h"

#define ENGINE_RVA_WRAPPEDPRINT 0x000642A0u

/* ★ 恒定名称：插件名与日志名固定，不随构建/日期变化。
   winmm 代理版（hook/winmm_proxy.c）用同一组常量，两处必须保持一致。 */
#define CHS_PLUGIN_NAME "CBU_Hide0n0cean_CHS"
#define CHS_LOG_NAME    "CBU_Hide0n0cean_CHS.log"

static FILE   *g_log        = NULL;
static volatile uint32_t g_call_count = 0;

/* ====================== Language 强制中文（2026-11-03 新增） ======================
 * 与 winmm 代理版共用 lang_force.h 的同一实现：DllMain 内把
 * <exe>\System.ini `[Engine.Engine] Language=int` 改写为 chs。
 * probe 只做路径拼装 + 日志。 */
static void log_line(const char *fmt, ...);   /* 前向声明（log_line 定义在本文件下方） */
#include "lang_force.h"

static void force_language_chs(void)
{
    char exe[MAX_PATH] = "?", path[MAX_PATH];
    HMODULE self = GetModuleHandleA(NULL);
    if (!self) return;
    if (!GetModuleFileNameA(self, exe, sizeof(exe))) return;
    char *slash = strrchr(exe, '\\');
    if (slash) *slash = 0;
    wsprintfA(path, "%s\\System.ini", exe);

    int r = lang_force_rewrite(path);
    if (r < 0)
        log_line("[LANG] System.ini rewrite FAIL err=%lu (%s)\n",
                 (unsigned long)GetLastError(), path);
    else if (r > 0)
        log_line("[LANG] System.ini Language -> chs (%s)\n", path);
    else
        log_line("[LANG] System.ini Language already chs (%s)\n", path);
}

/* 转发用 trampoline（MinHook 装配时填入原函数地址） */
typedef void (__cdecl *WrappedPrint_t)(void *Canvas, void *a1, void *a2, void *a3,
                                       void *a4, void *a5, void *Str);
static WrappedPrint_t orig_WrappedPrint = NULL;

static void log_line(const char *fmt, ...)
{
    if (!g_log) return;
    va_list ap; va_start(ap, fmt);
    vfprintf(g_log, fmt, ap); va_end(ap);
    fflush(g_log);
}

/* 首次命中只打一条日志，避免日志刷屏 */
static void log_first_hit(void)
{
    log_line("[D1] first WrappedPrint call reached detour (calls=%lu)\n",
             (unsigned long)g_call_count);
}

static void __cdecl my_WrappedPrint(void *Canvas, void *a1, void *a2, void *a3,
                                    void *a4, void *a5, void *Str)
{
    uint32_t n = ++g_call_count;
    if (n == 1)
        log_first_hit();
    else if ((n & 0xFFFFFu) == 0)
        log_line("[D1] WrappedPrint calls=%lu\n", (unsigned long)n);

    (void)Canvas; (void)a1; (void)a2; (void)a3; (void)a4; (void)a5; (void)Str;

    /* 转发：本阶段不改任何行为 */
    orig_WrappedPrint(Canvas, a1, a2, a3, a4, a5, Str);
}

static void *engine_rva(unsigned rva)
{
    HMODULE engine = GetModuleHandleA("Engine.dll");
    if (!engine) return NULL;
    return (void *)((char *)engine + rva);
}

static DWORD WINAPI hook_thread(LPVOID param)
{
    (void)param;

    void *target = engine_rva(ENGINE_RVA_WRAPPEDPRINT);
    if (!target) {
        log_line("[D1] FATAL: Engine.dll not loaded\n");
        return 1;
    }
    log_line("[D1] WrappedPrint runtime address = %p\n", target);

    MH_STATUS s = MH_Initialize();
    log_line("[D1] MH_Initialize -> %d\n", s);
    if (s != MH_OK) return 2;

    s = MH_CreateHook(target, (LPVOID)&my_WrappedPrint, (LPVOID *)&orig_WrappedPrint);
    log_line("[D1] MH_CreateHook -> %d (orig=%p)\n", s, (void *)orig_WrappedPrint);
    if (s != MH_OK) return 3;

    s = MH_EnableHook(target);
    log_line("[D1] MH_EnableHook -> %d\n", s);
    if (s != MH_OK) return 4;

    log_line("[D1] hook armed OK\n");
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE hInst, DWORD reason, LPVOID reserved)
{
    (void)hInst; (void)reserved;

    if (reason == DLL_PROCESS_ATTACH) {
        char exe[MAX_PATH] = "?";
        HMODULE self = GetModuleHandleA(NULL);
        if (self) GetModuleFileNameA(self, exe, sizeof(exe));

        char logpath[MAX_PATH];
        char *slash = strrchr(exe, '\\');
        if (slash) *slash = 0;
        wsprintfA(logpath, "%s\\%s", exe, CHS_LOG_NAME);

        /* ASI 与 winmm 代理共用同一日志名，但正常部署只用代理（ASI 是备用载体）。
           若两者同时加载，"wb" 会让后加载者清掉先加载者的内容 —— 因此 ASI 保留追加。 */
        g_log = fopen(logpath, "ab");
        log_line("[D1] DllMain attach pid=%lu t=%lu\n",
                 (unsigned long)GetCurrentProcessId(), (unsigned long)GetTickCount());

        /* ★ Language=int -> chs：引擎读配置之前改写，确保加载中文本地化 */
        force_language_chs();

        CreateThread(NULL, 0, hook_thread, NULL, 0, NULL);
    }
    else if (reason == DLL_PROCESS_DETACH) {
        if (orig_WrappedPrint && GetModuleHandleA("Engine.dll")) {
            MH_DisableHook((LPVOID)engine_rva(ENGINE_RVA_WRAPPEDPRINT));
            MH_Uninitialize();
        }
        if (g_log) { log_line("[D1] DllMain detach\n"); fclose(g_log); g_log = NULL; }
    }
    return TRUE;
}