#!/usr/bin/env python3
"""Split a large master CSV into translation-sized batches.

Two modes:

``--by-size N``  sequential chunks of N translatable rows (default).
``--by-namespace``  one batch per key namespace (``Namespace::Key`` or
                    ``Namespace/Key``), so related UI/settings strings stay together.

A manifest in the output directory records row counts and the source of each
batch, which lets a later merge verify nothing was lost.

Usage:
    python slice_csv.py [--by-size 300 | --by-namespace] [--out csv/slice]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402


def safe_name(text):
    out = []
    for ch in text:
        out.append(ch if ch.isalnum() or ch in "-_." else "_")
    return "".join(out).strip("_") or "group"


def write_batch(rows, path, encoding, newline, comments=None):
    C.write_rows(rows, path, encoding=encoding, newline=newline,
                 comments=comments)


def main():
    ap = argparse.ArgumentParser(description="Slice a master CSV into batches.")
    ap.add_argument("--master", default=None,
                    help="master CSV (default: from localization.config.json)")
    ap.add_argument("--out", default=None,
                    help="output directory (default: <slice_dir>)")
    ap.add_argument("--by-size", type=int, default=300,
                    help="rows per batch when slicing sequentially")
    ap.add_argument("--by-namespace", action="store_true",
                    help="emit one batch per key namespace instead of chunks")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan without writing files")
    args = ap.parse_args()

    project = C.Project(args.config)
    cols = project.columns
    master = args.master or project.master
    out_dir = args.out or project.slice_dir
    _, encoding, newline = C.read_text(master)

    comments, all_rows = C.read_rows_with_comments(master)
    header = all_rows[:1] if all_rows and C.is_header_row(all_rows[0], cols) else []
    all_rows = all_rows[len(header):]
    translatable = [row for row in all_rows
                    if len(row) > cols["source"] and row[cols["source"]].strip()]

    groups = []
    if args.by_namespace:
        buckets = {}
        for row in translatable:
            key = row[cols["key"]].strip() if len(row) > cols["key"] else ""
            namespace = C.SkipTable.namespace_of(key) or "GLOBAL"
            buckets.setdefault(namespace, []).append(row)
        for namespace in sorted(buckets):
            rows = buckets[namespace]
            for start in range(0, len(rows), args.by_size):
                groups.append((safe_name(namespace), start // args.by_size + 1,
                               rows[start:start + args.by_size]))
    else:
        for start in range(0, len(translatable), args.by_size):
            groups.append(("CHUNK", start // args.by_size + 1,
                           translatable[start:start + args.by_size]))

    manifest = {
        "master": os.path.basename(master),
        "total_rows": len(all_rows),
        "translatable_rows": len(translatable),
        "batch_size": args.by_size,
        "by_namespace": bool(args.by_namespace),
        "batches": [],
    }
    print("%d translatable row(s) -> %d batch(es)"
          % (len(translatable), len(groups)))
    for name, number, rows in groups:
        filename = "%s_%02d.csv" % (name, number)
        manifest["batches"].append({"file": filename, "rows": len(rows)})
        print("  %-28s %d row(s)" % (filename, len(rows)))
        if not args.dry_run:
            # Keep the header so each batch is a self-contained CSV; the
            # manifest count is translatable rows only.
            # Comments go out verbatim above the table; the header is a real
            # CSV row and is therefore written through the writer.
            write_batch(header + rows, os.path.join(out_dir, filename),
                        encoding, newline, comments=comments)

    if not args.dry_run:
        C.ensure_parent(os.path.join(out_dir, "manifest.json"))
        with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
        print("Wrote manifest: %s" % os.path.join(out_dir, "manifest.json"))


if __name__ == "__main__":
    main()
