#!/usr/bin/env python3
"""Validate a translated localization CSV.

Hard errors (exit code 1):
  * protected tags in the translation do not match the source multiset
  * leftover ``⟦n⟧`` placeholders
  * terms listed under ``rules.forbidden`` with severity ``error``

Warnings (exit code 0):
  * untranslated rows (unless ``rules.warn_untranslated`` is false)
  * glossary terms present in the source but absent from the translation
  * half-width punctuation in the translatable text
  * ``rules.banned`` renderings
  * the same source string translated differently in two rows

Configuration lives in ``localization.config.json``; see the skill body for the
schema. Current indices are reported so lines can be jumped to directly.

Usage:
    python validate.py <translated.csv> [--config <path>] [--strict]
"""
import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402

ASCII_PUNCT_RE = re.compile(r"[\"'`!?,;:()]")
ASCII_PERIOD_RE = re.compile(r"(?<!\.)\.(?!\.)(?<!\d)(?!\d)")
HALF_WIDTH = {",", ";", ":", "?", "!", "(", ")", '"', "'"}
PUNCT_MAP = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！",
             "(": "（", ")": "）", '"': "“", "'": "‘"}


def _safe_re(pattern):
    try:
        re.compile(pattern)
        return True
    except re.error:
        return False


def load_json(path):
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def find_punctuation(text):
    """Return the half-width punctuation found in ``text`` (decimal-safe).

    UE1 .int values are frequently stored wrapped in a literal pair of ASCII
    double quotes (the shell code re-adds or strips them at runtime). That outer
    pair is structure, not prose punctuation — the official French pack keeps
    it too. Strip exactly one whole-string wrapping pair before scanning so it
    is not flagged; inner quotes are still examined.
    """
    stripped = text
    if len(stripped) >= 2 and stripped[0] == '"' and stripped[-1] == '"':
        stripped = stripped[1:-1]
    found = set(ASCII_PUNCT_RE.findall(stripped))
    if ASCII_PERIOD_RE.search(stripped):
        found.add(".")
    return sorted(found)


