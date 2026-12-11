#!/usr/bin/env python3
"""Record the proper nouns used in one CSV into a Markdown ledger.

The ledger has three columns and is sorted by frequency (high to low), with
alphabetical tie-breaking so diffs stay stable:

    | 特殊名词 | 给出的翻译 | 词频 |

Terms come from the glossary plus an optional ``--new-terms`` JSON list. Only
terms that actually occur in the CSV are written.

Usage:
    python update_terms.py <csv> [--out <ledger.md>] [--new-terms terms.json]
"""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402

HEADER = "# 特殊名词表"
COLUMNS = "| 特殊名词 | 给出的翻译 | 词频 |"
SEPARATOR = "|---|---|---|"


def source_texts(rows, source_col):
    return [row[source_col] for row in rows
            if len(row) > source_col and row[source_col].strip()]


def parse_ledger(path):
    entries = []
    if not os.path.exists(path):
        return entries
    text, _, _ = C.read_text(path)
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        term, rendering, freq = cells[0], cells[1], cells[2]
        if not term or term in ("特殊名词", "Term") or set(term) <= set("-: "):
            continue
        try:
            freq = int(freq)
        except ValueError:
            freq = 0
        entries.append([term, rendering, freq])
    return entries


def write_ledger(path, entries):
    lines = [HEADER, "", COLUMNS, SEPARATOR]
    for term, rendering, freq in sorted(entries, key=lambda e: (-e[2], e[0].lower())):
        lines.append("| %s | %s | %d |" % (term, rendering, freq))
    C.ensure_parent(path)
    with open(path, "wb") as fh:
        fh.write(("\n".join(lines) + "\n").encode("utf-8"))


def load_new_terms(path):
    if not path or not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    out = []
    for item in raw:
        en = (item.get("en") or "").strip()
        zh = (item.get("zh") or "").strip()
        if en and zh:
            out.append((en, zh))
    return out


def main():
    ap = argparse.ArgumentParser(description="Write a per-CSV terms ledger.")
    ap.add_argument("csv", help="translated localization CSV")
    ap.add_argument("--out", default=None,
                    help="ledger path (default: <terms_dir>/Terms_<csv stem>.md)")
    ap.add_argument("--new-terms", default=None,
                    help="JSON list of {en, zh} discovered while translating")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    ap.add_argument("--merge", action="store_true",
                    help="add to an existing ledger instead of replacing it")
    args = ap.parse_args()

    project = C.Project(args.config)
    rows = C.read_rows(args.csv)
    texts = source_texts(rows, project.columns["source"])
    glossary, _ = C.load_glossary(project)

    # Glossary wins over new-term recollections of the same English term.
    candidates = {}
    for en, zh in load_new_terms(args.new_terms):
        candidates.setdefault(en.lower(), (en, zh))
    for term in glossary:
        candidates[term["en_lower"]] = (term["en"], term["zh"])

    stem = os.path.splitext(os.path.basename(args.csv))[0]
    out_path = args.out or os.path.join(project.terms_dir, "Terms_%s.md" % stem)

    entries = parse_ledger(out_path) if args.merge else []
    index = {entry[0].lower(): entry for entry in entries}
    added, refreshed = 0, 0
    for en_lower, (en, zh) in candidates.items():
        freq = C.count_term(texts, en)
        if freq <= 0:
            continue
        if en_lower in index:
            index[en_lower][1] = zh
            index[en_lower][2] += freq
            refreshed += 1
        else:
            entry = [en, zh, freq]
            entries.append(entry)
            index[en_lower] = entry
            added += 1

    write_ledger(out_path, entries)
    print("Wrote %s: %d new, %d refreshed, %d row(s) scanned."
          % (out_path, added, refreshed, len(texts)))


if __name__ == "__main__":
    main()
