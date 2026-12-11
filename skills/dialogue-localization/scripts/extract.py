#!/usr/bin/env python3
"""Build an editable translation workbook from a localization CSV.

Every protected tag (default ``{}`` / ``<>`` / ``[]``) is replaced with a
``⟦n⟧`` placeholder so it cannot be translated. Rows matched by the skip table
are dropped entirely, so they never appear as work.

Usage:
    python extract.py <source.csv> [--out workbook.json] [--config <path>]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Extract a translation workbook.")
    ap.add_argument("csv", help="source localization CSV")
    ap.add_argument("--out", default=None,
                    help="workbook path (default: <temp_dir>/workbook.json)")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json (default: nearest parent)")
    ap.add_argument("--terms", default=None,
                    help="glossary override; default comes from the config")
    ap.add_argument("--skip", default=None,
                    help="skip table override; '-' disables skipping")
    ap.add_argument("--include-translated", action="store_true",
                    help="also emit rows that already have a translation")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    rows = C.read_rows(args.csv)
    glossary, glossary_path = C.load_glossary(project, args.terms)
    if args.skip in ("-", "", "none"):
        skip, skip_path = C.SkipTable(), None
    else:
        skip, skip_path = C.load_skip(project, project.pairs, args.skip)

    out_path = args.out or os.path.join(project.temp_dir, "workbook.json")
    entries = []
    skipped = 0
    for row_index, row in enumerate(rows):
        if len(row) <= cols["source"]:
            continue
        if row_index == 0 and C.is_header_row(row, cols):
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        source = row[cols["source"]]
        existing = row[cols["translation"]] if len(row) > cols["translation"] else ""
        if not source.strip():
            continue
        if skip.is_skipped(key, source, project.pairs, project.tokens):
            skipped += 1
            continue
        if existing.strip() and not args.include_translated:
            skipped += 1
            continue
        protected, tokens = C.protect(source, project.pairs, project.tokens)
        entries.append({
            "row": row_index,
            "key": key,
            "source": source,
            "protected": protected,
            "tokens": tokens,
            "translation": existing,
        })

    C.ensure_parent(out_path)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"glossary": glossary, "rows": entries}, fh,
                  ensure_ascii=False, indent=2)

    print("Config: %s" % (project.config_path or "built-in defaults"))
    print("Glossary: %s (%d terms)" % (glossary_path or "none", len(glossary)))
    if skip_path:
        print("Skip table: %s (%d row(s) skipped)" % (skip_path, skipped))
    print("Wrote %s: %d row(s) to translate." % (out_path, len(entries)))


if __name__ == "__main__":
    main()
