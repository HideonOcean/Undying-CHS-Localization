#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CBU 字库字符集工作链：扫描 CHS 实际用字 -> 与已烘焙集比对 -> 有增删则重烘焙。

子命令
  report            只读：报告当前 AeonsFonts.utx 真正烘焙了哪些汉字（含墨水像素）
  scan              只读：扫描 txt/CHS/System，报告用字集与差异，不写任何文件
  bake [--force]    scan 有差异（或 --force）时重烘焙；无差异则跳过

为什么需要这个脚本
  字库是按"实际用到的字"烘焙的：每字占一个 16x22 格子，写进 256x512 的 P8 图集，
  页表记录 (SU,SV,16,22)。译文增删字后，图集必须跟着重烘，否则新字显示为空白/错字。

架构约束（务必理解，别乱改）
  * 页 36..66 是"有真实字形"的页，页 67..97 是它们的**完整镜像**（记录逐字节相同），
    指向另一张同像素、不同调色板的纹理。D3b 的 +31 页偏移就是靠这个镜像拿到白色版。
    => 任何一个字都必须成对写入 (page, page+31)，否则只会有一种颜色。
  * GBK 索引域映射到页 1..95。而镜像只覆盖 36..66，所以**只有页 36..66 的字能双色烘焙**。
    页 <36 或 >66 的字需要 D4 扩页，本脚本只报告、不处理。
  * 图集 256x512，格子 16x22 => 16 列 x 23 行 = 368 格。当前已用约 232 格。

用法
  python -B -I script/font_charset.py report
  python -B -I script/font_charset.py scan
  python -B -I script/font_charset.py bake            # 有差异才写
  python -B -I script/font_charset.py bake --force    # 强制重烘

产物纪律
  只改 AeonsFonts.utx 一个文件；写前打印 sha1，写后回读自检。
  调用方负责先备份到 backup/<date>/。
