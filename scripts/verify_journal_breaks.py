# -*- coding: utf-8 -*-
"""GetLine 断行模拟自检 —— 字体/文本链路共用。

为什么必须有这一步
------------------
游戏书页（日记正文 / objectives / 地图消息）由 `FillQuad -> GetLine` 渲染：
`GetLine` 按固定行宽 **235px**（245 - 5*2）切行，**只认 ASCII 空格与 `&n`** 做断点。
一旦「两个断点之间的显示宽度」超过行宽，`GetLine` 在到达下一个断点**之前**
因超宽退出，`LastGoodEnd` 尚未被设置 → 返回空行 → 该条之后全空白
+ `NumPages` 无限增长（hittable：日记页空白 / Objectives 页空白 / 无限翻页）。

因此：
- 文本处改了字数、或
- 字体处改了格宽/字号（直接决定每字像素宽）

都可能复现。文本处和字体处的“上线前自检”都必须跑本脚本作为门禁。

用法
----
  python -B -I script/verify_journal_breaks.py \
      --chs localization/txt/CHS/System/Aeons.chs [--glyph-w 18] [--maxpx 235]

无输出即通过；有 `★` 行即该节存在空行风险，禁止部署。
退出码：0 通过 / 1 有风险。
"""
import argparse
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ASCII_W = 9      # 18px 字号下 ASCII 平均宽；随字体处传参微调
SPACE_W = 4      # 断点空格宽
CJK_W  = 18      # 汉字/全角宽，由 --glyph-w 覆盖


def gk_width(p, gw):
    w = 0
    i = 0
    while i < len(p):
        b = p[i]
        if b < 0x80:
            w += SPACE_W if b == 0x20 else ASCII_W
            i += 1
        else:
            w += gw
            i += 2
    return w


def getline(src, maxpx, gw):
    i = 0
    LastGoodEnd = 0
    FoundWord = False
    W = 0
    L = len(src)
    while i < L:
        ch = src[i:i + 1]
        if ch == b'&' or W > maxpx:
            break
        if ch != b' ':
            FoundWord = True
        elif FoundWord:
            LastGoodEnd = i
            FoundWord = False
        i += 1
        if i < L:
            W = gk_width(src[:i], gw)
        else:
            LastGoodEnd = i
            break
    if i < L and src[i:i + 1] == b'&':
        return src[:i + 2], i + 2          # 含 &n（断点）
    return src[:LastGoodEnd], LastGoodEnd  # 可能空行


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--chs', required=True)
    ap.add_argument('--glyph-w', type=int, default=int(os.environ.get('CBU_GLYPH_W', 18)))
    ap.add_argument('--maxpx', type=int, default=235)
    a = ap.parse_args()

    t = open(a.chs, 'rb').read().decode('gbk', errors='replace')
    cur = None
    secs = {}
    for l in t.splitlines():
        s = l.strip()
        if s.startswith('[') and s.endswith(']'):
            cur = s[1:-1]
        elif cur and '=' in s and not s.startswith(';') and not s.startswith('//'):
            k, v = s.split('=', 1)
            secs.setdefault(cur, {})[k] = v

    bad = []

    # ── 书页节分两组（2026-11-03）──────────────────────────────
    #   判据 = 有 Title= 且有 Lines[（92 个日记页全满足）。
    #   A 含标记  = 带 journalart 或 ~P / ~P / ~ 帕仔  —— 历史「能显示」的一组
    #   B 无标记  = 两者皆无 —— 「日记空白/无限翻页」复现的全部怀疑池（含用户报告 5 条）
    #   分组的价值：A 组应恒 PASS（游戏里显示正常）；B 组是 ~P 页终止符实验的靶子。
    grp = {'A_含标记(journalart/~P)': [], 'B_无标记(待补~P终止符)': []}
    for sec, kv in sorted(secs.items()):
        has_title = 'Title' in kv
        has_lines = any(k.startswith('Lines[') for k in kv)
        joined = ' '.join(x for x in kv.values())
        has_mark = ('journalart' in joined or '~ P' in joined
                    or '~P' in joined or '~ 帕仔' in joined)
        if not ((has_title and has_lines) or sec.startswith('JE_') or has_mark):
            continue
        grp['A_含标记(journalart/~P)' if has_mark else 'B_无标记(待补~P终止符)'].append(sec)

    # 先陈列分组（说明谁是靶子）
    print('书页节分组：')
    for name, secs_ in grp.items():
        print('  %-28s %3d 个   %s %s' % (
            name, len(secs_), ' '.join(secs_[:8]),
            ('…共%d' % len(secs_)) if len(secs_) > 8 else ''))
    print()

    for grpname, sec_list in grp.items():
        for sec in sec_list:
            kv = secs[sec]
            src = b''
            for kk in sorted(kv):
                if kk.startswith('Lines[') and kv[kk].strip():
                    src += kv[kk].encode('gbk')
            if src and _sim(src, a, sec):
                bad.append((grpname, sec))

    # objectives 拼接：剥 id, 前缀后按 " &n &n " 连接
    po = secs.get('AeonsPlayer', {})
    ob = ''
    for n in range(100):
        v = po.get('ObjectivesText[%d]' % n, '')
        if v:
            body = v.split(',', 1)[1] if ',' in v else v
            ob += body + ' &n &n '
    if ob:
        s2 = ob.encode('gbk')
        hit = False
        rest = s2
        for _ in range(400):
            if not rest:
                break
            line, used = getline(rest, a.maxpx, a.glyph_w)
            if line == b'':
                hit = True
                break
            rest = rest[used:]
        if hit:
            print('★ ObjectivesText 拼接存在空行风险')
            bad.append('<ObjectivesText>')

    # 按组分报风险
    mark_bad = [sec for g, sec in bad if g.startswith('A_')]
    nomark_bad = [sec for g, sec in bad if g.startswith('B_')]
    obj_bad = [sec for sec in bad if not isinstance(sec, tuple)]

    fail = mark_bad or nomark_bad or obj_bad
    if fail:
        print('—— 分组断行自检：FAIL ——')
        if obj_bad:
            print('  ★ ObjectivesText 空行风险')
        if mark_bad:
            print('  ★ A·含标记(有 journalart/~P) 出问题 %d 个：%s'
                  % (len(mark_bad), ' '.join(mark_bad[:12])))
        if nomark_bad:
            print('  ★ B·无标记(待补~P) 出问题 %d 个：%s'
                  % (len(nomark_bad), ' '.join(nomark_bad[:12])))
        return 1
    print('—— 分组断行自检：PASS ——  A·含标记 OK 且 B·无标记 OK'
          '（%s，%dpx 行宽，每字 %dpx）'
          % (os.path.basename(a.chs), a.maxpx, a.glyph_w))
    return 0


def _sim(src, a, sec):
    rest = src
    hit = False
    for _ in range(600):
        if not rest:
            break
        line, used = getline(rest, a.maxpx, a.glyph_w)
        if line == b'':
            hit = True
            break
        rest = rest[used:]
    if hit:
        print('★ [%s] 存在空行风险（剩余 %d B）' % (sec, len(rest)))
    return hit


if __name__ == '__main__':
    sys.exit(main())