def main():
    ap = argparse.ArgumentParser(description="Validate a translated CSV.")
    ap.add_argument("csv", help="translated localization CSV")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    ap.add_argument("--terms", default=None, help="glossary override")
    ap.add_argument("--skip", default=None,
                    help="skip table override; '-' disables it")
    ap.add_argument("--exempt", default=None,
                    help="special-cases JSON whose listed keys may change tags")
    ap.add_argument("--strict", action="store_true",
                    help="treat warnings as failures")
    ap.add_argument("--max-report", type=int, default=60,
                    help="maximum number of findings printed per class")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    rules = project.config.get("rules") or {}
    tokens = project.tokens

    comments, rows = C.read_rows_with_comments(args.csv)
    # Report real file line numbers: the leading comment block is not part of
    # ``rows``, but the user will be looking at the file in an editor.
    line_offset = len(comments)
    glossary, glossary_path = C.load_glossary(project, args.terms)
    if args.skip in ("-", "", "none"):
        skip, skip_path = C.SkipTable(), None
    else:
        skip, skip_path = C.load_skip(project, project.pairs, args.skip)

    exempt_path = args.exempt or project.exempt_path
    exempt = set()
    spec = load_json(exempt_path)
    for category in (spec.get("special_categories") or {}).values():
        exempt.update(category.get("keys") or [])
    exempt.update(spec.get("exempt_keys") or [])

    errors, warnings = [], []
    skipped = 0
    checked = 0
    kept = 0
    seen_source = {}
    # 同源异译按「组」报，不按「行」报：一句台词分给 20 个角色时，
    # 逐行报会刷出 20 条，真正要看的只有 1 组。
    same_source = {}

    for index, row in enumerate(rows, start=1):
        if len(row) <= cols["source"]:
            continue
        if index == 1 and C.is_header_row(row, cols):
            skipped += 1
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        source = row[cols["source"]]
        translation = row[cols["translation"]] if len(row) > cols["translation"] else ""
        where = "line %d [%s]" % (index + line_offset, key)
        if not source.strip():
            continue

        if skip.is_skipped(key, source, project.pairs, tokens):
            skipped += 1
            if key in exempt or not translation.strip():
                continue
            # An edited skipped row still has to keep its tags intact.
            if Counter(C.tokenize(source, project.pairs, tokens)) != \
                    Counter(C.tokenize(translation, project.pairs, tokens)):
                errors.append("%s: protected tags changed in a skip-table row" % where)
            continue

        checked += 1

        # keep_untranslated_terms：整行就是「保留英文」的缩写/品牌，不要求翻译
        # （旧版把这个字段读进来却从不使用，属于「配置写了不生效」）
        src_plain = C.strip_tokens(source, project.pairs, tokens).strip()
        if src_plain and skip.keep_terms and \
                src_plain.lower() in {t.lower() for t in skip.keep_terms}:
            kept += 1
            continue

        if not translation.strip():
            if rules.get("warn_untranslated", True):
                warnings.append("%s: translation is empty" % where)
            continue

        if C.PLACEHOLDER_RE.search(translation):
            errors.append("%s: unresolved \u27e6n\u27e7 placeholder" % where)

        if key not in exempt:
            source_tokens = Counter(C.tokenize(source, project.pairs, tokens))
            translation_tokens = Counter(C.tokenize(translation, project.pairs, tokens))
            if source_tokens != translation_tokens:
                lost = list((source_tokens - translation_tokens).elements())
                extra = list((translation_tokens - source_tokens).elements())
                detail = []
                if lost:
                    detail.append("missing %r" % lost[:6])
                if extra:
                    detail.append("unexpected %r" % extra[:6])
                errors.append("%s: protected tags changed (%s)"
                              % (where, "; ".join(detail)))

        visible = C.strip_tokens(translation, project.pairs, tokens)

        for entry in project.forbidden("error"):
            if entry["term"] in translation:
                errors.append("%s: forbidden '%s' -> use %s"
                              % (where, entry["term"], entry.get("suggest", "?")))

        for entry in project.banned():
            if entry["term"] in translation:
                warnings.append("%s: '%s' is discouraged, prefer %s"
                                % (where, entry["term"], entry.get("suggest", "?")))

        punctuation = rules.get("punctuation") or {}
        # 标点豁免：按键符号（`.` `;` `,` `'`）、宽高比（`16:9`）、技术提示里的
        # 半角点，都是**本来就该保持半角**的内容，不该被报成「半角标点」。
        # 判据两种，任一命中即跳过：
        #   ① 键名命中 `exempt_key_prefixes`
        #   ② 去掉标签后的正文整体匹配某个 `exempt_patterns` 正则
        punct_exempt = any(key.startswith(p)
                           for p in (punctuation.get("exempt_key_prefixes") or []))
        if not punct_exempt:
            for pat in (punctuation.get("exempt_key_patterns") or []):
                try:
                    if re.search(pat, key):
                        punct_exempt = True
                        break
                except re.error:
                    continue
        if not punct_exempt:
            for pat in (punctuation.get("exempt_patterns") or []):
                try:
                    if re.fullmatch(pat, visible.strip()):
                        punct_exempt = True
                        break
                except re.error:
                    continue
        # 「只检查 text 区」：profile 必须是 cjk，且 zones 里真的列了 text。
        # 旧写法只判 `zones is not None`，导致 zones=[] 或 zones=['body'] 时
        # 仍然全量检查——配置写了却不起作用。
        zones = punctuation.get("zones", ["text"])
        if not punct_exempt and \
                punctuation.get("profile", "cjk") == "cjk" and \
                isinstance(zones, list) and "text" in zones:
            bad = find_punctuation(visible)
            if bad:
                warnings.append("%s: half-width punctuation %s"
                                % (where, " ".join("'%s'" % c for c in bad)))

        source_visible = C.strip_tokens(source, project.pairs, tokens).lower()
        translation_visible = C.strip_tokens(translation, project.pairs, tokens)
        # 术语豁免：英文术语在原文里作普通词（动词/泛指）或刻意保留原文时，
        # 不要求中文出现术语译名（逐条已人工核实，见 config 注释）。
        gexempt = any(re.search(pat, key) for pat in
                      (rules.get("glossary_exempt_key_patterns") or [])
                      if _safe_re(pat))
        if not gexempt:
            for term in glossary:
                if C.term_in_text(term, source_visible) and term["zh"] not in translation_visible:
                    warnings.append("%s: glossary term '%s' -> '%s' not found"
                                    % (where, term["en"], term["zh"]))

        # ---- 字节硬约束报警（引擎截断防御，§18/§19 实测 512B）----------------
        # 游戏按字节截断写入 GBK 的 .ini/.chs 值（512 含、513 起截，且不保证
        # GBK 双字节对齐）。凡命中 key_pattern 的行，译文按 GBK 长度检查：
        #   > hard(默认512)  -> error（引擎必截，交付即缺陷）
        #   > limit(默认500)  -> warning（超出安全预算，报警）
        # 仅报警不自动改写——排版是译者的判断。
        bytecap = rules.get("bytecap") or {}
        bc_pat = bytecap.get("key_pattern")
        if bc_pat and translation.strip():
            try:
                hit = re.search(bc_pat, key) is not None
            except re.error:
                hit = False
            if hit:
                limit = int(bytecap.get("limit", 500))
                hard = int(bytecap.get("hard", 512))
                try:
                    blen = len(translation.encode("gbk"))
                except UnicodeEncodeError:
                    blen = len(translation.encode("gbk", errors="replace"))
                    msg = ("%s: 译文含 GBK 不可编码字符（回写会丢字）" % where)
                    warnings.append(msg)
                if blen > hard:
                    errors.append("%s: 译文 %d B(GBK) 超引擎硬上限 %d B，必被截断"
                                  % (where, blen, hard))
                elif blen > limit:
                    warnings.append("%s: 译文 %d B(GBK) 超安全预算 %d B"
                                    % (where, blen, limit))

        # ---- CBU: ObjectivesText 的数字 ID 必须原样保留 -------------------
        # 值形如 `17,Meet with your old friend...`；`17,` 是任务目标 ID，
        # 只允许译逗号之后的文本。改掉 ID 会让任务目标错位。
        obj = rules.get("objectives") or {}
        obj_pat = obj.get("key_pattern")
        if obj_pat and translation.strip():
            try:
                hit = re.search(obj_pat, key) is not None
            except re.error:
                hit = False
            if hit:
                src_id = re.match(r"\s*(-?\d+)\s*,", source)
                trs_id = re.match(r"\s*(-?\d+)\s*,", translation)
                if src_id and (not trs_id or trs_id.group(1) != src_id.group(1)):
                    msg = ("%s: objectives id %r must be kept (got %r)"
                           % (where, src_id.group(1),
                              trs_id.group(1) if trs_id else None))
                    if str(obj.get("severity", "error")).lower() == "warning":
                        warnings.append(msg)
                    else:
                        errors.append(msg)

        # ---- CBU: `&` 菜单快捷键必须保留 ---------------------------------
        # `&File` 里的 `&` 是 Windows 快捷键标记。`&n`/`&i`/`&d=` 已被保护令牌
        # 剥离，剩下的 `&` 全部是快捷键，数量必须与原文一致。
        acc = rules.get("accelerator") or {}
        if acc.get("enabled", True):
            src_acc = C.strip_tokens(source, project.pairs, tokens).count("&")
            trs_acc = visible.count("&")
            if src_acc != trs_acc:
                msg = ("%s: accelerator '&' count %d -> %d"
                       % (where, src_acc, trs_acc))
                if str(acc.get("severity", "warning")).lower() == "error":
                    errors.append(msg)
                else:
                    warnings.append(msg)

        # 「同源异译」：severity=off/none/false 表示关闭检查（旧写法只看键是否存在，
        # 写 "off" 反而会开启）。
        consistency = rules.get("consistency") or {}
        sev = str(consistency.get("severity", "")).strip().lower()
        if sev and sev not in ("off", "none", "false", "ignore"):
            first = seen_source.get(source)
            if first is None:
                seen_source[source] = (where, translation)
            elif first[1] != translation:
                same_source.setdefault(source, []).append((where, translation))

    # 同源异译：一组一条，列出该组的几种译法（不再逐行刷屏）
    for source, items in same_source.items():
        variants = []
        for _where, trs in items:
            if trs not in variants:
                variants.append(trs)
        first_where, first_trs = seen_source[source]
        if first_trs in variants:
            variants.remove(first_trs)
        detail = " / ".join(repr(v[:28]) for v in variants[:3])
        if len(variants) > 3:
            detail += " 等 %d 种" % len(variants)
        msg = ("%r 有 %d 种译法（首见 %s 作 %r；另有 %s）"
               % (source[:40], len(variants) + 1, first_where, first_trs[:28], detail))
        if str(consistency.get("severity", "")).lower() == "error":
            errors.append(msg)
        else:
            warnings.append(msg)

    def report(label, items):
        if not items:
            return
        print("\n[%s] %d" % (label, len(items)))
        for item in items[:args.max_report]:
            print("  " + item)
        if len(items) > args.max_report:
            print("  ... %d more" % (len(items) - args.max_report))

    report("ERROR", errors)
    report("WARN", warnings)
    kept_note = ("; kept as-is %d (keep_untranslated_terms)" % kept) if kept else ""
    print("\nChecked %d row(s); skipped %d%s; %d error(s), %d warning(s)."
          % (checked, skipped, kept_note, len(errors), len(warnings)))
    print("Config: %s | glossary: %s (%d term(s)) | skip: %s"
          % (project.config_path or "defaults",
             glossary_path or "none", len(glossary), skip_path or "none"))

    if errors or (args.strict and warnings):
        sys.exit(1)


if __name__ == "__main__":
    main()
