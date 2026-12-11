# -*- coding: utf-8 -*-
"""给中文日记正文注入断行标记（` &n `），修复「日记截断 / 空白 / 无限翻页」。

为什么需要
----------
`JournalEntry.GetLine()` 的自动换行只认 **ASCII 空格**：
    if (Mid(Source,i,1) != " ") FoundWord = true;
    else if (FoundWord) { LastGoodEnd = i; FoundWord = false; }
    ... 宽度超限后：Line = Left(Source, LastGoodEnd);
中文没有空格 → LastGoodEnd 恒 0 → `Left(Source,0)` 返回空串
→ FillQuad 立即 break → CharOffsets 不前进 → NumPages++ 无限增长。

为什么用 ` &n ` 而不是裸空格
---------------------------
`GetLine` 走 '&' 分支返回 `Left(Source, i+2)`，**包含 `&n` 与它前面的空格**；
而走"超宽"分支返回的行**不含**尾部空格。
`FillQuad` 用 `Len(QuadString)` 累计消费量切下一段 —— 若空格不计入，
跨 quad 偏移会漂移，最终切进半个 GBK 对 → 空行 → break
（表现为「正文写到一半截断 + 翻页无内容」）。用 `&n` 让每行自带终止符。

为什么必须"整条拼接后再切"
--------------------------
引擎的 `PostBeginPlay` 把 `Lines[0..]` **首尾相连**成一条 Text。
若逐条 `Lines[i]` 单独注行，条与条的接缝处会出现超长无断点串
（例：`Lines[0]` 尾剩 11 字 + `Lines[1]` 头 14 字 = 25 字无断点）。
所以先把整条日记拼起来注行，再按 `&n` 边界切回若干个 `Lines[i]`（每个 ≤500 B）。

用法：
  python -B -I script/journal_wrap.py --chs <path> [--dry] [--per 14] [--maxb 500]
"""
import argparse
import re
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# `~ P` 已按术语表译为署名 `~ 帕仔`（2026-11-03）：两者都要作为整体保护，
# 否则换行会把「~」和「帕仔」拆到两行。
TOKEN_RE = re.compile(r'&i\s*[^&]*?\s*&i|&[A-Za-z]|~\s*(?:[A-Za-z]|帕仔)|&\d+')


def wrap_text(s, per):
    """每 per 个显示字符插 ` &n `；已有标记整体跳过、不计入。"""
    out, cnt, i, n = [], 0, 0, len(s)
    while i < n:
        m = TOKEN_RE.match(s, i)
        if m:
            out.append(m.group(0))
            i = m.end()
            cnt = 0
            continue
        ch = s[i]
        out.append(ch)
        i += 1
        if ch == ' ':
            continue
        cnt += 1
        if cnt >= per:
            out.append(' &n ')
            cnt = 0
    return ''.join(out)


