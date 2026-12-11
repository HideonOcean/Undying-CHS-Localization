# -*- coding: utf-8 -*-
"""汇总 Undying 特殊术语：人物/地名/武器/弹药/魔法/物品/敌人。

来源（按权威度）：
  1. UnrealScript 源码 ItemName / PickupMessage（物品、武器、弹药、魔法）
  2. ENG CSV 全文（人名、地名出现频次）
  3. 现有术语台账 terms-21153.csv（已定译名）
  4. Maps/*.sac 与 maps.xml（区域名）

产出：
  localization/术语总览.md            人读版
  localization/csv/term-candidates.csv 候选表（不匹配 terms*.csv，不会被当成术语表）
"""
import os
import re
import io
import csv
import json
import glob
import collections

BASE = os.path.join('localization', 'csv')
ENG = os.path.join(BASE, 'ENG')
GLOSS = os.path.join(BASE, 'terms-21153.csv')
OUT_MD = os.path.join('localization', '术语总览.md')
OUT_CSV = os.path.join(BASE, 'term-candidates.csv')

# ---------------------------------------------------------------- 人工整理表
# (英文, 建议译名, 类别, 备注)
TERMS = [
    # ---- 人物 ----
    ("Jeremiah Covenant", "耶利米·考文南特", "人物", "考文南特家长子"),
    ("Ambrose Covenant", "安布罗斯·考文南特", "人物", "老四"),
    ("Bethany Covenant", "贝瑟尼·考文南特", "人物", "二姐"),
    ("Lizbeth Covenant", "丽兹贝丝·考文南特", "人物", "五妹，主要反派"),
    ("Aaron Covenant", "亚伦·考文南特", "人物", "老三"),
    ("Joseph Covenant", "约瑟夫·考文南特", "人物", "父亲"),
    ("Evaline Covenant", "伊芙琳·考文南特", "人物", "母亲"),
    ("Gwendolyn", "格温多林", "人物", "家族成员"),
    ("Patrick Galloway", "帕特里克·加洛韦", "人物", "主角"),
    ("Otto Keisinger", "奥托·凯辛格", "人物", "反派学者"),
    ("Undying King", "不朽之王", "人物", "最终首领"),
    ("Professor Tarver", "塔弗教授", "人物", "学者"),
    ("Sedgewick", "塞奇威克", "人物", "灯塔看守"),
    ("Jemaas", "杰玛斯", "人物", "特桑提首领"),
    ("Scarrow", "斯卡罗", "人物/敌人", "特桑提敌人"),
    ("Trsanti", "特桑提", "人物", "族群名"),
    ("Irishman", "爱尔兰人", "人物", "对白中的称呼"),
    ("Covenant", "考文南特", "人物", "家族姓氏"),
    # ---- 简称（台账按裸姓氏收录，正文里也这样出现）----
    ("Jeremiah", "耶利米", "人物简称", ""),
    ("Ambrose", "安布罗斯", "人物简称", ""),
    ("Bethany", "贝瑟尼", "人物简称", ""),
    ("Lizbeth", "丽兹贝丝", "人物简称", ""),
    ("Aaron", "亚伦", "人物简称", ""),
    ("Joseph", "约瑟夫", "人物简称", "台账已作 约瑟夫"),
    ("Evaline", "伊芙琳", "人物简称", "台账仍为英文，需定译名"),
    ("Patrick", "帕特里克", "人物简称", ""),
    ("Galloway", "加洛韦", "人物简称", ""),
    ("Keisinger", "凯辛格", "人物简称", ""),
    ("Otto", "奥托", "人物简称", ""),
    ("Gwendolyn", "格温多林", "人物简称", ""),
    # ---- 地名 ----
    ("The Covenant Estate", "考文南特庄园", "地名", "主干区域"),
    ("Covenant Manor", "考文南特庄园", "地名", "Estate 的同义说法"),
    ("The Family Mausoleum", "家族陵墓", "地名", "台账仍是英文"),
    ("Old Cemetery", "老墓园", "地名", "台账仍是英文"),
    ("The Isle of the Standing Stones", "立石岛", "地名", "台账仍是英文"),
    ("Standing Stones", "立石", "地名", "立石岛简称"),
    ("The Lighthouse", "灯塔", "地名", "台账仍是英文"),
    ("The Abandoned Monastery", "废弃的修道院", "地名", ""),
    ("Catacombs", "地下墓穴", "地名", "含 Cisterns/Cliffs/Tunnels 等子区"),
    ("Cisterns", "蓄水池", "地名", "Catacombs_Cisterns"),
    ("Pirate's Cove", "海盗湾", "地名", ""),
    ("Oneiros", "奥尼罗斯", "地名", "梦境领域，勿意译"),
    ("Eternal Autumn", "永秋", "地名", "特桑提领地"),
    ("Widow's Watch", "寡妇望楼", "地名", "Manor 塔顶"),
    ("Bethany's Cottage", "贝瑟尼的小屋", "地名", "台账仍是英文"),
    ("Great Hall", "大厅", "地名", ""),
    ("Chapel", "礼拜堂", "地名", ""),
    ("Crypt", "地窖", "地名", ""),
    ("East Wing", "东翼", "地名", ""),
    ("West Wing", "西翼", "地名", ""),
    ("North Wing", "北翼", "地名", ""),
    ("Front Gate", "前门", "地名", ""),
    ("Gardens", "花园", "地名", ""),
    ("Kitchen", "厨房", "地名", ""),
    ("Study", "书房", "地名", ""),
    ("Manor Tower", "庄园塔楼", "地名", ""),
    ("Moondoor", "月门", "地名", "JEMAN02MOONDOOR"),
    ("Boston", "波士顿", "地名", "现实地名"),
    ("Ireland", "爱尔兰", "地名", "现实地名"),
    # ---- 武器 ----
    ("Revolver", "左轮手枪", "武器", "ItemName"),
    ("Shotgun", "霰弹枪", "武器", ""),
    ("Speargun", "鱼叉枪", "武器", ""),
    ("Molotov", "燃烧瓶", "武器", ""),
    ("Phoenix", "凤凰", "武器", "凤凰蛋发射器"),
    ("Tibetan War Cannon", "西藏战炮", "武器", "原文 Tibetian 拼写错误"),
    ("Scythe of the Celts", "凯尔特之镰", "武器", "台账仍是英文"),
    ("Scythe", "镰刀", "武器", "简称"),
    ("Minigun", "转轮机枪", "武器", ""),
    ("Gel'ziabar Stone", "戈尔扎巴石", "武器/法器", "萨满水晶"),
    ("Ether Trap", "以太陷阱", "武器", ""),
    # ---- 弹药 ----
    ("Bullet Ammo", "子弹", "弹药", ""),
    ("Shotgun Ammo", "霰弹", "弹药", ""),
    ("Spear Ammo", "鱼叉", "弹药", "ItemName 为空，看 PickupMessage"),
    ("Minigun Ammo", "机枪子弹", "弹药", ""),
    ("Dynamite", "炸药", "弹药", ""),
    ("Dynamite Sticks", "炸药棒", "弹药", ""),
    ("Molotov Cocktails", "燃烧瓶", "弹药", ""),
    ("Phoenix Egg", "凤凰蛋", "弹药", "PickupMessage 用词"),
    # ---- 魔法 ----
    ("Dispel Magic", "驱散魔法", "魔法", ""),
    ("Ectoplasm", "灵质", "魔法", ""),
    ("Haste", "疾速", "魔法", ""),
    ("Invoke", "召唤", "魔法", ""),
    ("Lightning", "闪电", "魔法", ""),
    ("MindShatter", "碎心术", "魔法", ""),
    ("PowerWord", "律令", "魔法", ""),
    ("Pyro", "烈焰", "魔法", ""),
    ("Scrye", "窥视", "魔法", "游戏内专有拼写"),
    ("Shield", "护盾", "魔法", ""),
    ("Skull Storm", "骷髅风暴", "魔法", ""),
    ("Ward", "守护", "魔法", ""),
    ("FireFly", "萤火", "魔法", ""),
    ("Incantation of Silence", "静默咒", "魔法", ""),
    ("Phase", "相位", "魔法", ""),
    ("Shala's Vortex", "莎拉漩涡", "魔法", ""),
    # ---- 物品 ----
    ("Aaron's Jaw", "亚伦的下颌", "物品", "任务道具"),
    ("Ancient Artifact", "上古神器", "物品", ""),
    ("Arcane Whorls", "奥术涡纹", "物品", ""),
    ("Amplifier", "增幅器", "物品", ""),
    ("Gold Flask", "金瓶", "物品", ""),
    ("Mercury Flask", "水银瓶", "物品", ""),
    ("Gold Sun", "太阳金饰", "物品", "ItemName 实为 Sun Medallion"),
    ("Sun Medallion", "太阳徽章", "物品", "时间传送门材料"),
    ("Time Incantation", "时间咒文", "物品", "时间传送门材料"),
    ("Lantern", "提灯", "物品", ""),
    ("Sextant", "六分仪", "物品", ""),
    ("Diary", "日记", "物品", ""),
    ("Document", "文件", "物品", ""),
    ("Coop Translocator", "合作传送器", "物品", "多人模式"),
    ("Health Pack", "医疗包", "物品", ""),
    # ---- 钥匙 ----
    ("Aaron's Room Key", "亚伦房间钥匙", "钥匙", ""),
    ("Abbot Key", "院长钥匙", "钥匙", ""),
    ("Bethany's Room Key", "贝瑟尼房间钥匙", "钥匙", ""),
    ("Bethany's Gate Key", "贝瑟尼门钥匙", "钥匙", ""),
    ("Chapel Key", "礼拜堂钥匙", "钥匙", ""),
    ("Chest Key", "箱子钥匙", "钥匙", ""),
    ("East Wing Key", "东翼钥匙", "钥匙", ""),
    ("Energy Key", "能量钥匙", "钥匙", ""),
    ("Garden Key", "花园钥匙", "钥匙", ""),
    ("Gold Key", "金钥匙", "钥匙", ""),
    ("Joseph's Room Key", "约瑟夫房间钥匙", "钥匙", ""),
    ("Kitchen Key", "厨房钥匙", "钥匙", ""),
    ("Monastery Key", "修道院钥匙", "钥匙", ""),
    ("Servants Key", "仆役钥匙", "钥匙", ""),
    ("Silver Key", "银钥匙", "钥匙", ""),
    ("Study Key", "书房钥匙", "钥匙", ""),
    ("Trapdoor Key", "活板门钥匙", "钥匙", ""),
    ("Widow's Watch Key", "寡妇望楼钥匙", "钥匙", ""),
    ("Lighthouse Gate Key", "灯塔门钥匙", "钥匙", ""),
    # ---- 敌人 / 生物 ----
    ("Hound", "猎犬", "敌人", ""),
    ("Howler", "嚎哭者", "敌人", ""),
    ("Sleed", "斯利德", "敌人", ""),
    ("Jile", "杰尔", "敌人", ""),
    ("Rat", "老鼠", "敌人", ""),
    ("Sheep", "绵羊", "敌人/中立", ""),
    ("Blood Statue", "血像", "敌人", ""),
    ("Buried Saint", "埋葬的圣徒", "敌人", ""),
]


