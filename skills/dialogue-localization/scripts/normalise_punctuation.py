#!/usr/bin/env python3
"""Normalise prose punctuation to full-width (the ``cjk`` house rule), safely.

This is the mechanical half of 二校: ``validate.py`` reports *every* half-width
punctuation mark, which in a large table means hundreds of warnings that a human
then has to eyeball one by one. This script applies the conversions that are
provably safe, leaves the rest alone, and prints what it skipped so the leftovers
can be judged by eye.

What it converts (only in the translatable text, never inside a protected tag):

    ,  -> ，     ;  -> ；     :  -> ：     ?  -> ？
    !  -> ！     (...) -> （…）    "..." -> “…”    '...' -> ‘…’
    sentence-final .  -> 。      ... -> ……

What it **never** touches:

  * digits — ``2.5``, ``100%``, ``1.5GB``, ``DirectX 9.0c``
  * ASCII runs that look like a domain / version / identifier —
    ``havok.com``, ``CO.KG``, ``ESRB.org``
  * anything inside ``{}`` ``<>`` ``[]`` (they are not even visible here)
  * a ``.`` that is not sentence-final (followed by a letter/digit)
  * ``…`` already used by the translation

Usage
-----
    # 预览（不改文件）
    python scripts/normalise_punctuation.py <csv> --report

    # 应用（原地或 --out）
    python scripts/normalise_punctuation.py <csv> [--out <csv>] [--config <path>]

    # 只处理某个目录下全部 CSV
    python scripts/normalise_punctuation.py <dir> --in-place
"""
import argparse
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402

if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")

CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
FULL = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！",
        "(": "（", ")": "）"}

# 半角句点旁边出现这些，说明是网址/版本/缩写，不动
ALNUM = re.compile(r"[0-9A-Za-z]")


SPACED_DOTS = re.compile(r"(?:\s*\.\s*){2,}")


def convert(visible):
    """Return (converted_text, changed_count). Operates on tag-free text."""
    out = []
    n = 0
    i = 0

    # 整段没有中文 = 纯英文/代号，不动（例如 "EN,ZH;X" 不是中文正文）
    if not CJK.search(visible):
        return visible, 0

    # 先归一化「. . . 」「 ... 」这类间隔省略号 → ……（只在中文字段内）
    visible, k = SPACED_DOTS.subn("……", visible)
    n += k

    while i < len(visible):
        ch = visible[i]

        if visible.startswith("...", i):
            out.append("……")
            i += 3
            n += 1
            continue

        if ch == ".":
            prev = visible[i - 1] if i > 0 else " "
            nxt = visible[i + 1] if i + 1 < len(visible) else " "
            # 小数 / 版本号 / 域名 / 缩写：左右都是 ASCII 字母数字
            if (prev.isdigit() and nxt.isdigit()) or \
               (ALNUM.match(prev or " ") and ALNUM.match(nxt or " ")):
                out.append(ch)
                i += 1
                continue
            # 句末：后面是空白、结尾、中文、右引号/括号，或紧跟受保护标签占位符
            if nxt.isspace() or nxt == "" or CJK.match(nxt or " ") \
                    or nxt in '”’）⟦':
                out.append("。")
                n += 1
                i += 1
                continue
            out.append(ch)
            i += 1
            continue

        if ch in FULL:
            # 千分位逗号（1,000）不是标点，保持半角
            if ch == ",":
                prev = visible[i - 1] if i > 0 else " "
                nxt = visible[i + 1] if i + 1 < len(visible) else " "
                if prev.isdigit() and nxt.isdigit() and len(visible) > i + 3 \
                        and visible[i + 2:i + 3].isdigit() \
                        and visible[i + 3:i + 4].isdigit():
                    out.append(ch)
                    i += 1
                    continue
            out.append(FULL[ch])
            n += 1
            i += 1
            continue

        # ---- 引号成对转换 -------------------------------------------
        if ch == '"':
            # 找配对，成对才转，落单的保持原样
            j = visible.find('"', i + 1)
            if j != -1:
                out.append("“")
                out.append(convert_inner(visible[i + 1:j]))
                out.append("”")
                i = j + 1
                n += 2
                continue
        if ch == "'":
            j = visible.find("'", i + 1)
            if j != -1 and not ALNUM.match(visible[i + 1:i + 2] or " "):
                out.append("‘")
                out.append(visible[i + 1:j])
                out.append("’")
                i = j + 1
                n += 2
                continue

        out.append(ch)
        i += 1

    return "".join(out), n