def chunk_by_n(s, maxb):
    """按 `&n` 边界贪心打包成每段 ≤maxb 字节（不切断 GBK 对）。"""
    # 先切成以 &n 结尾的小片
    parts, pos = [], 0
    for m in re.finditer(r'&n\s*', s):
        parts.append(s[pos:m.end()])
        pos = m.end()
    if pos < len(s):
        parts.append(s[pos:])

    chunks, cur = [], ''
    for p in parts:
        if cur and len((cur + p).encode('gbk')) > maxb:
            chunks.append(cur)
            cur = p
        else:
            cur += p
    if cur:
        chunks.append(cur)

    # 极端情况：单片自身就超限 → 按字符硬切（不切 GBK 对）
    out = []
    for c in chunks:
        while len(c.encode('gbk')) > maxb:
            k = len(c)
            while k > 0 and len(c[:k].encode('gbk')) > maxb:
                k -= 1
            if k == 0:
                break
            out.append(c[:k])
            c = c[k:]
        if c:
            out.append(c)
    return [x for x in out if x.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--chs', required=True)
    ap.add_argument('--per', type=int, default=14)
    ap.add_argument('--maxb', type=int, default=500)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    raw = open(a.chs, 'rb').read()
    lines = raw.decode('gbk').splitlines(keepends=True)

    # 先读出每条日记的 Lines[0..] 与是否有 Title=，并记住它们在文件里的行号
    # ★ 2026-11-03：日记节命名**不统一**（JE_Flight 有下划线、JEONE01HISTORY /
    #   JEMAN04PLAYROOM / PAPMAN01AARON 无下划线）。书页判据改用
    #   「有 Title= **且** 有 Lines[」——这是所有 92 个日记页的**唯一**共同特征，
    #   与 Canvas 文本（HUD/屏幕消息）彻底区分（后者无 Title+Lines）。
    cur = None
    entries = {}      # section -> [(line_idx, key, value)]
    sec_title = set()
    for idx, line in enumerate(lines):
        s = line.rstrip('\r\n')
        st = s.strip()
        if st.startswith('[') and st.endswith(']'):
            cur = st[1:-1]
            continue
        if not cur:
            continue
        if '=' not in s or st.startswith(';') or st.startswith('//'):
            continue
        k, v = s.split('=', 1)
        kk = k.strip()
        if kk == 'Title':
            sec_title.add(cur)
        if kk.startswith('Lines['):
            entries.setdefault(cur, []).append((idx, k, v))

    # ★ Objectives 页：ObjectivesEntry.Text 由 [AeonsPlayer].ObjectivesText[n] 拼接
    #   （BookJournal.UpdateObjectives 用 " &n &n " 连接）。单条目标文本若超过行宽
    #   （235px/18px≈13字，安全=12字），GetLine 在到达任何空格/&n 前就超宽退出，
    #   LastGoodEnd=0 → 空行 → Objectives 页空白 + 无限翻页。故对超长目标正文
    #   在每 per 字处插 ` &n `（id 前缀 `\d+,` 保留不动）。
    obj_rows = []
    for idx, line in enumerate(lines):
        s = line.rstrip('\r\n')
        st = s.strip()
        if 'AeonsPlayer' not in st and 'ObjectivesText[' not in s:
            continue
        if '=' not in s or st.startswith(';') or st.startswith('//'):
            continue
        k, v = s.split('=', 1)
        if not re.match(r'ObjectivesText\[\d+\]', k.strip()):
            continue
        obj_rows.append((idx, k.strip(), v))
    obj_n = 0
    for idx, k, v in obj_rows:
        body = v
        prefix = ''
        if ',' in v:
            prefix, body = v.split(',', 1)
            prefix = prefix + ','
        wrapped = wrap_text(body, a.per)
        if wrapped != body:
            s = lines[idx].rstrip('\r\n')
            eol = lines[idx][len(s):]
            lines[idx] = k + '=' + prefix + wrapped + eol
            obj_n += 1
    if obj_n:
        print('ObjectivesText 断行注入 %d 条' % obj_n)

    # ★ 处理范围：所有「书页」日记节（FillQuad 渲染，需要 GetLine 断行）。
    #   判据 = 有 Title= 且有 Lines[（92 个日记页全满足；Canvas 文本没有）。
    #   旧判据 `sec.startswith('JE_')` 只命中带下划线的 JE_Flight 一类，
    #   漏掉 JEONE01HISTORY / JEMAN04PLAYROOM / PAPMAN01AARON 等 ——
    #   正是「日记空白 + 无限翻页」复现（2026-11-03）。
    #   保留 journalart / ~ P 作双保险（都只出现于书页）。
    def is_book_section(sec, rows):
        if sec in sec_title and rows:
            return True
        joined = ''.join(v for _, _, v in rows)
        return (('journalart' in joined) or ('~ P' in joined) or ('~P' in joined)
                or ('~ 帕仔' in joined))

    total_rewritten = 0
    for sec, rows in entries.items():
        if not is_book_section(sec, rows):
            continue
        rows.sort(key=lambda t: int(t[1][6:-1]))
        joined = ''.join(v for _, _, v in rows)
        wrapped = wrap_text(joined, a.per)
        chunks = chunk_by_n(wrapped, a.maxb)
        if len(chunks) > 150:
            print('★[%s] 需要 %d 段 > MAX_LINES(150)，跳过' % (sec, len(chunks)))
            continue
        # 写回：前 N 段覆盖原 Lines[0..N-1]（超出的原键置空 => 截断拼接）
        oldn = len(rows)
        for j, (li, k, v) in enumerate(rows):
            newv = chunks[j] if j < len(chunks) else ''
            s = lines[li].rstrip('\r\n')
            eol = lines[li][len(s):]
            lines[li] = k + '=' + newv + eol
        # 若段数比原来多，需要新增键（极少见）：追加在该节末尾
        if len(chunks) > oldn:
            last_li = rows[-1][0]
            s = lines[last_li].rstrip('\r\n')
            eol = lines[last_li][len(s):]
            extra = []
            for j in range(oldn, len(chunks)):
                extra.append('Lines[%d]=%s\r\n' % (j, chunks[j]))
            lines[last_li] = lines[last_li].rstrip('\r\n') + '\r\n' + ''.join(extra)
        total_rewritten += 1

    print('JE_ 日记改写 %d 条' % total_rewritten)
    # 校验字节上限
    bad = []
    for line in lines:
        s = line.rstrip('\r\n')
        if s.strip().startswith('Lines[') and '=' in s:
            k, v = s.split('=', 1)
            if len(v.encode('gbk')) > 500:
                bad.append((k, len(v.encode('gbk'))))
    if bad:
        print('★ 超 500B：%s' % bad[:5])

    out = ''.join(lines)
    if a.dry:
        print('dry-run，未写盘')
        return
    open(a.chs, 'wb').write(out.encode('gbk'))
    print('写入 %s' % a.chs)


if __name__ == '__main__':
    main()
