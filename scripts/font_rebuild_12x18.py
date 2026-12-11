# -*- coding: utf-8 -*-
"""字库重建 · 单图集 12x18 / 双图集 16x22（512x1024 纹理，页 0..95 全真实页）。

约束推算
--------
UE1 UTexture 头部 +0x37 是 fci(USize*VSize)，必须保持 **3 字节**，
故 USize*VSize <= 1048575（512x1024 = 524288，fci 仍 3 字节，头长恒 0x3A）。
1024x1024 = 1048576 会变 4 字节，撑开 0x3A 头部 → 结构破坏，不可用。
**这正是「页段 A/B 仍要分」的原因：不能用一张大图，只能用两张 512x1024。**

容量
----
单图集 12x18：42 列 x 56 行 = 2352 格，装 2065 字有余，但 12px 笔画偏细。
双图集 16x22：32 列 x 46 行 = 1472 格/张，2065 字装不下 → 按 GBK 页号切两段。
    实测最均衡切分 = 页 1..51（1074 字）/ 页 52..95（991 字），余量 398/481。

双色（与页段无关）
------------------
日志实证 D2=026b6bd0 / D3b=026b67c0 是两个不同 UFont。
颜色由「字体对象 → 页表 texref → 纹理 → +0x05 调色板」承载：
    exp0  Dauphin16_Skinny (日记) : 页1..51 -> 棕A exp19 ; 页52..95 -> 棕B exp23
    exp12 Dauphin_Grey     (字幕) : 页1..51 -> 白A exp21 ; 页52..95 -> 白B exp25
每个字体对象的两段同属一族（棕/棕、白/白），所以切页段**不改变颜色**。

★ 四张纹理必须各有唯一 (Outer, Name)：同名同 Outer 会在加载时静默合并，
  这是历史「日记/字幕永远同色」的根因。B 族用全新名 CJKTexC/CJKPalC/CJKTexD/CJKPalD，
  不能改旧名（旧名叫 Texture/Palette 且被 import 表按索引引用）。

用法：
  python -B -I script/font_rebuild_12x18.py --utx <pkg> [--dry]
  python -B -I script/font_rebuild_12x18.py --utx <pkg> --dual --gw 16 --gh 22 --fsize 16 --split 51
"""
import hashlib
import os
import struct
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))


def _arg(flag, default=None):
    if flag in sys.argv:
        return sys.argv[sys.argv.index(flag) + 1]
    return default


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UTX = _arg('--utx', os.environ.get('CBU_UTX', r'E:/Games/Clive Barkers Undying/Textures/AeonsFonts.utx'))
CHS_DIR = os.environ.get('CBU_CHS_DIR', os.path.join(ROOT, 'localization', 'txt', 'CHS', 'System'))
FONT = os.environ.get('CBU_FONT', os.path.join(ROOT, 'SourceHanSansSC-VF.ttf'))
WEIGHT = 'Regular'   # 2026-11-03 正文由 Light 改 Regular：Light 横画太细、缩放后发灰发虚（font_small 早已用 Regular）

CPP = 256
# 格子尺寸由 --gw/--gh/--fsize 指定；默认沿用 12×18 单图集。
# 双图集（--dual）时按 16×22 排版：单张 512×1024 只有 1472 格，
# 2065 字装不下，必须切页段到两张纹理。U*V 必须 ≤524288 才能让
# +0x37 的 fci 保持 3 字节（头长恒 0x3A）；1024×1024 会变 4 字节，不可用。
# ★ 默认已是**双图集 16×22**（2026-11-02 部署验证通过）。单图集保留为显式回退：
#   python -B -I script/font_rebuild_12x18.py --utx <pkg> --single
GW = int(_arg('--gw', 18))      # 正文格宽（2026-11-02 由 16 放大到 18）
GH = int(_arg('--gh', 26))      # 正文格高（16x22 -> 18x26）
FSIZE = int(_arg('--fsize', GW))       # 字号默认跟格子宽（16→16，12→12）
USIZE, VSIZE = 512, 1024
HDR = 0x3A
INK = 112
NPAGES = 96

DUAL = '--single' not in sys.argv
SPLIT = int(_arg('--split', 51))      # 双图集：页 1..SPLIT 走 A 图，SPLIT+1..95 走 B 图

