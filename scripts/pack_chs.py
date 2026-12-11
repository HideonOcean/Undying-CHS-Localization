# -*- coding: utf-8 -*-
"""把 localization/txt/CHS/System 的译文同步进 Renewal_1.5.3_CHS 语言包。

纪律：
  * 只覆盖**已翻译**的文件；未翻译的（驱动/编辑器）保留英文占位，不做假翻译；
  * 同步后重生成 _manifest.txt（记录每个文件来源与字节数、sha1）；
  * 包内 System 目录保持原文件名集合（不新增、不删除），避免 System.ini 引用断裂。
用法：python -B -I script/pack_chs.py [--dry]
"""
import glob
import hashlib
import io
import os
import shutil
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

SRC = 'localization/txt/CHS/System'
PKG = 'Renewal_1.5.3_CHS/System'
MANIFEST = 'Renewal_1.5.3_CHS/_manifest.txt'
DRY = '--dry' in sys.argv


def sha1(p):
    return hashlib.sha1(open(p, 'rb').read()).hexdigest()


def main():
    tr = {os.path.basename(p)[:-4]: p for p in sorted(glob.glob(SRC + '/*.chs'))}
    existing = {os.path.basename(p)[:-4] for p in glob.glob(PKG + '/*.chs')}

    rows = []
    synced = kept = 0
    for stem, src in sorted(tr.items()):
        dst = os.path.join(PKG, stem + '.chs')
        size = os.path.getsize(src)
        if not DRY:
            shutil.copyfile(src, dst)
        rows.append((stem + '.chs', 'translated', size, sha1(src)))
        synced += 1
        print('%-24s <- 译文 %7d B  %s' % (stem + '.chs', size, sha1(src)[:12]))

    # 未翻译的保持英文占位
    for stem in sorted(existing - set(tr)):
        p = os.path.join(PKG, stem + '.chs')
        rows.append((stem + '.chs', 'english-placeholder', os.path.getsize(p), sha1(p)))
        kept += 1

    if not DRY:
        rows.sort()
        with io.open(MANIFEST, 'w', encoding='utf-8', newline='\n') as f:
            f.write('=== CBU 简体中文语言包 ===\n')
            f.write('=== System/*.chs 清单（translated=已翻译；english-placeholder=保留英文）===\n\n')
            for name, kind, size, h in rows:
                f.write('%-24s %-20s %8d B  sha1=%s\n' % (name, kind, size, h[:12]))
            f.write('\n合计 %d 个（译文 %d，英文占位 %d）\n' % (len(rows), synced, kept))
    print('\n%s：译文 %d 个，英文占位 %d 个，合计 %d' %
          ('dry-run' if DRY else '同步完成', synced, kept, len(rows)))


if __name__ == '__main__':
    main()
