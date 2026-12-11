# -*- coding: utf-8 -*-
"""地图本地化文本桥：MapsLocalized 的 schema/csv 双向同步。

背景
----
游戏内的地图专属文本（例：`Press F3 to Access Your Journal`）**不在 System 的 .chs 里**，
而在 `Maps/*.sac`（zlib 压缩）。Renewal 提供了外部覆盖机制：

    EngineRenewal.dll 内含格式串  ..\\MapsLocalized\\%s\\%s
    => <游戏>\\MapsLocalized\\<语言>\\<地图>.chs

所以这条链是独立于 System 的：

    localization/txt/FR/MapsLocalized/<map>.frt   keyed 法文参照（cp1252）
    localization/txt/ENG/MapsLocalized/<map>.int  英文原文池（从 .sac 解压恢复，**无键**）
    Renewal_1.5.3_CHS/MapsLocalized/chs/<map>.chs keyed 中文目标（GBK，含 #fr= 注释）
    localization/csv/CHS/MapsLocalized/<map>.csv  本脚本维护的中间表

★ 英文池没有键名（.sac 里不带 FR 键），所以**法文是唯一可靠的 keyed 参照**，
  英文池作为同义核对。翻译时两者并看。

用法：
  python -B -I script/maps_bridge.py build      # schema + FR -> csv（保留已有译文）
  python -B -I script/maps_bridge.py apply      # csv -> chs（原位，保留 #fr 注释）
  python -B -I script/maps_bridge.py stat       # 统计
"""
import argparse
import csv
import glob
import os
import re
import shutil
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FR_DIR = os.path.join(ROOT, 'localization', 'txt', 'FR', 'MapsLocalized')
ENG_DIR = os.path.join(ROOT, 'localization', 'txt', 'ENG', 'MapsLocalized')
CHS_DIR = os.path.join(ROOT, 'Renewal_1.5.3_CHS', 'MapsLocalized', 'chs')
CSV_DIR = os.path.join(ROOT, 'localization', 'csv', 'CHS', 'MapsLocalized')

HEADER = ['键值', '法文参照', '译文']


def parse_schema(path, enc):
    """解析 keyed schema -> [(section, key, value)]，保持文件顺序。"""
    out = []
    cur = None
    for line in open(path, 'rb').read().decode(enc, errors='replace').splitlines():
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            cur = s[1:-1]
            continue
        if cur and '=' in s and not s.startswith('#') and not s.startswith(';'):
            k, v = s.split('=', 1)
            out.append((cur, k.strip(), v))
    return out


def csv_key(sec, key):
    return '%s.%s' % (sec, key)


def cmd_build():
    os.makedirs(CSV_DIR, exist_ok=True)
    n_files = n_rows = n_done = 0
    for fr_path in sorted(glob.glob(os.path.join(FR_DIR, '*.frt'))):
        stem = os.path.splitext(os.path.basename(fr_path))[0]
        chs_path = os.path.join(CHS_DIR, stem + '.chs')
        if not os.path.exists(chs_path):
            continue
        fr = {(s, k): v for s, k, v in parse_schema(fr_path, 'cp1252')}
        chs = {(s, k): v for s, k, v in parse_schema(chs_path, 'gbk')}
        rows = []
        for (sec, key), fv in fr.items():
            if not fv or fv.strip().lower() in ('triggered', 'none'):
                continue
            if fv.strip().startswith('+'):
                continue                      # Objectives 之类的令牌
            rows.append([csv_key(sec, key), fv, chs.get((sec, key), '')])
        if not rows:
            continue
        out = os.path.join(CSV_DIR, stem + '.csv')
        with open(out, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, lineterminator='\r\n')
            w.writerow(HEADER)
            w.writerows(rows)
        n_files += 1
        n_rows += len(rows)
        n_done += sum(1 for r in rows if r[2].strip())
    print('build: %d 个地图 CSV，%d 行，已有译文 %d 行' % (n_files, n_rows, n_done))


