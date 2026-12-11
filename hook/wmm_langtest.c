/*
 * wmm_langtest.c — lang_force.h 的离线冒烟（进游戏前跑一遍，避免部署后才发现改写逻辑错）
 *
 * 用例：
 *   T1 [Engine.Engine] Language=int  (CRLF)      -> 返回 1，变 chs，其余行逐字节不变
 *   T2 [Engine.Engine] Language=Int   (LF)       -> 返回 1，变 chs，行尾仍 LF
 *   T3 [Engine.Engine] Language=chs   (CRLF)     -> 返回 0，文件原样
 *   T4 Language=fr 在别的节 [Other]              -> 返回 0，不动
 *   T5 [Engine.Engine] Language = int  (带空格)  -> 返回 1，保留 key 侧空格
 *   T6 无 [Engine.Engine] 节                      -> 返回 0
 *   T7 无行尾的末行 Language=int                  -> 返回 1，写 chs 无行尾
 *
 * 退出码 0 = 全过；非 0 = 有失败（部署门禁用）。
 */
#include <stdio.h>
#include <string.h>
#include "lang_force.h"

static int fails = 0;

static void write_file(const char *path, const char *data, size_t n)
{
    FILE *f = fopen(path, "wb");
    if (!f) { printf("  无法写 %s\n", path); fails++; return; }
    fwrite(data, 1, n, f);
    fclose(f);
}

static char *read_file(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *b = (char *)malloc((size_t)sz + 1);
    if (!b) { fclose(f); return NULL; }
    *n = fread(b, 1, (size_t)sz, f);
    b[*n] = 0;
    fclose(f);
    return b;
}

static void check_int(const char *name, int got, int want)
{
    if (got == want) printf("  ✓ %-24s rc=%d\n", name, got);
    else { printf("  ✗ %-24s rc=%d want=%d\n", name, got, want); fails++; }
}

static void check_bytes(const char *name, const char *buf, size_t n,
                        const char *want, size_t wn)
{
    if (n == wn && memcmp(buf, want, n) == 0) printf("  ✓ %-24s content ok\n", name);
    else {
        printf("  ✗ %-24s content mismatch (n=%u wn=%u)\n", name, (unsigned)n, (unsigned)wn);
        printf("       got  %.*s\n       want %.*s\n", (int)n, buf, (int)wn, want);
        fails++;
    }
}

#define S(x) (x), strlen(x)

