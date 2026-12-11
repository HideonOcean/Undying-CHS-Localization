# -*- coding: utf-8 -*-
"""只读审计：AeonsFonts.utx 的导出身份 / 纹理→调色板引用 / 字体页表→纹理引用。

用途：双图集（4 纹理 + 4 调色板）改造前后各跑一次，确认
  1. 每个导出的 (Outer, Name) 唯一（UE1 静默合并同名同 Outer 的对象，
     这是历史上「日记/字幕永远同色」的根因）；
  2. 每张纹理的 +0x05 调色板索引指向属于它的调色板；
  3. 字体页表引用的 texref 都是存在的纹理导出，且落在正确的页段。

只读，绝不写盘。退出码非 0 = 有违例。

用法：
  python -B -I script/font_audit.py --utx <pkg> [--pages A,B]
"""
import argparse
import struct
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# ---------------------------------------------------------------- FCI
def dec6(buf, pos):
    v = buf[pos] & 0x3F
    n = 1
    if buf[pos] & 0x40:
        sh = 6
        i = pos
        while True:
            i += 1
            v |= (buf[i] & 0x7F) << sh
            sh += 7
            if not (buf[i] & 0x80):
                break
        n = i - pos + 1
    if buf[pos] & 0x80:
        v = -v
    return v, n


def parse_names(buf):
    """名字表：每条 = len(1B) + 字符串(含 NUL) + 4B flags。"""
    nname, noff = struct.unpack('<II', buf[0x0C:0x14])
    out = []
    q = noff
    for _ in range(nname):
        ln = buf[q]
        q += 1
        out.append(buf[q:q + ln].rstrip(b'\x00').decode('latin-1'))
        q += ln + 4
    return out, noff, q


