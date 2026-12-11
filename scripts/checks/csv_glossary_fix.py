# -*- coding: utf-8 -*-
"""一校补漏：把术语表里已有、但译文里没落地的词改到位。

依据（2026-11-03 用户点名）：
  Undying → 不死之灵（启动器仍显示「运行 Undying」）
  Renewal → 重生     （Renewal Settings 仍显示 Renewal）
  ~ P     → ~ 帕仔   （日记结尾仍显示字面量 ~ P；术语表：日记结尾的署名）
以及同一类漏译：Sil Lith / Oneiros / Jemaas / Scarrow / Verago / Catacombs。

只改第 3 列（译文），原文列一律不动。
"""
import csv
import io
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, 'localization', 'csv', 'CHS')

URL_KEYS = {'[General].WebPage', '[General].Direct3DWebPage'}


def squash_spaces(v):
    """中文紧邻的孤立空格去掉；保留拉丁词之间的空格。"""
    v = re.sub(r'不死之灵 +(?=[一-鿿“])', '不死之灵', v)
    v = re.sub(r'(?<=[一-鿿]) +不死之灵', '不死之灵', v)
    v = re.sub(r'\s{2,}', ' ', v)
    return v


def edit_aeons(key, v):
    if key in ('[General].Start', '[General].Exit', '[General].Run'):
        v = v.replace('Undying', '不死之灵')
    if key == '[JEMANNAZTEE].Lines[1]':
        v = v.replace('玩 Undying、', '玩《不死之灵》、')
    if key == '[JEHG01BETHANY].Lines[1]':
        v = v.replace('Oneiros', '奥涅罗斯')
    if key == '[JEONE02SIL].Lines[1]':
        v = v.replace('“Sil Lith 居民”', '“翎羽人”').replace('Sil Lith 居民', '翎羽人')
    if key == '[JEONE02SIL].Title':
        v = v.replace('希尔·利斯', '翎羽人')
    if key == '[PAPMAN02LIZBETH].Lines[3]':
        v = v.replace('墓穴外', '地下墓穴外')
    # 全文件统一术语（同名不同写法）
    v = v.replace('杰玛斯首领', '蛮人首领').replace('杰玛斯人', '蛮人').replace('杰玛斯', '蛮人')
    v = v.replace('维拉戈', '红衣鬼影')
    v = v.replace('斯凯罗', '毒遁兽')
    v = v.replace('希尔·利斯', '翎羽人')
    # 日记署名 ~ P → ~ 帕仔（含 ~P / ~  P 变体）
    v = re.sub(r'~\s*P', '~ 帕仔', v)
    return v


def edit_plain_undying(key, v):
    if key in URL_KEYS:
        return v
    v = v.replace('Undying', '不死之灵')
    return squash_spaces(v)


def edit_undyingshellpc(key, v):
    if key in ('[RenewalSettingsGamePage].GameplayChangesText',
               '[RenewalSettingsGamePage].GoreText'):
        v = v.replace('Renewal', '重生')
        v = re.sub(r'重生 +(?=[一-鿿])', '重生', v)
    if key == '[ControlsWindow].LabelList[56]':
        v = v.replace('Renewal', '重生')
    if key == '[FindGameWindow].WindowTitleString':
        v = v.replace('Undying', '不死之灵')
        v = re.sub(r'不死之灵 +(?=[一-鿿])', '不死之灵', v)
    return v


def edit_subtitles(key, v):
    return v.replace('杰玛斯首领', '蛮人首领').replace('杰玛斯', '蛮人')


EDITORS = {
    'Aeons.csv': edit_aeons,
    'Core.csv': edit_plain_undying,
    'Window.csv': edit_plain_undying,
    'Startup.csv': edit_plain_undying,
    'undying.csv': edit_plain_undying,
    'undyingshellpc.csv': edit_undyingshellpc,
    'Subtitles.csv': edit_subtitles,
}


def main():
    total = 0
    for fn, ed in EDITORS.items():
        p = os.path.join(CSV, fn)
        raw = open(p, 'rb').read()
        bom = raw[:3] == b'\xef\xbb\xbf'
        text = raw.decode('utf-8-sig')
        lines = text.splitlines(keepends=True)
        out, changed = [], 0
        for line in lines:
            body = line.rstrip('\r\n')
            eol = line[len(body):]
            if not body.strip():
                out.append(line)
                continue
            fields = next(csv.reader([body]))
            key = fields[0] if fields else ''
            if len(fields) >= 3:
                old = fields[2]
                new = ed(key, old)
                if new != old:
                    buf = io.StringIO()
                    csv.writer(buf, lineterminator='').writerow(fields[:2] + [new])
                    out.append(buf.getvalue() + eol)
                    changed += 1
                    continue
            elif len(fields) == 2 and fn == 'Aeons.csv' and key == '[General].Product':
                out.append(body + ',不死之灵' + eol)
                changed += 1
                continue
            out.append(line)
        if changed:
            data = ''.join(out)
            open(p, 'wb').write((b'\xef\xbb\xbf' if bom else b'') + data.encode('utf-8'))
            print('%-22s 改 %d 行' % (fn, changed))
            total += changed
    print('合计 %d 行' % total)


if __name__ == '__main__':
    main()