int main(void)
{
    const char *dir = getenv("TEMP");
    if (!dir) dir = ".";
    char path[MAX_PATH];
    wsprintfA(path, "%s\\langtest_1.ini", dir);

    /* T1: CRLF 全文件，只有 Language=int 应被改写 */
    {
        const char *src =
            "[Engine.Engine]\r\n"
            "GameRenderDevice=VulkanDrv.VulkanRenderDevice\r\n"
            "Language=int\r\n"
            "LanguageExtra=other\r\n";                      /* 同节其它键不动 */
        const char *want =
            "[Engine.Engine]\r\n"
            "GameRenderDevice=VulkanDrv.VulkanRenderDevice\r\n"
            "Language=chs\r\n"
            "LanguageExtra=other\r\n";
        write_file(path, S(src));
        check_int("T1 crlf/lang=int", lang_force_rewrite(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T1 content", b, n, want, strlen(want));
        free(b);
    }

    /* T2: LF、值大写 */
    {
        const char *src = "[Engine.Engine]\nLanguage=INT\nConsole=Aeons.AeonsConsole\n";
        const char *want = "[Engine.Engine]\nLanguage=chs\nConsole=Aeons.AeonsConsole\n";
        write_file(path, S(src));
        check_int("T2 lf/lang=INT", lang_force_rewrite(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T2 content", b, n, want, strlen(want));
        free(b);
    }

    /* T3: 已是 chs → 0 且原样 */
    {
        const char *src = "[Engine.Engine]\r\nLanguage=chs\r\n";
        write_file(path, S(src));
        check_int("T3 already chs", lang_force_rewrite(path), 0);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T3 content", b, n, src, strlen(src));
        free(b);
    }

    /* T4: 别的节里的 Language 不动 */
    {
        const char *src = "[Other]\r\nLanguage=fr\r\n";
        write_file(path, S(src));
        check_int("T4 other section", lang_force_rewrite(path), 0);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T4 content", b, n, src, strlen(src));
        free(b);
    }

    /* T5: key 与 '=' 之间有空格 */
    {
        const char *src = "[Engine.Engine]\r\nLanguage = int\r\nX=1\r\n";
        const char *want = "[Engine.Engine]\r\nLanguage = chs\r\nX=1\r\n";
        write_file(path, S(src));
        check_int("T5 spaced key", lang_force_rewrite(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T5 content", b, n, want, strlen(want));
        free(b);
    }

    /* T6: 没有 [Engine.Engine] */
    {
        const char *src = "[FirstRun]\r\nLangId=4\r\n";
        write_file(path, S(src));
        check_int("T6 no engine sec", lang_force_rewrite(path), 0);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T6 content", b, n, src, strlen(src));
        free(b);
    }

    /* T7: 末行无行尾 */
    {
        const char *src = "[Engine.Engine]\r\nGameRenderDevice=X\r\nLanguage=int";
        const char *want = "[Engine.Engine]\r\nGameRenderDevice=X\r\nLanguage=chs";
        write_file(path, S(src));
        check_int("T7 no EOL", lang_force_rewrite(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T7 content", b, n, want, strlen(want));
        free(b);
    }

    /* T8: 只读属性也能改写 */
    {
        const char *src = "[Engine.Engine]\r\nLanguage=int\r\n";
        const char *want = "[Engine.Engine]\r\nLanguage=chs\r\n";
        write_file(path, S(src));
        SetFileAttributesA(path, FILE_ATTRIBUTE_READONLY);
        check_int("T8 readonly", lang_force_rewrite(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T8 content", b, n, want, strlen(want));
        free(b);
    }

    /* T9: RenewalSettings SmallFont -> AeonsFonts.CJKSmall（标题字体）*/
    {
        const char *src =
            "[Engine.RenewalConfig]\r\n"
            "SmallFont=Comic.Comic10\r\n"
            "JournalFont=AeonsFonts.Dauphin16_Skinny\r\n";
        const char *want =
            "[Engine.RenewalConfig]\r\n"
            "SmallFont=AeonsFonts.CJKSmall\r\n"
            "JournalFont=AeonsFonts.Dauphin16_Skinny\r\n";
        write_file(path, S(src));
        check_int("T9 smallfont", lang_force_rewrite_smallfont(path), 1);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T9 content", b, n, want, strlen(want));
        free(b);
        /* 已改后再跑应为 0（幂等） */
        check_int("T9 idempotent", lang_force_rewrite_smallfont(path), 0);
    }
    /* T10: SmallFont 已是目标值 -> 0 原样 */
    {
        const char *src = "[Engine.RenewalConfig]\r\nSmallFont=AeonsFonts.CJKSmall\r\n";
        write_file(path, S(src));
        check_int("T10 already cjk", lang_force_rewrite_smallfont(path), 0);
        size_t n = 0; char *b = read_file(path, &n);
        check_bytes("T10 content", b, n, src, strlen(src));
        free(b);
    }

    /* T11: JournalFont（正文）-> Dauphin16_Skinny：断言改写触发 + 值就以目标值开头 */
    {
        const char *src = "[Engine.RenewalConfig]\r\nJournalFont=X\r\nSmallFont=Y\r\n";
        write_file(path, S(src));
        check_int("T11 journalfont", lang_force_rewrite_journalfont(path), 1);
        size_t n = 0; char *gotb = read_file(path, &n);
        const char *hit = strstr(gotb, "JournalFont=AeonsFonts.Dauphin16_Skinny");
        const char *tail = strstr(gotb, "SmallFont=Y");
        if (hit && tail) printf("  ✓ T11 content prefix ok\n");
        else { printf("  ✗ T11 content missing JournalFont target\n"); fails++; }
        free(gotb);
    }

    DeleteFileA(path);
    printf(fails ? "\nlangtest FAIL (%d)\n" : "\nlangtest PASS\n", fails);
    return fails ? 1 : 0;
}