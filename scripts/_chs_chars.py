# -*- coding: utf-8 -*-
"""统一收集「游戏内实际要显示的汉字」（字体烘焙的唯一字集来源）。

★ 为什么必须同时扫两处：
  - `localization/txt/CHS/System/*.chs`  —— 引擎/UI/书页/字幕正文
  - `Renewal_1.5.3_CHS/MapsLocalized/chs/*.chs` —— 地图专属文本（门提示、区域名…）

2026-11-03 踩过：只扫 System（2066 字）时，地图译文新增的
「北坊垒墅岩庙敲橇牧舟芝触踩轰雪」等 15 个字没有任何字形，
游戏里显示为空白 —— 字体覆盖检查必须覆盖两条文本链的并集。

★ 只取「键=值」的值部分，跳过注释：
  地图 .chs 的 `#fr=` 是 **cp1252** 法文注释（é=0xE9），按 GBK 解码会变成乱码，
  若把它们计入字集，会把一堆伪字符烘进图集。
"""
import glob
import os


def collect(project_root='.'):
    chars = set()

    def take(path, values_only):
        try:
            raw = open(path, 'rb').read()
        except OSError:
            return
        for line in raw.decode('gbk', errors='ignore').splitlines():
            s = line.strip()
            if not s or s.startswith('#') or s.startswith(';') or s.startswith('//'):
                continue
            if values_only:
                if '=' not in s:
                    continue
                s = s.split('=', 1)[1]
            chars.update(c for c in s if ord(c) > 0x7F)

    for p in sorted(glob.glob(os.path.join(project_root, 'localization', 'txt', 'CHS', 'System', '*.chs'))):
        take(p, values_only=False)
    for p in sorted(glob.glob(os.path.join(project_root, 'Renewal_1.5.3_CHS', 'MapsLocalized', 'chs', '*.chs'))):
        take(p, values_only=True)
    return {c for c in chars if len(c.encode('gbk', errors='ignore')) == 2}
