#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CBU localization workbench bridge: per-language INI (.int/.frt/.chs) <-> CSV.

Layout (language-scoped, same basename inside each language):
    localization/txt/ENG/System/<base>.int  <->  localization/csv/ENG/<base>.csv
    localization/txt/FR/System/<base>.frt   <->  localization/csv/FR/<base>.csv
    localization/txt/CHS/System/<base>.chs  <->  localization/csv/CHS/<base>.csv

Modes:
  txt2csv: parse each INI file and emit a CSV.
      CHS  -> 3 columns  键值,原文,译文   (translation column to fill)
      ENG/FR -> 2 columns 键值,原文      (reference only, no translation column)
      UTF-8 BOM + CRLF; full quoting so long / comma / quote-bearing values are never
      truncated or split; formula-injection guard (' prefix on =,+,-,@ leading cells)
      so Excel never shows #NAME?.
  csv2txt: merge non-empty 译文 back into the matching .chs (in place); every untouched
      line stays byte-identical. Only CHS carries a translation column today.

Key format: [Section].Key  (e.g. [JE_DispelMagic].Title). When a key repeats inside one
  section (Preferences= / Property= / Object-with-Description lines) an occurrence suffix
  #N is appended so every row stays unique for write-back.

txt2csv keeps the CSV "pure" (translatable text only):
  - empty values dropped
  - values with no ASCII letter dropped (Objectives= -12, LangId=4, ... gameplay flags)
  - blocklisted keys dropped: AliasNames[n] (engine command identifiers), LangId, SubLangId,
    Autodetect, NameArticle
  - Object=(...) kept only when it carries a Description= (mutator / menu-skin display names)
  - ObjectivesText[N]=<id>,<text>: the numeric id stays untouched; translate the text after it.

Encodings: INI is read as cp1252/ANSI (established format). csv2txt writes with --encoding
  (default gbk). The final .chs encoding (GBK vs UTF-8) is still pending the in-game PoC;
  confirm before a bulk write-back.
"""
import argparse
import csv
import os
import re
import sys

LANGS = {"ENG": "int", "FR": "frt", "CHS": "chs"}   # lang dir -> INI extension
HEADER3 = ["键值", "原文", "译文"]
HEADER2 = ["键值", "原文"]
BLOCK_KEYS = {"AliasNames", "LangId", "SubLangId", "Autodetect", "NameArticle"}


def norm_key(key):
    return re.sub(r"\[\d+\]$", "", key)              # AliasNames[0] -> AliasNames


def is_translatable(key, value):
    v = value.strip()
    if not v:
        return False
    if not re.search(r"[A-Za-z]", v):
        return False                                   # numeric gameplay flags: Objectives= -12, LangId=4
    if norm_key(key) in BLOCK_KEYS:
        return False
    if key == "Object" and "Description=" not in v:
        return False                                   # pure class refs: Object=(Name=Engine.Console,...)
    return True


def is_translatable_for(key, value, lang):
    """语言感知的「该不该进 CSV」判定。

    ★ CHS 必须独立判断（2026-11-03）：
      `is_translatable` 要求值里含 ASCII 字母 —— 那是给英文原文设计的。
      .chs 里是**中文译文**，几乎不含 ASCII 字母，若沿用会把整行判掉，
      导致 txt2csv 反向重建 CSV 时丢掉全部中文键（实测丢了 404 键）。
      CHS 的正确判据：值里含**汉字**或以引号/标点开头的中文正文。
    """
    if lang != "CHS":
        return is_translatable(key, value)
    v = value.strip()
    if not v:
        return False
    if norm_key(key) in BLOCK_KEYS:
        return False
    if key == "Object" and "Description=" not in v:
        return False
    # 含汉字 → 一定保留
    if re.search(r"[一-鿿]", v):
        return True
    # 纯 ASCII 的值：沿用英文判据（数字标志会被排除）
    return is_translatable(key, value)


def guard(s):
    """Excel #NAME? defence: ' prefix on formula-leading cells (=,+,-,@)."""
    return "'" + s if s.startswith(("=", "+", "-", "@")) else s


def unguard(s):
    """仅供**原文**列使用：去掉 txt2csv 写入的 Excel 公式防护前缀 `'`。

    ★ 译文列**不得**调用本函数（2026-11-03）：
      txt2csv 只为「原文」列加 guard（译文列初始为空，从不 guard）；
      译文是译者写的正文，若它本身以 `'` 开头（如 `'-'` 引用、`'- 里奇` 签名），
      启发式剥引号会把合法字符吃掉 —— 这正是「开头为单引号的文本回填丢字」的根因。
    """
    return s[1:] if len(s) > 1 and s[0] == "'" and s[1] in ("=", "+", "-", "@") else s


def read_text(path):
    data = open(path, "rb").read()
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8")
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return data.decode("utf-8", "replace")


def split_kv(line):
    i = line.find("=")                                 # split on FIRST '='; values may hold more (= in &d=, Caption=...)
    if i < 0:
        return None
    return line[:i].strip(), line[i + 1:].strip()


def parse_ini(text):
    """解析 .int/.chs 的键值行。

    每个 record 额外带 ``ri``（在本文件行序列中的下标），供 csv2txt **原位改写**：
    只替换命中键的那一行，节标题/空行/注释/未命中行全部原样保留。
    早期版本只返回键值行，csv2txt 会把这些行之外的骨架全部丢掉 —— 会毁掉 ini 结构。
    """
    records = []
    section = ""
    counter = {}
    for ri, raw in enumerate(text.splitlines(keepends=True)):
        line = raw.rstrip("\r\n")
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1]
            continue
        if not s or s.startswith(";") or s.startswith("#"):
            continue
        kv = split_kv(line)
        if kv is None:
            continue
        key, value = kv
        ck = (section, key)
        occ = counter.get(ck, 0)
        counter[ck] = occ + 1
        records.append({"section": section, "key": key, "value": value, "occ": occ,
                        "line": line, "ri": ri})
    return records


