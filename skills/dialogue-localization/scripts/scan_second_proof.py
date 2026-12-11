#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""二校扫描：结合上下文审查整句质量（只统计，不判定，不自动改写）。

二校在一校之后，问题从「准不准」变成「在可用上下文里像不像这个角色会说的话」。
本脚本把二校必须逐条检查的三类硬问题挑出来，并把 EN / FR / 相邻上下文一并列出，
让判定只能基于英文事实 + 法语语感 + 上下文，而不是只读中文感觉。

报告类别
--------
  * **儿化音** — 译文出现儿化（这儿/事儿/一点儿…），属硬错误。
    真语素（孤儿/婴儿/儿子/女儿/儿童/儿歌/胎儿/患儿/少儿）不会误报。
  * **方言口音** — 北方或其它地域方言词（甭/俺/埋汰/得瑟…），目标必须是中性普通话。
    角色粗粝靠用词和语气，不靠地域口音。
  * **翻译腔** — `作为`/`进行`/`将会`/`它的`/`似乎`/`位于`/`给予` 一类硬译。
    多数可改，少数在上下文里成立 —— 脚本只列，判定留给逐行阅读。
  * **上下文** — 同文件相邻行的原文（±N），用作二校的「可用上下文」。
    CSV 没有 `上下文` 列时，这就是唯一可依据的上下文；仍不足时只按 EN + FR 判，
    不得补设场景、人物关系或前因后果。

用法
----
    python scripts/scan_second_proof.py <已译.csv> \
        [--eng <en.csv>] [--fr <fr.csv>] [--context-lines 2] \
        [--max-report 40] [--json out.json]

