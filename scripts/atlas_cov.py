# -*- coding: utf-8 -*-
# atlas_cov.py  (2026-10-22)
#
# 对中华图的覆盖检查：把译文工作台里的每个汉字（CJK 统一码）对照"已烘的 232 字图集"，
# 缺字列清单并统计覆盖率 —— NOLF2 同款"缺字检查小工具"。
#
# 用法（在 mass 回写前跑）：
#   python -B -I script/atlas_cov.py [--txt localization/txt/CHS  ... ] [--atlas charset.txt]
#
# 图集字符集判定（与 temp/d2_atlas_grow.py 一致）：
#   POOL = 1000 常用字（见 PROCEDURAL 的 POOL 字串）;
#   ATLAS = set(random.Random(20261021).choice(POOL) for 300) | {汉}   => 232 字
#   即"图集已烘的字" = 与烘焙脚本相同的确定性集合（若日后换 POOL/种子，在这里同步）。
#
# 输出：控制台摘要 + temp/atlas_cov_report.txt（缺字清单）
#
# 源文件读取规则：.chs 为 CP1252/GBK 不确定 —— 本脚本**只管汉字**：
#   按 'gbk' 试解码，失败则按 latin1 当原始字节逐个字节判断 ≥0x81 的高字节对；
#   （推荐：译文工作台 CSV 已是 UTF-8，可直接喂 .csv）
import os, re, sys, random, glob

# ---------- 图集字符集（权威，与烘焙脚本种子一致） ----------
POOL = (
    '的一是不了在人有我他这个们中来上大为和国地到以说时要就出会可也你对生能而子那得于着下自之年过发后作里'
    '用道行所然家种事成方多经么去法学如都同现当没动面起看定天分还进好小部其些主样理心她本前开但因只从想实'
    '日军者意无力它与长把机十民第公此已工使情明性知全三又关点正业外将两高间由问很最重并物手应战向头文体政'
    '美相见被利什二等产或新己制身果加西斯月话合回特代内信表化老给世位次度门任常先海通教儿原东声提立及比员'
    '解水名真论处走义各入几口认条平系气题活尔更别打女变四神总何电数安少报才结反受目太量再感建务做接必场件'
    '计管期市直德资命山金指克许统区保至队形社便空决治展马科司五基眼书非则听白却界达光放强即像难且权思王象'
    '完设式色路记南品住告类求据程北边死张该交规万取拉格望觉术领共确传师观清今切院让识候带导争运笑飞风步改'
    '收根干造言联持组每济车亲极林服快办议往元英士证近失转夫令准布始怎呢存未远叫台单影具罗字爱击流备兵连调'
    '深商算质团集百需价花党华城石级整府离况亚请技际约示复病息究线似官火断精满支视消越器容照须九增研写称企'
    '八功吗包片史委乎查轻易早曾除农找装广显吧阿李标谈吃图念六引历首医局突专费号尽另周较注语仅考落青随选列'
)
_rng = random.Random(20261021)
ATLAS = set(_rng.choice(POOL) for _ in range(300)) | {'汉'}

# ---------- 工具 ----------
def decode_chs(raw: bytes):
    """按 GBK 解出文本；失败则回退逐字节组装可打印的高位对（尽力而为）。"""
    try:
        return raw.decode('gbk')
    except UnicodeDecodeError:
        # 高字节对 + ASCII 混合
        out = []
        i = 0
        while i < len(raw):
            b = raw[i]
            if 0x81 <= b <= 0xFE and i + 1 < len(raw) and 0x40 <= raw[i+1] <= 0xFE:
                out.append(raw[i:i+2].decode('gbk', 'ignore'))
                i += 2
            else:
                out.append(chr(b) if 0x20 <= b < 0x7f else '')
                i += 1
        return ''.join(out)

CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]')

def harvest_cjk(text: str):
    return set(CJK_RE.findall(text))

def fmt_line(f: str, miss: set, cnt: int, cov: dict):
    return '%s\n  chars=%d  missing=%d\n  missing=%s\n' % (
        f, cnt, len(miss), ' '.join(sorted(miss)) if miss else '(none)')

# ---------- 主流程 ----------
def main():
    roots = sys.argv[1:] if len(sys.argv) > 1 else ['localization/txt/CHS']
    out_path = 'temp/atlas_cov_report.txt'
    lines = []
    total_chars = 0
    missing_all = set()

    for root in roots:
        if not os.path.isdir(root):
            continue
        for path in glob.glob(os.path.join(root, '**', '*'), recursive=True):
            if not os.path.isfile(path):
                continue
            if not re.search(r'\.(chs|csv|txt)$', path, re.I):
                continue
            try:
                raw = open(path, 'rb').read()
            except OSError:
                continue
            text = decode_chs(raw)
            cjk = harvest_cjk(text)
            miss = cjk - ATLAS
            total_chars += len(cjk)
            missing_all |= miss
            if miss:
                lines.append(fmt_line(os.path.relpath(path, root), miss, len(cjk), None))
            elif cjk:
                lines.append('%-60s chars=%d  missing=0\n' % (os.path.relpath(path, root), len(cjk)))

    summary = ('ATLAS covered = %d (烘焙图集字符数)\n'
               'total CJK distinct in sources = %d\n'
               'total missing distinct = %d\n'
               'missing chars: %s\n\n' % (
                   len(ATLAS), len(harvest_cjk(''.join(open(os.path.join(r, p), 'rb').read().decode('gbk', 'ignore')
                                                        for r in roots for p in glob.glob(os.path.join(r, '**', '*'), recursive=True)
                                                        if os.path.isfile(os.path.join(r, p)) and re.search(r'\.(chs|csv|txt)$', p, re.I)))),
                   len(missing_all), ' '.join(sorted(missing_all))))
    report = '==== atlas_cov report ====\n' + summary + '\n'.join(lines)
    open(out_path, 'w', encoding='utf-8').write(report)
    print(summary)
    print('full report ->', out_path)

if __name__ == '__main__':
    main()