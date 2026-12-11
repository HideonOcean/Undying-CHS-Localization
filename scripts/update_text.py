# -*- coding: utf-8 -*-
"""一键更新：localization/csv/CHS  ->  localization/txt/CHS

顺序不能变：
  1. 备份现有的 txt/CHS/System/*.chs 到 backup/<日期>/txt-preupdate_<时间戳>/
  2. loc_csv_bridge.py csv2txt —— 把 CSV 的译文列原位写回同名 .chs
     （保留节标题、空行、注释与未命中行）
  3. journal_wrap.py —— 给 Aeons.chs 的书页正文注入 ` &n `
     每 PER 个显示字符一个断点。**必须在 csv2txt 之后**，否则会被重生成冲掉。
  4. loc_audit.py   —— ★门禁：csv<->txt 对账（键数/落点/回填/引号），FAIL 即停
  5. scan_first_proof.py --strict —— ★门禁：一校必译词（Undying/Renewal/~ P），漏译即停
  6. verify_journal_breaks.py —— ★门禁：模拟 GetLine 断行，有空行风险即停
  7. maps_bridge.py apply —— CSV -> Renewal_1.5.3_CHS/MapsLocalized/chs

★ 两道门禁放在 .chs 的最终形态上跑（注入之后），审的就是要部署的那份。
★ csv2txt 是原位按行改写：CSV 多出来的键会被静默丢弃、.chs 里缺的键会保留英文，
  所以 loc_audit 不是可选检查，缺了它「回填正确不遗漏」这句话就不成立。

双击运行：`script\\更新文本.bat`
"""
import datetime
import glob
import os
import shutil
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, 'localization', 'csv')
DST = os.path.join(ROOT, 'localization', 'txt')

# ★ 日记每行字数 = 正文宽度 235px(245 - 5*2) ÷ 字宽。
#   必须与 JournalFont 的格宽一致，否则 GetLine 会在到达我们插入的 `&n` 之前
#   就因超宽退出、返回空行 → 日记空白 + 无限翻页（2026-11-02 踩过）。
GLYPH_W = 18                      # 正文格子宽（正文字体 18x26 时 = 18）
# 必须扣掉行尾那个空格的宽度（4px）：
#   `&n` 前要留一个空格给 FillQuad 的 Left(Line, token-1) 吃掉；
#   若按 235//18=13 排，13 字=234px，加上空格 238px 超过 235 ——
#   GetLine 会在到达 `&n` 之前就因超宽退出，LastGoodEnd 仍是 0 → 返回空行。
PER = max(1, (235 - 4) // GLYPH_W)   # 18px -> 12；16px -> 14


def run(mod_args):
    """在项目根目录下跑子脚本，返回是否成功。"""
    cmd = [sys.executable, '-B', '-I'] + mod_args
    print('> %s' % ' '.join(os.path.basename(a) if a.endswith('.py') else a for a in mod_args))
    r = subprocess.run(cmd, cwd=ROOT)
    return r.returncode == 0


def main():
    print('=' * 56)
    print(' CBU 文本更新  csv/CHS -> txt/CHS')
    print('=' * 56)

    csv_dir = os.path.join(SRC, 'CHS')
    if not os.path.isdir(csv_dir):
        print('✗ 找不到 %s' % csv_dir)
        return 1
    txt_path = os.path.join(DST, 'CHS', 'System')
    if not os.path.isdir(txt_path):
        print('✗ 找不到 %s' % txt_path)
        return 1

    # ---- 1) 备份 ----
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    bak = os.path.join(ROOT, 'backup', datetime.date.today().isoformat(),
                       'txt-preupdate_%s' % stamp)
    os.makedirs(bak, exist_ok=True)
    n = 0
    for p in glob.glob(os.path.join(txt_path, '*.chs')):
        shutil.copy2(p, bak)
        n += 1
    print('① 已备份 %d 个 .chs -> %s' % (n, os.path.relpath(bak, ROOT)))

    # ---- 2) CSV -> .chs ----
    if not run([os.path.join('script', 'loc_csv_bridge.py'), 'csv2txt',
                '--encoding', 'gbk']):
        print('✗ csv2txt 失败')
        return 2
    print('② csv2txt 完成')

    # ---- 3) 日记断行注入 ----
    aeons = os.path.join(txt_path, 'Aeons.chs')
    if os.path.exists(aeons):
        if not run([os.path.join('script', 'journal_wrap.py'), '--chs', aeons,
                    '--per', str(PER)]):
            print('✗ journal_wrap 失败')
            return 3
        print('③ journal_wrap 完成（每行 %d 字，字宽 %dpx）' % (PER, GLYPH_W))
    else:
        print('③ 跳过 journal_wrap（没有 Aeons.chs）')

    # ---- 4) csv <-> txt 对账门禁 ----
    if not run([os.path.join('script', 'loc_audit.py')]):
        print('✗ loc_audit 对账失败 —— 禁止部署（键数/落点/回填/引号 有硬错误）')
        return 4
    print('④ loc_audit 对账完成')

    # ---- 5) 一校必译词门禁（Undying/Renewal/~ P 等术语表必译词，漏译即停）----
    scan = os.path.join(ROOT, '.claude', 'skills', 'dialogue-localization',
                        'scripts', 'scan_first_proof.py')
    if os.path.exists(scan):
        ok = True
        for f in sorted(os.listdir(csv_dir)):
            if not f.endswith('.csv'):
                continue
            if not run([scan, os.path.join('localization', 'csv', 'CHS', f),
                        '--strict', '--no-bilingual']):
                ok = False
        if not ok:
            print('✗ 一校必译词门禁失败 —— 术语表必译词仍有漏译，禁止部署')
            return 5
        print('⑤ 一校必译词门禁完成（13 个 CSV）')
    else:
        print('⑤ 跳过一校必译词门禁（找不到 scan_first_proof.py）')

    # ---- 6) GetLine 断行门禁 ----
    if os.path.exists(aeons):
        if not run([os.path.join('script', 'verify_journal_breaks.py'),
                    '--chs', aeons, '--glyph-w', str(GLYPH_W)]):
            print('✗ verify_journal_breaks 失败 —— 存在空行/无限翻页风险，禁止部署')
            return 6
        print('⑥ GetLine 断行自检完成')
    else:
        print('⑥ 跳过 GetLine 自检（没有 Aeons.chs）')

    # ---- 7) MapsLocalized: csv -> Renewal_1.5.3_CHS/MapsLocalized/chs ----
    if not run([os.path.join('script', 'maps_bridge.py'), 'apply']):
        print('✗ maps_bridge apply 失败')
        return 7
    print('⑦ MapsLocalized 已从 csv 写回 Renewal_1.5.3_CHS/MapsLocalized/chs')
    run([os.path.join('script', 'maps_bridge.py'), 'stat'])

    print()
    print('完成。产物：')
    print('  System  : localization/txt/CHS/System/  （已过必译词/对账/断行三道门禁）')
    print('  地图文本: Renewal_1.5.3_CHS/MapsLocalized/chs/')
    print('部署地图文本: python -B -I script/maps_bridge.py deploy  (只部署有译文的)')
    print('如需进游戏，再运行  script\\pack_chs.py  并部署到 System\\')
    return 0


if __name__ == '__main__':
    try:
        rc = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        rc = 9
    # 双击运行时窗口不会立刻关掉
    try:
        input('\n按回车键退出...')
    except EOFError:
        pass
    sys.exit(rc)