def cmd_apply():
    n_files = n_rows = 0
    for csv_path in sorted(glob.glob(os.path.join(CSV_DIR, '*.csv'))):
        stem = os.path.splitext(os.path.basename(csv_path))[0]
        chs_path = os.path.join(CHS_DIR, stem + '.chs')
        if not os.path.exists(chs_path):
            continue
        trans = {}
        with open(csv_path, 'rb') as f:
            data = f.read()
        if data[:3] == b'\xef\xbb\xbf':
            data = data[3:]
        for row in csv.reader(data.decode('utf-8').splitlines()):
            if len(row) < 3 or row[0] == HEADER[0] or not row[0].strip():
                continue
            if row[2].strip():
                trans[row[0]] = row[2]
        if not trans:
            continue
        # ★ 字节级原位改写，绝不解码重编码整个文件：
        #   `#fr=` 法文注释是 cp1252 字节（é=0xE9），整文件按 GBK 读会变 �；
        #   只替换命中行的「键=值」段，注释/其它行原样保留。
        data_chs = open(chs_path, 'rb').read()
        raw_lines = data_chs.split(b'\r\n')
        cur = None
        changed = 0
        out = []
        for raw_line in raw_lines:
            line_str = raw_line.decode('cp1252', errors='replace')
            s = line_str.strip()
            if s.startswith('[') and s.endswith(']'):
                cur = s[1:-1]
                out.append(raw_line)
                continue
            if cur and '=' in s and not s.startswith('#') and not s.startswith(';'):
                k = s.split('=', 1)[0].strip()
                v = trans.get(csv_key(cur, k))
                if v is not None:
                    eol = b'\r' if raw_line.endswith(b'\r') else b''
                    out.append(k.encode('gbk') + b'=' + v.encode('gbk') + eol)
                    changed += 1
                    continue
            out.append(raw_line)
        if out and out[-1] != b'':
            out.append(b'')
        open(chs_path, 'wb').write(b'\r\n'.join(out))
        n_files += 1
        n_rows += changed
    print('apply: %d 个地图 .chs，写入 %d 行' % (n_files, n_rows))


GAME_DIR = os.environ.get('CBU_GAME_DIR', r'E:\Games\Clive Barkers Undying')


def cmd_deploy():
    """只部署**有译文**的地图到 <游戏>\MapsLocalized\chs\。

    ★ 绝不能把空值 schema 全部部署 —— `Title=` 为空很可能把地图标题清空。
    """
    dst_dir = os.path.join(GAME_DIR, 'MapsLocalized', 'chs')
    os.makedirs(dst_dir, exist_ok=True)
    n = 0
    for chs_path in sorted(glob.glob(os.path.join(CHS_DIR, '*.chs'))):
        rows = parse_schema(chs_path, 'gbk')
        if not any(v.strip() for _, _, v in rows):
            continue
        shutil.copyfile(chs_path, os.path.join(dst_dir, os.path.basename(chs_path)))
        n += 1
        print('  %-24s -> 已部署' % os.path.basename(chs_path))
    print('deploy: %d 个地图（只含有译文的）' % n)


def cmd_stat():
    total = done = 0
    files = 0
    for csv_path in sorted(glob.glob(os.path.join(CSV_DIR, '*.csv'))):
        files += 1
        with open(csv_path, 'rb') as f:
            data = f.read()
        if data[:3] == b'\xef\xbb\xbf':
            data = data[3:]
        for row in csv.reader(data.decode('utf-8').splitlines()):
            if len(row) < 3 or row[0] == HEADER[0] or not row[0].strip():
                continue
            total += 1
            if row[2].strip():
                done += 1
    print('MapsLocalized: %d 个地图，%d / %d 行已译（%.1f%%）'
          % (files, done, total, 100.0 * done / max(1, total)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['build', 'apply', 'deploy', 'stat'])
    a = ap.parse_args()
    {'build': cmd_build, 'apply': cmd_apply, 'deploy': cmd_deploy, 'stat': cmd_stat}[a.cmd]()


if __name__ == '__main__':
    main()
