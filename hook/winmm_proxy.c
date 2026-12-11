/*
 * winmm_proxy.c — Undying CHS 引擎补丁装载载体（D1 空窗 PoC）
 *
 * 背景：无任何模块会加载 *.asi（DEPHook.asi 是历史遗留）。经实测，加载链
 *   Undying.exe → Core.dll → WINMM.dll，而 System/ 无 winmm.dll →
 *   本地放一个 winmm.dll 代理 = 在进程启动最早阶段被 Windows 注入（应用目录优先）。
 *
 * 本代理：
 *   1) 转发生成器列出的全部真实 32 位 winmm.dll 导出（jmp 桩 → pfn_* → GetProcAddress 填充）；
 *   2) DllMain(PROCESS_ATTACH) 同步解析真实 winmm（LOAD_LIBRARY_SEARCH_SYSTEM32）；
 *   3) 后台线程轮询 Engine.dll 出现后挂 MinHook 钩 WrappedPrint（纯转发 + 日志，D1 行为）。
 *
 * 构建产物纪律：Output/winmm.dll（代理本体）+ Output/winmm_orig 不需要——真实 winmm 走系统目录。
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdint.h>
#include "MinHook.h"
#include "winmm_ptrs.c"   /* 生成：extern void *pfn_X + wmm_entries[] */

#define ENGINE_RVA_WRAPPEDPRINT 0x000642A0u

/* ★ 恒定名称：插件名与日志名固定，不随构建/日期变化。
   asi 版（hook/cjk_d1.c）用同一组常量，两处必须保持一致。 */
#define CHS_PLUGIN_NAME "CBU_Hide0n0cean_CHS"
#define CHS_LOG_NAME    "CBU_Hide0n0cean_CHS.log"

/* D2: GBK 解码裸函数（gbk_patch.S）与首个 GBK 对诊断全局 */
extern void gbk_helper_draw(void);
extern void gbk_helper_size(void);
/* D3: Canvas 路径（WrappedPrint 量宽/绘制 + execTextSize） */
extern void gbk_helper_measure(void);
extern void gbk_helper_cdraw(void);
extern void gbk_helper_ctsize(void);
/* D3b: UCanvasNew::WrappedPrintNew 取字节点 */
extern void gbk_helper_wrpnew(void);
extern volatile unsigned long g_gbk_ren_calls;    /* helper 入口次数（无条件） */
extern volatile unsigned long g_gbk_ren_pairs;    /* 解出的 GBK 对数 */
extern volatile unsigned long g_gbk_ren_swap;     /* 成功换成 CJK 字体的次数 */
extern volatile unsigned long g_gbk_ren_swap_on;
extern volatile unsigned long g_gbk_ren_reject;   /* 字体校验拒绝次数 */
extern volatile unsigned long g_gbk_rej1, g_gbk_rej2, g_gbk_rej3;
extern volatile unsigned long g_gbk_rej4, g_gbk_rej5, g_gbk_rej6;
extern volatile unsigned long g_gbk_diag1, g_gbk_diag2, g_gbk_diag3, g_gbk_diag4;
extern volatile unsigned long g_gbk_need_reload;  /* 1 = 指针失效，请求重载 */
extern volatile unsigned long g_gbk_fp_h[8];      /* 4 槽 × (FPlane.R, count) */
extern volatile unsigned long g_gbk_fin_h[8];     /* 4 槽 × (0x08(%ebx) 形参字体, count) */
extern volatile unsigned long g_gbk_len_cnt[4];   /* 串长档计数 <16/<64/<256/256+ */
extern volatile unsigned long g_gbk_argfont;      /* D3b 形参字体 */
extern volatile unsigned long g_gbk_argfont_np;   /* 该字体 NumPages */
extern volatile unsigned long g_gbk_up_h[8];      /* 4 槽 × (上层 UI 返回地址, count) */
extern volatile unsigned long g_gbk_ren_pg[4];    /* D3b 页号四档 */
extern volatile unsigned long g_gbk_off_idx;      /* 加偏移后的 idx16 */
extern volatile unsigned long g_gbk_off_cpp;      /* D3b 字体 CPP */
extern volatile unsigned long g_gbk_y_h[8];       /* 4 槽 × (Canvas.CurY, count) */
extern volatile unsigned long g_gbk_clip_h[8];    /* 4 槽 × (ClipX<<16|ClipY, count) */
extern volatile unsigned long g_gbk_sig[16];      /* 4 槽 × {0x18,0x1c,flags,canvas} */
extern volatile unsigned long g_gbk_sig_cnt[4];   /* 每槽计数 */
extern volatile unsigned long g_gbk_miss_cur, g_gbk_miss_len;
static const int g_d3c_on = 1;   /* D3c 隔离开关：0=不打测长补丁 */
extern volatile unsigned long g_gbk_ren_ra0, g_gbk_ren_ra1;
extern volatile unsigned long g_gbk_ren_fp[16];   /* 4 槽 × (ptr,cnt,sx,sy) */
extern volatile unsigned long g_gbk_ren_white;     /* 字幕白字页偏移生效次数 */
extern volatile unsigned long g_gbk_ts_white;      /* 测长侧白字页偏移生效次数 */
extern volatile unsigned long g_gbk_ren_rc0, g_gbk_ren_rc1;
extern volatile unsigned long g_gbk_ren_j_1ffb5;  /* 续点运行时地址（ASLR 安全） */
extern volatile unsigned long g_gbk_ren_j_1ff47;
/* D3c: execTextSize 测长面 */
extern void gbk_helper_tsize(void);
extern volatile unsigned long g_gbk_ts_calls, g_gbk_ts_pairs;
extern volatile unsigned long g_gbk_ts_j_20c8b, g_gbk_ts_j_20ca7;
extern volatile unsigned long g_gbk_ts_j_20cd1, g_gbk_ts_j_20d85;
extern volatile unsigned long g_gbk_cjk_font;      /* 已烘 CJK 的 UFont* */
extern volatile unsigned long g_gbk_canvas_font;   /* Canvas 原字体（MedFont） */
extern volatile unsigned long g_gbk_canvas_pairs;
extern volatile unsigned long g_gbk_canvas_measure_n;
extern volatile unsigned long g_gbk_canvas_draw_n;
extern volatile unsigned long g_gbk_canvas_size_n;
extern volatile unsigned long g_gbk_canvas_draw_calls;
extern volatile unsigned long g_gbk_flag;
extern volatile unsigned long g_gbk_lead;
extern volatile unsigned long g_gbk_trail;
extern volatile unsigned long g_gbk_idx16;
extern volatile unsigned long g_gbk_font;
extern volatile unsigned long g_gbk_src;
extern volatile unsigned long g_gbk_draw_n;   /* 画侧 helper 命中次数（非锁存） */
extern volatile unsigned long g_gbk_size_n;   /* 量侧 helper 命中次数（非锁存） */
extern volatile unsigned long g_gbk_draw_calls;  /* 画侧 helper 入口次数（无条件） */
extern volatile unsigned long g_gbk_draw_high;   /* 画侧见到 >=0x80 字节次数 */
extern volatile unsigned long g_gbk_draw_seen;
extern volatile unsigned long g_gbk_draw_str, g_gbk_draw_i, g_gbk_draw_font;
extern volatile unsigned long g_gbk_probe_on, g_gbk_probe_cnt;   /* 逐次记录探针 */
extern volatile unsigned long g_gbk_draw_b0, g_gbk_draw_b1, g_gbk_draw_b2;

/* D2 观测桩：文本 exec 入口计数（纯观测，不改变行为） */
extern void gbk_thunk_drawtext(void);
extern void gbk_thunk_colored(void);
extern void gbk_thunk_textsize(void);
extern void gbk_thunk_cdraw(void);
extern void gbk_thunk_ctext(void);
extern void gbk_thunk_clipped(void);
extern volatile unsigned long gbk_nt_drawtext, gbk_nt_colored, gbk_nt_textsize;
extern volatile unsigned long gbk_nt_cdraw, gbk_nt_ctext, gbk_nt_clipped;
extern void gbk_thunk_native_subtitle(void);
extern volatile unsigned long gbk_nt_native_subtitle;
extern void *gbk_orig_drawtext, *gbk_orig_colored, *gbk_orig_textsize;
extern void *gbk_orig_cdraw, *gbk_orig_ctext, *gbk_orig_clipped;
extern void *gbk_orig_native_subtitle;

static FILE   *g_log        = NULL;
static volatile uint32_t g_call_count = 0;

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

static void __cdecl my_WrappedPrint(void *Canvas, void *a1, void *a2, void *a3,
                                    void *a4, void *a5, void *Str)
{
    uint32_t n = ++g_call_count;
    if (n == 1)
        log_line("[D1] first WrappedPrint call reached detour (calls=%lu)\n",
                 (unsigned long)n);
    else if ((n & 0xFFFFFu) == 0)
        log_line("[D1] WrappedPrint calls=%lu\n", (unsigned long)n);

    (void)Canvas; (void)a1; (void)a2; (void)a3; (void)a4; (void)a5; (void)Str;
    orig_WrappedPrint(Canvas, a1, a2, a3, a4, a5, Str);
}

/* ====================== Language 强制中文（2026-11-03 新增） ======================
 *
 * 需求：把 <exe>\System.ini 的 `[Engine.Engine] Language=int` 改写为 `chs`，
 *       使中文本地化（*.chs）在启动时被真正加载，而不是默认英文（int）。
 * 时机：DllMain PROCESS_ATTACH 内立刻执行 —— 此后引擎才读配置。
 *       在 DllMain 里只做纯文件 I/O（不 LoadLibrary），无 loader-lock 风险。
 * 实现：lang_force.h（与 ASI 共用同一份，host 侧只做路径拼装 + 日志）。 */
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

    /* ★ RenewalSettings.ini `SmallFont` -> CJKSmall（2026-11-03）：
       日志标题走 F_Normal=SmallFont；重装/重置后回退成 Comic.Comic10 则中文标题全消失。 */
    wsprintfA(path, "%s\\RenewalSettings.ini", exe);
    int s = lang_force_rewrite_smallfont(path);
    if (s < 0)
        log_line("[LANG] RenewalSettings SmallFont rewrite FAIL err=%lu (%s)\n",
                 (unsigned long)GetLastError(), path);
    else if (s > 0)
        log_line("[LANG] RenewalSettings SmallFont -> AeonsFonts.CJKSmall (%s)\n", path);
    else
        log_line("[LANG] RenewalSettings SmallFont already CJKSmall (%s)\n", path);

    /* JournalFont 兜底（正文用）：同为 CHS 必需位，只动值。 */
    int j = lang_force_rewrite_journalfont(path);
    if (j < 0)
        log_line("[LANG] RenewalSettings JournalFont rewrite FAIL err=%lu (%s)\n",
                 (unsigned long)GetLastError(), path);
    else if (j > 0)
        log_line("[LANG] RenewalSettings JournalFont -> Dauphin16_Skinny (%s)\n", path);
}


/*
 * 解析真实 winmm 导出到 pfn_* 槽。
 * 必须在 DLL attach 完成后进行（不在 DllMain 内）：在 DllMain 里嵌套 LoadLibrary
 * 真实 winmm 会在 loader-lock 上死锁（smoke 实测 timeGetTime 卡死）。
 * 静态导入只需跳转桩存在；指针在音频初始化前（数秒后）填好即可。
 */
