#!/usr/bin/env python3
"""Scan a translated CSV for the things 一校 / 二校 must look at.

This script **only counts and lists** — it never decides whether a row is wrong.
The judgement is made by reading each row against the English source, the
official French reference, and any available context. Use its output as a work
list, not as a verdict. 一校 uses it to find mistranslation suspects, omissions,
tag damage, glossary misses and same-file conflicts. 二校 also uses the row order
and context column to review whole-sentence quality; it may rewrite whole
sentences when the sources support it.

What it reports (per row, with ``line N [key]`` so you can jump straight there):

  * **半中半英** — the translation contains Chinese *and* runs of Latin letters.
    Most such rows are legitimate (proper nouns, onomatopoeia, engine tokens);
    the list exists so every one gets looked at, not so every one gets changed.
  * **可疑短译** — stripped of protected tags, the translation is far shorter
    than the source (length ratio below ``--min-ratio``). A terse rendering is
    often right; the list is the suspect pool.
  * **空译文 / 未译** — source has text, translation is empty.
  * **标签被改** — the protected-tag multiset differs from the source: either a
    different count, or the same count with altered content (most often a
    rewritten ``<run d="N"/>`` timing code).
  * **语气疑似软化** — the source carries profanity/intensity words but the
    translation shows none. Usually legitimate (``hell`` is a filler), so this is
    a review list only: the pipeline translates **uncensored** content and a
    rendering that reads *more polite than the source* is a defect, not a fix.
  * **术语未对齐** — a glossary term appears in the source but its required
    rendering is absent from the translation.
  * **同文异键** — the same source string is translated differently elsewhere
    **in the same file** (集团内一致性；跨文件不算).
  * **法语缺键** — the key is absent from the French reference (no reference to
    compare against; not an error by itself).

Usage
-----
    python scripts/scan_first_proof.py <translated.csv> \
        [--eng <english.csv>] [--fr <french.csv>] [--config <path>] \
        [--min-ratio 0.35] [--max-report N] [--json out.json]

Every finding row is echoed with its EN and FR source so the reviewer cannot
judge from Chinese alone.

``--eng`` defaults to the configured ``reference_eng`` and ``--fr`` to
``reference_fr``; both are optional — without them only the mechanical checks
(tags, empty, half-mixed, same-source) run.
"""
import argparse
import io
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402

# 中文输出在 GBK 终端会炸；统一按 UTF-8 写，替换不了的字符降级
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")

LATIN_RUN = re.compile(r"[A-Za-z]{2,}")

# 占位/哨兵原文：不是真句子，不参与「同文异键」判定
SENTINEL = {"none", "null", "n/a", "na", "-", "—", "?", "??", "???", "tbd",
            "todo", "x", "xx", "xxx", "placeholder", "empty"}

# 「疑似被软化」用：原文的粗口/强度标记 vs 中文里对应的粗口
SOURCE_COARSE = re.compile(
    r"\b(fuck\w*|shit\w*|damn\w*|bastard\w*|asshole\w*|bitch\w*|hell|piss\w*"
    r"|crap\w*|dick\w*|son of a bitch|goddamn\w*)\b", re.I)
TARGET_COARSE = re.compile(
    r"他妈的|他妈|妈的|操|肏|混蛋|王八|狗娘养|狗日的|见鬼|该死|屁|屎|尿"
    r"|贱人|婊子|杂种|畜生|滚|去死|他娘|娘的|丫")
CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿]")


def resolve_reference(ref, target_csv):
    """``ref`` 可以是具体文件，也可以是参照语言目录。

    给目录时按「相对路径同名」找：目标 CHS/Localization/Maps/M01_Bridge.csv
    → 参照 <ref>/Maps/M01_Bridge.csv；找不到再退到按 basename 搜索。
    """
    if not ref:
        return None
    if os.path.isfile(ref):
        return ref
    if not os.path.isdir(ref):
        return None
    target = os.path.abspath(target_csv)
    parts = []
    head = target
    while True:
        head, tail = os.path.split(head)
        if not tail:
            break
        parts.append(tail)
        cand = os.path.join(ref, *reversed(parts))
        if os.path.isfile(cand):
            return cand
        if len(parts) > 6:
            break
    base = os.path.basename(target)
    for root, _dirs, files in os.walk(ref):
        if base in files:
            return os.path.join(root, base)
    return None


