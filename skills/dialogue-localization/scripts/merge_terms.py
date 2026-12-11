#!/usr/bin/env python3
"""Aggregate every per-CSV terms ledger into one Terms_Total.md.

Run this once at the end of a batch. Frequencies are summed across ledgers and
each term keeps a single rendering (the glossary wins when ledgers disagree).
The output has exactly the three columns used by the per-file ledgers.

Usage:
    python merge_terms.py [--out csv/Terms/Terms_Total.md] [--config <path>]
"""
import argparse
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _csvlocal as C  # noqa: E402
import update_terms as T  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Merge ledgers into Terms_Total.md.")
    ap.add_argument("--out", default=None,
                    help="default: <terms_dir>/Terms_Total.md")
    ap.add_argument("--config", default=None,
                    help="path to localization.config.json")
    args = ap.parse_args()

    project = C.Project(args.config)
    out_path = args.out or os.path.join(project.terms_dir, "Terms_Total.md")
    pattern = os.path.join(project.terms_dir, "Terms_*.md")

    merged = {}
    order = []
    ledgers = 0
    for path in sorted(glob.glob(pattern)):
        if os.path.abspath(path) == os.path.abspath(out_path):
            continue
        entries = T.parse_ledger(path)
        if not entries:
            continue
        ledgers += 1
        for term, rendering, freq in entries:
            key = term.lower()
            if key not in merged:
                merged[key] = [term, rendering, freq]
                order.append(key)
            else:
                merged[key][2] += freq

    glossary, _ = C.load_glossary(project)
    authoritative = {term["en_lower"]: term["zh"] for term in glossary}
    for key in order:
        if key in authoritative:
            merged[key][1] = authoritative[key]

    rows = [merged[key] for key in order]
    T.write_ledger(out_path, rows)
    print("Merged %d ledger(s), %d term(s) -> %s" % (ledgers, len(rows), out_path))


if __name__ == "__main__":
    main()
