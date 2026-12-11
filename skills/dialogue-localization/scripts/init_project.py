#!/usr/bin/env python3
"""Scaffold a localization project: config file plus empty CSV folders.

Existing files are never overwritten; a name clash is reported and skipped.

Usage:
    python init_project.py <project-root> [--source-lang en] [--target-lang zh-Hans]
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "localization.config.template.json")
PRESETS = os.path.join(HERE, "..", "assets", "presets")
CONFIG_NAME = "localization.config.json"


def apply_preset(config, preset_name):
    """Merge a language preset into ``config['rules']``."""
    path = os.path.join(PRESETS, preset_name + ".json")
    if not os.path.isfile(path):
        available = sorted(os.path.splitext(f)[0]
                           for f in os.listdir(PRESETS)
                           if f.endswith(".json"))
        raise SystemExit("Unknown preset %r. Available: %s"
                         % (preset_name, ", ".join(available) or "none"))
    with open(path, encoding="utf-8") as fh:
        preset = json.load(fh)
    preset.pop("_note", None)
    rules = config.setdefault("rules", {})
    for key, value in preset.items():
        rules[key] = value
    return path


def write_if_missing(path, content):
    if os.path.exists(path):
        print("  skip (exists): %s" % path)
        return False
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    print("  wrote: %s" % path)
    return True


def main():
    ap = argparse.ArgumentParser(description="Scaffold a localization project.")
    ap.add_argument("root", help="project directory to initialize")
    ap.add_argument("--source-lang", default="en",
                    help="source language tag, recorded in the config")
    ap.add_argument("--target-lang", default="zh-Hans",
                    help="target language tag, recorded in the config")
    ap.add_argument("--cjk-punctuation", action="store_true",
                    help="enable full-width punctuation conversion")
    ap.add_argument("--preset", default=None,
                    help="merge a language preset from assets/presets (e.g. zh-hans)")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    os.makedirs(root, exist_ok=True)
    with open(TEMPLATE, encoding="utf-8") as fh:
        config = json.load(fh)
    config["source_language"] = args.source_lang
    config["target_language"] = args.target_lang
    if args.cjk_punctuation:
        config["rules"]["punctuation"] = {"profile": "cjk", "zones": ["text"]}
    if args.preset:
        apply_preset(config, args.preset)

    print("Initializing %s" % root)
    write_if_missing(os.path.join(root, CONFIG_NAME),
                     json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    write_if_missing(os.path.join(root, "csv", "master.csv"),
                     'key,source,translation\n')
    write_if_missing(os.path.join(root, "csv", "terms.csv"),
                     'en,zh,note\n')
    write_if_missing(os.path.join(root, "csv", "skip.json"),
                     json.dumps({
                         "_comment": "Keys listed here are never translated.",
                         "skip_namespaces": [],
                         "skip_key_prefixes": [],
                         "skip_exact_keys": [],
                         "skip_if_no_translatable_text": True,
                         "keep_untranslated_terms": [],
                     }, ensure_ascii=False, indent=2) + "\n")
    for folder in ("csv/temp", "csv/Terms", "csv/slice"):
        target = os.path.join(root, folder)
        os.makedirs(target, exist_ok=True)
        write_if_missing(os.path.join(target, ".gitkeep"), "")
    print("Done. Edit %s, then run scripts/extract.py." % CONFIG_NAME)


if __name__ == "__main__":
    main()
