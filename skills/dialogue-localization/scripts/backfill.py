#!/usr/bin/env python3
"""Accumulate translations from batch CSVs back into the master table.

Only non-empty translations are written, so an empty cell never erases an
existing translation. When two batches disagree about the same key, the old
value is kept and the conflict is reported (``--overwrite`` flips that).

Run it after each batch; it is idempotent and batches can finish in any order.

Usage:
    python backfill.py <batch.csv> [<batch2.csv> ...] [--master <master.csv>]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402


def collect(paths, cols):
    """key -> (translation, origin) from every batch CSV."""
    found = {}
    for path in paths:
        for row in C.read_rows(path):
            if len(row) <= cols["translation"]:
                continue
            key = row[cols["key"]].strip()
            translation = row[cols["translation"]]
            if not key or not translation.strip():
                continue
            found.setdefault(key, (translation, path))
    return found


def main():
    ap = argparse.ArgumentParser(description="Backfill translations into master.")
    ap.add_argument("batches", nargs="+", help="batch CSV file(s)")
    ap.add_argument("--master", default=None,
                    help="master CSV (default: from localization.config.json)")
    ap.add_argument("--out", default=None,
                    help="write elsewhere instead of editing the master in place")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    ap.add_argument("--overwrite", action="store_true",
                    help="let a batch replace an existing different translation")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would change without writing")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    master = args.master or project.master
    _, encoding, newline = C.read_text(master)
    comments, rows = C.read_rows_with_comments(master)

    incoming = collect(args.batches, cols)
    filled, skipped, conflicts = 0, 0, []
    covered = set()

    for row in rows:
        if len(row) <= cols["source"]:
            continue
        key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
        if not key or key not in incoming:
            continue
        translation = incoming[key][0]
        while len(row) <= cols["translation"]:
            row.append("")
        current = row[cols["translation"]]
        covered.add(key)
        if not current.strip():
            row[cols["translation"]] = translation
            filled += 1
        elif current == translation:
            skipped += 1
        elif args.overwrite:
            row[cols["translation"]] = translation
            filled += 1
        else:
            conflicts.append((key, current, translation, incoming[key][1]))
            skipped += 1

    if not args.dry_run:
        C.write_rows(rows, args.out or master, encoding=encoding,
                     newline=newline, comments=comments)
    print("%s %d row(s), skipped %d already-set row(s), %d conflict(s)."
          % ("Would fill" if args.dry_run else "Filled", filled, skipped, len(conflicts)))
    for key, old, new, origin in conflicts[:20]:
        print("  conflict %s: kept %r, ignored %r from %s"
              % (key, old[:40], new[:40], os.path.basename(origin)))
    orphans = sorted(set(incoming) - covered)
    if orphans:
        print("WARNING: %d batch key(s) are absent from the master (sample: %s)"
              % (len(orphans), ", ".join(orphans[:5])))


if __name__ == "__main__":
    main()
