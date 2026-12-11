#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新生成术语台账（每次校对都必须跑，输出整体覆盖，不累积）。

为什么不沿用 update_terms.py 的「合并」语义
------------------------------------------
update_terms.py --merge 会把上一轮的词频累加进旧台账，于是台账一旦生成就
越来越难判断「本轮实际是什么状态」，也无法发现「译文改了但台账没跟上」。
本项目的台账是校对时的现场快照：每次跑都从 CHS 当前内容重算，
覆盖写入，文件头带输入 sha1 与生成时间，旧值不保留。

台账回答三个问题
----------------
1. 术语表里的每个词，在本文件出现了几次？
2. 其中多少行的译文真的用上了规定译名？
3. 没对上的行具体在哪（行号 + 键 + 缺的译名），供一校逐条处理。

产物
----
    localization/csv/Terms/Terms_<stem>.md   每个输入文件一份
    localization/csv/Terms/Terms_Total.md    全部输入汇总

用法
----
    python scripts/ledger.py --all
    python scripts/ledger.py localization/csv/CHS/Aeons.csv localization/csv/CHS/Subtitles.csv
    python scripts/ledger.py --all --config <path>

只读 CHS/术语表，只写 Terms/ 下的 Markdown。不改任何译文。
"""
import argparse
import hashlib
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402

BANNER = "> 自动生成，禁止手改。每次校对必须重新生成（整体覆盖，不累积）。"


def sha1_of(path):
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def collect(project, path):
    """返回 (meta, rows) —— rows: [{line, key, src, trs}]"""
    cols = project.columns
    comments, rows_raw = C.read_rows_with_comments(path)
    offset = len(comments)
    out = []
    for index, row in enumerate(rows_raw, start=1):
        if index == 1 and C.is_header_row(row, cols):
            continue
        if len(row) <= cols["source"]:
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        src = row[cols["source"]]
        trs = row[cols["translation"]] if len(row) > cols["translation"] else ""
        if not src.strip():
            continue
        out.append({"line": index + offset, "key": key, "src": src, "trs": trs})
    meta = {
        "path": path,
        "rel": os.path.relpath(path, project.root).replace(os.sep, "/"),
        "sha1": sha1_of(path),
        "rows": len(out),
        "translated": sum(1 for r in out if r["trs"].strip()),
    }
    return meta, out


def build(project, rows, glossary):
    """按术语统计；返回 (entries, detail) 供渲染。"""
    entries = []
    detail = []
    for term in glossary:
        en = term["en"]
        zh = term["zh"]
        occ = [r for r in rows if C.term_in_text(term, r["src"].lower())]
        if not occ:
            continue
        done = [r for r in occ if r["trs"].strip()]
        aligned = [r for r in done if zh in r["trs"]]
        unaligned = [r for r in done if zh not in r["trs"]]
        entries.append({
            "en": en, "zh": zh,
            "occ": len(occ), "done": len(done),
            "aligned": len(aligned), "unaligned": len(unaligned),
            "untranslated": len(occ) - len(done),
        })
        for r in unaligned:
            detail.append((en, zh, r["line"], r["key"], r["trs"]))
    return entries, detail


HEADER = "| 术语 | 规定译名 | 出现 | 已译 | 已对齐 | 未对齐 | 未译 |"
SEP = "|---|---|---|---|---|---|---|"


def render(path, title, meta_lines, entries, detail, extra_note=""):
    lines = ["# 术语台账 — %s" % title, "", BANNER, ""]
    lines.extend("> " + m for m in meta_lines)
    if extra_note:
        lines.append("> " + extra_note)
    lines.append("")
    if not entries:
        lines.append("本文件命中术语 0 条。")
    else:
        lines.append(HEADER)
        lines.append(SEP)
        for e in sorted(entries, key=lambda x: (-x["unaligned"], -x["occ"], x["en"].lower())):
            lines.append("| %s | %s | %d | %d | %d | %d | %d |"
                         % (e["en"], e["zh"], e["occ"], e["done"],
                            e["aligned"], e["unaligned"], e["untranslated"]))
    if detail:
        lines += ["", "## 未对齐明细（%d 行）" % len(detail), ""]
        for en, zh, line, key, trs in detail[:400]:
            lines.append("- 行 %d `%s` — `%s` 应有「%s」；现译 %r"
                         % (line, key, en, zh, trs[:60]))
        if len(detail) > 400:
            lines.append("- …（另有 %d 行）" % (len(detail) - 400))
    lines.append("")
    C.ensure_parent(path)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description="重新生成术语台账（覆盖写入）")
    ap.add_argument("csv", nargs="*", help="CHS CSV；不给则需 --all")
    ap.add_argument("--all", action="store_true", help="处理 localization/csv/CHS 下全部 CSV")
    ap.add_argument("--out-dir", default=None, help="台账目录（默认 terms_dir）")
    ap.add_argument("--config", default=None, help="localization.config.json 路径")
    args = ap.parse_args()

    project = C.Project(args.config)
    glossary, glossary_path = C.load_glossary(project)
    out_dir = args.out_dir or project.terms_dir
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    glossary_note = "术语源：%s（%d 条）" % (
        os.path.relpath(glossary_path, project.root).replace(os.sep, "/")
        if glossary_path else "无", len(glossary))

    files = list(args.csv)
    if args.all or not files:
        chs_dir = os.path.join(project.root, "localization", "csv", "CHS")
        files = sorted(os.path.join(chs_dir, n) for n in os.listdir(chs_dir)
                       if n.lower().endswith(".csv"))
    if not files:
        raise SystemExit("没有输入文件；给路径或加 --all")

    total_entries = {}
    total_detail = 0
    total_rows = total_translated = 0
    written = []
    per_file_summary = []

    for path in files:
        if not os.path.isfile(path):
            print("跳过（不存在）：%s" % path)
            continue
        meta, rows = collect(project, path)
        entries, detail = build(project, rows, glossary)
        stem = os.path.splitext(os.path.basename(path))[0]
        out_path = os.path.join(out_dir, "Terms_%s.md" % stem)
        render(out_path, stem,
               ["生成时间：%s" % stamp,
                "输入：%s  sha1=%s" % (meta["rel"], meta["sha1"][:12]),
                "行数 %d，已译 %d（%.1f%%）"
                % (meta["rows"], meta["translated"],
                   100.0 * meta["translated"] / meta["rows"] if meta["rows"] else 0)],
               entries, detail, glossary_note)
        written.append(out_path)
        total_rows += meta["rows"]
        total_translated += meta["translated"]
        per_file_summary.append((stem, meta, entries, len(detail)))
        total_detail += len(detail)
        for e in entries:
            agg = total_entries.get(e["en"].lower())
            if agg is None:
                total_entries[e["en"].lower()] = dict(e, files=1)
            else:
                for f in ("occ", "done", "aligned", "unaligned", "untranslated"):
                    agg[f] += e[f]
                agg["files"] += 1

    if written:
        total_path = os.path.join(out_dir, "Terms_Total.md")
        lines = ["# 术语台账 — 汇总", "", BANNER, "",
                 "> 生成时间：%s" % stamp,
                 "> 文件数：%d，合计行数 %d，已译 %d（%.1f%%）"
                 % (len(per_file_summary), total_rows, total_translated,
                    100.0 * total_translated / total_rows if total_rows else 0),
                 "> " + glossary_note,
                 "> 未对齐合计：%d 行" % total_detail,
                 ""]
        if total_entries:
            lines += ["| 术语 | 规定译名 | 出现 | 已对齐 | 未对齐 | 未译 | 涉及文件 |",
                      "|---|---|---|---|---|---|---|"]
            for e in sorted(total_entries.values(),
                            key=lambda x: (-x["unaligned"], -x["occ"], x["en"].lower())):
                lines.append("| %s | %s | %d | %d | %d | %d | %d |"
                             % (e["en"], e["zh"], e["occ"], e["aligned"],
                                e["unaligned"], e["untranslated"], e.get("files", 1)))
        else:
            lines.append("本批次未命中任何术语。")
        lines += ["", "## 逐文件概览", "",
                  "| 文件 | 行数 | 已译 | 命中术语 | 未对齐 |",
                  "|---|---|---|---|---|"]
        for stem, meta, entries, nd in per_file_summary:
            lines.append("| %s | %d | %d | %d | %d |"
                         % (stem, meta["rows"], meta["translated"], len(entries), nd))
        lines.append("")

        # ---- 术语台账：待确认 / 已确认（术语表只读，新译名只能进台账）----
        # 数据源：<terms_dir>/_pending_terms.csv。术语表(terms-*.csv)内已有的条目
        # 一律视为「已确认」（术语表是唯一裁决源）；表外的新译名标「待确认」，
        # 待用户批准后才允许录入术语表。
        import csv as _csv
        pend_path = os.path.join(out_dir, "_pending_terms.csv")
        pend_rows = []
        if os.path.isfile(pend_path):
            with io.open(pend_path, encoding="utf-8-sig", newline="") as fh:
                rd = _csv.reader(fh)
                hdr = next(rd, None)
                for row in rd:
                    if len(row) >= 5 and row[1].strip():
                        pend_rows.append(row)
        gloss_zh = {t["en"].lower(): (t["en"], t["zh"]) for t in glossary}

        conf, pend = [], []
        for row in pend_rows:
            en = row[1].strip()
            zh = row[2].strip()
            status = row[3].strip()
            cat = row[4].strip() if len(row) > 4 else ""
            basis = row[5].strip() if len(row) > 5 else ""
            if en.lower() in gloss_zh and gloss_zh[en.lower()][1] == zh:
                conf.append((en, zh, cat, basis))
            else:
                pend.append((en, zh, cat, basis, status))

        # 术语表里有、但台账没列到的，也算已确认（保持可见）
        listed = {r[1].lower() for r in pend_rows}
        for en_low, (en_disp, zh) in gloss_zh.items():
            if en_low in listed:
                continue
            conf.append((en_disp, zh, "", "术语表原著条目"))

        lines += ["", "## 术语台账 · 待确认（未经批准不得录入术语表）", ""]
        if pend:
            lines += ["| 英文 | 拟用译名 | 类别 | 状态 | 依据 |",
                      "|---|---|---|---|---|"]
            for en, zh, cat, basis, status in sorted(pend, key=lambda x: x[0].lower()):
                lines.append("| %s | %s | %s | %s | %s |"
                             % (en, zh, cat, status, basis))
        else:
            lines.append("（无）")
        lines += ["", "## 术语台账 · 已确认（与 terms 表一致，可直接使用）", ""]
        if conf:
            lines += ["| 英文 | 译名 | 类别 | 依据 |", "|---|---|---|---|"]
            seen_conf = set()
            for en, zh, cat, basis in sorted(conf, key=lambda x: x[0].lower()):
                if en.lower() in seen_conf:
                    continue
                seen_conf.add(en.lower())
                lines.append("| %s | %s | %s | %s |" % (en, zh, cat, basis))
        else:
            lines.append("（无）")
        lines.append("")
        C.ensure_parent(total_path)
        with io.open(total_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines))
        written.append(total_path)

    print("台账已重新生成（覆盖）：")
    for w in written:
        print("  %s" % os.path.relpath(w, project.root).replace(os.sep, "/"))
    print("合计 %d 文件 / %d 行 / 已译 %d / 未对齐 %d 行"
          % (len(per_file_summary), total_rows, total_translated, total_detail))


if __name__ == "__main__":
    main()