def csv_key(rec):
    base = "[%s].%s" % (rec["section"], rec["key"])
    return base if rec["occ"] == 0 else "%s#%d" % (base, rec["occ"])


def txt2csv(src_root, csv_root):
    total = 0
    for lang in sorted(LANGS):
        ext = LANGS[lang]
        src_dir = os.path.join(src_root, lang, "System")
        out_dir = os.path.join(csv_root, lang)
        if not os.path.isdir(src_dir):
            print("txt2csv: skip %s (no %s)" % (lang, src_dir))
            continue
        os.makedirs(out_dir, exist_ok=True)
        header = HEADER3 if lang == "CHS" else HEADER2
        n = 0
        nfiles = 0
        for fn in sorted(os.listdir(src_dir)):
            if not fn.lower().endswith("." + ext):
                continue
            nfiles += 1
            base = os.path.splitext(fn)[0]
            # ★ CHS 的 .chs 是 GBK 中文；read_text 默认按 cp1252 会把汉字变乱码，
            #   导致「含汉字」判据失效、整份文件被过滤（2026-11-03 实测反向丢 404 键）。
            text = (open(os.path.join(src_dir, fn), 'rb').read().decode('gbk', 'replace')
                    if lang == 'CHS' else read_text(os.path.join(src_dir, fn)))
            records = parse_ini(text)
            # ★ CHS 列不加 guard：该列装的是 .chs 的中文现值，不是 Excel 公式；
            #   guard 只为「原文」列防 #NAME?。给中文加 `'` 会让 `- 里奇` 变成 `'- 里奇`
            #   （反向重建后回填即丢真字符，2026-11-03 实测）。
            gl = (lambda v: v) if lang == "CHS" else guard
            rows = [[csv_key(r), gl(r["value"])] for r in records
                    if is_translatable_for(r["key"], r["value"], lang)]
            if lang == "CHS":
                # ★ 译文列**不加 guard**（2026-11-03）：
                #   guard 的 `'` 前缀只是 Excel 公式防护，作用在「原文」列；
                #   若译文也带 `'`，csv2txt 回填时会把 `- 里奇` 变成 `'- 里奇` 写进 .chs。
                #   译文列留空，由译者填写。
                rows = [row + [""] for row in rows]     # 3rd column for translations
            with open(os.path.join(out_dir, base + ".csv"), "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, lineterminator="\r\n")
                w.writerow(header)
                w.writerows(rows)
            n += len(rows)
        total += n
        print("txt2csv[%s]: %d files -> csv\\%s  (%d rows)" % (lang, nfiles, lang, n))
    print("txt2csv total rows: %d" % total)


def csv2txt(csv_root, src_root, encoding):
    for lang in sorted(LANGS):
        if lang != "CHS":
            continue                                     # ENG/FR reference CSVs have no translation column
        csv_dir = os.path.join(csv_root, lang)
        src_dir = os.path.join(src_root, lang, "System")
        if not os.path.isdir(csv_dir):
            continue
        for fn in sorted(os.listdir(csv_dir)):
            if not fn.lower().endswith(".csv"):
                continue
            base = os.path.splitext(fn)[0]
            chs = os.path.join(src_dir, base + "." + LANGS[lang])
            if not os.path.exists(chs):
                print("csv2txt: skip %s (no matching .%s)" % (fn, LANGS[lang]))
                continue
            trans = {}
            with open(os.path.join(csv_dir, fn), "rb") as f:
                data = f.read()
            if data[:3] == b"\xef\xbb\xbf":
                data = data[3:]
            for row in csv.reader(data.decode("utf-8").splitlines()):
                if len(row) < 3 or row[0] == HEADER3[0] or row[0].strip() == "":
                    continue
                # ★ 译文列原样使用，不做 unguard（见 unguard 文档）
                trs = row[2]
                if trs:
                    trans[row[0]] = trs
            if not trans:
                print("csv2txt: %s (no translations, untouched)" % fn)
                continue
            # ★ CHS 的 .chs 是 GBK 中文；read_text 默认按 cp1252 会把汉字变乱码，
            #   再按 gbk 回写必然 UnicodeEncodeError（2026-11-03 踩过：\xb2 触发）。
            #   必须与 txt2csv 一致按 GBK 读（txt2csv 改过，这里漏了同一处）。
            if lang == 'CHS':
                data = open(chs, 'rb').read()
                text = (data[3:].decode('utf-8') if data[:3] == b'\xef\xbb\xbf'
                        else data.decode('gbk'))
            else:
                text = read_text(chs)
            recs = parse_ini(text)
            by_key = {csv_key(r): r for r in recs}
            # ★ 原位改写：保留节标题、空行、注释与所有未命中行；
            #   只替换 trans 里命中的那一行（按 rec["ri"] 定位）。
            raw_lines = text.splitlines(keepends=True)
            new_lines = list(raw_lines)
            changed = 0
            for r in recs:
                trs = trans.get(csv_key(r))
                if not trs or trs == r["value"]:
                    continue
                line = raw_lines[r["ri"]]
                eol = line[len(line.rstrip("\r\n")):]          # 保住原行尾（\r\n）
                idx = line.find("=")
                new_lines[r["ri"]] = line[:idx + 1] + trs + eol
                changed += 1
            missing = [k for k in trans if k not in by_key]
            body = "".join(new_lines)
            if not body.endswith(("\r\n", "\n")):
                body += "\r\n"
            with open(chs, "w", encoding=encoding, newline="") as f:
                f.write(body)
            print("csv2txt: %-24s translated %d rows (encoding=%s)%s" % (
                fn, changed, encoding, ("  missing-keys=%s" % missing) if missing else ""))


def main():
    ap = argparse.ArgumentParser(description="CBU per-language .int/.frt/.chs <-> .csv bridge (same basename only)")
    ap.add_argument("mode", choices=["txt2csv", "csv2txt"])
    ap.add_argument("--src", default=None, help="txt root (default localization/txt, expects <lang>/System)")
    ap.add_argument("--csv", default=None, help="csv root (default localization/csv, expects <lang>/)")
    ap.add_argument("--encoding", default="gbk", help="csv2txt output .chs encoding (default gbk; GBK vs UTF-8 pending PoC)")
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = args.src or os.path.join(root, "localization", "txt")
    csvd = args.csv or os.path.join(root, "localization", "csv")
    if args.mode == "txt2csv":
        txt2csv(src, csvd)
    else:
        csv2txt(csvd, src, args.encoding)


if __name__ == "__main__":
    main()
