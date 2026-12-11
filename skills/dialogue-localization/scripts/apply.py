#!/usr/bin/env python3
"""Write workbook translations back into a CSV's translation column.

Placeholders are expanded back to their original tags. BOM, line endings and
quoting are preserved. Rows are matched by index first (duplicate keys are
common in localization tables) and by key only as a fallback.

Usage:
    python apply.py <source.csv> <workbook.json> [--out <target.csv>]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Apply workbook translations.")
    ap.add_argument("csv", help="source localization CSV")
    ap.add_argument("workbook", help="workbook.json produced by extract.py")
    ap.add_argument("--out", default=None,
                    help="target CSV (default: overwrite the source file)")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    _, encoding, newline = C.read_text(args.csv)
    comments, rows = C.read_rows_with_comments(args.csv)

    with open(args.workbook, encoding="utf-8") as fh:
        entries = json.load(fh)["rows"]
    by_row = {e["row"]: e for e in entries if "row" in e}
    by_key = {}
    for entry in entries:
        by_key.setdefault(entry["key"], entry)

    applied, untranslated, missing_tags = 0, 0, 0
    for index, row in enumerate(rows):
        if len(row) <= cols["source"]:
            continue
        if index == 0 and C.is_header_row(row, cols):
            continue
        while len(row) <= cols["translation"]:
            row.append("")
        entry = by_row.get(index)
        if entry is None and row[cols["key"]].strip():
            entry = by_key.get(row[cols["key"]].strip())
        if not entry or not entry.get("translation"):
            continue
        restored = C.restore(entry["translation"], entry.get("tokens") or [])
        # Only a placeholder that survives restore() is a real problem: it means
        # the workbook referenced a token index this row does not have.
        if C.PLACEHOLDER_RE.search(restored):
            missing_tags += 1
        row[cols["translation"]] = restored
        applied += 1

    target = args.out or args.csv
    C.write_rows(rows, target, encoding=encoding, newline=newline,
                 comments=comments)
    print("Applied %d translation(s) -> %s" % (applied, target))
    if missing_tags:
        print("WARNING: %d row(s) contain unresolved \u27e6n\u27e7 placeholders"
              % missing_tags)


if __name__ == "__main__":
    main()