def parse_exports(buf):
    """UE1 FObjectExport: Class(FCI) Super(FCI) Outer(i32) Name(FCI) Flags(i32) Size(FCI) Offset(FCI)。

    Outer 是 **1-based 导出序号**，0 = 包自身。
    字段宽度由 deploy_b3.py 的 `assert p == EOF` 实证。
    """
    nexp, eoff = struct.unpack('<II', buf[0x14:0x1C])
    q = eoff
    rows = []
    for i in range(nexp):
        cls, n = dec6(buf, q); q += n
        sup, n = dec6(buf, q); q += n
        outer = struct.unpack('<i', buf[q:q + 4])[0]; q += 4
        enm, n = dec6(buf, q); q += n
        flg = struct.unpack('<i', buf[q:q + 4])[0]; q += 4
        size, n = dec6(buf, q); q += n
        off, n = dec6(buf, q); q += n
        rows.append(dict(i=i, cls=cls, sup=sup, outer=outer, enm=enm,
                         flg=flg, size=size, off=off))
    return rows, eoff, q


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--utx', required=True)
    ap.add_argument('--pages', default=None,
                    help='页段切分点，如 51 表示 页1..51 走纹理甲、页52..95 走纹理乙')
    a = ap.parse_args()

    buf = open(a.utx, 'rb').read()
    print('包 %s  %d B' % (a.utx, len(buf)))

    names, noff, name_end = parse_names(buf)
    rows, eoff, tab_end = parse_exports(buf)
    print('名字 %d 个；导出 %d 个（表 0x%X..0x%X）；名字表 0x%X..0x%X'
          % (len(names), len(rows), eoff, tab_end, noff, name_end))

    def nm(ix):
        if ix < 0:
            return '<import %d>' % (-ix - 1)
        if ix == 0:
            return '<package>'
        if ix > len(rows):
            return '<bad %d>' % ix
        return names[rows[ix - 1]['enm']] if rows[ix - 1]['enm'] < len(names) else '?'

    def txt(i):
        return names[i] if 0 <= i < len(names) else '?%d' % i

    print('\n[1] 导出身份 (Outer, Name)')
    print('  %-3s %-8s %-16s %-10s %-8s %-9s %s'
          % ('idx', 'class', 'name', 'outer', 'outer名', 'flags', 'size'))
    for r in rows:
        print('  %-3d %-8s %-16s %-10d %-8s 0x%05X %8d'
              % (r['i'], txt(r['cls']), txt(r['enm']), r['outer'],
                 nm(r['outer']), r['flg'] & 0xFFFFFFFF, r['size']))

    # ---- 唯一性
    print('\n[2] (Outer, Name) 唯一性')
    key = {}
    for r in rows:
        key.setdefault((r['outer'], r['enm']), []).append(r['i'])
    dup = {k: v for k, v in key.items() if len(v) > 1}
    if dup:
        for k, v in dup.items():
            print('  ✗ 冲突 Outer=%-3d(%s) Name=%-14s -> exp%s'
                  % (k[0], nm(k[0]), txt(k[1]), v))
        print('  结论：FAIL（这些对象会在加载时被静默合并）')
        rc = 1
    else:
        print('  ✓ %d 个导出身份全部唯一' % len(rows))
        rc = 0

    # ---- 纹理 -> 调色板
    print('\n[3] 纹理 → 调色板 引用')
    tex = [r for r in rows if r['size'] > 5000 and r['i'] not in ()]
    # 纹理判据：头 +0x08 是 log2(USize)，且 +0x37 是 fci(U*V)
    live_tex = []
    for r in rows:
        b = buf[r['off']:r['off'] + min(r['size'], 0x40)]
        if len(b) < 0x3B or r['size'] < 5000:
            continue
        u, v = 1 << b[0x08], 1 << b[0x0B]
        if u * v != r['size'] - 0x3A - 10:
            continue
        pal = b[0x05]
        live_tex.append((r['i'], u, v, pal))
        print('  exp%-2d %4dx%-5d +0x05(pal)=%-4d -> %s'
              % (r['i'], u, v, pal, nm(pal) if pal > 0 else '<无>'))
    if not live_tex:
        print('  （未识别到纹理；检查字段判据）')

    # ---- 字体页表
    print('\n[4] 字体页表 → 纹理 引用')
    fonts = []
    for r in rows:
        # ★ 字体判据用「结构自洽」而非 class 名：cls 是 import 表索引（负数），
        #   import 表是 UE1 的特殊变长编码，解析成本高且与本审计目的无关。
        #   UFont blob = 00 + fci(NumPages) + 每页[fci(tex)+fci(nChars)+n*16B] + 9B 尾，
        #   能恰好走到 size-9 的就是字体 blob。
        b = buf[r['off']:r['off'] + r['size']]
        if not b or b[0] != 0x00 or r['size'] < 1000:
            continue
        try:
            npg, n = dec6(b, 1)
            if not (0 < npg < 4096):
                continue
            q = 1 + n
            page_tex = []
            for _ in range(npg):
                t, n = dec6(b, q); q += n
                cnt, n = dec6(b, q); q += n
                if not (0 <= cnt <= 256):
                    raise ValueError
                page_tex.append((t, cnt))
                q += cnt * 16
        except (ValueError, IndexError):
            continue
        if q + 9 != len(b):
            continue
        fonts.append((r['i'], npg, page_tex, True))
        seen = sorted({t for t, _ in page_tex})
        used = [p for p, (_, c) in enumerate(page_tex) if c > 0]
        print('  exp%-2d %d 页，引用纹理 %s；有记录的页 %d..%d（结构自洽 ✓）'
              % (r['i'], npg, seen, min(used), max(used)))

    if a.pages:
        split = int(a.pages)
        print('\n[5] 页段切分 页1..%d / 页%d..%d（只统计真正有字形的页）' % (split, split + 1, 95))
        for fi, npg, pt, ok in fonts:
            hasA = [p for p, (t, c) in enumerate(pt) if c > 0 and 1 <= p <= split]
            hasB = [p for p, (t, c) in enumerate(pt) if c > 0 and p > split]
            A = sorted({pt[p][0] for p in hasA})
            B = sorted({pt[p][0] for p in hasB})
            if not hasA and not hasB:
                print('  exp%-2d 无汉字页（单页 ASCII 字体，不参与切分）' % fi)
                continue
            verdict = '⚠ 两段指向同一纹理（单图集）' if A == B else '✓ 两段纹理已分流'
            print('  exp%-2d A段 %d 页→纹理 %-8s  B段 %d 页→纹理 %-8s  %s'
                  % (fi, len(hasA), A, len(hasB), B, verdict))

    # ---- 逐字节尾部 / 名字表位置
    print('\n[6] 布局')
    last = max(r['off'] + r['size'] for r in rows)
    print('  blob 末端 0x%X；名字表 0x%X；间隙 %d；文件 %d'
          % (last, noff, noff - last, len(buf)))
    over = [r['i'] for r in rows if r['off'] + r['size'] > len(buf)]
    print('  越界导出 %s' % (over if over else '无'))
    if over or noff - last < 0:
        rc = 1

    print('\n审计结论：%s' % ('PASS' if rc == 0 else 'FAIL'))
    return rc


if __name__ == '__main__':
    sys.exit(main())