def load_glossary():
    out = {}
    if not os.path.isfile(GLOSS):
        return out
    for i, row in enumerate(csv.reader(io.open(GLOSS, encoding='utf-8-sig', newline=''))):
        if i == 0 or len(row) < 2:
            continue
        en, zh = row[0].strip(), row[1].strip()
        if en and zh:
            out[en.lower()] = zh
    return out


def load_texts():
    texts = []
    for p in glob.glob(os.path.join(ENG, '*.csv')):
        for r in list(csv.reader(io.open(p, encoding='utf-8-sig', newline='')))[1:]:
            if len(r) > 1 and r[1].strip():
                texts.append(r[1])
    return texts


def count_term(texts, term):
    esc = re.escape(term)
    if re.match(r'^[0-9A-Za-z]', term) and re.search(r'[0-9A-Za-z]$', term):
        rx = re.compile(r'(?<![0-9a-zA-Z])%s(?![0-9a-zA-Z])' % esc, re.I)
    else:
        rx = re.compile(esc, re.I)
    return sum(1 for t in texts if rx.search(t))


def is_untranslated(zh):
    """台账里直接把英文抄回来的条目 = 未译。"""
    return bool(zh) and re.fullmatch(r"[A-Za-z0-9' \-\.&]+", zh) is not None