def load_reference(path, cols):
    """base key -> [source text, ...] in file order, for an ENG/FR table.

    A key may repeat inside one file, and the translated CSV may carry a
    ``#<line>`` disambiguator on each occurrence while the reference keeps the
    bare key. Lookups therefore go through ``C.base_key`` and use the
    occurrence index to pick the matching reference row.
    """
    if not path or not os.path.isfile(path):
        return {}
    out = {}
    for index, row in enumerate(C.read_rows(path), start=1):
        if index == 1 and C.is_header_row(row, cols):
            continue
        k = C.base_key(row[cols["key"]] if len(row) > cols["key"] else "")
        v = row[cols["source"]] if len(row) > cols["source"] else ""
        if k:
            out.setdefault(k, []).append(v)
    return out


def reference_value(table, key, occurrence):
    """Occurrence *n* of *key* in a reference table, or None when absent."""
    values = table.get(C.base_key(key))
    if not values:
        return None
    return values[occurrence] if occurrence < len(values) else values[-1]


def main():
    ap = argparse.ArgumentParser(description="一校扫描（只统计，不判定）")
    ap.add_argument("csv", help="已翻译的 CSV（含译文列）")
    ap.add_argument("--eng", default=None, help="英文基准 CSV；默认取配置 reference_eng")
    ap.add_argument("--fr", default=None, help="法语参考 CSV；默认取配置 reference_fr")
    ap.add_argument("--config", default=None, help="localization.config.json 路径")
    ap.add_argument("--min-ratio", type=float, default=0.20,
                    help="中文字数/英文字数 低于此值列为可疑短译（默认 0.20）"
                         "；中文天然比英文省字，阈值别调高，否则噪声淹没真问题")
    ap.add_argument("--max-report", type=int, default=40,
                    help="每类最多打印多少条（默认 40）")
    ap.add_argument("--json", default=None, help="把完整结果写成 JSON")
    ap.add_argument("--no-bilingual", action="store_true",
                    help="不打印 EN/FR 双语对照（默认打印；不建议关闭）")
    ap.add_argument("--strict", action="store_true",
                    help="硬门禁：必译词未对齐 >0 即退出码 1。"
                         "空译文/标签被改 属历史积压，只列出供一校分批清理，不进硬门禁")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    pairs = project.config.get("protected_pairs") or C.DEFAULTS["protected_pairs"]
    tokens = project.tokens
    rules = project.config.get("rules") or {}

    eng_path = resolve_reference(args.eng or project.config.get("reference_eng"),
                                 args.csv)
    fr_path = resolve_reference(args.fr or project.config.get("reference_fr"),
                                args.csv)
    eng = load_reference(eng_path, cols)
    fr = load_reference(fr_path, cols)

    rows = C.read_rows(args.csv)
    glossary, _glossary_path = C.load_glossary(project)
    skip, _skip_path = C.load_skip(project, pairs)

    findings = defaultdict(list)
    review_rows = []                    # 每行只要命中任一清单就记一笔，供双语对照
    stat = defaultdict(int)
    seen_source = defaultdict(set)      # source → {translation}
    seen_key = defaultdict(int)         # base key → occurrences so far

    for index, row in enumerate(rows, start=1):
        if index == 1 and C.is_header_row(row, cols):
            continue
        line_no = index + 1
        if len(row) <= cols["source"]:
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        src = row[cols["source"]]
        trs = row[cols["translation"]] if len(row) > cols["translation"] else ""
        if not key:
            continue
        where = "line %d [%s]" % (line_no, key)
        stat["total"] += 1
        found_before = sum(len(v) for v in findings.values())
        occurrence = seen_key[C.base_key(key)]
        seen_key[C.base_key(key)] += 1

        if skip.is_skipped(key, src, pairs, tokens):
            stat["skipped"] += 1
            continue

        # --- 空译文 -------------------------------------------------------
        if src.strip() and not trs.strip():
            findings["空译文"].append(where)
            stat["empty"] += 1
            review_rows.append((line_no, key, src, trs, occurrence))
            continue

        if not trs.strip():
            continue

        # --- 标签多重集 ---------------------------------------------------
        tok_eq = project.config.get("token_equivalence") or {}
        src_tags = sorted(tok_eq.get(t, t)
                          for t in C.tokenize(src, pairs, tokens))
        trs_tags = sorted(tok_eq.get(t, t)
                          for t in C.tokenize(trs, pairs, tokens))
        if src_tags != trs_tags:
            if len(src_tags) == len(trs_tags):
                # 数量一致但内容不同 —— 最常见的是改到了 <run d="N"/> 的时间码
                lost = [t for t in src_tags if t not in trs_tags]
                added = [t for t in trs_tags if t not in src_tags]
                detail = "内容被改：%s → %s" % (
                    " ".join(lost[:2]) or "-", " ".join(added[:2]) or "-")
            else:
                detail = "数量不符：源 %d 个 / 译 %d 个" % (len(src_tags), len(trs_tags))
            findings["标签被改"].append("%s  %s" % (where, detail))
            stat["tag_mismatch"] += 1

        visible = C.strip_tokens(trs, pairs, tokens)
        src_visible = C.strip_tokens(src, pairs, tokens)

        # --- 半中半英 -----------------------------------------------------
        if CJK_RE.search(visible):
            lats = [m.group(0) for m in LATIN_RUN.finditer(visible)]
            if lats:
                uniq = sorted(set(lats))
                findings["半中半英"].append(
                    "%s  %s" % (where, ",".join(uniq[:6])))
                stat["mixed"] += 1

        # --- 可疑短译 -----------------------------------------------------
        if src_visible.strip():
            ratio = len(visible.strip()) / max(1, len(src_visible.strip()))
            if ratio < args.min_ratio:
                findings["可疑短译"].append(
                    "%s  比 %.2f  源 %r → 译 %r"
                    % (where, ratio, src_visible.strip()[:40],
                       visible.strip()[:40]))
                stat["short"] += 1

        # --- 语气疑似被软化 -----------------------------------------------
        # 只列「原文有粗口、译文里找不到任何粗口痕迹」的行，供人工判断。
        # 不是说这些行一定错：「How the hell did you get here?」译成「你怎么来的？」
        # 完全成立（hell 是语气词）。脚本只负责把可疑的挑出来。
        if SOURCE_COARSE.search(src_visible) and not TARGET_COARSE.search(visible):
            findings["语气疑似软化"].append(
                "%s  源 %r → 译 %r"
                % (where, src_visible.strip()[:40], visible.strip()[:40]))
            stat["softened"] += 1

        # --- 术语未对齐 ---------------------------------------------------
        # ★ 只对「真文本」查术语（2026-11-03）：
        #   `journalart.invoke` 这类受保护标记里含术语词，拿原始 src 查会把
        #   「Invoke/Lightning/Haste/Shield/Amplifier」全报成漏译，噪声淹没真问题。
        #   URL 里的 undying 同理（http://undying.ea.com 不能译）。
        #   `~ P` 是日记署名，必须保留参与匹配，所以不能直接用 strip_tokens。
        src_gloss = re.sub(r"journalart\.[A-Za-z0-9_]+", " ", src)
        src_gloss = re.sub(r"https?://\S+", " ", src_gloss)
        low_src = src_gloss.lower()
        matched = [e for e in glossary if C.term_in_text(e, low_src)]

        def is_required(en):
            """必译词：术语表里另有 required_terms 规则，按文件/键收窄。

            不能把所有 "Undying" 都判死 —— 字幕里的 "Eternal and Undying"
            是形容词（永恒不灭），URL 里的 undying 也不能译。
            """
            base = os.path.basename(args.csv)
            for rule in rules.get("required_terms") or []:
                if isinstance(rule, str):
                    if en.lower() == rule.strip().lower():
                        return True
                    continue
                if en.lower() != (rule.get("term") or "").strip().lower():
                    continue
                files = rule.get("files")
                if files and base not in files:
                    continue
                if key in (rule.get("except_keys") or []):
                    continue
                return True
            return False

        for entry in matched:
            en = (entry.get("en") or "").strip()
            zh = (entry.get("zh") or "").strip()
            if not en or not zh or zh in trs:
                continue
            # 长词优先：源里是 "Undying King" 且译文已有「不朽之王」，
            # 不应再因短词 "Undying" 要求出现「不死之灵」。
            if any(o is not entry and len(o["en"]) > len(en)
                   and en.lower() in o["en"].lower() and o["zh"] in trs
                   for o in matched):
                continue
            cat = "必译词未对齐" if is_required(en) else "术语未对齐"
            findings[cat].append("%s  %s → 应为 %s" % (where, en, zh))
            if cat == "必译词未对齐":
                stat["required"] += 1
            else:
                stat["glossary"] += 1

        # --- 同文异键（同文件内） -----------------------------------------
        src_norm = src.strip()
        if src_norm and src_norm.lower() not in SENTINEL:
            seen_source[src_norm].add(trs.strip())

        # --- 法语缺键 -----------------------------------------------------
        # 重复键在译文侧带 `#行号` 后缀，参考表保持裸键 → 按 base key 查。
        if fr and reference_value(fr, key, occurrence) is None:
            findings["法语缺键"].append(where)
            stat["no_fr"] += 1

        if sum(len(v) for v in findings.values()) > found_before:
            review_rows.append((line_no, key, src, trs, occurrence))

    for src, variants in seen_source.items():
        if len(variants) > 1:
            findings["同文异键"].append(
                "%r → %s" % (src[:40], " / ".join(sorted(v[:24] for v in variants))))

    # ---------------------------------------------------------------- 输出
    print("扫描 %s" % args.csv)
    print("  英文基准 %s（%d 键）" % (eng_path or "未提供", len(eng)))
    print("  法语参考 %s（%d 键）" % (fr_path or "未提供", len(fr)))
    print("  术语表 %d 条" % len(glossary))
    print("  行数 %d（skip %d）" % (stat["total"], stat["skipped"]))
    print()
    print("  统计：空译文 %d | 标签被改 %d | 半中半英 %d | 可疑短译 %d | "
          "语气疑似软化 %d | 术语未对齐 %d | 必译词未对齐 %d | 法语缺键 %d"
          % (stat["empty"], stat["tag_mismatch"], stat["mixed"], stat["short"],
             stat["softened"], stat["glossary"], stat["required"], stat["no_fr"]))
    print()

    order = ["必译词未对齐", "标签被改", "空译文", "半中半英", "可疑短译",
             "语气疑似软化", "术语未对齐", "同文异键", "法语缺键"]
    for name in order:
        items = findings.get(name) or []
        if not items:
            continue
        print("── %s：%d 条" % (name, len(items)))
        for it in items[:args.max_report]:
            print("   %s" % it)
        if len(items) > args.max_report:
            print("   …（另有 %d 条）" % (len(items) - args.max_report))
        print()

    if review_rows and not args.no_bilingual:
        print("── 双语对照：%d 行（一校/二校必须逐行读 EN + FR 再判 ZH）" % len(review_rows))
        print("   EN 为唯一语义基准；FR 仅作语气、省略、人称、语域、潜台词参考。")
        print()
        for line_no, key, src, trs, occurrence in review_rows[:args.max_report]:
            en = reference_value(eng, key, occurrence)
            fr_v = reference_value(fr, key, occurrence)
            en_txt = en if en is not None else src
            fr_txt = fr_v if fr_v is not None else "FR 无此键"
            print("   line %d [%s]" % (line_no, key))
            print("     EN: %s" % (en_txt.strip()[:160] or "(空)"))
            print("     FR: %s" % (fr_txt.strip()[:160] or "(空)"))
            print("     ZH: %s" % (trs.strip()[:160] or "(空)"))
        if len(review_rows) > args.max_report:
            print("   …（另有 %d 行，用 --max-report 或 --json 看全量）"
                  % (len(review_rows) - args.max_report))
        print()
        print("   判据：EN 决定事实；FR 不得引入 EN 没有的动作、对象或事实。")
        print()

    print("注意：以上只是待查清单，不是判定结果。")
    print("  逐行判定请以英文为基准、法语为参考人工阅读，脚本不替你下结论。")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"stat": dict(stat),
                       "findings": {k: v for k, v in findings.items()}},
                      fh, ensure_ascii=False, indent=2)
        print("\n→ %s" % args.json)

    if args.strict:
        hard = [c for c in ("必译词未对齐",) if findings.get(c)]
        if hard:
            print("\n[STRICT] 未通过（必译词仍有未对齐）：%s" % "、".join(hard))
            return 1
        if findings.get("空译文") or findings.get("标签被改"):
            print("\n[STRICT] 必译词 0 未对齐（通过）；空译文/标签被改系历史积压，见上列清单")
        else:
            print("\n[STRICT] 通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