BROWN = bytes([0x3a, 0x1c, 0x00, 0xff])
WHITE = bytes([0xeb, 0xeb, 0xe6, 0xff])

SKINNY, GREY = 0, 12
TEX_B, PAL_B = 18, 19          # 棕 A
TEX_W, PAL_W = 20, 21          # 白 A
# 双图集追加 4 个导出：棕 B / 白 B 各一纹理一调色板
# ★ 名字必须全新：「Texture」「Palette」已被 exp18/19 占用，且 import 表按名字索引引用，
#   改旧名会波及 import。同一 (Outer, Name) 会在加载时静默合并 —— 历史「日记字幕永远同色」的根因。
DUAL_NEW = ('CJKTexC', 'CJKPalC', 'CJKTexD', 'CJKPalD')
NAME_FLAGS = bytes([0x10, 0x00, 0x07, 0x00])

DRY = '--dry' in sys.argv


def dec6(buf, pos):
    v = buf[pos] & 0x3F; n = 1
    if buf[pos] & 0x40:
        sh = 6; i = pos
        while True:
            i += 1; v |= (buf[i] & 0x7F) << sh; sh += 7
            if not (buf[i] & 0x80): break
        n = i - pos + 1
    if buf[pos] & 0x80: v = -v
    return v, n


def fci(v):
    neg = v < 0; v = abs(v)
    out = bytearray(); b = v & 0x3F; v >>= 6
    if v:
        out.append(b | 0x40 | (0x80 if neg else 0))
        while v:
            b = v & 0x7F; v >>= 7
            out.append(b | (0x80 if v else 0))
    else:
        out.append(b | (0x80 if neg else 0))
    return bytes(out)


def export_rows(buf):
    cnt, off = struct.unpack('<II', buf[0x14:0x1C])
    p = off; rows = []
    for i in range(cnt):
        s = p
        cls, n = dec6(buf, p); p += n
        sup, n = dec6(buf, p); p += n
        grp = struct.unpack('<I', buf[p:p + 4])[0]; p += 4
        enm, n = dec6(buf, p); p += n
        flg = struct.unpack('<I', buf[p:p + 4])[0]; p += 4
        size, n = dec6(buf, p); p += n
        offv, n = dec6(buf, p); p += n
        rows.append(dict(i=i, cls=cls, sup=sup, grp=grp, enm=enm, flg=flg,
                         size=size, off=offv, raw=bytes(buf[s:p])))
    return rows, off, p


def row_bytes(r):
    return (fci(r['cls']) + fci(r['sup']) + struct.pack('<I', r['grp']) +
            fci(r['enm']) + struct.pack('<I', r['flg']) +
            fci(r['size']) + fci(r['off']))


def gbk_idx(ch):
    b = ch.encode('gbk')
    if len(b) != 2:
        return None
    b1, b2 = b
    if 0x40 <= b2 <= 0x7E:
        off = b2 - 0x40
    elif 0x80 <= b2 <= 0xFE:
        off = b2 - 0x80 + 0x3F
    else:
        return None
    i = 0x101 + (b1 - 0x81) * 0xC0 + off
    return i >> 8, i & 0xFF