`--eng` / `--fr` 默认取配置的 `reference_eng` / `reference_fr`（可为目录）。
"""
import argparse
import io
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402
import scan_first_proof as F  # noqa: E402  复用参照解析与 base_key 查找

# 注意：不要在这里再包一层 sys.stdout —— scan_first_proof 被导入时已经包过，
# 二次包装会让旧 wrapper 被回收时关闭底层 buffer。

# 儿化音：`儿` 在词尾，且前一汉字不是真语素
ERHUA_RE = re.compile(
    r"(?<![孤婴幼胎产患少男女])儿(?=$|[\s，。！？、；：…」』”’\)）])")
# 真语素白名单（说明用，实际由上面的后顾式排除）
MORPHEME = ("孤儿", "婴儿", "幼儿", "胎儿", "患儿", "少儿", "婴儿",
            "儿子", "女儿", "儿童", "儿歌", "儿时", "男儿", "女儿红")


def load_cfg_list(project, name):
    out = []
    for entry in (project.rule(name, []) or []):
        term = (entry.get("term") or "").strip()
        if term:
            out.append((term, entry.get("suggest") or entry.get("note") or ""))
    return out


def main():
    ap = argparse.ArgumentParser(description="二校扫描（只统计，不判定）")
    ap.add_argument("csv", help="已翻译的 CSV（含译文列）")
    ap.add_argument("--eng", default=None, help="英文基准 CSV；默认取配置 reference_eng")
    ap.add_argument("--fr", default=None, help="法语参考 CSV；默认取配置 reference_fr")
    ap.add_argument("--config", default=None, help="localization.config.json 路径")
    ap.add_argument("--context-lines", type=int, default=2,
                    help="上下文取同文件相邻行数（前后各 N 行，默认 2）")
    ap.add_argument("--max-report", type=int, default=40,
                    help="每类最多打印多少条（默认 40）")
    ap.add_argument("--json", default=None, help="把完整结果写成 JSON")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    pairs = project.pairs
    tokens = project.tokens

    eng_path = F.resolve_reference(args.eng or project.config.get("reference_eng"), args.csv)
    fr_path = F.resolve_reference(args.fr or project.config.get("reference_fr"), args.csv)
    eng = F.load_reference(eng_path, cols)
    fr = F.load_reference(fr_path, cols)

    rows = C.read_rows(args.csv)
    skip, _ = C.load_skip(project, pairs)

    # 儿化音词表直接取 forbidden 里含「儿」的条目（项目自己的裁决）
    erhua_terms = [(t, s) for t, s in load_cfg_list(project, "forbidden") if "儿" in t]
    dialect = load_cfg_list(project, "dialect")
    translationese = load_cfg_list(project, "translationese")

    # 先收集可审行（有原文、有译文、未被 skip）
    records = []
    seen_key = Counter()
    offset = 0
    for index, row in enumerate(rows, start=1):
        if index == 1 and C.is_header_row(row, cols):
            offset = 1
            continue
        if len(row) <= cols["source"]:
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        src = row[cols["source"]]
        trs = row[cols["translation"]] if len(row) > cols["translation"] else ""
        if not key or not src.strip():
            continue
        occurrence = seen_key[C.base_key(key)]
        seen_key[C.base_key(key)] += 1
        if skip.is_skipped(key, src, pairs, tokens):
            continue
        records.append(dict(line=index + offset, key=key, src=src, trs=trs,
                            occ=occurrence))

    findings = {"儿化音": [], "方言口音": [], "翻译腔": []}
    reviewed = 0
    nctx = max(0, args.context_lines)

    for i, rec in enumerate(records):
        if not rec["trs"].strip():
            continue                       # 未译行不属于二校范围
        reviewed += 1
        visible = C.strip_tokens(rec["trs"], pairs, tokens)
        where = "line %d [%s]" % (rec["line"], rec["key"])

        # 上下文：同文件相邻行的原文（可用上下文）
        ctx = []
        for j in range(max(0, i - nctx), min(len(records), i + nctx + 1)):
            if j == i:
                continue
            # 上下文保留原文形态（含 [%key] 这类令牌），便于判断指代
            ctx.append("%d:%s" % (records[j]["line"],
                                  records[j]["src"].strip()[:52]))

        en = F.reference_value(eng, rec["key"], rec["occ"])
        fr_v = F.reference_value(fr, rec["key"], rec["occ"])
        payload = {
            "where": where,
            "en": (en if en is not None else rec["src"]).strip()[:160],
            "fr": (fr_v if fr_v is not None else "FR 无此键").strip()[:160],
            "zh": visible.strip()[:160],
            "context": " | ".join(ctx),
        }

        hit = False
        # ---- 儿化音 ------------------------------------------------------
        erhua = [t for t, _s in erhua_terms if t in visible]
        if not erhua and ERHUA_RE.search(visible):
            erhua = ["(词尾儿)"]
        if erhua:
            findings["儿化音"].append(dict(payload, hits=erhua))
            hit = True

        # ---- 方言/口音 ---------------------------------------------------
        hits = [(t, s) for t, s in dialect if t in visible]
        if hits:
            findings["方言口音"].append(dict(payload, hits=[t for t, _ in hits]))
            hit = True

        # ---- 翻译腔 ------------------------------------------------------
        hits = [(t, s) for t, s in translationese if t in visible]
        if hits:
            findings["翻译腔"].append(dict(payload, hits=[t for t, _ in hits],
                                          notes=[s for _t, s in hits]))
            hit = True

        rec["hit"] = hit

    # ---------------------------------------------------------------- 输出
    print("二校扫描 %s" % args.csv)
    print("  英文基准 %s（%d 键）" % (eng_path or "未提供", len(eng)))
    print("  法语参考 %s（%d 键）" % (fr_path or "未提供", len(fr)))
    print("  行数 %d，其中已译可审 %d" % (len(records), reviewed))
    print()
    print("  统计：儿化音 %d | 方言口音 %d | 翻译腔 %d"
          % (len(findings["儿化音"]), len(findings["方言口音"]),
             len(findings["翻译腔"])))
    print()

    order = [("儿化音", "硬错误：必须去掉，或换成真语素"),
             ("方言口音", "硬错误：目标必须是中性普通话"),
             ("翻译腔", "待判：结合上下文看是否成立")]
    for name, hint in order:
        items = findings[name]
        if not items:
            continue
        print("── %s：%d 条（%s）" % (name, len(items), hint))
        for it in items[:args.max_report]:
            print("   %s  命中 %s" % (it["where"], "、".join(it["hits"])))
            print("     EN: %s" % (it["en"] or "(空)"))
            print("     FR: %s" % (it["fr"] or "(空)"))
            print("     ZH: %s" % (it["zh"] or "(空)"))
            if it.get("context"):
                print("     上下文: %s" % it["context"])
            for note in it.get("notes") or []:
                print("     说明: %s" % note)
        if len(items) > args.max_report:
            print("   …（另有 %d 条）" % (len(items) - args.max_report))
        print()

    print("二校判据（缺一不可）：")
    print("  信 — EN 的事实、动作、否定、数量、条件、指代、时态、态度、语域完整落地；")
    print("       FR 只提供语气与潜台词，不得引入 EN 没有的事实。")
    print("  达 — 在可用上下文里，这是角色能直接说出的自然中文（中性普通话，无儿化、")
    print("       无北方口音、无地域腔），不是逐词搬移的翻译腔。")
    print("  润色不是净化：原文粗粝就译粗粝，不得因为读着不好看就软化语域。")
    print()
    print("注意：以上只是待查清单，不是判定结果。")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"reviewed": reviewed,
                       "findings": findings}, fh, ensure_ascii=False, indent=2)
        print("\n→ %s" % args.json)


if __name__ == "__main__":
    main()