static void resolve_real_winmm(void)
{
    /* 必须按绝对路径装载真实 winmm：
     * LoadLibraryEx("winmm.dll", ...) 会命中已加载的同名代理自身（loader 先查已装载表）→
     * pfn 填成代理自己的 thunk → jmp 桩 → pfn → jmp 桩 … 无限递归挂死（smoke 实测）。
     * 绝对路径绕过名字查找；32 位进程访问 System32\winmm.dll 经 WOW64 重定向到 SysWOW64（真实 32 位 DLL）。
     */
    char realpath[MAX_PATH];
    UINT n = GetSystemDirectoryA(realpath, sizeof(realpath));
    if (n == 0 || n + 12 >= sizeof(realpath)) {
        log_line("[D1] GetSystemDirectoryA failed (n=%u) err=%lu\n", n, (unsigned long)GetLastError());
        return;
    }
    wsprintfA(realpath + n, "\\winmm.dll");
    log_line("[D1] loading real winmm from %s\n", realpath);

    HMODULE real = LoadLibraryExA(realpath, NULL, 0);
    log_line("[D1] LoadLibraryEx(real winmm) = %p\n", (void *)real);
    if (!real) {
        log_line("[D1] real winmm load failed err=%lu; trying literal SysWOW64\n",
                 (unsigned long)GetLastError());
        real = LoadLibraryExA("C:\\Windows\\SysWOW64\\winmm.dll", NULL, 0);
        log_line("[D1] LoadLibraryEx(SysWOW64 literal) = %p\n", (void *)real);
        if (!real) return;
    }

    unsigned i, ok = 0;
    for (i = 0; i < WMM_ENTRIES; i++) {
        void *p = (void *)GetProcAddress(real, wmm_entries[i].name);
        if (p) { *wmm_entries[i].pfn = p; ok++; }
        else   { *wmm_entries[i].pfn = NULL;
                 log_line("[D1] MISS winmm export %s\n", wmm_entries[i].name); }
    }
    log_line("[D1] resolved %u/%u winmm exports\n", ok, (unsigned)WMM_ENTRIES);
    /* 关键诊断：timeGetTime/waveOutGetNumDevs 的实际解析地址（与直接加载对比 RVA） */
    void *tg = (void *)GetProcAddress(real, "timeGetTime");
    void *wg = (void *)GetProcAddress(real, "waveOutGetNumDevs");
    log_line("[D1] real=%p timeGetTime=%p(rva=%08X) numdevs=%p(rva=%08X)\n",
             (void *)real, tg,
             tg ? (unsigned)((char *)tg - (char *)real) : 0u,
             wg,
             wg ? (unsigned)((char *)wg - (char *)real) : 0u);
}

/* 供冒烟测试同步触发（等价于后台线程的解析步骤） */
void __declspec(dllexport) wmm_resolve_now(void)
{
    resolve_real_winmm();
}

/* ================= AOB 特征定位（学 SR_GAME_CHINESE 的做法）=================
 *
 * 目的：抗社区补丁版本漂移。硬编码 RVA 一旦偏移变化就 SKIP（补丁失效），
 *       而 AOB 特征扫描能在指令序列不变的前提下自动重新定位。
 *
 * 安全纪律（照抄参考项目的取向）：
 *   · 命中数必须**恰好 1**；0 个或 2 个以上都放弃该 hook —— 绝不盲猜。
 *   · 命中后还要用 expect 字节做二次确认（memcmp），防止特征碰巧撞上别处。
 *   · 定位失败只影响该 hook，不阻止其它 hook 安装，更不阻止游戏运行。
 */
typedef struct {
    const char *name;
    const uint8_t *pat;      /* L1：精确字节（= 补丁窗口原文） */
    const uint8_t *msk;      /* L1 掩码（本项目全 1） */
    size_t len;
    uint32_t known_rva;      /* VA 表：已知 RVA，最先尝试（最快且未改动时必然正确） */
    /* ---- 以下为分层放宽，可为 NULL ----
     * L2 放宽特征：把「编译期漂移字段」（rel32/disp32）通配。
     *   ⚠ 通配区间必须由反汇编推导，不能拍脑袋圈范围 ——
     *     参考项目就因为「按帧大小猜区间」导致 L1 落空后 L2 以同样理由再次落空。
     * L3 换代构建的精确特征：同源重编译后的新字节序列。
     */
    const uint8_t *pat2;
    const uint8_t *msk2;
    size_t len2;
    const uint8_t *pat3;
    const uint8_t *msk3;
    size_t len3;
    /* 1 = 命中的位移可按 delta 平移续点（Renewal：续点是数据槽）
     * 0 = 不允许位移（Engine：续点是 helper 内的立即数，无法运行时修正） */
    int delta_ok;
} aob_sig;

/* 定位结果：tier 说明命中的是哪一层，delta 是相对 known_rva 的位移 */
typedef struct {
    uint32_t rva;
    int      tier;    /* 0=VA 表 1=L1 2=L2 3=L3 */
    int32_t  delta;
} site_loc;

/* 在模块的可执行段内扫描一个 (pat,msk) 模式，返回文件 RVA；命中数写入 *hits。
 * 最多数到 2 个就停（只关心是否唯一）。
 * 注意：这里一律按「段内可见字节」比较，不做重定位修正 —— 特征必须是位置无关的
 * 指令字节序列。 */
