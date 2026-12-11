# -*- coding: utf-8 -*-
"""csv <-> txt(.chs) 对账门禁 —— 确保键数对得上、回填正确、不遗漏。

为什么需要（2026-11-03）
------------------------
csv2txt 是**原位按行改写**：CSV 里多出来的键在 .chs 里找不到落点会被静默丢弃，
.chs 里有的键在 CSV 里缺失则会保留英文而无人知晓。
另外 `unguard` 曾是启发式（`'` + `=+-@` 就剥引号），若作用在**译文**上，
会把「以单引号开头的正文」吃掉首字符 —— 用户点名过这个风险。

本脚本检查四项（退出码非 0 = 有硬错误）：
  1. 键数一致：CHS CSV 键集 == ENG CSV 键集（ENG CSV 由原文 .int 生成，是全集基准）
  2. 有落点：每个 CHS CSV 键都能在对应 .chs 中定位（无孤儿键）
  3. 回填一致：CSV 译文 == .chs 现值（journal_wrap/objectives 注入的空白与 `&n` 归一后再比）
  4. 引号安全：译文以 `'` 开头时，.chs 里也必须以 `'` 开头（防 unguard 吞字）

用法：
  python -B -I script/loc_audit.py [--csv-root localization/csv] [--txt-root localization/txt]
"""
import argparse
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loc_csv_bridge as L

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_csv_rows(path):
    d = open(path, 'rb').read()
    if d[:3] == b'\xef\xbb\xbf':
        d = d[3:]
    rows = [r for r in csv.reader(d.decode('utf-8').splitlines()) if r]
    return [r for r in rows if r[0] != L.HEADER3[0] and r[0] != L.HEADER2[0]]


def norm_for_compare(v):
    """去掉 journal_wrap 注入的空白与 &n，只比实义字符。"""
    v = v.replace('&n', '')
    v = v.replace('~ P', '').replace('~P', '')
    return re.sub(r'\s+', '', v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv-root', default=os.path.join(ROOT, 'localization', 'csv'))
    ap.add_argument('--txt-root', default=os.path.join(ROOT, 'localization', 'txt'))
    a = ap.parse_args()

    chs_dir = os.path.join(a.csv_root, 'CHS')
    eng_dir = os.path.join(a.csv_root, 'ENG')
    sys_dir = os.path.join(a.txt_root, 'CHS', 'System')

    errors, warns = [], []
    n_rows = n_tr = 0

    for fn in sorted(os.listdir(chs_dir)):
        if not fn.endswith('.csv'):
            continue
        base = fn[:-4]
        chs_rows = read_csv_rows(os.path.join(chs_dir, fn))
        chs_keys = {r[0] for r in chs_rows}

        # --- 1. 键数：与 ENG CSV 全集对齐 ---
        eng_path = os.path.join(eng_dir, base + '.csv')
        if os.path.exists(eng_path):
            eng_keys = {r[0] for r in read_csv_rows(eng_path)}
            miss = sorted(eng_keys - chs_keys)
            extra = sorted(chs_keys - eng_keys)
            if miss:
                errors.append('%s: CHS CSV 缺 %d 键（有原文未建行）%s' % (base, len(miss), miss[:3]))
            if extra:
                warns.append('%s: CHS CSV 多 %d 键（ENG 无对应）%s' % (base, len(extra), extra[:3]))

        # --- 2/3/4. 落点、回填、引号 ---
        chs_path = os.path.join(sys_dir, base + '.chs')
        if not os.path.exists(chs_path):
            if chs_keys:
                errors.append('%s: 有 CSV 但无 .chs' % base)
            continue
        text = open(chs_path, 'rb').read().decode('gbk', errors='replace')
        recs = L.parse_ini(text)
        bykey = {L.csv_key(r): r['value'] for r in recs}

        # ★ Lines[] 按**节整体**比对：journal_wrap 会把整条日记拼接后重新分块，
        #   逐键（Lines[0]/[1]/[2]）必然对不上，但整节内容必须一致。
        sec_of = lambda k: k.split('].', 1)[0] + ']' if '].' in k else ''
        csv_lines = {}
        chs_lines = {}
        for r in chs_rows:
            if '.Lines[' in r[0]:
                csv_lines.setdefault(sec_of(r[0]), []).append(r[2] if len(r) > 2 else '')
        for r in recs:
            if r['key'].startswith('Lines['):
                sec = '[%s]' % r['section']
                chs_lines.setdefault(sec, []).append(r['value'])

        orphan, mismatch, quote_bad = [], [], []
        for r in chs_rows:
            k = r[0]
            n_rows += 1
            if '.Lines[' in k:
                continue                       # 交由下面按节比对
            if k not in bykey:
                orphan.append(k)
                continue
            trs = r[2] if len(r) > 2 else ''
            if not trs.strip():
                continue
            n_tr += 1
            cur = bykey[k]
            if trs == cur:
                continue
            if norm_for_compare(trs) == norm_for_compare(cur):
                continue
            mismatch.append((k, cur[:40], trs[:40]))
            if trs.startswith("'") and not cur.startswith("'"):
                quote_bad.append(k)

        # 按节比对 Lines
        for sec, trs_list in csv_lines.items():
            a_ = norm_for_compare(''.join(trs_list))
            b_ = norm_for_compare(''.join(chs_lines.get(sec, [])))
            if a_ and a_ != b_:
                mismatch.append((sec + '.Lines[*]', b_[:40], a_[:40]))
                n_tr += 1

        if orphan:
            errors.append('%s: CSV 键在 .chs 无落点 %d 个 %s' % (base, len(orphan), orphan[:3]))
        if mismatch:
            errors.append('%s: 回填不一致 %d 行 %s' % (base, len(mismatch), mismatch[:2]))
        if quote_bad:
            errors.append('%s: 译文首字符单引号被吞 %d 行 %s' % (base, len(quote_bad), quote_bad[:3]))

    print('对账：CSV 行 %d，有译文 %d' % (n_rows, n_tr))
    for w in warns:
        print('  [WARN] ' + w)
    if errors:
        print('\n[ERROR] %d 项：' % len(errors))
        for e in errors:
            print('  ✗ ' + e)
        print('\nloc_audit：FAIL')
        return 1
    print('  ✓ 键数一致、全部有落点、回填一致、引号安全')
    print('loc_audit：PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())