def main():
    from PIL import Image, ImageDraw, ImageFont

    buf = open(UTX, 'rb').read()
    print('源 %d B sha1 %s' % (len(buf), hashlib.sha1(buf).hexdigest()[:12]))
    rows, expOff, tab_end = export_rows(buf)
    nexp0 = len(rows)
    assert len(rows) == 22, '源包必须是 22 导出版（双色基线），实际 %d' % len(rows)

    # 用字
    # ★ 必须扫「System + MapsLocalized」两处（见 script/_chs_chars.py 说明）：
    #   2026-11-03 踩过只扫 System 导致地图新增 15 字无字形。
    from _chs_chars import collect as collect_chars
    chars = collect_chars('.')
    idx = {}
    for c in sorted(chars):
        gi = gbk_idx(c)
        if gi:
            idx[c] = gi
    print('用字 %d' % len(idx))

    # 图集
    cols, rows_n = USIZE // GW, VSIZE // GH
    cap = cols * rows_n
    print('图集 %dx%d，%dx%d 格 = %d 列 x %d 行 = %d 格'
          % (USIZE, VSIZE, GW, GH, cols, rows_n, cap))

    font = ImageFont.truetype(FONT, FSIZE)
    font.set_variation_by_name(WEIGHT)

    def render_atlas(chars_set):
        """把一组字排进一张 512×1024 图集，返回 (pix, cell, placed)。

        ★★ 必须按**字体基线**垂直对齐，不能按 bbox 底对齐。
           旧写法 y0 = GH-1-oh 把每个字的墨迹底边都压到格子底：
           墨迹矮的字（`一` 只有 3px 高、`-`、`·`）全被推到底部，
           屏幕上 `一` 和 `-` 看着像下划线 `_`、中点 `·` 看着像句点 `.`。
           基线对齐后，矮笔画自然落在字形中部（`一` 在约 1/3 高度）。
        """
        pix = bytearray(USIZE * VSIZE)
        cell = {}
        placed = 0
        PAD = 16
        asc, desc = font.getmetrics()
        base_tmp = PAD + asc              # 临时图里的基线
        base_cell = max(0, GH - desc - 1)  # 格子里的基线
        for c in sorted(chars_set):
            img = Image.new('L', (GW + PAD * 2, GH + PAD * 2), 0)
            ImageDraw.Draw(img).text((PAD, base_tmp), c, font=font, fill=255, anchor='ls')
            bb = img.getbbox()
            if not bb:
                continue
            l, t, r, b = bb
            # 水平：汉字按字形在 em 框内的自然位置摆放（CJK advance = GW，天然居中）
            cx, cy = (placed % cols) * GW, (placed // cols) * GH
            assert cy + GH <= VSIZE, '容量不足：%d > %d' % (placed, cap)
            px = img.load()
            for y in range(t, b):
                gy = (y - base_tmp) + base_cell
                if not (0 <= gy < GH):
                    continue  # 超出格子高度：裁掉（不整体平移，保基线一致）
                for x in range(l, r):
                    if px[x, y] > 100:
                        gx = x - PAD
                        if 0 <= gx < GW:
                            pix[(cy + gy) * USIZE + (cx + gx)] = INK
            cell[c] = (cx, cy, GW, GH)
            placed += 1
        return pix, cell, placed

    if DUAL:
        setA = {c for c, (pg, cr) in idx.items() if pg <= SPLIT}
        setB = {c for c, (pg, cr) in idx.items() if pg > SPLIT}
        print('双图集切分：页 1..%d -> A 图 %d 字；页 %d..95 -> B 图 %d 字'
              % (SPLIT, len(setA), SPLIT + 1, len(setB)))
        pixA, cellA, nA = render_atlas(setA)
        pixB, cellB, nB = render_atlas(setB)
        print('  A 图排布 %d 字（容量 %d，余 %d）' % (nA, cap, cap - nA))
        print('  B 图排布 %d 字（容量 %d，余 %d）' % (nB, cap, cap - nB))
        assert nA <= cap and nB <= cap
        pix, cell = pixA, dict(cellA)
        cell.update(cellB)
        placed = nA + nB
        print('合计 %d 字' % placed)
    else:
        pix, cell, placed = render_atlas(set(idx))
        print('排布 %d 字（容量 %d，余 %d）' % (placed, cap, cap - placed))
        assert placed <= cap

    # ---- 页表 ----
    # ★★ 关键：page0 是 ASCII 字形页，必须**原样沿用原字体**（含它指向的 ASCII 纹理），
    #    不能改指汉字纹理，否则英文/数字全部丢失（2026-11-02 事故主因）。
    #    原版结构：exp0 page0 tex=2(exp1 ASCII)；exp12 page0 tex=14(exp13 ASCII)。
    #    汉字页才换成各自的棕/白纹理。
    orig_pages = {}
    for fexp in (SKINNY, GREY):
        o2 = rows[fexp]['off']
        q = o2 + 1
        np_, n = dec6(buf, q); q += n
        ps = []
        for _ in range(np_):
            t, n = dec6(buf, q); q += n
            cc, n = dec6(buf, q); q += n
            recs = [struct.unpack('<4i', buf[q + j * 16:q + j * 16 + 16]) for j in range(cc)]
            q += cc * 16
            ps.append([t, recs])
        orig_pages[fexp] = ps

    def build_tbl(fexp, tex_a, tex_b):
        """tex_a/tex_b 为本族 A/B 两张纹理的 texref；非双图集时 tex_b 不参与。"""
        ps = orig_pages[fexp]
        tbl = []
        for pg in range(NPAGES):
            # page0 是 ASCII 字形页，原样沿用原字体（含它指向的 ASCII 纹理）。
            # 改指汉字纹理会让英文/数字全部丢失（2026-11-02 事故主因）。
            if pg == 0 and pg < len(ps):
                tex, src_recs = ps[pg][0], ps[pg][1]
                recs = list(src_recs) + [(0, 0, 0, 0)] * (CPP - len(src_recs))
            else:
                tex = tex_a
                recs = [(0, 0, 0, 0)] * CPP
            if pg > 0:                     # ★ page0 是 ASCII 页，绝不写汉字
                for c, (p2, cr) in idx.items():
                    if p2 == pg and c in cell:
                        recs[cr] = cell[c]
                # 双图集：页段决定走 A 图还是 B 图。**不论该页有没有汉字都要分流**，
                # 否则 B 段里没字的页会残留 tex_a，审计里就会出现 A/B 混指。
                if DUAL and pg > SPLIT:
                    tex = tex_b
            tbl.append([tex, recs])
        return tbl

    # 双图集时 B 族纹理是新增导出（序号 22..25），其 texref = 序号+1
    NEW_TEX_C, NEW_PAL_C, NEW_TEX_D, NEW_PAL_D = 22, 23, 24, 25
    tex_b_there = (NEW_TEX_C + 1) if DUAL else (TEX_B + 1)
    tex_w_b = (NEW_TEX_D + 1) if DUAL else (TEX_W + 1)

    tbl0 = build_tbl(SKINNY, TEX_B + 1, tex_b_there)
    tbl12 = build_tbl(GREY, TEX_W + 1, tex_w_b)
    if DUAL:
        print('页面纹理：exp0  page0=pkg%d(ASCII) 页1..%d=pkg%d(棕A) 页%d..95=pkg%d(棕B)'
              % (tbl0[0][0], SPLIT, TEX_B + 1, SPLIT + 1, tex_b_there))
        print('          exp12 page0=pkg%d(ASCII) 页1..%d=pkg%d(白A) 页%d..95=pkg%d(白B)'
              % (tbl12[0][0], SPLIT, TEX_W + 1, SPLIT + 1, tex_w_b))
    else:
        print('页面纹理：exp0 page0=pkg%d(ASCII)  汉字页=pkg%d' % (tbl0[0][0], TEX_B + 1))
        print('          exp12 page0=pkg%d(ASCII) 汉字页=pkg%d' % (tbl12[0][0], TEX_W + 1))

    def emit(tbl):
        nb = bytearray(b'\x00' + fci(len(tbl)))
        for tex, recs in tbl:
            nb += fci(tex) + fci(CPP)
            for rec in recs:
                nb += struct.pack('<4i', *rec)
        nb += bytes([0x00, 0x01, 0x00, 0x00, 0, 0, 0, 0, 0])
        return bytes(nb)

    blob0 = emit(tbl0)
    blob12 = emit(tbl12)
    print('页表 %d B（%d 页, CPP=%d）' % (len(blob0), NPAGES, CPP))

    # 纹理头
    # ★★ 必须逐张从各自的原纹理克隆：+0x05 是**调色板导出序号**，
    #   exp18 原值 20(->exp19 棕)，exp20 原值 22(->exp21 白)。
    #   两张共用同一份头会让 exp20 读到棕调色板，字幕变棕、白板 exp21 无人引用。
    def make_hdr(texexp, pal_index=None):
        h = bytearray(buf[rows[texexp]['off']:rows[texexp]['off'] + HDR])
        struct.pack_into('<I', h, 0x0E, USIZE)
        struct.pack_into('<I', h, 0x14, VSIZE)
        struct.pack_into('<I', h, 0x20, VSIZE)
        # ★ +0x08 是 log2(USize)，+0x0B 是 log2(VSize)。
        #   源包可能已是 512x1024（重跑本脚本时），所以只断言「是 2 的幂且不超过目标」，
        #   不再要求必须是原始的 256x512 —— 否则第二次构建必定失败。
        assert (1 << h[0x08]) in (256, USIZE), h[0x08]
        assert (1 << h[0x0B]) in (512, VSIZE), h[0x0B]
        h[0x08] = 9                               # log2(512)
        h[0x0B] = 10                              # log2(1024)
        assert (1 << h[0x08]) == USIZE and (1 << h[0x0B]) == VSIZE
        assert len(fci(USIZE * VSIZE)) == 3, len(fci(USIZE * VSIZE))
        old = bytes(h[0x37:0x3A])
        h[0x37:0x3A] = fci(USIZE * VSIZE)
        if pal_index is not None:
            # ★ +0x05 是调色板导出序号（1-based）。克隆后必须显式改写，
            #   否则 B 族纹理仍指向 A 族的调色板 —— 四张纹理实际只有两个调色板。
            h[0x05] = pal_index
        print('  头 exp%-2d +0x05=pal%-3d +0x37 %s -> %s'
              % (texexp, h[0x05], old.hex(' '), h[0x37:0x3A].hex(' ')))
        return h

    h_b, h_w = make_hdr(TEX_B), make_hdr(TEX_W)
    assert h_b[0x05] == PAL_B + 1, h_b[0x05]
    assert h_w[0x05] == PAL_W + 1, h_w[0x05]
    print('纹理头：exp18->pal%d(棕)  exp20->pal%d(白)'
          % (h_b[0x05], h_w[0x05]))

    # ★ 尾部 10 字节 = USize(4), VSize(4), log2(USize), log2(VSize)。
    #   exp1/18/20 全部实测为 (8,7)/(8,9)，即先 U 后 V；写成 10,9 会颠倒且 U 越界。
    trailer = struct.pack('<II', USIZE, VSIZE) + bytes([9]) + bytes([10])
    tex_b = bytes(h_b) + bytes(pix) + trailer
    tex_w = bytes(h_w) + bytes(pix) + trailer
    print('单张纹理 %d B（棕/白各一）' % len(tex_b))

    # 双图集：B 族两张纹理，各自克隆 A 族的头但改指自己的新调色板
    if DUAL:
        h_c = make_hdr(TEX_B, NEW_PAL_C + 1)
        h_d = make_hdr(TEX_W, NEW_PAL_D + 1)
        tex_c = bytes(h_c) + bytes(pixB) + trailer
        tex_d = bytes(h_d) + bytes(pixB) + trailer
        # +0x05 在纹理头内部，直接查头对象（不是 tex_c[HDR+0x05]）
        assert h_c[0x05] == NEW_PAL_C + 1, h_c[0x05]
        assert h_d[0x05] == NEW_PAL_D + 1, h_d[0x05]
        print('纹理头：CJKTexC->pal%d(棕B)  CJKTexD->pal%d(白B)'
              % (h_c[0x05], h_d[0x05]))

    # 调色板
    def pal(exp, ent):
        pb = bytearray(buf[rows[exp]['off']:rows[exp]['off'] + rows[exp]['size']])
        pc, pn = dec6(pb, 1)
        pent = 1 + pn
        pb[pent:pent + 4] = bytes([0xff, 0x00, 0xff, 0xff])
        pb[pent + 112 * 4: pent + 112 * 4 + 4] = ent
        return bytes(pb)

    palb, palw = pal(PAL_B, BROWN), pal(PAL_W, WHITE)
    if DUAL:
        palc, pald = pal(PAL_B, BROWN), pal(PAL_W, WHITE)   # B 族各持一份独立调色板

    # 重建（单图集搬 6 个导出；双图集搬 10 个）
    rows2 = [dict(r) for r in rows]
    if DUAL:
        # 追加 4 行：cls/sup/flg 照抄被克隆的 A 族对象，Outer 同父，Name 用新名索引
        nname0, _ = struct.unpack('<II', buf[0x0C:0x14])
        for src, newname in ((TEX_B, DUAL_NEW[0]), (PAL_B, DUAL_NEW[1]),
                             (TEX_W, DUAL_NEW[2]), (PAL_W, DUAL_NEW[3])):
            s = rows[src]
            rows2.append(dict(i=len(rows2), cls=s['cls'], sup=s['sup'],
                              grp=s['grp'], enm=nname0 + DUAL_NEW.index(newname),
                              flg=s['flg'], size=0, off=0, raw=b''))
        blobs = {SKINNY: blob0, GREY: blob12, TEX_B: tex_b, PAL_B: palb,
                 TEX_W: tex_w, PAL_W: palw,
                 NEW_TEX_C: tex_c, NEW_PAL_C: palc,
                 NEW_TEX_D: tex_d, NEW_PAL_D: pald}
        order = [SKINNY, GREY, TEX_B, PAL_B, TEX_W, PAL_W,
                 NEW_TEX_C, NEW_PAL_C, NEW_TEX_D, NEW_PAL_D]
    else:
        blobs = {SKINNY: blob0, GREY: blob12, TEX_B: tex_b, PAL_B: palb,
                 TEX_W: tex_w, PAL_W: palw}
        order = [SKINNY, GREY, TEX_B, PAL_B, TEX_W, PAL_W]
    for _ in range(10):
        table = b''.join(row_bytes(r) for r in rows2)
        pos = expOff + len(table)
        for ri in order:
            rows2[ri]['size'] = len(blobs[ri])
            rows2[ri]['off'] = pos
            pos += len(blobs[ri])
        t2 = b''.join(row_bytes(r) for r in rows2)
        if t2 == table:
            break
    assert t2 == table, '导出表未收敛'

    out = bytearray(buf[:expOff]) + t2
    newoff = {}
    for ri in order:
        newoff[ri] = len(out)
        out += blobs[ri]

    # ★ 导出计数必须同步写回：t2 已包含追加的 4 行，但包头仍写着 22。
    #   不同步会让 UCC/引擎只读前 22 行，新增的 4 个对象变成孤儿（且 blob 无主）。
    struct.pack_into('<I', out, 0x14, len(rows2))
    print('导出计数 %d -> %d' % (nexp0, len(rows2)))

    # ★★ name table 必须原样搬到文件末尾。
    #   原包布局：header | exp1..17 blob | 导出表(expOff..) | exp0/12/18..21 blob | name table
    #   本脚本只重写导出表之后的 blob，若不补搬 name table，文件会缺少名字表，
    #   UCC 立刻断言 Export.ObjectName!=NAME_None [UnLinker.cpp:845]，游戏内表现为全场文字空白。
    #   （2026-11-02 两次「所有文字丢失空白」的真因，并非纹理头字段。）
    nameCnt, nameOff = struct.unpack('<II', buf[0x0C:0x14])
    newNameOff = len(out)
    if DUAL:
        # 新名必须插在流水表内部（现有 36 名的 flags 之后），不能追加到文件末尾：
        # 末尾 3 个 00 字节是文件结束标记，追加会破坏它。
        # 先算出「第 nameCnt 名结束」的绝对偏移。
        endp = nameOff
        for _ in range(nameCnt):
            ln = buf[endp]
            endp += 1 + ln
            endp += 4                      # 4B flags
        assert bytes(buf[endp:]) == bytes([0, 0, 0]), buf[endp:].hex()
        added = bytearray()
        for nm in DUAL_NEW:
            namebytes = (nm + '\x00').encode('latin-1')
            added += bytes([len(namebytes)]) + namebytes + NAME_FLAGS
        out += buf[nameOff:endp] + bytes(added) + buf[endp:]
        struct.pack_into('<I', out, 0x0C, nameCnt + len(DUAL_NEW))
        print('name table %d -> %d 名（插入 %d 条，0x%X..0x%X），表迁到 0x%X'
              % (nameCnt, nameCnt + len(DUAL_NEW), len(DUAL_NEW),
                 nameOff, endp, newNameOff))
    else:
        out += buf[nameOff:]
        print('name table %d 名，0x%X -> 0x%X' % (nameCnt, nameOff, newNameOff))
    struct.pack_into('<I', out, 0x10, newNameOff)

    tex_list = [TEX_B, TEX_W] + ([NEW_TEX_C, NEW_TEX_D] if DUAL else [])
    for texp in tex_list:
        o = newoff[texp]
        struct.pack_into('<I', out, o + 0x33, o + HDR + USIZE * VSIZE)

    v = bytes(out)
    print('新文件 %d B（+%d）' % (len(v), len(v) - len(buf)))

    if DRY:
        print('dry-run，未写盘')
        return
    open(UTX, 'wb').write(v)
    print('写入 sha1 %s' % hashlib.sha1(v).hexdigest())


if __name__ == '__main__':
    main()