def main():
    gl = load_glossary()
    texts = load_texts()
    print('ENG 文本行 %d；台账 %d 条' % (len(texts), len(gl)))

    rows = []
    seen = set()
    for en, sugg, cat, note in TERMS:
        key = en.lower()
        if key in seen:
            continue
        seen.add(key)
        cnt = count_term(texts, en)
        cur = gl.get(key, '')
        status = ('台账未收' if not cur else
                  ('台账仍是英文' if is_untranslated(cur) else '台账已定'))
        rows.append(dict(en=en, zh=sugg, cat=cat, note=note,
                         cur=cur, status=status, count=cnt))

    # 台账里有、但我没列到的（保持可见，避免遗漏）
    listed = {r['en'].lower() for r in rows}
    extra = [(k, v) for k, v in gl.items() if k not in listed]
    print('台账额外条目 %d: %s' % (len(extra), [k for k, _ in extra]))

    # CSV 候选
    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with io.open(OUT_CSV, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh, lineterminator='\n')
        w.writerow(['术语', '建议译名', '类别', '现有台账译名', '台账状态', 'ENG出现行数', '备注'])
        for r in sorted(rows, key=lambda x: (x['cat'], -x['count'], x['en'].lower())):
            w.writerow([r['en'], r['zh'], r['cat'], r['cur'], r['status'],
                        r['count'], r['note']])

    # Markdown
    bycat = collections.defaultdict(list)
    for r in rows:
        bycat[r['cat']].append(r)
    order = ['人物', '人物简称', '人物/敌人', '地名', '武器', '武器/法器', '弹药', '魔法',
             '物品', '钥匙', '敌人', '敌人/中立']
    cats = [c for c in order if c in bycat] + [c for c in bycat if c not in order]

    lines = ['# Undying 特殊术语总览', '',
             '> 由 `temp/terms/build_glossary.py` 生成；来源为 UnrealScript 的 '
             '`ItemName`/`PickupMessage`、ENG 全文频次、现有台账、关卡名。',
             '> 本表是**候选清单**，不是术语表；定稿需人工裁决后并入 '
             '`localization/csv/terms-21153.csv`。', '']
    stat = collections.Counter(r['status'] for r in rows)
    lines += ['## 概览', '',
              '| 项 | 数量 |', '|---|---|',
              '| 候选术语 | %d |' % len(rows),
              '| 台账已定 | %d |' % stat.get('台账已定', 0),
              '| 台账仍是英文（待译） | %d |' % stat.get('台账仍是英文', 0),
              '| 台账未收（新增候选） | %d |' % stat.get('台账未收', 0),
              '']
    for c in cats:
        items = sorted(bycat[c], key=lambda x: (-x['count'], x['en'].lower()))
        lines += ['## %s（%d）' % (c, len(items)), '',
                  '| 英文 | 建议译名 | 出现 | 台账状态 | 备注 |',
                  '|---|---|---|---|---|']
        for r in items:
            note = '' if r['note'] == r['status'] else r['note']
            lines.append('| %s | %s | %d | %s | %s |'
                         % (r['en'], r['zh'], r['count'], r['status'], note))
        lines.append('')
    # ---- 缺口与建议 ----
    untrans = [r for r in rows if r['status'] == '台账仍是英文']
    hot = [r for r in rows if r['status'] == '台账未收' and r['count'] >= 3]
    hot.sort(key=lambda x: -x['count'])
    lines += ['## 缺口与建议', '']
    if untrans:
        lines += ['### A. 台账条目仍是英文（必须定译名）', '',
                  '| 英文 | 建议译名 | 类别 |', '|---|---|---|']
        for r in untrans:
            lines.append('| %s | %s | %s |' % (r['en'], r['zh'], r['cat']))
        lines.append('')
    if hot:
        lines += ['### B. 未入台账的高频专名（建议优先补）', '',
                  '| 英文 | 建议译名 | 出现 | 类别 |', '|---|---|---|---|']
        for r in hot[:25]:
            lines.append('| %s | %s | %d | %s |'
                         % (r['en'], r['zh'], r['count'], r['cat']))
        lines.append('')
    lines += ['### C. 处理顺序建议', '',
              '1. 先定 A 类（台账已有条目但没译）——它们是正文高频词，定完立刻生效。',
              '2. 再补 B 类高频专名（人名/地名优先于物品名，因为跨文件复用）。',
              '3. 物品/钥匙/魔法名量大但影响面小，可按文件推进时逐批补。',
              '4. 任何并入 `terms-21153.csv` 的动作都属于**计划外改动**，',
              '   须先列出改动前后并取得同意（见 SKILL.md 的 Change gate）。',
              '']
    if extra:
        lines += ['## 台账中另有、本表未列的条目', '',
                  '| 英文 | 台账译名 |', '|---|---|']
        for k, v in sorted(extra):
            lines.append('| %s | %s |' % (k, v))
        lines.append('')
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    io.open(OUT_MD, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines))

    print('写出 %s（%d 行）' % (OUT_MD, len(lines)))
    print('写出 %s（%d 条）' % (OUT_CSV, len(rows)))
    for c in cats:
        print('  %-10s %d' % (c, len(bycat[c])))


if __name__ == '__main__':
    main()
