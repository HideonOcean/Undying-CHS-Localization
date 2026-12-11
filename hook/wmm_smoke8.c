/* wmm_smoke8.c — D3b 引擎补丁冒烟（Engine.dll 五窗口 + EngineRenewal.dll 一窗口）
 *
 * 断言（读回内存）：
 *   Engine.dll：
 *     D2  execDrawText      RVA 0x0D9ED2  65 B -> E9 + NOP
 *     D2  execTextSize      RVA 0x0DAD25  60 B -> E9 + NOP
 *     D3  WrappedPrint/量宽 RVA 0x064464  20 B -> E9 + NOP
 *     D3  WrappedPrint/绘制 RVA 0x064720  20 B -> E9 + NOP
 *     D3  Canvas/TextSize   RVA 0x0666A0  17 B -> E9 + NOP
 *   EngineRenewal.dll：
 *     D3b UCanvasNew/取字   RVA 0x1FF41   6 B -> E9 + NOP
 *   并校验 helper 的两个续点跳板已被填成 base+0x1FFB5 / base+0x1FF47。
 *
 * 使用 temp\mkfake_d3.py 生成的假 Engine.dll 与 temp\mkfake_d3b.py 生成的假
 * EngineRenewal.dll（两段原文都已写入）。
 */
#include <windows.h>
#include <stdio.h>

/* asm 侧跳板槽（gbk_patch.S 的 .data）—— 在 winmm.dll 里，必须运行时取址 */


static int check(const unsigned char *p, int n, const char *name)
{
    int i;
    printf("%-18s @%p n=%2d: ", name, (const void *)p, n);
    for (i = 0; i < (n < 10 ? n : 10); i++) printf("%02X ", p[i]);
    printf("| last %02X\n", p[n - 1]);
    if (p[0] != 0xE9) { printf("FAIL: %s not patched\n", name); return 0; }
    for (i = 5; i < n; i++)
        if (p[i] != 0x90) { printf("FAIL: %s NOP at %d\n", name, i); return 0; }
    return 1;
}

