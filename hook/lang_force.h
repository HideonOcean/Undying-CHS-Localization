/*
 * lang_force.h — System.ini `[Engine.Engine] Language=` 强制 chs（2026-11-03）
 *
 * 需求：汉化补丁启动时把 <exe>\System.ini 的 `Language=int` 改写为 `chs`，
 *       让中文本地化 *.chs 真正被加载。winmm 代理与 ASI 共用本实现
 *       （单一来源，改动一处、两处同步）。
 *
 * 只改值：保留键名、行尾（\r\n / \n）与其余行；已是 chs 不改、不写盘。
 *
 * 接口（无日志依赖，便于宿主/测试各自记录）：
 *   lang_force_rewrite(path)  -> 0 未改  1 已改并写盘  -1 出错
 *   lang_force(path_dir?)     -> 由宿主给出 System.ini 完整路径的便捷封装在宿主侧
 */
#ifndef LANG_FORCE_H
#define LANG_FORCE_H

#include <windows.h>
#include <stdlib.h>
#include <string.h>

static int lang_force_ci_eq(const char *s, size_t n, const char *lit)
{
    size_t i;
    for (i = 0; i < n && lit[i]; i++) {
        unsigned char a = (unsigned char)s[i], b = (unsigned char)lit[i];
        if (a >= 'a' && a <= 'z') a -= 'a' - 'A';
        if (b >= 'a' && b <= 'z') b -= 'a' - 'A';
        if (a != b) return 0;
    }
    return lit[i] == 0;
}

/* 通用：把 <path> 里 `[sec]` 节的 `key` 值改为 want。返回 0/1/-1。 */
static int lang_force_rewrite_cfg(const char *path,
                                  const char *sec, size_t keylen,
                                  const char *key, const char *want,
                                  size_t want_len)
{
    HANDLE h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return -1;
    DWORD sz = GetFileSize(h, NULL);
    if (sz == 0 || sz > (1u << 20)) { CloseHandle(h); return -1; }

    char *buf = (char *)malloc((size_t)sz + 1);
    if (!buf) { CloseHandle(h); return -1; }
    DWORD rd = 0;
    if (!ReadFile(h, buf, sz, &rd, NULL) || rd != sz) {
        free(buf); CloseHandle(h); return -1;
    }
    CloseHandle(h);

    /* 逐行输出到独立 out 缓冲（支持行长变化：dst/src 不同步，绝不复写未读区）。
       out 容量给足 sz*2+256；改写只会让个别行变长，不会超过此界。 */
    size_t out_cap = (size_t)sz * 2 + 256;
    char *out = (char *)malloc(out_cap);
    if (!out) { free(buf); return -1; }
    int in_engine = 0, changed = 0;
    size_t src = 0, dst = 0;
    while (src < (size_t)sz) {
        const char *cur = buf + src;
        char *nl = (char *)memchr(cur, '\n', (size_t)sz - src);
        size_t llen = nl ? (size_t)(nl - cur) : (size_t)sz - src;
        size_t oline = llen + (nl ? 1u : 0u);

        size_t vis = llen;
        if (vis && cur[vis - 1] == '\r') vis--;

        int rewritten = 0;
        if (vis >= 2 && cur[0] == '[' && cur[vis - 1] == ']') {
            in_engine = lang_force_ci_eq(cur + 1, vis - 2, sec);
        } else if (in_engine && vis) {
            const char *eq = (const char *)memchr(cur, '=', vis);
            if (eq) {
                size_t klen = (size_t)(eq - cur);
                while (klen && (cur[klen - 1] == ' ' || cur[klen - 1] == '\t')) klen--;
                if (klen == keylen && lang_force_ci_eq(cur, klen, key)) {
                    const char *val = eq + 1;
                    size_t vlen = (size_t)(cur + vis - val);
                    while (vlen && (*val == ' ' || *val == '\t')) { val++; vlen--; }
                    if (!(vlen == want_len && lang_force_ci_eq(val, want_len, want))) {
                        /* 重写：key + '=' + （'=' 原有空白）+ want + 原行尾（含 \r\n / \n / 无）。 */
                        size_t keyend = (size_t)(val - cur);
                        memcpy(out + dst, cur, keyend);
                        memcpy(out + dst + keyend, want, want_len);
                        size_t adv = keyend + want_len;
                        if (cur[vis] == '\r') { memcpy(out + dst + adv, "\r\n", 2); adv += 2; }
                        else if (nl) { out[dst + adv] = '\n'; adv += 1; }
                        dst += adv;
                        src += oline;
                        changed = 1;
                        rewritten = 1;
                    }
                }
            }
        }

        if (!rewritten) {
            memcpy(out + dst, cur, oline);
            dst += oline;
            src += oline;
        }
        if (dst > out_cap) break;   /* 防御：不应发生，容量 2x+256 已覆盖 */
    }
    free(buf);

    if (!changed) { free(out); return 0; }

    DWORD attr = GetFileAttributesA(path);
    if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_READONLY))
        SetFileAttributesA(path, attr & ~FILE_ATTRIBUTE_READONLY);

    h = CreateFileA(path, GENERIC_WRITE, 0, NULL,
                    OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) { free(out); return -1; }
    DWORD wr = 0;
    BOOL ok = WriteFile(h, out, (DWORD)dst, &wr, NULL);
    CloseHandle(h);
    free(out);
    return (ok && wr == (DWORD)dst) ? 1 : -1;
}

/* System.ini `[Engine.Engine] Language` -> chs */
static int lang_force_rewrite(const char *path)
{
    return lang_force_rewrite_cfg(path, "Engine.Engine", 8, "Language",
                                  "chs", 3);
}

/* RenewalSettings.ini `[Engine.RenewalConfig]* 强制 CHS 所需字体位（2026-11-04）：
   - SmallFont   -> AeonsFonts.CJKSmall   （标题用；重装/默认会回退成 Comic10 → 中文标题消失）
   - JournalFont -> AeonsFonts.Dauphin16_Skinny （正文用；被改/未指对 → 正文崩）
   只强锁这两个 CHS 必需的位；其余（LargeFont/MediumFont/HudScale/bGore 等）留给玩家自定，
   故本补丁**不随包发布 RenewalSettings.ini**（避免覆盖玩家设置）。 */
static int lang_force_rewrite_smallfont(const char *path)
{
    return lang_force_rewrite_cfg(path, "Engine.RenewalConfig", 9,
                                  "SmallFont", "AeonsFonts.CJKSmall", 19);
}

static int lang_force_rewrite_journalfont(const char *path)
{
    return lang_force_rewrite_cfg(path, "Engine.RenewalConfig", 11,
                                  "JournalFont", "AeonsFonts.Dauphin16_Skinny", 27);
}

#endif /* LANG_FORCE_H */