static uint32_t aob_scan_ex(HMODULE mod, const uint8_t *pat, const uint8_t *msk,
                            size_t len, int *hits)
{
    uint8_t *base = (uint8_t *)mod;
    PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)base;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) { *hits = -1; return 0; }
    PIMAGE_NT_HEADERS nt = (PIMAGE_NT_HEADERS)(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) { *hits = -1; return 0; }

    PIMAGE_SECTION_HEADER sec = IMAGE_FIRST_SECTION(nt);
    int found = 0;
    uint32_t first_rva = 0;

    for (WORD i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (!(sec[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        if (!sec[i].SizeOfRawData) continue;

        uint8_t *b = base + sec[i].VirtualAddress;
        uint8_t *e = b + sec[i].SizeOfRawData;
        for (uint8_t *p = b; p + len <= e; p++) {
            size_t k;
            for (k = 0; k < len; k++)
                if (msk[k] && p[k] != pat[k]) break;
            if (k != len) continue;

            if (!found) first_rva = (uint32_t)(p - base);
            if (++found >= 2) { *hits = 2; return first_rva; }
        }
    }
    *hits = found;
    return first_rva;
}

/* ================= 定位失败时的取证：可执行段落盘 =================
 *
 * 学 SR_GAME_CHINESE 的 text_dump=auto：诊断能力常驻，但只在失败路径上落盘。
 * 平时零开销；某个站点三层都定位失败时，把该模块的可执行段原样写出来，
 * 事后可以在任何机器上离线反汇编、重新推导特征，不需要用户装调试器。
 *
 * 模式（ini: System\CBU_Hide0n0cean_CHS.ini 的 text_dump）
 *   0    = 关
 *   1    = 总是落盘（开发者主动采集）
 *   auto = 仅定位失败时落（默认）
 */
#define TXTDUMP_OFF  0
#define TXTDUMP_ON   1
#define TXTDUMP_AUTO 2

static int g_text_dump_mode = TXTDUMP_AUTO;
static int g_dumped_this_run = 0;

static void load_dump_mode(void)
{
    char exe[MAX_PATH], ini[MAX_PATH], buf[16];
    char *slash;
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    slash = strrchr(exe, '\\');
    if (slash) *slash = 0;
    wsprintfA(ini, "%s\\CBU_Hide0n0cean_CHS.ini", exe);
    if (GetPrivateProfileStringA("CBU", "text_dump", "auto",
                                 buf, sizeof(buf), ini) > 0) {
        if (buf[0] == '0') g_text_dump_mode = TXTDUMP_OFF;
        else if (buf[0] == '1') g_text_dump_mode = TXTDUMP_ON;
        else g_text_dump_mode = TXTDUMP_AUTO;
    }
    log_line("[DUMP] text_dump=%s (ini=%s)\n",
             g_text_dump_mode == TXTDUMP_OFF ? "0" :
             g_text_dump_mode == TXTDUMP_ON ? "1" : "auto", ini);
}

/* 把模块的可执行段写成 <System>\dumps\exec_<基址>_<tick>.bin */
static void dump_exec_sections(HMODULE mod, const char *why)
{
    uint8_t *base = (uint8_t *)mod;
    PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)base;
    PIMAGE_NT_HEADERS nt;
    PIMAGE_SECTION_HEADER sec;
    char exe[MAX_PATH], dir[MAX_PATH], path[MAX_PATH], hdr[512];
    char *slash;
    FILE *f;
    int i, wrote = 0;
    DWORD n;

    if (g_text_dump_mode == TXTDUMP_OFF) return;
    if (g_text_dump_mode == TXTDUMP_AUTO && g_dumped_this_run) return;
    g_dumped_this_run = 1;

    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return;
    nt = (PIMAGE_NT_HEADERS)(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return;

    GetModuleFileNameA(NULL, exe, sizeof(exe));
    slash = strrchr(exe, '\\');
    if (slash) *slash = 0;
    wsprintfA(dir, "%s\\dumps", exe);
    CreateDirectoryA(dir, NULL);              /* 已存在时失败无害 */
    wsprintfA(path, "%s\\exec_%08lX_%08lX.bin", dir,
              (unsigned long)(uintptr_t)mod,
              (unsigned long)GetTickCount());
    f = fopen(path, "wb");
    if (!f) {
        log_line("[DUMP] cannot open %s err=%lu\n",
                 path, (unsigned long)GetLastError());
        return;
    }

    n = (DWORD)wsprintfA(hdr,
        "CBU exec dump\r\nwhy=%s\r\nbase=%p\r\nsize_of_image=0x%lX\r\n"
        "timestamp=0x%08lX\r\nsections:\r\n",
        why, (void *)mod,
        (unsigned long)nt->OptionalHeader.SizeOfImage,
        (unsigned long)nt->FileHeader.TimeDateStamp);
    fwrite(hdr, 1, n, f);

    sec = IMAGE_FIRST_SECTION(nt);
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        n = (DWORD)wsprintfA(hdr,
            "  %-8.8s va=0x%08lX vsize=0x%08lX raw=0x%08lX flags=0x%08lX\r\n",
            sec[i].Name,
            (unsigned long)sec[i].VirtualAddress,
            (unsigned long)sec[i].Misc.VirtualSize,
            (unsigned long)sec[i].SizeOfRawData,
            (unsigned long)sec[i].Characteristics);
        fwrite(hdr, 1, n, f);
    }
    fwrite("\r\n", 1, 2, f);

    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (!(sec[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        if (!sec[i].SizeOfRawData) continue;
        n = (DWORD)wsprintfA(hdr, "== %-8.8s @RVA 0x%08lX (%lu bytes) ==\r\n",
            sec[i].Name, (unsigned long)sec[i].VirtualAddress,
            (unsigned long)sec[i].SizeOfRawData);
        fwrite(hdr, 1, n, f);
        fwrite(base + sec[i].VirtualAddress, 1, sec[i].SizeOfRawData, f);
        fwrite("\r\n", 1, 2, f);
        wrote++;
    }
    fclose(f);
    log_line("[DUMP] %d exec section(s) of %p -> %s (why=%s)\n",
             wrote, (void *)mod, path, why);
}

/* 解析一个补丁点（分层）：
 *   ① VA 表：已知 RVA 处字节匹配即用（最快，未改动时必然正确）
 *   ② L1 精确特征：恰好 1 命中
 *   ③ L2 放宽特征：通配编译期漂移字段，仍须唯一
 *   ④ L3 换代精确特征：仍须唯一
 * 任何一层命中后都用该层掩码再自校验一次，防止特征碰巧撞上别处。
 *
 * 位移纪律：
 *   delta != 0（窗口整体移位）时，若续点是 helper 内的立即数（Engine.dll），
 *   拒绝打补丁并落盘 —— 硬打必然跳到错误地址。
 *   Renewal 的续点是数据槽，可按 delta 平移，允许通过。
 *
 * 返回 0 = 全部失败，非 0 = 命中 RVA。 */
static uint32_t resolve_site_ex(HMODULE mod, const aob_sig *sig,
                                const uint8_t *expect, size_t expect_n,
                                site_loc *loc)
{
    uint8_t *base = (uint8_t *)mod;
    int tier;
    const uint8_t *pats[4];
    const uint8_t *msks[4];
    size_t lens[4];
    const char *tier_name[4] = { "VA", "L1", "L2", "L3" };

    memset(loc, 0, sizeof(*loc));

    /* ① VA 表 */
    if (sig->known_rva && sig->len == expect_n &&
        memcmp(base + sig->known_rva, expect, expect_n) == 0) {
        loc->rva = sig->known_rva;
        loc->tier = 0;
        loc->delta = 0;
        log_line("[AOB] %s: VA hit @0x%X\n", sig->name, sig->known_rva);
        return loc->rva;
    }
    if (sig->known_rva) {
        log_line("[AOB] %s: VA 0x%X bytes differ -> trying patterns\n",
                 sig->name, sig->known_rva);
    }

    pats[1] = sig->pat;   msks[1] = sig->msk;   lens[1] = sig->len;
    pats[2] = sig->pat2;  msks[2] = sig->msk2;  lens[2] = sig->len2;
    pats[3] = sig->pat3;  msks[3] = sig->msk3;  lens[3] = sig->len3;

    for (tier = 1; tier <= 3; tier++) {
        int hits = 0;
        uint32_t rva;
        size_t k;

        if (!pats[tier] || !msks[tier] || !lens[tier]) continue;
        if (lens[tier] < expect_n) {
            log_line("[AOB] %s: %s len %u < window %u, tier ignored\n",
                     sig->name, tier_name[tier], (unsigned)lens[tier],
                     (unsigned)expect_n);
            continue;
        }

        rva = aob_scan_ex(mod, pats[tier], msks[tier], lens[tier], &hits);
        if (hits == 0) {
            log_line("[AOB] %s: %s no match (%u B)\n",
                     sig->name, tier_name[tier], (unsigned)lens[tier]);
            continue;
        }
        if (hits != 1) {
            log_line("[AOB] %s: %s %d+ matches, AMBIGUOUS -> rejected\n",
                     sig->name, tier_name[tier], hits);
            continue;
        }
        for (k = 0; k < lens[tier]; k++) {
            if (msks[tier][k] && base[rva + k] != pats[tier][k]) break;
        }
        if (k != lens[tier]) {
            log_line("[AOB] %s: %s @0x%X self-check failed\n",
                     sig->name, tier_name[tier], rva);
            continue;
        }

        loc->rva = rva;
        loc->tier = tier;
        loc->delta = sig->known_rva ? (int32_t)(rva - sig->known_rva) : 0;

        if (loc->delta != 0 && !sig->delta_ok) {
            log_line("[AOB] %s: %s hit @0x%X but shifted %+ld bytes; "
                     "continuations are helper immediates and cannot follow "
                     "-> REFUSED (dump written)\n",
                     sig->name, tier_name[tier], rva, (long)loc->delta);
            dump_exec_sections(mod, sig->name);
            memset(loc, 0, sizeof(*loc));
            return 0;
        }
        log_line("[AOB] %s: %s hit @0x%X (delta %+ld)%s\n",
                 sig->name, tier_name[tier], rva, (long)loc->delta,
                 loc->delta ? ", continuations relocated" : "");
        return rva;
    }

    log_line("[AOB] %s: all tiers failed -> hook skipped (dump written)\n",
             sig->name);
    dump_exec_sections(mod, sig->name);
    return 0;
}

/* 兼容包装：只关心 RVA 的调用方 */
static uint32_t resolve_site(HMODULE mod, const aob_sig *sig,
                             const uint8_t *expect, size_t expect_n)
{
    site_loc loc;
    return resolve_site_ex(mod, sig, expect, expect_n, &loc);
}

/* ================= D2: GBK 双字节解码就地补丁 ================= */

/*
 * 把解码块 [rva, rva+n) 替换为 `E9 rel32`（跳 helper）+ NOP 填充。
 * 覆盖前的字节必须与 expect 完全一致（防御性校验，防止版本漂移）。
 * 返回 0 成功；<0 出错（原样跳过，不破坏游戏）。
 */
static int apply_gbk_patch_ex(HMODULE engine, uint32_t rva,
                              const uint8_t *expect, size_t expect_n,
                              const uint8_t *msk,
                              const void *helper, const char *name)
{
    uint8_t *dst;
    size_t i;
    if (!rva) {
        log_line("[D2] %s: no site resolved, SKIP\n", name);
        return -1;
    }
    dst = (uint8_t *)engine + rva;
    /* 掩码校验：msk==NULL 时等价于逐字节 memcmp（L1/VA 命中）；
       走 L2 时只校验非通配字节，因为漂移字段本来就允许不同。 */
    for (i = 0; i < expect_n; i++) {
        if (msk && !msk[i]) continue;
        if (dst[i] != expect[i]) {
            log_line("[D2] %s: original bytes MISMATCH at +%u (expect %02X, got %02X), SKIP\n",
                     name, (unsigned)i, expect[i], dst[i]);
            return -1;
        }
    }
    DWORD old;
    if (!VirtualProtect(dst, expect_n, PAGE_EXECUTE_READWRITE, &old)) {
        log_line("[D2] %s: VirtualProtect failed err=%lu\n",
                 name, (unsigned long)GetLastError());
        return -2;
    }
    uint32_t rel = (uint32_t)((uint8_t *)helper - (dst + 5));
    uint8_t *p = dst;
    *p++ = 0xE9;
    memcpy(p, &rel, 4);
    p += 4;
    memset(p, 0x90, expect_n - 5);
    VirtualProtect(dst, expect_n, old, &old);

    /* 回读校验 */
    if (dst[0] != 0xE9 || *(int32_t *)(dst + 1) != (int32_t)rel) {
        log_line("[D2] %s: read-back FAILED\n", name);
        return -3;
    }
    log_line("[D2] %s patched: %u bytes -> E9 rel=%+d (helper=%p)\n",
             name, (unsigned)expect_n, (int32_t)rel, helper);
    return 0;
}

static int apply_gbk_patch(HMODULE engine, uint32_t rva,
                           const uint8_t *expect, size_t expect_n,
                           const void *helper, const char *name)
{
    return apply_gbk_patch_ex(engine, rva, expect, expect_n, NULL, helper, name);
}

/* 原解码块字节（重装版 Engine.dll 原文，2026-10-20 逐字节 dump 核对）
 * 注意: rel32 是内容无关但必须逐字节一致 —— 前版填 00/39 导致 memcmp 全 SKIP。
 * DRAW: 0F84 rel32=0x182 -> 0x103DA05F(终止); E8 rel32=0xFFF8CE38 -> FUN_10366d30; 3B CB=CMP ECX,EBX
 * SIZE: E8 rel32=0xFFF8BFEA -> FUN_10366d30 */
static const uint8_t EXP_EXECDRAWTEXT[65] = {
    0x8A,0x04,0x02, 0x84,0xC0, 0x0F,0x84,0x82,0x01,0x00,0x00,  /* mov al,[edx+eax]; test; jz +0x182 */
    0x8B,0x4F,0x4C, 0x88,0x45,0xE3, 0x3B,0xCB, 0x75,0x05,     /* hasMap 分支 */
    0x88,0x45,0xC8, 0xEB,0x1B,
    0x8D,0x4D,0xE3, 0x51, 0x8D,0x4F,0x38,
    0xE8,0x38,0xCE,0xF8,0xFF, 0x3B,0xC3, 0x74,0x07,            /* call FUN_10366d30 */
    0x8A,0x10, 0x88,0x55,0xC8, 0xEB,0x04,
    0xC6,0x45,0xC8,0x20,
    0x8B,0x4D,0xC8, 0x8B,0x5F,0x28, 0x81,0xE1,0xFF,0x00,0x00,0x00
};
/* D3 原字节（由 Ghidra 反汇编逐条编码推导；apply_gbk_patch 的 memcmp 会先验，
   不一致就 SKIP，不会破坏游戏）。三段都是无 rel32 的定长指令序列。 */
static const uint8_t EXP_WP_MEASURE[20] = {   /* 0x10364464 */
    0x8B,0x4D,0x84, 0x8B,0x55,0x18, 0x81,0xE1,0xFF,0x00,0x00,0x00,
    0x8B,0x72,0x28, 0x8B,0xC1, 0x99, 0xF7,0xFE
};
static const uint8_t EXP_WP_DRAW[20] = {      /* 0x10364720 */
    0x8B,0x4D,0x8C, 0x8B,0x7D,0x18, 0x81,0xE1,0xFF,0x00,0x00,0x00,
    0x8B,0x77,0x28, 0x8B,0xC1, 0x99, 0xF7,0xFE
};
static const uint8_t EXP_CANVAS_TEXTSIZE[17] = {  /* 0x103666A0 */
    0x8B,0x4D,0xE8, 0x8B,0x77,0x28, 0x81,0xE1,0xFF,0x00,0x00,0x00,
    0x8B,0xC1, 0x99, 0xF7,0xFE
};

/* D3b: EngineRenewal.dll UCanvasNew::WrappedPrintNew 的取字/映射节点（实机 dump）
 *
 * 落点 = RVA 0x1FF41，6 字节：FF B5 3C FD FF FF = push -0x2c4(%ebp)
 *   （不是 0x1FF0B —— 那句 mov (%edi),%al 只在整串第一个字走一次；循环回边在
 *     0x20441 `jne 0x1001FF41`，后续每个字都从 0x1FF41 起。0x1FF41 又正好在
 *     4 个 RemapChar 分支之前，一处拦截全覆盖。）
 * 入口：AL=b1、EDI=&str[i]、ESI=font（+EBX=栈帧基址）
 * 出口：见 gbk_patch.S 的 _gbk_helper_wrpnew 注释头。
 *
 * ★ 续点跳转不能用 VA 常量：EngineRenewal.dll 带 DYNAMIC_BASE，会被重定位。
 *   运行时把 base+0x1FFB5 / base+0x1FF47 写进 asm 的两个跳板槽。 */
static const uint8_t EXP_WRPNEW_TAKECHAR[6] = {
    0xFF,0xB5, 0x3C,0xFD,0xFF,0xFF
};
#define REN_RVA_TAKECHAR_LO 0x1FF41u
#define REN_RVA_JUMP_GBK    0x1FFB5u   /* mov 0x28(%esi),%edi; cltd; idiv %edi */
#define REN_RVA_JUMP_1B     0x1FF47u   /* mov %esi,%ecx; ...; call RemapChar */

/* D3c: UCanvasNew::execTextSize 的逐字测长循环取字节点（测长面）
 * 原始 11 字节（RVA 0x20C80 起）：
 *   8A 14 37              mov  (%edi,%esi,1),%dl    ; DL = str[i]
 *   84 D2                 test %dl,%dl
 *   0F 84 FA 00 00 00     je   0x10020D85           ; '\0' -> 串尾
 * 紧接的 0x20C8B `cmp $0xa,%dl` 是换行判断，不在窗口内。
 * 入口 ESI=strdata、EDI=i、EBX=帧基址、[EBX+0x18]=font。 */
static const uint8_t EXP_TEXTSIZE_CHR[11] = {
    0x8A,0x14,0x37, 0x84,0xD2, 0x0F,0x84,0xFA,0x00,0x00,0x00
};
#define REN_RVA_TS_LO    0x20C80u
#define REN_RVA_TS_1B    0x20C8Bu   /* 单字节原路（cmp $0xa） */
#define REN_RVA_TS_CALL  0x20CA7u   /* call 之后 */
#define REN_RVA_TS_CJK   0x20CD1u   /* CJK 直落点（ECX=宽度） */
#define REN_RVA_TS_END   0x20D85u   /* 串尾出口 */

static const uint8_t EXP_EXECTEXTSIZE[60] = {
    0x8A,0x04,0x08, 0x8B,0x4F,0x4C, 0x85,0xC9,
    0x89,0x5D,0xC4, 0x88,0x45,0xEF, 0x75,0x05,                 /* hasMap 分支 */
    0x88,0x45,0xE8, 0xEB,0x1B,
    0x8D,0x45,0xEF, 0x8D,0x4F,0x38, 0x50,
    0xE8,0xEA,0xBF,0xF8,0xFF, 0x85,0xC0, 0x74,0x07,            /* call FUN_10366d30 */
    0x8A,0x08, 0x88,0x4D,0xE8, 0xEB,0x04,
    0xC6,0x45,0xE8,0x20,
    0x8B,0x4D,0xE8, 0x8B,0x77,0x28, 0x81,0xE1,0xFF,0x00,0x00,0x00
};

/* 全 1 掩码：AOB 特征就是 expect 字节本身（无通配）。
 * 这比手写特征更严格 —— 补丁窗口的字节必须一字不差，误命中概率极低。 */
static const uint8_t MSK_ALL_65[65] = {
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1
};
static const uint8_t MSK_ALL_60[60] = {
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1
};
static const uint8_t MSK_ALL_20[20] = {
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1
};
static const uint8_t MSK_ALL_17[17] = {
    1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1
};
static const uint8_t MSK_ALL_11[11] = {
    1,1,1,1,1,1,1,1,1,1,1
};
static const uint8_t MSK_ALL_6[6] = { 1,1,1,1,1,1 };

/* ================= L2 放宽掩码（只通配"可推导"的漂移字段）=================
 *
 * 纪律：通配位置必须来自反汇编，不能按"帧大小"之类的猜测圈范围。
 * 本项目的两个 Engine 窗口里，真正会漂移的只有 rel32 操作数：
 *   execDrawText  : [7..10]  = jz  +0x182 的目标偏移
 *                   [34..37] = call FUN_10366d30 的目标偏移
 *   execTextSize  : [29..32] = call FUN_10366d30 的目标偏移
 * 短跳（75 05 / 74 07 / EB 1B）是函数内局部偏移，不漂移，保持必须匹配；
 * 其余字节是指令骨架，也必须匹配。
 *
 * 注意：通配后窗口内容可能与 expect 不同，apply_gbk_patch 必须按同一掩码校验，
 * 否则会被 memcmp 直接拒绝 —— 这是本项目最容易踩的坑。
 */
static uint8_t MSK_L2_65[65];
static uint8_t MSK_L2_60[60];

static void build_l2_masks(void)
{
    size_t i;
    for (i = 0; i < 65; i++) MSK_L2_65[i] = 1;
    MSK_L2_65[7] = MSK_L2_65[8] = MSK_L2_65[9] = MSK_L2_65[10] = 0;
    MSK_L2_65[34] = MSK_L2_65[35] = MSK_L2_65[36] = MSK_L2_65[37] = 0;

    for (i = 0; i < 60; i++) MSK_L2_60[i] = 1;
    MSK_L2_60[29] = MSK_L2_60[30] = MSK_L2_60[31] = MSK_L2_60[32] = 0;
}

static void apply_gbk_patches(HMODULE engine)
{
    uint32_t r;

    log_line("[D2] applying GBK decode patches (base=%p)\n", (void *)engine);

    build_l2_masks();   /* L2 掩码只在运行时生成一次，避免手写 65/60 个 0/1 出错 */

    {
        aob_sig s;
        site_loc loc;
        const uint8_t *vm;
        memset(&s, 0, sizeof(s));
        s.name = "execDrawText";
        s.pat = EXP_EXECDRAWTEXT; s.msk = MSK_ALL_65; s.len = 65;
        s.known_rva = 0x0D9ED2u;
        s.pat2 = EXP_EXECDRAWTEXT; s.msk2 = MSK_L2_65; s.len2 = 65;
        s.delta_ok = 0;                     /* 续点是 helper 内立即数，不可平移 */
        r = resolve_site_ex(engine, &s, EXP_EXECDRAWTEXT, 65, &loc);
        vm = (loc.tier >= 2) ? MSK_L2_65 : NULL;
        apply_gbk_patch_ex(engine, r, EXP_EXECDRAWTEXT, 65, vm,
                           (const void *)&gbk_helper_draw, "execDrawText");
    }
    {
        aob_sig s;
        site_loc loc;
        const uint8_t *vm;
        memset(&s, 0, sizeof(s));
        s.name = "execTextSize";
        s.pat = EXP_EXECTEXTSIZE; s.msk = MSK_ALL_60; s.len = 60;
        s.known_rva = 0x0DAD25u;
        s.pat2 = EXP_EXECTEXTSIZE; s.msk2 = MSK_L2_60; s.len2 = 60;
        s.delta_ok = 0;
        r = resolve_site_ex(engine, &s, EXP_EXECTEXTSIZE, 60, &loc);
        vm = (loc.tier >= 2) ? MSK_L2_60 : NULL;
        apply_gbk_patch_ex(engine, r, EXP_EXECTEXTSIZE, 60, vm,
                           (const void *)&gbk_helper_size, "execTextSize");
    }

    /* D3: Canvas 路径。窗口都是 "MOV ECX,[EBP-x]; [MOV EDX/EDI,[EBP+0x18]];
       AND ECX,0xFF; MOV ESI,[reg+0x28]; MOV EAX,ECX; CDQ; IDIV ESI"，
       紧跟在 charmap 分支之后，因此单字节字符的映射值仍由原逻辑算好。 */
    {
        aob_sig s = { "WrappedPrint/measure", EXP_WP_MEASURE, MSK_ALL_20, 20, 0x064464u };
        r = resolve_site(engine, &s, EXP_WP_MEASURE, 20);
        apply_gbk_patch(engine, r, EXP_WP_MEASURE, 20,
                        (const void *)&gbk_helper_measure, "WrappedPrint/measure");
    }
    {
        aob_sig s = { "WrappedPrint/draw", EXP_WP_DRAW, MSK_ALL_20, 20, 0x064720u };
        r = resolve_site(engine, &s, EXP_WP_DRAW, 20);
        apply_gbk_patch(engine, r, EXP_WP_DRAW, 20,
                        (const void *)&gbk_helper_cdraw, "WrappedPrint/draw");
    }
    {
        aob_sig s = { "Canvas::execTextSize", EXP_CANVAS_TEXTSIZE, MSK_ALL_17, 17, 0x0666A0u };
        r = resolve_site(engine, &s, EXP_CANVAS_TEXTSIZE, 17);
        apply_gbk_patch(engine, r, EXP_CANVAS_TEXTSIZE, 17,
                        (const void *)&gbk_helper_ctsize, "Canvas::execTextSize");
    }
}

/* D3b: UCanvasNew 路径（EngineRenewal.dll）。字幕实际走这里，不是 Engine.dll 的
   UCanvas。EngineRenewal 可能比 Engine.dll 晚装载，单独等它；装载后按实际基址
   填好 no-ASLR 跳板再打补丁。 */
static void apply_renewal_patches(HMODULE ren)
{
    if (!ren) return;
    /* 续点跳板必须先写好，否则 helper 一被跳到就会 jump *0 —— 但 patch 写入后
       任何线程都可能立刻执行，所以顺序是：先填槽，再改代码。 */
    *(volatile unsigned long *)&g_gbk_ren_j_1ffb5 = (unsigned long)((char *)ren + REN_RVA_JUMP_GBK);
    *(volatile unsigned long *)&g_gbk_ren_j_1ff47 = (unsigned long)((char *)ren + REN_RVA_JUMP_1B);
    *(volatile unsigned long *)&g_gbk_ts_j_20c8b = (unsigned long)((char *)ren + REN_RVA_TS_1B);
    *(volatile unsigned long *)&g_gbk_ts_j_20ca7 = (unsigned long)((char *)ren + REN_RVA_TS_CALL);
    *(volatile unsigned long *)&g_gbk_ts_j_20cd1 = (unsigned long)((char *)ren + REN_RVA_TS_CJK);
    *(volatile unsigned long *)&g_gbk_ts_j_20d85 = (unsigned long)((char *)ren + REN_RVA_TS_END);
    log_line("[D3b] EngineRenewal.dll base=%p jump slots: gbk=%p onebyte=%p\n",
             (void *)ren, (void *)((char *)ren + REN_RVA_JUMP_GBK),
             (void *)((char *)ren + REN_RVA_JUMP_1B));
    log_line("[D3c] execTextSize slots: 1b=%p call=%p cjk=%p end=%p\n",
             (void *)((char *)ren + REN_RVA_TS_1B), (void *)((char *)ren + REN_RVA_TS_CALL),
             (void *)((char *)ren + REN_RVA_TS_CJK), (void *)((char *)ren + REN_RVA_TS_END));
    {
        aob_sig s;
        site_loc loc;
        uint32_t r;
        memset(&s, 0, sizeof(s));
        s.name = "UCanvasNew/takechar";
        s.pat = EXP_WRPNEW_TAKECHAR; s.msk = MSK_ALL_6;
        s.len = sizeof(EXP_WRPNEW_TAKECHAR);
        s.known_rva = REN_RVA_TAKECHAR_LO;
        s.delta_ok = 1;     /* 续点是数据槽，可按 delta 平移（见下方 amp 调整） */
        r = resolve_site_ex(ren, &s, EXP_WRPNEW_TAKECHAR,
                            sizeof(EXP_WRPNEW_TAKECHAR), &loc);
        apply_gbk_patch(ren, r, EXP_WRPNEW_TAKECHAR, sizeof(EXP_WRPNEW_TAKECHAR),
                        (const void *)&gbk_helper_wrpnew, "UCanvasNew/takechar");
        /* 续点跳板也按重定位后的实际位置调整：所有续点相对补丁点的偏移是固定的，
           所以 rel = 解析出的 rva - 原 rva，累加到各续点上。 */
        if (r && r != REN_RVA_TAKECHAR_LO) {
            int32_t delta = (int32_t)r - (int32_t)REN_RVA_TAKECHAR_LO;
            *(volatile unsigned long *)&g_gbk_ren_j_1ffb5 += delta;
            *(volatile unsigned long *)&g_gbk_ren_j_1ff47 += delta;
            log_line("[AOB] takechar relocated by %+d -> jump slots adjusted\n", delta);
        }
    }
    /* D3c 隔离实验：g_d3c_on == 0 时不打测长补丁（验证英文回归是否由它引起）。 */
    if (g_d3c_on) {
        aob_sig s;
        site_loc loc;
        uint32_t r;
        memset(&s, 0, sizeof(s));
        s.name = "UCanvasNew/textsize";
        s.pat = EXP_TEXTSIZE_CHR; s.msk = MSK_ALL_11;
        s.len = sizeof(EXP_TEXTSIZE_CHR);
        s.known_rva = REN_RVA_TS_LO;
        s.delta_ok = 1;
        r = resolve_site_ex(ren, &s, EXP_TEXTSIZE_CHR,
                            sizeof(EXP_TEXTSIZE_CHR), &loc);
        apply_gbk_patch(ren, r, EXP_TEXTSIZE_CHR, sizeof(EXP_TEXTSIZE_CHR),
                        (const void *)&gbk_helper_tsize, "UCanvasNew/textsize");
        if (r && r != REN_RVA_TS_LO) {
            int32_t delta = (int32_t)r - (int32_t)REN_RVA_TS_LO;
            *(volatile unsigned long *)&g_gbk_ts_j_20c8b += delta;
            *(volatile unsigned long *)&g_gbk_ts_j_20ca7 += delta;
            *(volatile unsigned long *)&g_gbk_ts_j_20cd1 += delta;
            *(volatile unsigned long *)&g_gbk_ts_j_20d85 += delta;
            log_line("[AOB] textsize relocated by %+d -> jump slots adjusted\n", delta);
        }
    } else {
        log_line("[D3c] DISABLED by g_d3c_on=0 (isolation build)\n");
    }
}

/* 观测桩安装：入口 MinHook -> 裸 thunk（inc 计数 + jmp trampoline） */
static void install_count_hook(HMODULE engine, uint32_t rva, void (*thunk)(void),
                               void **orig_slot, const char *name)
{
    void *target = (char *)engine + rva;
    MH_STATUS s = MH_CreateHook(target, (LPVOID)thunk, (LPVOID *)orig_slot);
    if (s != MH_OK) {
        log_line("[D2] count-hook %s @%p: CreateHook -> %d (skip)\n", name, target, s);
        return;
    }
    s = MH_EnableHook(target);
    log_line("[D2] count-hook %s @%p: %s (orig=%p)\n", name, target,
             s == MH_OK ? "ON" : "EnableHook FAILED", *orig_slot);
}

/* === 图集定位：按“实心块”指纹在进程内存里搜真正的像素基址 ===
 * 依据：屏幕上的 'B' 是实心块，而 B 记录为 (SU=33,SV=24,W=8,H=22)。
 * 于是真正的图集里必有一段 8 宽 × 22 行（行距 = 纹理宽）的同值非零像素。
 * 对每个候选块反推基址 base = hit - (SV*stride + SU)，再读出 A 单元与 CJK
 * 单元的实际字节 —— 一次运行即可判定图集在哪、A 是否正常、CJK 是否空白。 */
/* 在候选包文件里按 40 字节指纹找图集：命中即得到“内存块地址 -> 文件偏移”
 * 的对应关系，之后写字形只需用相对偏移，不依赖任何包头解析。 */
static void sig_search(const char *path, const unsigned char *sig, size_t siglen)
{
    FILE *f = fopen(path, "rb");
    if (!f) { log_line("[D2]   SIG: open %s FAILED\n", path); return; }
    enum { CH = 1 << 20 };
    unsigned char *buf = (unsigned char *)malloc(CH + siglen);
    if (!buf) { log_line("[D2]   SIG: malloc FAILED\n"); fclose(f); return; }
    size_t keep = 0, base = 0;
    int found = 0;
    for (;;) {
        size_t got = fread(buf + keep, 1, CH, f);
        size_t total = keep + got;
        if (total < siglen) break;
        for (size_t i = 0; i + siglen <= total; i++) {
            if (buf[i] != sig[0]) continue;
            if (memcmp(buf + i, sig, siglen) != 0) continue;
            log_line("[D2]   SIG FOUND in %s at file offset %lu\n", path,
                     (unsigned long)(base + i));
            if (++found >= 3) break;
        }
        if (found >= 3 || got == 0) break;
        keep = siglen - 1;
        memmove(buf, buf + total - keep, keep);
        base += total - keep;
    }
    if (!found) log_line("[D2]   SIG: not found in %s\n", path);
    free(buf);
    fclose(f);
}

/* 由本 DLL 的 System\ 目录拼出相对路径 */
static void build_game_path(const char *rel, char *out, size_t cap)
{
    char mod[MAX_PATH];
    DWORD n = GetModuleFileNameA(NULL, mod, MAX_PATH);
    if (!n || n >= MAX_PATH) { out[0] = 0; return; }
    char *slash = strrchr(mod, '\\');
    if (slash) *slash = 0;                      /* ...\System */
    slash = strrchr(mod, '\\');
    if (slash) *slash = 0;                      /* ...\游戏根 */
    snprintf(out, cap, "%s\\%s", mod, rel);
}

static int scan_solid_pass(const unsigned char *p, size_t sz, size_t st,
                           int *hits, int *good)
{
    size_t span = (size_t)22 * st + 8;
    if (sz < span) return 0;
    for (size_t i = 8; i + span < sz; i++) {
        unsigned char v = p[i];
        if (!v) continue;
        if (p[i + 1] != v || p[i + 2] != v || p[i + 3] != v ||
            p[i + 4] != v || p[i + 5] != v || p[i + 6] != v || p[i + 7] != v)
            continue;
        int rows = 0;
        for (int y = 1; y < 22; y++) {
            const unsigned char *q = p + i + (size_t)y * st;
            if (q[0] == v && q[1] == v && q[2] == v && q[3] == v &&
                q[4] == v && q[5] == v && q[6] == v && q[7] == v)
                rows++;
        }
        if (rows < 19) continue;
        /* 反推基址：块应位于 (SU=33, SV=24) */
        size_t off = (size_t)24 * st + 33;
        if (i < off || i - off + (size_t)91 * st + 16 >= sz) {
            log_line("[D2] ATLAS HIT v=%02X addr=%p stride=%u rows=%d (no room for base)\n",
                     v, (void *)(p + i), (unsigned)st, rows);
            (*hits)++;
            continue;
        }
        const unsigned char *at = p + (i - off);
        int ka = 0, kh = 0, topnz = 0;
        for (int y = 0; y < 22; y++)
            for (int x = 0; x < 11; x++)
                if (at[(size_t)y * st + 21 + x]) ka++;
        for (int y = 0; y < 22; y++)
            for (int x = 0; x < 16; x++)
                if (at[(size_t)91 * st + 40 + x]) kh++;
        for (int y = 0; y < 24; y++)
            for (size_t x = 0; x < st; x++)
                if (at[(size_t)y * st + x]) topnz++;
        log_line("[D2] ATLAS HIT v=%02X addr=%p st=%u rows=%d base=%p A_nz=%d CJK_nz=%d top24_nz=%d\n",
                 v, (void *)(p + i), (unsigned)st, rows, (void *)at, ka, kh, topnz);
        /* 字体图集特征：顶部 24 行基本空白 + A 单元有正常笔画量 + CJK 单元空 */
        int looks_font = (topnz < (int)(st * 24 / 4)) && (ka >= 20) && (ka <= 220) && (kh < 64);
        if (looks_font) {
            char prof[200]; int n = 0;
            for (int y = 0; y < 64 && n < 190; y++) {
                int nz = 0;
                for (size_t x = 0; x < st; x++) if (at[(size_t)y * st + x]) nz++;
                n += snprintf(prof + n, sizeof(prof) - (size_t)n, "%d,", nz);
            }
            prof[n] = 0;
            log_line("[D2]   *** FONT-LIKE *** rowprofile[0..63]=%s\n", prof);
            log_line("[D2]   A(21,24)  raw=%02X %02X %02X %02X  CJK(40,91) raw=%02X %02X %02X %02X\n",
                     at[(size_t)24*st+21], at[(size_t)24*st+22], at[(size_t)24*st+23],
                     at[(size_t)24*st+24], at[(size_t)91*st+40], at[(size_t)91*st+41],
                     at[(size_t)91*st+42], at[(size_t)91*st+43]);
            log_line("[D2]   sig(from hit-8)=%02X %02X %02X %02X %02X %02X\n",
                     p[i-8], p[i-7], p[i-6], p[i-5], p[i-4], p[i-3]);
            {
                char pa[MAX_PATH], pb[MAX_PATH];
                build_game_path("System\\Aeons.u", pa, sizeof pa);
                build_game_path("Textures\\AeonsFonts.utx", pb, sizeof pb);
                if (pa[0]) sig_search(pa, p + i - 8, 40);
                if (pb[0]) sig_search(pb, p + i - 8, 40);
            }
            *good = 1;
            return 1;
        }
        i += (size_t)22 * st;          /* 跳过整块，避免同一块多次命中 */
        (*hits)++;
        if (*hits >= 12) return 1;
    }
    return 0;
}

static void scan_atlas_solid(void)
{
    static const size_t ST[2] = { 256, 512 };
    int hits = 0, good = 0;
    for (int si = 0; si < 2 && !good; si++) {
        uintptr_t addr = 0x01000000u;
        const uintptr_t limit = 0x30000000u;
        while (addr < limit && !good) {
            MEMORY_BASIC_INFORMATION mbi;
            if (VirtualQuery((void *)addr, &mbi, sizeof mbi) != sizeof mbi) break;
            uintptr_t base = (uintptr_t)mbi.BaseAddress;
            size_t sz = (size_t)mbi.RegionSize;
            if (!sz) break;
            /* 32KB 纹理块常常是独立小区域，门槛放到 16KB */
            if (mbi.State == MEM_COMMIT && mbi.Type != MEM_IMAGE &&
                !(mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS)) &&
                sz >= 0x4000) {
                if (scan_solid_pass((const unsigned char *)base, sz, ST[si],
                                    &hits, &good))
                    break;
            }
            if (base + sz <= addr) break;
            addr = base + sz;
        }
        if (hits >= 12) break;
    }
    if (good) log_line("[D2] ATLAS: font-like atlas located\n");
    else if (!hits) log_line("[D2] ATLAS: no solid 22-row block found (stride 256/512)\n");
    else log_line("[D2] ATLAS: %d solid blocks seen, none font-like\n", hits);
}

/* 运行时字体结构转储（读只内存，另一线程安全）：确定页44/字形58 是否就位 */
static void dump_font_diag(void)
{
    unsigned long fp = g_gbk_font;
    log_line("[D2] GBK pair seen via helper src=%lu font=%p\n",
             (unsigned long)g_gbk_src, (void *)fp);
    if (!fp) { log_line("[D2]   (font pointer null)\n"); return; }
    unsigned char *F = (unsigned char *)fp;
    long cpp      = *(long *)(F + 0x28);
    long numpages = *(long *)(F + 0x30);
    void *pages   = *(void **)(F + 0x2c);
    log_line("[D2]   font: CPP=%ld NumPages=%ld Pages=%p\n", cpp, numpages, pages);
    /* 字符重映射：+0x38 为 CharacterMap 结构，+0x4c 为存在标志。
       若存在，引擎会把字符先映射成“槽位”，槽位才是字形记录下标。 */
    log_line("[D2]   font mapflag(+0x4c)=%ld\n", *(long *)(F + 0x4c));
    log_line("[D2]   map hdr +0x38: %08lX %08lX %08lX %08lX %08lX %08lX\n",
             *(unsigned long *)(F + 0x38), *(unsigned long *)(F + 0x3c),
             *(unsigned long *)(F + 0x40), *(unsigned long *)(F + 0x44),
             *(unsigned long *)(F + 0x48), *(unsigned long *)(F + 0x4c));
    if (cpp <= 0) { log_line("[D2]   (bad CPP)\n"); return; }
    unsigned page = (unsigned)(g_gbk_idx16 / (unsigned long)cpp);
    unsigned chr  = (unsigned)(g_gbk_idx16 % (unsigned long)cpp);
    log_line("[D2]   idx16=%04lX -> page=%u chr=%u\n", g_gbk_idx16, page, chr);
    if (page >= (unsigned)numpages)
        log_line("[D2]   page %u >= NumPages(%ld) -> OUT OF BOUNDS, glyph skipped\n",
                 page, numpages);
    /* 页0（A 从这取）+ 目标页 */
    void *tex0 = 0;
    for (int k = 0; k < 2; k++) {
        unsigned pg = (k == 0) ? 0 : page;
        if (pg >= (unsigned)numpages) continue;
        unsigned char *P = (unsigned char *)pages + pg * 0x10;
        void *tex   = *(void **)(P + 0);
        void *chars = *(void **)(P + 4);
        long nchars = *(long *)(P + 8);
        log_line("[D2]   page%u: tex=%p chars=%p NumChars=%ld\n", pg, tex, chars, nchars);
        if (pg == 0) tex0 = tex;
        if (pg == page)
            log_line("[D2]   tex same as page0? %s\n",
                     (tex == tex0 && tex0) ? "YES" : "NO/differs");
        if (!chars || nchars <= 0) continue;
        if (pg == 0 && nchars > 0x46) {
            for (int k = 0x40; k <= 0x46; k++) {
                unsigned char *G = (unsigned char *)chars + k * 0x10;
                log_line("[D2]     glyph[0x%02X] '%c': SU=%ld SV=%ld W=%ld H=%ld\n", k,
                         (k >= 0x20 && k < 0x7f) ? k : '?',
                         *(long *)(G + 0), *(long *)(G + 4),
                         *(long *)(G + 8), *(long *)(G + 0xc));
            }
        }
        if (pg == page && chr < (unsigned)nchars) {
            unsigned char *G = (unsigned char *)chars + chr * 0x10;
            log_line("[D2]     glyph[%u] target: SU=%ld SV=%ld W=%ld H=%ld\n", chr,
                     *(long *)(G + 0), *(long *)(G + 4),
                     *(long *)(G + 8), *(long *)(G + 0xc));
        }
    }
    /* === 像素源探针：在纹理对象里找 mip 数据指针，直接把 A 单元 / CJK 单元的
       实际采样字节读出来 —— 判定引擎到底采的是哪份图集（utx / Aeons.u） === */
    if (tex0) {
        unsigned char *T = (unsigned char *)tex0;
        for (int o = 0; o < 0x400; o += 4) {
            uint32_t v = *(uint32_t *)(T + o);
            if (v < 0x00010000u || v > 0x7FF00000u) continue;
            if ((v & 3) != 0) continue;
            MEMORY_BASIC_INFORMATION mbi;
            if (VirtualQuery((void *)(uintptr_t)v, &mbi, sizeof mbi) != sizeof mbi) continue;
            if (mbi.State != MEM_COMMIT) continue;
            if ((mbi.Protect & 0xFF) == PAGE_NOACCESS) continue;
            uintptr_t base = (uintptr_t)mbi.BaseAddress;
            if ((uintptr_t)v + 4096 > base + mbi.RegionSize) continue;
            const unsigned char *p = (const unsigned char *)(uintptr_t)v;
            int zeros = 0;
            for (int i = 0; i < 4096; i++) if (!p[i]) zeros++;
            if (zeros < 2000) continue;               /* 8bit 图集应大片 0 */
            log_line("[D2] PIXEL CAND +0x%02X -> %p zeros4096=%d first16=%02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X %02X\n",
                     o, (void *)p, zeros,
                     p[0],p[1],p[2],p[3],p[4],p[5],p[6],p[7],
                     p[8],p[9],p[10],p[11],p[12],p[13],p[14],p[15]);
            /* A 单元 (21,24) 与 CJK 单元 (40,91)，按 256 宽 */
            if ((uintptr_t)v + 32768 <= base + mbi.RegionSize) {
                const unsigned char *A = p + 24 * 256 + 21;
                const unsigned char *B = p + 24 * 256 + 33;
                const unsigned char *H = p + 91 * 256 + 40;
                log_line("[D2]   A(21,24)   = %02X %02X %02X %02X %02X %02X %02X %02X\n",
                         A[0],A[1],A[2],A[3],A[4],A[5],A[6],A[7]);
                log_line("[D2]   B(33,24)   = %02X %02X %02X %02X %02X %02X %02X %02X\n",
                         B[0],B[1],B[2],B[3],B[4],B[5],B[6],B[7]);
                log_line("[D2]   CJK(40,91) = %02X %02X %02X %02X %02X %02X %02X %02X\n",
                         H[0],H[1],H[2],H[3],H[4],H[5],H[6],H[7]);
            }
        }
    }

    /* 纹理对象识别：UE1 UObject 头 + UTexture 字段。
       +0x00 vtable, +0x08 FName idx, +0x0c FName num, +0x10 Outer, +0x14 Class */
    if (tex0) {
        unsigned char *T = (unsigned char *)tex0;
        log_line("[D2]   TEX OBJ @%p: vt=%p fname=(%ld,%ld) outer=%p class=%p\n",
                 tex0, *(void **)(T + 0x00),
                 *(long *)(T + 0x08), *(long *)(T + 0x0c),
                 *(void **)(T + 0x10), *(void **)(T + 0x14));
        for (int i = 0; i < 0x80; i += 16) {
            log_line("[D2]     +%02X: %08lX %08lX %08lX %08lX\n", i,
                     *(unsigned long *)(T + i + 0), *(unsigned long *)(T + i + 4),
                     *(unsigned long *)(T + i + 8), *(unsigned long *)(T + i + 12));
        }
        /* 只在纹理对象“看起来是真 UTexture”（vtable 落在 Engine.dll 区）时才扫，
           避免假引擎/冒烟环境里对垃圾指针做全内存扫描 */
        {
            uint32_t vt = *(uint32_t *)(T + 0x00);
            if (vt >= 0x10300000u && vt < 0x11000000u)
                scan_atlas_solid();
            else
                log_line("[D2]   (tex vtable %p not in Engine range; atlas scan skipped)\n",
                         (void *)(uintptr_t)vt);
        }
    }
}

/* 轮询首个 GBK 对：journal 路径不经过 WrappedPrint，需独立线程看 g_gbk_flag */
/* ★ 轮询窗口从 30s(60×500ms) 放宽到 30min(3600×500ms)。
   原因：日记只有玩家主动打开书才会渲染（通常在启动后几分钟甚至数十分钟），
   旧窗口在玩家打开日记前就超时退出，永远打不出 DRAW PROBE ——
   2026-11-02 因此连续多轮误判"日记空白"。窗口放宽后首对 GBK 一旦出现仍立即返回。 */
static DWORD WINAPI gbk_log_thread(LPVOID param)
{
    (void)param;
    for (int i = 0; i < 3600; i++) {
        if (g_gbk_flag) {
            log_line("[D2] FIRST GBK pair decoded: lead=%02lX trail=%02lX idx16=%04lX (2-byte advance)\n",
                     (unsigned long)g_gbk_lead, (unsigned long)g_gbk_trail,
                     (unsigned long)g_gbk_idx16);
            dump_font_diag();
            /* 首对到达后再等 1.5s：FillQuad 先 TextSize 后 DrawText，
               计数需在两侧都跑过之后取，才能判定画侧是否被接管 */
            Sleep(1500);
            log_line("[D2] HELPER HITS: draw=%lu size=%lu  (draw=0 => 画侧未走补丁)\n",
                     (unsigned long)g_gbk_draw_n, (unsigned long)g_gbk_size_n);
            log_line("[D2] DRAW PROBE: calls=%lu high=%lu font=%p str=%p i=%lu\n",
                     (unsigned long)g_gbk_draw_calls, (unsigned long)g_gbk_draw_high,
                     (void *)g_gbk_draw_font, (void *)(uintptr_t)g_gbk_draw_str,
                     (unsigned long)g_gbk_draw_i);
            log_line("[D2] DRAW SNAP @str+i: %02lX %02lX %02lX %02lX | %02lX %02lX %02lX %02lX | %02lX %02lX %02lX %02lX\n",
                     g_gbk_draw_b0 & 0xFF, (g_gbk_draw_b0 >> 8) & 0xFF,
                     (g_gbk_draw_b0 >> 16) & 0xFF, (g_gbk_draw_b0 >> 24) & 0xFF,
                     g_gbk_draw_b1 & 0xFF, (g_gbk_draw_b1 >> 8) & 0xFF,
                     (g_gbk_draw_b1 >> 16) & 0xFF, (g_gbk_draw_b1 >> 24) & 0xFF,
                     g_gbk_draw_b2 & 0xFF, (g_gbk_draw_b2 >> 8) & 0xFF,
                     (g_gbk_draw_b2 >> 16) & 0xFF, (g_gbk_draw_b2 >> 24) & 0xFF);
            if (g_gbk_draw_font) {
                unsigned char *D = (unsigned char *)(uintptr_t)g_gbk_draw_font;
                long dcpp = *(long *)(D + 0x28);
                long dnp  = *(long *)(D + 0x30);
                void *dp  = *(void **)(D + 0x2c);
                log_line("[D2] DRAW FONT %p: CPP=%ld NumPages=%ld Pages=%p mapflag=%ld\n",
                         (void *)g_gbk_draw_font, dcpp, dnp, dp, *(long *)(D + 0x4c));
                if (dp && dnp > 0) {
                    unsigned char *P = (unsigned char *)dp;
                    void *dtex = *(void **)(P + 0);
                    void *dch  = *(void **)(P + 4);
                    long  dnc  = *(long *)(P + 8);
                    log_line("[D2]   draw page0: tex=%p chars=%p NumChars=%ld\n",
                             dtex, dch, dnc);
                    if (dch && dnc > 0x42) {
                        unsigned char *A = (unsigned char *)dch + 0x41 * 0x10;
                        unsigned char *B = (unsigned char *)dch + 0x42 * 0x10;
                        log_line("[D2]   draw glyph[0x41]=%ld,%ld,%ld,%ld  glyph[0x42]=%ld,%ld,%ld,%ld\n",
                                 *(long *)(A+0), *(long *)(A+4), *(long *)(A+8), *(long *)(A+0xc),
                                 *(long *)(B+0), *(long *)(B+4), *(long *)(B+8), *(long *)(B+0xc));
                    }
                }
            }
            log_line("[D2] EXEC HITS: ST.DrawText=%lu ST.Colored=%lu ST.TextSize=%lu "
                     "Canvas.DrawText=%lu Canvas.TextSize=%lu Canvas.Clipped=%lu\n",
                     (unsigned long)gbk_nt_drawtext, (unsigned long)gbk_nt_colored,
                     (unsigned long)gbk_nt_textsize, (unsigned long)gbk_nt_cdraw,
                     (unsigned long)gbk_nt_ctext, (unsigned long)gbk_nt_clipped);
            return 0;
        }
        Sleep(500);
    }
    log_line("[D2] no GBK pair seen within 30min\n");
    return 1;
}

/* D3 轮询：Canvas 路径第一次解出 GBK 对时打印字体情况。
   WrappedPrint 里量宽与绘制各走一次 helper，execTextSize 一次，计数可判断
   三条补丁是否都被接管。最长等 20 分钟（一场游戏的时间尺度）。 */
static void log_font_info(const char *tag, unsigned long ptr)
{
    if (!ptr) {
        log_line("[D3] %s = NULL (尚未捕获)\n", tag);
        return;
    }
    const unsigned char *F = (const unsigned char *)(uintptr_t)ptr;
    log_line("[D3] %s %p: CPP=%ld NumPages=%ld Pages=%p remap=%ld\n",
             tag, (void *)(uintptr_t)ptr,
             *(const long *)(F + 0x28), *(const long *)(F + 0x30),
             *(const void **)(F + 0x2c), *(const long *)(F + 0x4c));
}

static DWORD WINAPI d3_log_thread(LPVOID param)
{
    (void)param;
    for (int i = 0; i < 2400; i++) {
        if (g_gbk_canvas_pairs) {
            Sleep(2000);   /* 让 DrawText 与 TextSize 都跑过一遍 */
            log_line("[D3] CANVAS GBK pairs=%lu  measure=%lu draw=%lu size=%lu drawcalls=%lu\n",
                     (unsigned long)g_gbk_canvas_pairs,
                     (unsigned long)g_gbk_canvas_measure_n,
                     (unsigned long)g_gbk_canvas_draw_n,
                     (unsigned long)g_gbk_canvas_size_n,
                     (unsigned long)g_gbk_canvas_draw_calls);
            log_font_info("CANVAS FONT (subtitle 原字体)", g_gbk_canvas_font);
            log_font_info("CJK FONT   (替换用)", g_gbk_cjk_font);
            if (!g_gbk_cjk_font)
                log_line("[D3] !! CJK FONT 未捕获：先开一次日记再触发字幕，否则中文不显示\n");
            return 0;
        }
        Sleep(500);
    }
    log_line("[D3] no Canvas GBK pair within 20 min\n");
    return 1;
}

/* D3-1b 字幕路径观测：每 5 秒打印一次 Canvas/ST exec 计数与原生字幕函数调用数。
   目的：字幕触发时刻到底走没走 UCanvas::execDrawText/execTextSize/execDrawTextClipped
   （= 脚本 DrawSubtitles 是否真的在字幕时刻调 Canvas），以及原生字幕函数 0x103d29b0
   是否被调用。之前 gbk_log_thread 只在"日记首 GBK 对"后打一次快照，覆盖不到字幕时刻。 */
extern volatile unsigned long gbk_nt_native_subtitle;             /* asm 计数槽 */
extern volatile unsigned long g_gbk_canvas_measure_n, g_gbk_canvas_draw_n, g_gbk_canvas_size_n;

/* ================= DumpText：未命中 / 异常文本收集 =================
 *
 * 学 SR_GAME_CHINESE 的 DumpText.dtxt：把「引擎送进来但我们没处理好的文本」
 * 去重落盘，让漏翻/编码问题变成可枚举的清单，而不是靠玩家碰运气。
 *
 * 我们的两个收集点：
 *   A. D3b helper 见过、但整串没有一个 GBK 对的字符串 —— 可能是漏翻的英文，
 *      也可能是被错误编码的中文（GBK 双字节判断失败）。
 *   B. 字体替换被状态机拒绝（_g_gbk_ren_reject 增长）时的字符串。
 *
 * 实现约束：helper 在渲染线程里，不能做文件 IO。所以 helper 只把字符串指针
 * 记进一个环形缓冲，由后台线程定期取出、去重、追加写盘。
 */
#define DUMP_RING 128
/* 两个 extern 已在文件头声明，此处不重复 */

static const char *volatile g_dump_ring[DUMP_RING];
static volatile LONG g_dump_head = 0;
static char g_dump_seen[DUMP_RING][96];
static int  g_dump_seen_n = 0;
static FILE *g_dump_fp = NULL;

/* helper 侧调用（渲染线程，无锁，只写入槽位） */
void __declspec(dllexport) gbk_dump_text(const char *s)
{
    LONG i = InterlockedIncrement(&g_dump_head) - 1;
    g_dump_ring[i & (DUMP_RING - 1)] = s;
}

static void dump_open(const char *exe_dir)
{
    char dir[MAX_PATH], p[MAX_PATH];
    /* ★ 所有 dump 统一进 dumps\ 子目录，System\ 根目录只留 .log 与 .ini。
       与 dump_exec_sections 用同一目录名，便于一次性打包取证。 */
    wsprintfA(dir, "%s\\dumps", exe_dir);
    CreateDirectoryA(dir, NULL);              /* 已存在时失败无害 */
    wsprintfA(p, "%s\\GbkMissDump.txt", dir);
    /* ★ "wb"：每次启动覆盖，避免与上一次会话的未命中记录混在一起。 */
    g_dump_fp = fopen(p, "wb");
    if (g_dump_fp) {
        setvbuf(g_dump_fp, NULL, _IOFBF, 1 << 16);
        log_line("[DUMP] miss text -> %s\n", p);
    } else {
        log_line("[DUMP] open failed (%s), miss dump disabled\n", p);
    }
}

/* 把一个字符串转成可读快照（只取 ASCII 可见字符，避免刷屏） */
static void dump_snapshot(const char *s, char *out, size_t cap)
{
    size_t i = 0;
    if (!s) { out[0] = 0; return; }
    for (; i + 1 < cap && s[i]; i++) {
        unsigned char c = (unsigned char)s[i];
        out[i] = (c >= 0x20 && c < 0x7F) ? (char)c : '.';
    }
    out[i] = 0;
}

static DWORD WINAPI dump_thread(LPVOID param)
{
    (void)param;
    LONG last = 0;
    for (;;) {
        Sleep(3000);
        if (!g_dump_fp) continue;

        LONG now = g_dump_head;
        if (now == last) continue;

        /* 只在环形缓冲跨度内取，避免读到被覆盖的旧指针 */
        LONG from = (now - last > DUMP_RING) ? (now - DUMP_RING) : last;
        for (LONG k = from; k < now; k++) {
            const char *s = g_dump_ring[k & (DUMP_RING - 1)];
            char snap[96];
            int dup = 0, i;

            if (!s) continue;
            /* MinGW 无 __try/__except；用 IsBadReadPtr 做可读性预检。
               指针来自引擎，随时可能失效，所以必须防。 */
            if (IsBadReadPtr(s, 1)) continue;
            dump_snapshot(s, snap, sizeof(snap));
            if (!snap[0]) continue;

            for (i = 0; i < g_dump_seen_n; i++)
                if (strcmp(g_dump_seen[i], snap) == 0) { dup = 1; break; }
            if (dup) continue;

            if (g_dump_seen_n < DUMP_RING)
                strcpy(g_dump_seen[g_dump_seen_n++], snap);

            fprintf(g_dump_fp, "%s\n", snap);
        }
        last = now;
        fflush(g_dump_fp);
        log_line("[DUMP] flushed, %d distinct so far\n", g_dump_seen_n);
    }
    return 0;
}

static DWORD WINAPI canvas_probe_thread(LPVOID param)
{
    (void)param;
    for (int i = 0; i < 360; i++) {   /* 360 × 5s = 30 分钟 */
        /* ★ 不再调用 try_load_cjk_font：其内部的 UObject::AddToRoot(__thiscall)
           在 MinGW 下调用约定不匹配，会导致启动崩溃。字体完全依赖 D2 捕获。 */
        /* helper 已自行清零失效的字体槽；D2 会在下次文本测量时重新捕获
           （见 .Lrej1_badptr / _gbk_helper_size 的覆盖逻辑）。此处只清标志。 */
        if (g_gbk_need_reload) {
            g_gbk_need_reload = 0;
            log_line("[FONT] font slot was invalidated, waiting for D2 recapture\n");
        }
        log_line("[D3P] t=%04ds  Canvas.DrawText=%lu TextSize=%lu Clipped=%lu | ST.DrawText=%lu ST.TextSize=%lu | pairs=%lu drawcalls=%lu | nativeSub=%lu cjk=%p\n",
                 i * 5,
                 (unsigned long)gbk_nt_cdraw, (unsigned long)gbk_nt_ctext, (unsigned long)gbk_nt_clipped,
                 (unsigned long)gbk_nt_drawtext, (unsigned long)gbk_nt_textsize,
                 (unsigned long)g_gbk_canvas_pairs, (unsigned long)g_gbk_canvas_draw_calls,
                 (unsigned long)gbk_nt_native_subtitle, (void *)g_gbk_cjk_font);
        log_line("[D3bP] ren.calls=%lu pairs=%lu swap=%lu white=%lu cjk=%p | ts.calls=%lu ts.pairs=%lu white=%lu\n",
                 (unsigned long)g_gbk_ren_calls, (unsigned long)g_gbk_ren_pairs,
                 (unsigned long)g_gbk_ren_swap, (unsigned long)g_gbk_ren_white,
                 (void *)g_gbk_cjk_font,
                 (unsigned long)g_gbk_ts_calls, (unsigned long)g_gbk_ts_pairs,
                 (unsigned long)g_gbk_ts_white);
        log_line("[D3bR] ra0=%08lX x%lu | ra1=%08lX x%lu\n",
                 (unsigned long)g_gbk_ren_ra0, (unsigned long)g_gbk_ren_rc0,
                 (unsigned long)g_gbk_ren_ra1, (unsigned long)g_gbk_ren_rc1);
        log_line("[D3bF] f0=%p x%lu sx=%08lX sy=%08lX | f1=%p x%lu sx=%08lX sy=%08lX\n",
                 (void *)g_gbk_ren_fp[0], (unsigned long)g_gbk_ren_fp[1],
                 (unsigned long)g_gbk_ren_fp[2], (unsigned long)g_gbk_ren_fp[3],
                 (void *)g_gbk_ren_fp[4], (unsigned long)g_gbk_ren_fp[5],
                 (unsigned long)g_gbk_ren_fp[6], (unsigned long)g_gbk_ren_fp[7]);
        log_line("[D3bS] swap.reject=%lu (font validation refused) | miss=%lu\n",
                 (unsigned long)g_gbk_ren_reject, (unsigned long)g_gbk_miss_len);
        if (g_gbk_ren_reject)
            log_line("[D3bV] rejects: pages=%lu pagesNull=%lu pageOOR=%lu chrOOR=%lu dataNull=%lu texNull=%lu\n",
                     (unsigned long)g_gbk_rej1, (unsigned long)g_gbk_rej2,
                     (unsigned long)g_gbk_rej3, (unsigned long)g_gbk_rej4,
                     (unsigned long)g_gbk_rej5, (unsigned long)g_gbk_rej6);
        if (g_gbk_diag1)
            log_line("[D3bD] font=%p NumPages=%lu CPP=%lu Pages=%p\n",
                     (void *)g_gbk_diag1, (unsigned long)g_gbk_diag2,
                     (unsigned long)g_gbk_diag3, (void *)g_gbk_diag4);
        /* FPlane 直方图：无条件打印，哪怕全 0 也要看到（否则无法区分"没采集"和"值为0"） */
        log_line("[D3bC] FPlane.R hist: %08lX x%lu | %08lX x%lu | %08lX x%lu | %08lX x%lu\n",
                 (unsigned long)g_gbk_fp_h[0], (unsigned long)g_gbk_fp_h[1],
                 (unsigned long)g_gbk_fp_h[2], (unsigned long)g_gbk_fp_h[3],
                 (unsigned long)g_gbk_fp_h[4], (unsigned long)g_gbk_fp_h[5],
                 (unsigned long)g_gbk_fp_h[6], (unsigned long)g_gbk_fp_h[7]);
        /* 入参字体直方图：验证日记/字幕是否在此呈现为两个不同对象 */
        log_line("[D3bI] arg-font hist: %p x%lu | %p x%lu | %p x%lu | %p x%lu\n",
                 (void *)g_gbk_fin_h[0], (unsigned long)g_gbk_fin_h[1],
                 (void *)g_gbk_fin_h[2], (unsigned long)g_gbk_fin_h[3],
                 (void *)g_gbk_fin_h[4], (unsigned long)g_gbk_fin_h[5],
                 (void *)g_gbk_fin_h[6], (unsigned long)g_gbk_fin_h[7]);
        log_line("[D3bA] last argfont=%p NumPages=%lu  (1=字幕字体 98=日记字体)\n",
                 (void *)g_gbk_argfont, (unsigned long)g_gbk_argfont_np);
        log_line("[D3bU] caller-of-caller hist: %08lX x%lu | %08lX x%lu | %08lX x%lu | %08lX x%lu\n",
                 (unsigned long)g_gbk_up_h[0], (unsigned long)g_gbk_up_h[1],
                 (unsigned long)g_gbk_up_h[2], (unsigned long)g_gbk_up_h[3],
                 (unsigned long)g_gbk_up_h[4], (unsigned long)g_gbk_up_h[5],
                 (unsigned long)g_gbk_up_h[6], (unsigned long)g_gbk_up_h[7]);
        log_line("[D3bP2] page hist: <36=%lu | 36-66=%lu | 67-97=%lu | >=98=%lu\n",
                 (unsigned long)g_gbk_ren_pg[0], (unsigned long)g_gbk_ren_pg[1],
                 (unsigned long)g_gbk_ren_pg[2], (unsigned long)g_gbk_ren_pg[3]);
        log_line("[D3bY] CurY hist: %ld x%lu | %ld x%lu | %ld x%lu | %ld x%lu\n",
                 (long)g_gbk_y_h[0], (unsigned long)g_gbk_y_h[1],
                 (long)g_gbk_y_h[2], (unsigned long)g_gbk_y_h[3],
                 (long)g_gbk_y_h[4], (unsigned long)g_gbk_y_h[5],
                 (long)g_gbk_y_h[6], (unsigned long)g_gbk_y_h[7]);
        log_line("[D3bO] last idx16=%lu  CPP=%lu  -> page=%lu  (37..60=(idx/CPP) 原页; 68..91=偏移后)\n",
                 (unsigned long)g_gbk_off_idx, (unsigned long)g_gbk_off_cpp,
                 g_gbk_off_cpp ? (unsigned long)(g_gbk_off_idx / g_gbk_off_cpp) : 0ul);
        log_line("[D3bK] RenderTarget hist: %p x%lu | %p x%lu | %p x%lu | %p x%lu\n",
                 (void *)g_gbk_clip_h[0], (unsigned long)g_gbk_clip_h[1],
                 (void *)g_gbk_clip_h[2], (unsigned long)g_gbk_clip_h[3],
                 (void *)g_gbk_clip_h[4], (unsigned long)g_gbk_clip_h[5],
                 (void *)g_gbk_clip_h[6], (unsigned long)g_gbk_clip_h[7]);
        /* 串长直方图：D3b 层日记/字幕最后的可见差异候选 */
        log_line("[D3bL] strlen hist: <16=%lu <64=%lu <256=%lu 256+=%lu\n",
                 (unsigned long)g_gbk_len_cnt[0], (unsigned long)g_gbk_len_cnt[1],
                 (unsigned long)g_gbk_len_cnt[2], (unsigned long)g_gbk_len_cnt[3]);
        /* 判别依据探针：四项元组直方图 */
        {
            int k;
            for (k = 0; k < 4 && g_gbk_sig_cnt[k]; k++)
                log_line("[D3bG] sig%d: v18=%08lX v1c=%08lX flags=%08lX canvas=%08lX  x%lu\n",
                         k,
                         (unsigned long)g_gbk_sig[k*4+0], (unsigned long)g_gbk_sig[k*4+1],
                         (unsigned long)g_gbk_sig[k*4+2], (unsigned long)g_gbk_sig[k*4+3],
                         (unsigned long)g_gbk_sig_cnt[k]);
        }
        /* 把待采样的未命中字符串交给 DumpText 线程 */
        if (g_gbk_miss_cur) {
            gbk_dump_text((const char *)g_gbk_miss_cur);
            *(volatile unsigned long *)&g_gbk_miss_cur = 0;
        }
        if (g_gbk_ren_fp[8])
            log_line("[D3bF] f2=%p x%lu sx=%08lX sy=%08lX | f3=%p x%lu sx=%08lX sy=%08lX\n",
                     (void *)g_gbk_ren_fp[8], (unsigned long)g_gbk_ren_fp[9],
                     (unsigned long)g_gbk_ren_fp[10], (unsigned long)g_gbk_ren_fp[11],
                     (void *)g_gbk_ren_fp[12], (unsigned long)g_gbk_ren_fp[13],
                     (unsigned long)g_gbk_ren_fp[14], (unsigned long)g_gbk_ren_fp[15]);
        Sleep(5000);
    }
    return 1;
}

/* 后台：① 延时后解析真实 winmm（避免 DllMain 内嵌套 LoadLibrary 死锁）
         ② 等 Engine.dll 装载 → 挂 MinHook 钩 WrappedPrint（纯转发）。 */
static DWORD WINAPI hook_thread(LPVOID param)
{
    (void)param;
    Sleep(150);               /* 让加载器完全离开 attach 阶段 */
    resolve_real_winmm();
    load_dump_mode();         /* text_dump=auto 的取值在第一次失败前就绪 */

    HMODULE engine = NULL;
    int tries = 0;
    while (!(engine = GetModuleHandleA("Engine.dll"))) {
        if (++tries > 60) {
            log_line("[D1] FATAL: Engine.dll never appeared (tries=%d)\n", tries);
            return 1;
        }
        Sleep(250);
    }
    Sleep(500);               /* 刚出现在模块表时其 DllMain 可能仍在执行；让开加载窗口再挂钩 */
    void *target = (void *)((char *)engine + ENGINE_RVA_WRAPPEDPRINT);
    log_line("[D1] Engine.dll base=%p  WrappedPrint@%p\n", (void *)engine, target);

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

    /* D2: GBK 双字节解码就地补丁（execDrawText + execTextSize） */
    apply_gbk_patches(engine);

    /* D3b: UCanvasNew（EngineRenewal.dll）—— 字幕真正的渲染路径。
       Renewal 可能晚于 Engine.dll 装载；再等一小会儿，等不到就跳过（不影响 D2/D3）。 */
    {
        HMODULE ren = NULL;
        for (int t = 0; t < 200 && !(ren = GetModuleHandleA("EngineRenewal.dll")); t++)
            Sleep(50);        /* 最多 10s */
        if (ren) apply_renewal_patches(ren);
        else log_line("[D3b] EngineRenewal.dll not loaded after 10s -> SKIP (D2/D3 still active)\n");
    }

    /* D2 观测桩：判定日记走的是 ScriptedTexture 还是 UCanvas 的哪条文本路径 */
    install_count_hook(engine, 0x0D9DD0u, gbk_thunk_drawtext,  &gbk_orig_drawtext,  "ST::DrawText");
    install_count_hook(engine, 0x0DA890u, gbk_thunk_colored,   &gbk_orig_colored,   "ST::DrawColoredText");
    install_count_hook(engine, 0x0DAC00u, gbk_thunk_textsize,  &gbk_orig_textsize,  "ST::TextSize");
    install_count_hook(engine, 0x0650F0u, gbk_thunk_cdraw,     &gbk_orig_cdraw,     "Canvas::DrawText");
    install_count_hook(engine, 0x066550u, gbk_thunk_ctext,     &gbk_orig_ctext,     "Canvas::TextSize");
    install_count_hook(engine, 0x065D50u, gbk_thunk_clipped,   &gbk_orig_clipped,   "Canvas::DrawTextClipped");
    /* D3-1b：原生字幕入口观测（0xD29B0，SubtitlesText/Subtitles Localize + FindFunctionChecked） */
    install_count_hook(engine, 0x0D29B0u, gbk_thunk_native_subtitle, &gbk_orig_native_subtitle, "Native::Subtitle");

    /* 主动加载 CJK 字体：不再依赖“玩家先开日记”。
       必须在 Engine.dll / Core.dll 都就绪之后调用（此处已满足）。 */
    /* ★ 不再主动 StaticLoadObject：实测返回的对象会因 GC 回收而失效
       （[D3bD] 显示内存被复用为 "PlayerName" 等字符串），且会占住捕获槽，
       导致 D2 拿到的真实字体被跳过。
       改为纯 D2 捕获 —— helper 现在会复查槽内旧值是否失效并覆盖。 */
    log_line("[FONT] using D2-captured font only (no StaticLoadObject)\n");

    /* DumpText：打开日志文件并起收集线程（学习参考项目的未命中收集） */
    {
        char exe[MAX_PATH] = ".";
        HMODULE self = GetModuleHandleA(NULL);
        if (self) {
            GetModuleFileNameA(self, exe, sizeof(exe));
            char *slash = strrchr(exe, '\\');
            if (slash) *slash = 0;
        }
        dump_open(exe);
    }

    CreateThread(NULL, 0, gbk_log_thread, NULL, 0, NULL);
    CreateThread(NULL, 0, d3_log_thread, NULL, 0, NULL);
    CreateThread(NULL, 0, canvas_probe_thread, NULL, 0, NULL);
    if (g_dump_fp) CreateThread(NULL, 0, dump_thread, NULL, 0, NULL);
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

        /* ★ "wb" 而非 "ab"：每次启动覆盖重写。
           追加模式会让多次会话混在同一文件里，无法判断某条诊断属于哪次启动
           （2026-11-02 曾因此把一份日志误读成三次启动）。 */
        g_log = fopen(logpath, "wb");
        log_line("[D1] DllMain attach pid=%lu t=%lu (module=winmm proxy)\n",
                 (unsigned long)GetCurrentProcessId(), (unsigned long)GetTickCount());

        /* ★ Language=int -> chs：引擎读配置之前改写，确保加载中文本地化 */
        force_language_chs();

        resolve_real_winmm();
        CreateThread(NULL, 0, hook_thread, NULL, 0, NULL);
    }
    else if (reason == DLL_PROCESS_DETACH) {
        if (orig_WrappedPrint && GetModuleHandleA("Engine.dll")) {
            MH_DisableHook((LPVOID)((char *)GetModuleHandleA("Engine.dll") + ENGINE_RVA_WRAPPEDPRINT));
            MH_Uninitialize();
        }
        if (g_log) { log_line("[D1] DllMain detach\n"); fclose(g_log); g_log = NULL; }
    }
    return TRUE;
}