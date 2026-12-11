# -*- coding: utf-8 -*-
"""SmallFont 专用小字号字库（14×18 @14px），只覆盖 Renewal Settings 用字。

为什么单独做一套
----------------
`RenewalSettings.ini` 的 `SmallFont=` 原来指 `Comic.Comic10`（字形高 14px）。
直接把 `SmallFont` 指到 16×22 的 `Dauphin_Grey` 会溢出且糊：EngineRenewal 的
`FontScaling=Auto` 在本机把字体乘 1.28（日志 `sx=sy=3FA3D70A`），
16×22 实际渲染成 20×28，21px 控件里必然糊成一团。

所以给 SmallFont 单独烘一套 **14×18 @14px** 的字库：
  * 14px 行高正好等于 Comic10，乘 1.28 后是 18px，仍清晰；
  * 只装 Renewal Settings 实际用到的字（约 285 汉字 + ASCII），
    图集只要 512×512（1008 格），比主字库小 4 倍。

结构
----
新增 3 个导出（接在当前 26 个之后）：
    expN+0  CJKSmall      字体（96 页；页0=ASCII，页1..95=汉字）
    expN+1  CJKSmallTex   纹理 512×512（ASCII 与汉字共用一张）
    expN+2  CJKSmallPal   调色板（白）

★ 三者的 (Outer, Name) 必须全局唯一 —— 同名同 Outer 会在加载时静默合并
  （历史「日记/字幕永远同色」的根因）。

用法：
  python -B -I script/font_small.py --utx <pkg> [--dry] [--gw 12] [--gh 16] [--fsize 12]
"""
import argparse
import hashlib
import os
import re
import struct
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHS_DIR = os.environ.get('CBU_CHS_DIR', os.path.join(ROOT, 'localization', 'txt', 'CHS', 'System'))
FONT = os.environ.get('CBU_FONT', os.path.join(ROOT, 'SourceHanSansSC-VF.ttf'))
WEIGHT = 'Regular'      # Light / Regular / Medium；Regular 是抗 1.28× 缩放与细体的折中
CPP = 256
NPAGES = 96
HDR = 0x3A
INK = 112
WHITE = bytes([0xeb, 0xeb, 0xe6, 0xff])
NAME_FLAGS = bytes([0x10, 0x00, 0x07, 0x00])
NEW_NAMES = ('CJKSmall', 'CJKSmallTex', 'CJKSmallPal')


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


def fci(v):
    neg = v < 0
    v = abs(v)
    out = bytearray()
    b = v & 0x3F
    v >>= 6
    if v:
        out.append(b | 0x40 | (0x80 if neg else 0))
        while v:
            b = v & 0x7F
            v >>= 7
            out.append(b | (0x80 if v else 0))
    else:
        out.append(b | (0x80 if neg else 0))
    return bytes(out)


def parse(buf):
    nname, noff, nexp, eoff, nimp, ioff = struct.unpack('<IIIIII', buf[0x0C:0x24])
    names = []
    q = noff
    for _ in range(nname):
        ln = buf[q]
        names.append(buf[q + 1:q + 1 + ln].rstrip(b'\x00').decode('latin-1'))
        q += 1 + ln + 4
    rows = []
    q = eoff
    for i in range(nexp):
        s = q
        cls, n = dec6(buf, q); q += n
        sup, n = dec6(buf, q); q += n
        grp = struct.unpack('<i', buf[q:q + 4])[0]; q += 4
        enm, n = dec6(buf, q); q += n
        flg = struct.unpack('<i', buf[q:q + 4])[0]; q += 4
        size, n = dec6(buf, q); q += n
        off, n = dec6(buf, q); q += n
        rows.append(dict(i=i, cls=cls, sup=sup, grp=grp, enm=enm, flg=flg,
                         size=size, off=off, raw=bytes(buf[s:q])))
    return names, noff, nname, rows, eoff, q