"""
import argparse
import hashlib
import io
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UTX = os.environ.get('CBU_UTX', r'E:/Games/Clive Barkers Undying/Textures/AeonsFonts.utx')
CHS_DIR = os.environ.get('CBU_CHS_DIR', os.path.join(ROOT, 'localization', 'txt', 'CHS', 'System'))
MANIFEST = os.environ.get('CBU_FONT_MANIFEST', os.path.join(ROOT, 'localization', '_font_charset.json'))

# 字体导出（两套字体都要写同样的记录）
FONT_EXPORTS = (0, 12)          # exp0 Dauphin16_Skinny(JournalFont), exp12 Dauphin_Grey(MediumFont)
TEX_EXPORTS = (18, 20)          # exp18 棕纹理, exp20 白纹理（像素内容相同，调色板不同）
# 注意 exp0 与 exp12 页表结构相同：页0 = ASCII 页（沿用原纹理），页 1..95 = 汉字页

CPP = 256
# ★ 2026-11-02 架构变更：单张 512x1024、12x18 格、页 0..95 全真实页、取消镜像。
#   镜像时代的常量（16x22 / 256x512 / 页36..66 / MIRROR_DELTA=31）已废弃，
#   由 script/font_rebuild_12x18.py 接管烘焙；本文件的 bake 子命令仅保留作历史参考。
GW, GH = 12, 18                 # 格子尺寸
COLS = 512 // GW                # 42
USIZE, VSIZE = 512, 1024
MAX_ROWS = VSIZE // GH          # 56
CAPACITY = COLS * MAX_ROWS      # 2352
HDR = 0x3A                      # 纹理内像素起点
TAIL_LEN = 9                    # UFont 尾部（CharactersPerPage=256 + 5 字节）

BAKE_MIN_PAGE, BAKE_MAX_PAGE = 1, 95   # 页0 是 ASCII 页，汉字只用 1..95
MIRROR_DELTA = 0                # 已取消镜像（保留名以兼容旧代码路径）

INK = 112                       # 图集调色板里的墨色索引
FONT_PATH = os.environ.get('CBU_FONT', os.path.join(ROOT, 'SourceHanSansSC-VF.ttf'))
FONT_SIZE = 12
THRESHOLD = 100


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


def row_bytes(r):
    return (fci(r['cls']) + fci(r['sup']) + struct.pack('<I', r['grp']) +
            fci(r['enm']) + struct.pack('<I', r['flg']) +
            fci(r['size']) + fci(r['off']))


# ---------------------------------------------------------------- package io
def export_rows(buf):
    cnt, off = struct.unpack('<II', buf[0x14:0x1C])
    p = off
    rows = []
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


def parse_pages(buf, o):
    """返回 (pages, tail)。pages = [[tex, [(su,sv,w,h), ...]], ...]"""
    assert buf[o] == 0, 'font blob[0]=%02X' % buf[o]
    p = o + 1
    np_, n = dec6(buf, p); p += n
    ps = []
    for _ in range(np_):
        t, n = dec6(buf, p); p += n
        c, n = dec6(buf, p); p += n
        recs = [struct.unpack('<4i', buf[p + j * 16:p + j * 16 + 16]) for j in range(c)]
        p += c * 16
        ps.append([t, recs])
    return ps, p


def emit_pages(ps, tail):
    nb = bytearray(b'\x00' + fci(len(ps)))
    for tex, recs in ps:
        nb += fci(tex) + fci(len(recs))
        for rec in recs:
            nb += struct.pack('<4i', *rec)
    return bytes(nb) + tail


# ---------------------------------------------------------------- GBK
def gbk_idx(ch):
    """返回 (idx16, page, chr)。非 GBK 双字节返回 None。"""
    try:
        b = ch.encode('gbk')
    except Exception:
        return None
    if len(b) != 2:
        return None
    b1, b2 = b
    if not (0x81 <= b1 <= 0xFE):
        return None
    if 0x40 <= b2 <= 0x7E:
        off = b2 - 0x40
    elif 0x80 <= b2 <= 0xFE:
        off = b2 - 0x80 + 0x3F
    else:
        return None
    idx16 = 0x101 + (b1 - 0x81) * 0xC0 + off
    return idx16, idx16 >> 8, idx16 & 0xFF


# ---------------------------------------------------------------- texture
def tex_pixels(buf, rows, exp):
    o = rows[exp]['off']
    us = struct.unpack('<I', buf[o + 0x0E:o + 0x12])[0]
    vs = struct.unpack('<I', buf[o + 0x14:o + 0x18])[0]
    return o + HDR, us, vs


def cell_has_ink(buf, rows, exp, su, sv, w, h):
    base, us, vs = tex_pixels(buf, rows, exp)
    for y in range(sv, min(sv + h, vs)):
        row = base + y * us
        for x in range(su, min(su + w, us)):
            if buf[row + x]:
                return True
    return False


# ---------------------------------------------------------------- scan/report
def scan_chs(path):
    """返回 {char: count}，只统计非 ASCII。"""
    from collections import Counter
    c = Counter()
    files = []
    if not os.path.isdir(path):
        return c, files
    for fn in sorted(os.listdir(path)):
        if not os.path.splitext(fn)[1].lower() in ('.chs', '.int', '.txt'):
            continue
        p = os.path.join(path, fn)
        raw = open(p, 'rb').read()
        text = None
        for enc in ('gbk', 'utf-8-sig', 'utf-8', 'cp1252'):
            try:
                text = raw.decode(enc)
                used_enc = enc
                break
            except Exception:
                continue
        if text is None:
            files.append((fn, '?', 0, 0))
            continue
        nz = [ch for ch in text if ord(ch) > 0x7F]
        c.update(nz)
        files.append((fn, used_enc, len(text), len(set(nz))))
    return c, files


def baked_map(buf, rows):
    """{char: (page, chr, su, sv)} —— 只认页 36..66 且有墨水像素的。"""
    f_off = rows[FONT_EXPORTS[0]]['off']
    ps, pend = parse_pages(buf, f_off)
    tail = bytes(buf[pend: f_off + rows[FONT_EXPORTS[0]]['size']])
    out = {}
    for b1 in range(0x81, 0xFF):
        for b2 in range(0x40, 0xFF):
            try:
                ch = bytes([b1, b2]).decode('gbk')
            except Exception:
                continue
            gi = gbk_idx(ch)
            if not gi:
                continue
            _, pg, cr = gi
            if not (BAKE_MIN_PAGE <= pg <= BAKE_MAX_PAGE):
                continue
            if pg >= len(ps):
                continue
            tex, recs = ps[pg]
            if cr >= len(recs):
                continue
            su, sv, w, h = recs[cr]
            if w <= 0 or h <= 0:
                continue
            if cell_has_ink(buf, rows, tex - 1, su, sv, w, h):
                out[ch] = (pg, cr, su, sv)
    return out, ps, tail


def used_cells(ps):
    cells = set()
    for k in range(BAKE_MIN_PAGE, BAKE_MAX_PAGE + 1):
        if k >= len(ps):
            continue
        for (su, sv, w, h) in ps[k][1]:
            if w > 0 and h > 0:
                cells.add((su, sv))
    return cells


def free_cells(ps):
    used = used_cells(ps)
    allc = []
    for r in range(MAX_ROWS):
        for c in range(COLS):
            cell = (c * GW, r * GH)
            if cell not in used:
                allc.append(cell)
    return allc


def cmd_report(args):
    buf = open(UTX, 'rb').read()
    rows, _, _ = export_rows(buf)
    baked, ps, tail = baked_map(buf, rows)
    cells = used_cells(ps)
    print('utx %d bytes  sha1 %s' % (len(buf), hashlib.sha1(buf).hexdigest()[:12]))
    print('页数 %d  尾部 %s' % (len(ps), tail.hex(' ')))
    for e in TEX_EXPORTS:
        base, us, vs = tex_pixels(buf, rows, e)
        print('exp%-2d 纹理 %dx%d 像素起点 0x%X' % (e, us, vs, base))
    print('\n已烘焙汉字 %d 个（页 %d..%d，格子有墨水）'
          % (len(baked), BAKE_MIN_PAGE, BAKE_MAX_PAGE))
    print('图集格子：已用 %d / %d，空闲 %d'
          % (len(cells), CAPACITY, CAPACITY - len(cells)))
    if baked:
        s = ''.join(sorted(baked))
        print('\n字符集：')
        for i in range(0, len(s), 60):
            print('  ' + s[i:i + 60])
    man = load_manifest()
    if man:
        print('\n清单记录 %d 字（%s）' % (len(man['chars']), man.get('utx_sha1', '?')[:12]))


def cmd_scan(args):
    scan_core(CHS_DIR)
    return 0


MAPS_CHS_DIR = os.path.join(os.path.dirname(CHS_DIR), '..', '..', '..',
                            'Renewal_1.5.3_CHS', 'MapsLocalized', 'chs')
MAPS_CHS_DIR = os.path.normpath(MAPS_CHS_DIR)


def scan_core(chs_dir):
    used, files = scan_chs(chs_dir)
    # ★ 地图专属文本也是游戏内要显示的字，必须计入字集
    #   （2026-11-03 踩过：只扫 System 导致 15 个字无字形）
    # 地图 .chs 的 `#fr=` 是 cp1252 法文注释，按 GBK 读会出伪字符；
    # 只取「键=值」的值部分，跳过注释行。
    maps_used = {}
    n_maps = 0
    if os.path.isdir(MAPS_CHS_DIR):
        for fn in sorted(os.listdir(MAPS_CHS_DIR)):
            if not fn.lower().endswith('.chs'):
                continue
            n_maps += 1
            raw = open(os.path.join(MAPS_CHS_DIR, fn), 'rb').read()
            for line in raw.decode('gbk', errors='ignore').splitlines():
                t = line.strip()
                if not t or t[0] in '#;/' or '=' not in t:
                    continue
                for ch in t.split('=', 1)[1]:
                    if ord(ch) > 0x7F:
                        maps_used[ch] = maps_used.get(ch, 0) + 1
    if maps_used:
        from collections import Counter
        used = Counter(used)
        used.update(maps_used)
        files = files + [('<MapsLocalized %d files>' % n_maps, 'gbk', 0, len(maps_used))]
    print('扫描 %s' % chs_dir)
    print('%-24s %-10s %-8s %-8s' % ('file', 'enc', 'chars', '非ASCII'))
    for fn, enc, n, nz in files:
        print('%-24s %-10s %-8d %-8d' % (fn, enc, n, nz))

    cjk = {ch: n for ch, n in used.items() if gbk_idx(ch)}
    unenc = {ch: n for ch, n in used.items() if not gbk_idx(ch)}
    print('\n非 ASCII 去重 %d；其中 GBK 双字节 %d，无法 GBK 编码 %d'
          % (len(used), len(cjk), len(unenc)))
    if unenc:
        print('  不可编码字符：%r' % ''.join(sorted(unenc))[:120])

    buf = open(UTX, 'rb').read()
    rows, _, _ = export_rows(buf)
    baked, ps, _ = baked_map(buf, rows)

    need = set(cjk)
    have = set(baked)
    added = sorted(need - have)
    removed = sorted(have - need)

    print('\n已烘焙 %d 字；CHS 需要 %d 字' % (len(have), len(need)))
    print('新增 %d 字 / 删除 %d 字' % (len(added), len(removed)))
    if added:
        print('  新增：%s' % ''.join(added)[:200])
    if removed:
        print('  删除（仅提示，默认不从图集抹除）：%s' % ''.join(removed)[:200])

    # 可烘焙性检查
    out_of_range = [ch for ch in added if not (BAKE_MIN_PAGE <= gbk_idx(ch)[1] <= BAKE_MAX_PAGE)]
    free = free_cells(ps)
    print('\n可烘焙性：')
    print('  页 %d..%d 内可烘 = %d 字' % (BAKE_MIN_PAGE, BAKE_MAX_PAGE, len(added) - len(out_of_range)))
    print('  图集空闲格子 = %d' % len(free))
    if out_of_range:
        print('  !! 超出镜像覆盖范围（需 D4 扩页）%d 字：%s'
              % (len(out_of_range), ''.join(out_of_range)[:120]))
    if len(added) - len(out_of_range) > len(free):
        print('  !! 空闲格子不足：需要 %d，仅有 %d' % (len(added) - len(out_of_range), len(free)))
    return added, removed, ps, rows, buf


# ---------------------------------------------------------------- bake
def render(ch):
    """16x22 格子，simsun@16，阈值 100，底部对齐 y=21。失败返回 None。"""
    from PIL import Image, ImageDraw, ImageFont
    pad = 8
    img = Image.new('L', (GW + pad * 2, GH + pad * 2), 0)
    dr = ImageDraw.Draw(img)
    dr.text((pad, GH + pad - 2), ch, font=ImageFont.truetype(FONT_PATH, FONT_SIZE),
            fill=255, anchor='ls')
    bbox = img.getbbox()
    if not bbox:
        return None
    l, t, r, b = bbox
    ow, oh = r - l, b - t
    px = img.load()
    x0 = (GW - ow) // 2
    y0 = GH - 1 - oh
    cell = [[0] * GW for _ in range(GH)]
    for y in range(t, b):
        for x in range(l, r):
            if px[x, y] > THRESHOLD:
                cx, cy = x - l + x0, y - t + y0
                if 0 <= cx < GW and 0 <= cy < GH:
                    cell[cy][cx] = 1
    return cell


def cmd_charlist(args):
    """导出/核对字符清单。

    学 SR_GAME_CHINESE 的 charlist.txt：把「字库里到底有哪些字」变成一份
    可交付、可 diff、可反馈的文本。用户报「某个字是空白」时，对照本清单即可
    判断是字库缺字还是别的原因；`--check` 能直接从译文里算出缺哪些字，
    不必先去游戏里撞见。
    """
    buf = open(UTX, 'rb').read()
    rows, _, _ = export_rows(buf)
    baked, ps, _tail = baked_map(buf, rows)
    chars = sorted(baked)
    cells = used_cells(ps)

    out = args.out or os.path.join('Output', 'charlist.txt')
    d = os.path.dirname(out)
    if d:
        os.makedirs(d, exist_ok=True)

    lines = []
    lines.append('# CBU 字库字符清单 (charlist)')
    lines.append('#')
    lines.append('# 本文件由 script/font_charset.py charlist 生成，可安全删除后重建。')
    lines.append('# 用途：缺字反馈时对照本清单，判断是字库缺字还是渲染问题。')
    lines.append('#')
    lines.append('# utx sha1 = %s' % hashlib.sha1(buf).hexdigest())
    lines.append('# 已烘焙汉字 = %d' % len(chars))
    lines.append('# 图集占用   = %d / %d 格' % (len(cells), CAPACITY))
    lines.append('# 覆盖页     = %d..%d（校色页 %d..%d 为镜像）'
                 % (BAKE_MIN_PAGE, BAKE_MAX_PAGE,
                    BAKE_MIN_PAGE + MIRROR_DELTA, BAKE_MAX_PAGE + MIRROR_DELTA))
    lines.append('')
    for i in range(0, len(chars), 50):
        lines.append(''.join(chars[i:i + 50]))
    with io.open(out, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(lines) + '\n')
    print('写出 %s（%d 字）' % (out, len(chars)))

    if not args.check:
        return 0

    # ---- 核对：把给定文本里出现、但字库没有的字列出来 ----
    targets = []
    if os.path.isdir(args.check):
        for fn in sorted(os.listdir(args.check)):
            if os.path.splitext(fn)[1].lower() in ('.csv', '.chs', '.int', '.txt'):
                targets.append(os.path.join(args.check, fn))
    elif os.path.isfile(args.check):
        targets.append(args.check)
    else:
        print('!! --check 路径不存在：%s' % args.check)
        return 2

    missing = {}
    total = set()
    for path in targets:
        raw = open(path, 'rb').read()
        text = None
        for enc in ('utf-8-sig', 'utf-8', 'gbk', 'cp1252'):
            try:
                text = raw.decode(enc)
                break
            except Exception:
                continue
        if text is None:
            continue
        used = set(ch for ch in text if ord(ch) > 0x7F)
        total |= used
        for ch in used:
            gi = gbk_idx(ch)
            if gi is None:
                missing.setdefault(ch, set()).add('非GBK')
            elif ch not in baked:
                missing.setdefault(ch, set()).add('未烘焙')

    print('核对 %d 个文件，非 ASCII 用字 %d 个' % (len(targets), len(total)))
    if not missing:
        print('全部已覆盖 ✓')
        return 0
    print('!! 缺 %d 字：' % len(missing))
    for i, ch in enumerate(sorted(missing)):
        proto = ','.join(sorted(missing[ch]))
        print('   %s U+%04X (%s)' % (ch, ord(ch), proto))
    print()
    print('处理：把缺字补进译文用字后重跑 bake；若字在页 %d..%d 之外，'
          '需要 D4 扩页。' % (BAKE_MIN_PAGE, BAKE_MAX_PAGE))
    return 1


def cmd_bake(args):
    added, removed, ps, rows, buf = scan_core(CHS_DIR)
    prune = list(removed) if args.prune else []
    if not added and not prune and not args.force:
        print('\n无新增字符，跳过烘焙。')
        return 0
    if not added and not prune:
        print('\n--force 但无新增字符，跳过。')
        return 0

    todo = [ch for ch in added if BAKE_MIN_PAGE <= gbk_idx(ch)[1] <= BAKE_MAX_PAGE]
    skip = [ch for ch in added if ch not in todo]
    # 若启用 prune，被删除字的格子先视为空闲
    if prune:
        pruned_cells = set()
        for ch in prune:
            gi = gbk_idx(ch)
            if not gi:
                continue
            _, pg, cr = gi
            if pg < len(ps) and cr < len(ps[pg][1]):
                su, sv, w, h = ps[pg][1][cr]
                if w > 0 and h > 0:
                    pruned_cells.add((su, sv))
        free = [c for c in free_cells(ps)] + sorted(pruned_cells)
    else:
        free = free_cells(ps)
    if len(todo) > len(free):
        print('\n空闲格子不足（需 %d，有 %d），中止。' % (len(todo), len(free)))
        return 2
    if skip:
        print('\n!! 跳过 %d 字（超出页 %d..%d，需 D4 扩页）：%s'
              % (len(skip), BAKE_MIN_PAGE, BAKE_MAX_PAGE, ''.join(skip)[:100]))

    # 渲染
    cells = {}
    failed = []
    for ch in todo:
        g = render(ch)
        if not g:
            failed.append(ch)
        else:
            cells[ch] = g
    if failed:
        print('!! 渲染失败 %d 字：%s' % (len(failed), ''.join(failed)[:100]))
    place = {ch: free[i] for i, ch in enumerate(cells)}

    print('\n开始烘焙 %d 字' % len(place))

    # 写字体页表（两套字体都写；每页成对写 p 与 p+31）
    new_blobs = {}
    for fexp in FONT_EXPORTS:
        f_off = rows[fexp]['off']
        fpages, fpend = parse_pages(buf, f_off)
        ftail = bytes(buf[fpend: f_off + rows[fexp]['size']])
        assert len(ftail) == TAIL_LEN, 'tail len %d' % len(ftail)
        assert ftail[:4] == b'\x00\x01\x00\x00', 'CharactersPerPage != 256'
        for ch, (cx, cy) in place.items():
            _, pg, cr = gbk_idx(ch)
            for target in (pg, pg + MIRROR_DELTA):
                if target >= len(fpages):
                    raise SystemExit('页 %d 越界（共 %d 页），需 D4 扩页' % (target, len(fpages)))
                recs = fpages[target][1]
                if cr >= len(recs):
                    recs.extend([(0, 0, 0, 0)] * (cr + 1 - len(recs)))
                recs[cr] = (cx, cy, GW, GH)
        # prune：把被删除字的记录清成空（成对清）
        for ch in prune:
            gi = gbk_idx(ch)
            if not gi:
                continue
            _, pg, cr = gi
            for target in (pg, pg + MIRROR_DELTA):
                if target < len(fpages) and cr < len(fpages[target][1]):
                    fpages[target][1][cr] = (0, 0, 0, 0)
        new_blobs[fexp] = emit_pages(fpages, ftail)
        print(' exp%-2d 页表 %d 字节 -> %d 字节'
              % (fexp, rows[fexp]['size'], len(new_blobs[fexp])))

    # 纹理：两套纹理写同样的像素
    new_tex = {}
    for teXP in TEX_EXPORTS:
        o = rows[teXP]['off']
        blob = bytearray(buf[o:o + rows[teXP]['size']])
        us = struct.unpack('<I', blob[0x0E:0x12])[0]
        vs = struct.unpack('<I', blob[0x14:0x18])[0]
        for ch, (cx, cy) in place.items():
            g = cells[ch]
            for y in range(GH):
                base = HDR + (cy + y) * us + cx
                for x in range(GW):
                    if g[y][x]:
                        blob[base + x] = INK
        # prune：擦掉被删除字的像素
        for ch in prune:
            gi = gbk_idx(ch)
            if not gi:
                continue
            _, pg, cr = gi
            if pg < len(ps) and cr < len(ps[pg][1]):
                su, sv, w, h = ps[pg][1][cr]
                for y in range(h):
                    base = HDR + (sv + y) * us + su
                    for x in range(w):
                        blob[base + x] = 0
        new_tex[teXP] = bytes(blob)
        print(' exp%-2d 纹理写入 %d 字%s'
              % (teXP, len(place), '，擦除 %d 字' % len(prune) if prune else ''))

    # ---- 布局：优先原地覆写；尺寸变化才搬到文件尾并把导出表移到新尾部 ----
    out = bytearray(buf)
    rows2 = [dict(r) for r in rows]
    all_new = dict(new_blobs)
    all_new.update(new_tex)

    inplace = all(len(blob) == rows[exp]['size'] for exp, blob in all_new.items())
    if inplace:
        for exp, blob in all_new.items():
            o = rows[exp]['off']
            out[o:o + len(blob)] = blob
        print(' 布局：原地覆写（新旧尺寸一致，无需搬移）')
    else:
        # 现状：导出表 0x18 指向表首，各块紧随其后；名字表已位于文件尾。
        # 策略：新块追加到文件尾（名字表之后），再把新导出表也放到文件尾，改 0x18。
        for exp, blob in all_new.items():
            while len(out) % 4:
                out.append(0)
            rows2[exp]['off'] = len(out)
            rows2[exp]['size'] = len(blob)
            out += blob
        while len(out) % 4:
            out.append(0)
        new_table_off = len(out)
        out += b''.join(row_bytes(r) for r in rows2)
        struct.pack_into('<I', out, 0x18, new_table_off)
        print(' 布局：搬到文件尾（尺寸变化），导出表 -> 0x%X' % new_table_off)
    # 纹理像素结束绝对偏移（跟随各自 off）
    for teXP in TEX_EXPORTS:
        newoff = rows2[teXP]['off']
        struct.pack_into('<I', out, newoff + 0x33, newoff + HDR + USIZE * VSIZE)

    v = bytes(out)
    # 自检
    rv, _, _ = export_rows(v)
    for r in rv:
        assert row_bytes(r) == r['raw'], 'row %d 重编码失败' % r['i']
    for exp in list(new_blobs) + list(new_tex):
        assert rv[exp]['off'] == rows2[exp]['off']
        assert rv[exp]['size'] == rows2[exp]['size']
    v2, ps2, tail2 = None, None, None
    for fexp in FONT_EXPORTS:
        ps2, pend = parse_pages(v, rv[fexp]['off'])
        t2 = v[pend:rv[fexp]['off'] + rv[fexp]['size']]
        assert t2 == ftail, 'exp%d 尾部被破坏' % fexp
        for ch, (cx, cy) in place.items():
            _, pg, cr = gbk_idx(ch)
            assert ps2[pg][1][cr] == (cx, cy, GW, GH), '%r 页%d 记录未写入' % (ch, pg)
            assert ps2[pg + MIRROR_DELTA][1][cr] == (cx, cy, GW, GH), '%r 镜像未写入' % ch
    for teXP in TEX_EXPORTS:
        pe = struct.unpack('<I', v[rv[teXP]['off'] + 0x33:rv[teXP]['off'] + 0x37])[0]
        assert pe == rv[teXP]['off'] + HDR + USIZE * VSIZE, 'exp%d pixelend 错' % teXP

    # 墨水复核
    rb, _, _ = export_rows(v)
    baked2, _, _ = baked_map(v, rb)
    missing = [ch for ch in place if ch not in baked2]
    assert not missing, '写入后仍无墨水：%s' % ''.join(missing)

    open(UTX, 'wb').write(v)
    save_manifest(sorted(baked2), v)
    print('\n写入 %d bytes  sha1 %s' % (len(v), hashlib.sha1(v).hexdigest()))
    print('已烘焙总数 %d 字' % len(baked2))
    return 0


# ---------------------------------------------------------------- manifest
def load_manifest():
    if not os.path.exists(MANIFEST):
        return None
    try:
        return json.load(open(MANIFEST, encoding='utf-8'))
    except Exception:
        return None


def save_manifest(chars, buf):
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    json.dump(dict(utx_sha1=hashlib.sha1(buf).hexdigest(),
                   count=len(chars),
                   chars=''.join(chars)),
              open(MANIFEST, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('清单已更新：%s（%d 字）' % (MANIFEST, len(chars)))


def main():
    global UTX, CHS_DIR, MANIFEST
    ap = argparse.ArgumentParser(description='CBU 字库字符集工作链')
    ap.add_argument('--utx', default=None, help='覆盖 utx 路径（测试用，勿指向游戏目录）')
    ap.add_argument('--chs-dir', default=None, help='覆盖 CHS 文本目录（测试用）')
    ap.add_argument('--manifest', default=None, help='覆盖清单路径（测试用）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('report').set_defaults(func=cmd_report)
    sub.add_parser('scan').set_defaults(func=cmd_scan)
    cl = sub.add_parser('charlist')
    cl.add_argument('--out', default=None, help='输出路径（默认 Output/charlist.txt）')
    cl.add_argument('--check', default=None,
                    help='核对路径（文件或目录）：列出其中出现但字库没有的字')
    cl.set_defaults(func=cmd_charlist)

    b = sub.add_parser('bake')
    b.add_argument('--force', action='store_true', help='即使无新增也重烘')
    b.add_argument('--prune', action='store_true', help='同时抹除已不被 CHS 使用的字')
    b.set_defaults(func=cmd_bake)
    a = ap.parse_args()
    if a.utx:
        UTX = a.utx
    if a.chs_dir:
        CHS_DIR = a.chs_dir
    if a.manifest:
        MANIFEST = a.manifest
    return a.func(a) or 0


if __name__ == '__main__':
    sys.exit(main())