def convert_inner(text):
    """引号内的文字：只转逗号句号，不递归处理引号。"""
    out = []
    for k, ch in enumerate(text):
        if ch == ",":
            out.append("，")
        elif ch == ".":
            nxt = text[k + 1] if k + 1 < len(text) else " "
            prev = text[k - 1] if k > 0 else " "
            if (prev.isdigit() and nxt.isdigit()) or \
               (ALNUM.match(prev or " ") and ALNUM.match(nxt or " ")):
                out.append(ch)
            else:
                out.append("。")
        else:
            out.append(ch)
    return "".join(out)


def process_file(path, project, out_path=None, report_only=False, verbose=True):
    cols = project.columns
    pairs = project.pairs
    tokens = project.tokens
    text, encoding, newline = C.read_text(path)
    comments, rows = C.read_rows_with_comments(
        path, prefixes=project.config.get("comment_prefixes"))
    rows = list(rows)

    changed_rows = 0
    total_marks = 0
    skipped = []

    for index, row in enumerate(rows):
        if len(row) <= cols["translation"]:
            continue
        if index == 0 and C.is_header_row(row, cols):
            continue
        src = row[cols["source"]] if len(row) > cols["source"] else ""
        trs = row[cols["translation"]]
        if not src.strip() or not trs.strip():
            continue

        # 把受保护标签替换成占位符，只改可见文本，再还原
        protected, tokens = C.protect(trs, pairs)
        new_visible, n = convert(protected)
        if n:
            changed_rows += 1
            total_marks += n
            row[cols["translation"]] = C.restore(new_visible, tokens)

        # 报告仍然带半角标点的行（这些是要人工判断的）
        visible_after = C.strip_tokens(row[cols["translation"]], pairs, tokens)
        leftover = sorted(set(re.findall(r'[,;:?!()"]', visible_after)))
        if leftover:
            skipped.append((index, row[cols["key"]], leftover,
                            visible_after.strip()[:60]))

    if verbose:
        print("%s：%d 行、%d 处标点已转全角" % (path, changed_rows, total_marks))
        if skipped:
            print("  仍需人工判断 %d 行（半角标点未自动转换）：" % len(skipped))
            for idx, key, marks, sample in skipped[:10]:
                print("    line %d [%s] %s  %r" % (idx + 2, key,
                                                   " ".join(marks), sample))
            if len(skipped) > 10:
                print("    …（另有 %d 行）" % (len(skipped) - 10))

    if report_only:
        return changed_rows, total_marks, skipped

    target = out_path or path
    C.write_rows(rows, target, encoding=encoding, newline=newline,
                 comments=comments)
    return changed_rows, total_marks, skipped


def main():
    ap = argparse.ArgumentParser(description="把正文标点规范成全角（安全子集）")
    ap.add_argument("path", help="CSV 文件或目录")
    ap.add_argument("--out", default=None, help="输出文件（仅单文件时有效）")
    ap.add_argument("--in-place", dest="in_place", action="store_true",
                    help="目录模式下原地覆盖")
    ap.add_argument("--report", action="store_true", help="只预览，不写文件")
    ap.add_argument("--config", default=None, help="localization.config.json")
    args = ap.parse_args()

    project = C.Project(args.config)
    target = args.path
    if os.path.isdir(target):
        files = sorted(
            os.path.join(root, f)
            for root, _d, fs in os.walk(target) for f in fs
            if f.lower().endswith(".csv"))
        grand = 0
        for f in files:
            if args.report:
                _c, n, _s = process_file(f, project, report_only=True,
                                         verbose=False)
                print("%-58s %4d 处" % (os.path.relpath(f), n))
                grand += n
            else:
                _c, n, _s = process_file(f, project, verbose=False)
                print("%-58s %4d 处" % (os.path.relpath(f), n))
                grand += n
        print("\n合计 %d 处" % grand)
        return

    process_file(target, project, args.out, args.report)


if __name__ == "__main__":
    main()