int main(void)
{
    HMODULE e, r;
    int ok = 1;

    r = LoadLibraryA("EngineRenewal.dll");
    printf("renewal=%p err=%lu\n", (void *)r, (unsigned long)GetLastError());
    e = LoadLibraryA("Engine.dll");
    printf("engine =%p err=%lu\n", (void *)e, (unsigned long)GetLastError());
    if (!e || !r) return 2;

    HMODULE m = LoadLibraryA("winmm.dll");
    printf("proxy  =%p\n", (void *)m);
    if (!m) return 1;

    Sleep(6000);   /* hook_thread: 解析 + MH + 五段 Engine 补丁 + EngineRenewal 补丁 */

    {
        const unsigned char *b = (const unsigned char *)e;
        const unsigned char *q = (const unsigned char *)r;
        ok &= check(b + 0x0D9ED2u, 65, "ST::DrawText");
        ok &= check(b + 0x0DAD25u, 60, "ST::TextSize");
        ok &= check(b + 0x064464u, 20, "WP/measure");
        ok &= check(b + 0x064720u, 20, "WP/draw");
        ok &= check(b + 0x0666A0u, 17, "Canvas/TextSize");
        ok &= check(q + 0x1FF41u, 6,  "UCanvasNew/takechar");
        ok &= check(q + 0x20C80u, 11, "UCanvasNew/textsize");
    }

    /* 续点跳板：asm 里两个槽必须等于 base+0x1FFB5 / base+0x1FF47 */
    {
        /* 跳板槽在 winmm.dll 的 .data 里且未导出 —— 从 helper 机器码反查：
           helper 末尾有 `FF 25 <abs32>`（jmp *slot），那 4 字节就是槽地址。 */
        unsigned long want_gbk = (unsigned long)r + 0x1FFB5u;
        unsigned long want_1b  = (unsigned long)r + 0x1FF47u;
        /* helper 地址直接由补丁点反解：0x1FF41 处是 E9 rel32 */
        const unsigned char *patch = (const unsigned char *)r + 0x1FF41u;
        const unsigned char *h = (const unsigned char *)(0);
        (void)GetProcAddress(m, "gbk_helper_wrpnew");
        if (patch[0] == 0xE9)
            h = patch + 5 + *(const long *)(patch + 1);
        printf("helper=%p\n", (const void *)h);
        if (!h) { printf("FAIL: gbk_helper_wrpnew not exported\n"); ok = 0; }
        else {
            unsigned long got_gbk = 0, got_1b = 0;
            int i;
            for (i = 0; i + 6 < 0x600; i++) {
                if (h[i] == 0xFF && h[i + 1] == 0x25) {
                    unsigned long slot = *(const unsigned long *)(h + i + 2);
                    unsigned long v;
                    if (!slot) continue;
                    v = *(volatile unsigned long *)slot;
                    if (v == want_gbk) got_gbk = v;
                    else if (v == want_1b) got_1b = v;
                    printf("  jmp *slot @%p -> slot=%p value=%08lX\n",
                           (const void *)(h + i), (void *)slot, v);
                }
            }
            printf("jump slots: gbk=%08lX want %08lX | 1b=%08lX want %08lX\n",
                   got_gbk, want_gbk, got_1b, want_1b);
            if (got_gbk != want_gbk || got_1b != want_1b) {
                printf("FAIL: D3b jump slots not armed\n");
                ok = 0;
            }
        }
    }

    /* D3c: execTextSize 跳板槽 */
    {
        unsigned long want_c8b = (unsigned long)r + 0x20C8Bu;
        unsigned long want_cd1 = (unsigned long)r + 0x20CD1u;
        unsigned long want_d85 = (unsigned long)r + 0x20D85u;
        unsigned long got_c8b = 0, got_cd1 = 0, got_d85 = 0;
        const unsigned char *t = (const unsigned char *)r + 0x20C80u;
        printf("ts helper=%s\n", t[0] == 0xE9 ? "patched" : "NOT PATCHED");
        if (t[0] == 0xE9) {
            const unsigned char *th = t + 5 + *(const long *)(t + 1);
            int k;
            for (k = 0; k + 6 < 0x120; k++) {
                if (th[k] == 0xFF && th[k + 1] == 0x25) {
                    unsigned long slot = *(const unsigned long *)(th + k + 2);
                    unsigned long v;
                    if (!slot) continue;
                    v = *(volatile unsigned long *)slot;
                    if (v == want_c8b) got_c8b = v;
                    else if (v == want_cd1) got_cd1 = v;
                    else if (v == want_d85) got_d85 = v;
                }
            }
        }
        printf("ts slots:  1b=%08lX want %08lX | cjk=%08lX want %08lX | end=%08lX want %08lX\n",
               got_c8b, want_c8b, got_cd1, want_cd1, got_d85, want_d85);
        if (got_c8b != want_c8b || got_cd1 != want_cd1 || got_d85 != want_d85) {
            printf("FAIL: D3c jump slots not armed\n");
            ok = 0;
        }
    }

    printf("%s\n", ok ? "PATCH READBACK OK" : "PATCH READBACK FAILED");

    {
        FILE *f = fopen("CBU_Hide0n0cean_CHS.log", "rb");
        if (f) {
            static char buf[32768];
            size_t n = fread(buf, 1, sizeof(buf) - 1, f);
            char *line;
            buf[n] = 0;
            fclose(f);
            printf("--- CBU_Hide0n0cean_CHS.log (patch lines) ---\n");
            line = strtok(buf, "\n");
            while (line) {
                if (strstr(line, "[D2]") || strstr(line, "[D3]"))
                    printf("%s\n", line);
                line = strtok(NULL, "\n");
            }
        } else printf("no CBU_Hide0n0cean_CHS.log in cwd\n");
    }
    return ok ? 0 : 3;
}