def row_bytes(r):
    return (fci(r['cls']) + fci(r['sup']) + struct.pack('<i', r['grp']) +
            fci(r['enm']) + struct.pack('<i', r['flg']) +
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


def settings_chars():
    """SmallFont 需要覆盖的**全部**汉字。

    ★★ 不能只取 Renewal Settings 的用字。
       `AeonsRootWindow.SetupFonts()` 把 `Fonts[F_Normal] = SmallFont`，
       而书窗的**标题、按钮、标签**全部走 `Fonts[F_Normal]`
       （`ShellLabelAutoWrap.Paint` / `BookWindow.uc:651`）。
       只烘设置界面的 285 字时，书名里的字没有字形 ——
       表现就是"[CONMAN01INTRO] 归属显示空白"、"显示为『的』"（只有偶然出现在
       设置文本里的那个字有字形）。所以必须把全部 .chs 的用字都烘焙进来。

    容量：512×1024 @12×16 = 42×64 = 2688 格 ≥ 95(ASCII)+2064(汉字)=2159。
    """
    # ★ 必须扫「System + MapsLocalized」两处（见 script/_chs_chars.py 说明）
    from _chs_chars import collect as collect_chars
    return collect_chars('.'), ['<all .chs + MapsLocalized>']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--utx', required=True)
    ap.add_argument('--gw', type=int, default=12)
    ap.add_argument('--gh', type=int, default=16)
    ap.add_argument('--fsize', type=int, default=12)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    from PIL import Image, ImageDraw, ImageFont

    # 512x1024：@13x17 = 39x60 = 2340 格，才装得下全部 2159 字
    USIZE, VSIZE = 512, 1024
    GW, GH, FSIZE = a.gw, a.gh, a.fsize

    buf = open(a.utx, 'rb').read()
    names, noff, nname, rows, eoff, tab_end = parse(buf)
    print('源 %s  %d B  导出 %d  名字 %d' % (a.utx, len(buf), len(rows), len(names)))
    assert len(rows) % 2 == 0, len(rows)

    # ---- 用字 ----
    cjk, rel = settings_chars()
    cjk = {c for c in cjk if gbk_idx(c)}
    ascii_chars = [chr(c) for c in range(0x20, 0x7F)]
    print('Settings 节 %d 个，用字 %d 字' % (len(rel), len(cjk)))
    print('ASCII %d 字 + 汉字 %d 字 = %d 字'
          % (len(ascii_chars), len(cjk), len(ascii_chars) + len(cjk)))

    cols, rowsn = USIZE // GW, VSIZE // GH
    cap = cols * rowsn
    need = len(ascii_chars) + len(cjk)
    print('图集 %dx%d %dx%d 格 = %d 列 x %d 行 = %d 格（需 %d，余 %d）'
          % (USIZE, VSIZE, GW, GH, cols, rowsn, cap, need, cap - need))
    assert need <= cap, '容量不足 %d > %d' % (need, cap)
    assert len(fci(USIZE * VSIZE)) == 3, len(fci(USIZE * VSIZE))

    # ---- 渲染 ----
    f = ImageFont.truetype(FONT, FSIZE)
    f.set_variation_by_name(WEIGHT)
    pix = bytearray(USIZE * VSIZE)
    cell = {}
    placed = 0
    # 基线：临时图基线 = PAD+ascent；格子基线按 descent 下压（见 put 的说明）
    _asc, _desc = f.getmetrics()
    base_tmp = 16 + _asc
    base_cell = max(0, GH - _desc - 1)

    def put(ch, full_width):
        """把字排进一个 GW×GH 格子。

        ★ FFontCharacter 的 SizeU **既是取样宽度、也是字符步进**。
          ASCII 用字体真实步进 `getlength(ch)`（'i'≈4、'm'≈11），
          汉字步进 = 字号 = GW。
        ★★ 垂直方向按 **字体基线** 对齐，不能按 bbox 底对齐：
           旧写法把每个字的墨迹底边压到格子底，导致
           `一`(3px 高) 和 `-` 变成下划线 `_`、中点 `·` 变成句点 `.`。
           基线对齐后矮笔画自然落在字形中部。
        """
        nonlocal placed
        PAD = 16
        img = Image.new('L', (GW + PAD * 2, GH + PAD * 2), 0)
        ImageDraw.Draw(img).text((PAD, base_tmp), ch, font=f, fill=255, anchor='ls')
        bb = img.getbbox()
        if not bb and ch != ' ':
            return False
        cx, cy = (placed % cols) * GW, (placed // cols) * GH
        adv = int(round(f.getlength(ch)))
        adv = max(2, min(GW, adv))
        if bb:
            l, t, r, b = bb
            px = img.load()
            for y in range(t, b):
                gy = (y - base_tmp) + base_cell
                if not (0 <= gy < GH):
                    continue
                for x in range(l, r):
                    if px[x, y] > 100:
                        gx = x - PAD
                        if 0 <= gx < GW:
                            pix[(cy + gy) * USIZE + (cx + gx)] = INK
        cell[ch] = (cx, cy, adv, GH)
        placed += 1
        return True

    for ch in ascii_chars:
        put(ch, False)
    for ch in sorted(cjk):
        put(ch, True)
    print('排布 %d 字（容量 %d）' % (placed, cap))

    # ---- 页表 ----
    # 页0 = ASCII（按字节索引），页1..95 = 汉字（按 GBK 页号）
    texref = len(rows) + 2      # 新纹理导出序号(len(rows)+1) 的 1-based texref
    tbl = []
    for pg in range(NPAGES):
        recs = [(0, 0, 0, 0)] * CPP
        if pg == 0:
            for ch in ascii_chars:
                if ch in cell:
                    recs[ord(ch)] = cell[ch]
        else:
            for ch, (p2, cr) in ((c, gbk_idx(c)) for c in cjk):
                if p2 == pg and ch in cell:
                    recs[cr] = cell[ch]
        tbl.append([texref, recs])

    npg = len(tbl)
    blob = bytearray(b'\x00' + fci(npg))
    for t, recs in tbl:
        blob += fci(t) + fci(CPP)
        for rec in recs:
            blob += struct.pack('<4i', *rec)
    blob += bytes([0x00, 0x01, 0x00, 0x00, 0, 0, 0, 0, 0])
    print('字体页表 %d B（%d 页）' % (len(blob), npg))

    # ---- 纹理头（从现有 CJK 纹理克隆，改尺寸与调色板）----
    src = None
    for r in rows:
        b = buf[r['off']:r['off'] + 0x40]
        if r['size'] > 5000 and len(b) > 0x0B and r['size'] == (1 << b[8]) * (1 << b[0x0B]) + HDR + 10:
            src = r
            break
    assert src, '找不到可克隆的纹理'
    h = bytearray(buf[src['off']:src['off'] + HDR])
    struct.pack_into('<I', h, 0x0E, USIZE)
    struct.pack_into('<I', h, 0x14, VSIZE)
    struct.pack_into('<I', h, 0x20, VSIZE)
    h[0x08] = 9      # log2(512)
    h[0x0B] = 10     # log2(1024)
    h[0x05] = len(rows) + 3          # 调色板 1-based 序号
    h[0x37:0x3A] = fci(USIZE * VSIZE)
    assert h[0x08] == 9 and h[0x0B] == 10 and len(fci(USIZE * VSIZE)) == 3
    trailer = struct.pack('<II', USIZE, VSIZE) + bytes([9]) + bytes([10])
    tex = bytes(h) + bytes(pix) + trailer
    print('纹理 %d B  调色板指 exp%d' % (len(tex), len(rows) + 2))

    # ---- 调色板（白）----
    pal_src = None
    for r in rows:
        if r['size'] < 2000 and r['size'] > 500:
            b = buf[r['off']:r['off'] + r['size']]
            pc, pn = dec6(b, 1)
            pent = 1 + pn
            if b[pent + INK * 4:pent + INK * 4 + 4] == WHITE:
                pal_src = r
                break
    if pal_src is None:
        pal_src = rows[-1]
    pb = bytearray(buf[pal_src['off']:pal_src['off'] + pal_src['size']])
    pc, pn = dec6(pb, 1)
    pent = 1 + pn
    pb[pent:pent + 4] = bytes([0xff, 0x00, 0xff, 0xff])
    pb[pent + INK * 4:pent + INK * 4 + 4] = WHITE
    pal = bytes(pb)
    assert pal[pent + INK * 4:pent + INK * 4 + 4] == WHITE

    # ---- 追加 3 个导出 ----
    base = len(rows)
    greyr = None
    for r in rows:
        b = buf[r['off']:r['off'] + r['size']]
        if b and b[0] == 0:
            np_, n = dec6(b, 1)
            if np_ == NPAGES:
                greyr = r
                break
    assert greyr, '找不到 96 页字体可克隆属性'
    rows2 = [dict(r) for r in rows]
    for k, nm in enumerate(NEW_NAMES):
        s = greyr if k == 0 else rows[-2] if k == 1 else rows[-1]
        rows2.append(dict(i=len(rows2), cls=s['cls'], sup=s['sup'], grp=s['grp'],
                          enm=nname + k, flg=s['flg'], size=0, off=0, raw=b''))
    # ★★ 原包布局：header | exp1..17 blob | 导出表 | exp0/12/18..25 blob | 名字表
    #   导出表**夹在 blob 中间**，所以不能简单写 `buf[:eoff] + 表 + 新 blob`：
    #   那样会把表之后的 4 张 512×1024 纹理全丢掉（试跑实测少了 2.2 MB）。
    #
    #   正确做法（与 hook 侧的 delta 重定位同思路）：
    #     out = header + 新导出表 + 旧「表之后到名字表」整段原样搬移 + 新 blob + 名字表
    #   旧 blob 区的绝对偏移整体平移 delta = 新表长 - 旧表长。
    blobs = {base: bytes(blob), base + 1: tex, base + 2: pal}
    order = [base, base + 1, base + 2]

    old_tab_len = tab_end - eoff
    old_tail = buf[tab_end:noff]          # 表之后的原有 blob 整段（含 exp0/12/18..25）

    for _ in range(12):
        t0 = b''.join(row_bytes(r) for r in rows2)
        delta = len(t0) - old_tab_len
        # ★ 只有「导出表之后」的 blob 需要平移 delta；
        #   exp1..17 位于导出表**之前**（off < eoff），它们绝对不动。
        #   一律平移会让 exp1 的 off 从 0x1230 变成 0x1230+delta，
        #   UCC 立刻 UTexture::Serialize 崩溃（实测）。
        for k, r in enumerate(rows2[:len(rows)]):
            r['off'] = (rows[k]['off'] + delta) if rows[k]['off'] >= tab_end else rows[k]['off']
        pos = eoff + len(t0) + len(old_tail)
        for ri in order:
            rows2[ri]['size'] = len(blobs[ri])
            rows2[ri]['off'] = pos
            pos += len(blobs[ri])
        t1 = b''.join(row_bytes(r) for r in rows2)
        if t1 == t0:
            break
    assert t1 == t0, '导出表未收敛'

    out = bytearray(buf[:eoff]) + t1 + old_tail
    newoff = {}
    for ri in order:
        newoff[ri] = len(out)
        out += blobs[ri]
    struct.pack_into('<I', out, 0x14, len(rows2))

    # 名字表插在末尾结束标记之前
    endp = noff
    for _ in range(nname):
        ln = buf[endp]
        endp += 1 + ln
        endp += 4
    assert bytes(buf[endp:]) == bytes([0, 0, 0]), buf[endp:].hex()
    added = bytearray()
    for nm in NEW_NAMES:
        nb = (nm + '\x00').encode('latin-1')
        added += bytes([len(nb)]) + nb + NAME_FLAGS
    newnoff = len(out)
    out += buf[noff:endp] + bytes(added) + buf[endp:]
    struct.pack_into('<I', out, 0x0C, nname + len(NEW_NAMES))
    struct.pack_into('<I', out, 0x10, newnoff)

    # 新纹理的 pixelEnd
    struct.pack_into('<I', out, newoff[base + 1] + 0x33, newoff[base + 1] + HDR + USIZE * VSIZE)
    # ★ 原有纹理的 +0x33 是**绝对文件偏移**，表长变化后必须整体平移 delta，
    #   否则引擎按它 SEEK 会读到错误位置。
    for k, r in enumerate(rows2[:len(rows)]):
        if r['off'] < tab_end + delta:
            continue                       # 表前 blob 未移动，pixelEnd 不动
        o = r['off']
        b = buf[rows[k]['off']:rows[k]['off'] + min(r['size'], 0x40)]
        if (r['size'] > 5000 and len(b) > 0x0B
                and r['size'] == (1 << b[8]) * (1 << b[0x0B]) + HDR + 10):
            struct.pack_into('<I', out, o + 0x33, struct.unpack('<I', b[0x33:0x37])[0] + delta)

    v = bytes(out)
    print('导出 %d -> %d   名字 %d -> %d' % (len(rows), len(rows2), nname, nname + 3))
    print('新文件 %d B（+%d）' % (len(v), len(v) - len(buf)))
    if a.dry:
        print('dry-run，未写盘')
        return
    open(a.utx, 'wb').write(v)
    print('写入 sha1 %s' % hashlib.sha1(v).hexdigest())


if __name__ == '__main__':
    main()
