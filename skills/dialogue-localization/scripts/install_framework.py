#!/usr/bin/env python3
"""Install the localization framework into a project directory.

Creates the canonical folder skeleton and copies this skill into
``.claude/skills/dialogue-localization``. The project configuration is written
**inside that skill folder** (``localization.config.json``), so the project root
keeps no framework files at all: deleting the skill is a complete uninstall.

Idempotent: existing files and folders are never overwritten, so running it
again only adds what is missing (use ``--force-skill`` to refresh the code,
``--force-config`` to rewrite the per-project configuration).

Leave ``--master`` out on the first run if the master table does not exist yet;
the generated config carries ``master_csv: null`` until it is configured.

Usage:
    python install_framework.py <project-root> [--master localization/csv/master.csv]
                                [--preset zh-hans] [--force-skill] [--dry-run]
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
SKILL_NAME = os.path.basename(SKILL_ROOT)
TEMPLATE = os.path.join(SKILL_ROOT, "assets", "localization.config.template.json")

# Folder skeleton. package_out is deliberately absent: derived artifacts live
# under temp/ so the root stays limited to the documented roles.
SKELETON = [
    ".claude/skills",
    "backup",
    "localization/csv",
    "localization/txt",
    "package",
    "script",
    "temp",
    "tool",
]

CONFIG_DEFAULTS = {
    "master_csv": None,
    "glossary": "localization/csv/terms.csv",
    "skip": "localization/csv/skip.json",
    "temp_dir": "temp",
    "terms_dir": "localization/csv/Terms",
    "slice_dir": "localization/csv/slice",
}

CONFIG_NAME = "localization.config.json"
NOTICE_START = "<!-- first-run-notice:start -->"
NOTICE_END = "<!-- first-run-notice:end -->"

SKIP_STARTER = {
    "_comment": [
        "Keys listed here are never translated; see references/config.md.",
        "Precedence: exact key > prefix > namespace > no translatable text.",
    ],
    "skip_namespaces": [],
    "skip_key_prefixes": [],
    "skip_exact_keys": [],
    "skip_if_no_translatable_text": True,
    "keep_untranslated_terms": [],
}

SETTINGS_STARTER = {
    "permissions": {"allow": []},
}


def log(verb, path, dry_run):
    print("  %s %s" % ("would " + verb if dry_run else verb, path))


def make_dirs(root, dry_run):
    for rel in SKELETON:
        path = os.path.join(root, rel)
        if os.path.isdir(path):
            continue
        log("mkdir", rel + "/", dry_run)
        if not dry_run:
            os.makedirs(path, exist_ok=True)


def write_file(path, content, dry_run):
    if os.path.exists(path):
        # A zero-byte file is a leftover placeholder, not real content. Fill it
        # rather than leaving the project with a config that silently does
        # nothing.
        try:
            if os.path.getsize(path) > 0:
                return False
        except OSError:
            return False
        log("fill empty", path, dry_run)
        if not dry_run:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
        return True
    log("write", path, dry_run)
    if not dry_run:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    return True


def install_skill(root, dry_run, force):
    target = os.path.join(root, ".claude", "skills", SKILL_NAME)
    # The project config lives inside the skill, so replacing the folder would
    # destroy it. Stash it and restore it after the copy.
    stash = None
    config_path = os.path.join(target, CONFIG_NAME)
    if os.path.isdir(target):
        if not force:
            log("keep existing skill", target, dry_run)
            return
        log("replace skill", target, dry_run)
        if os.path.isfile(config_path):
            with open(config_path, encoding="utf-8-sig") as fh:
                stash = fh.read()
        if not dry_run:
            shutil.rmtree(target)
    else:
        log("copy skill", target, dry_run)
    if dry_run:
        return
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(SKILL_ROOT, target, ignore=skip)
    if stash is not None:
        with open(os.path.join(target, CONFIG_NAME), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write(stash)
        log("restore config", os.path.join(target, CONFIG_NAME), dry_run)


def config_path_for(root):
    """Per-project config lives with the installed skill, not at the root."""
    return os.path.join(root, ".claude", "skills", SKILL_NAME, CONFIG_NAME)


def strip_first_run_notice(skill_dir, dry_run):
    """Remove the "not configured yet" block once the project is configured.

    The notice lives in the installed copy only; the packaged SKILL.md keeps it
    so a freshly copied skill still warns its reader. Removal is line-based and
    idempotent, so running the installer again is harmless.
    """
    path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines(True)
    try:
        start = next(i for i, line in enumerate(lines)
                     if line.strip() == NOTICE_START)
        end = next(i for i, line in enumerate(lines)
                   if line.strip() == NOTICE_END and i > start)
    except StopIteration:
        return False
    # Drop the block plus the blank line that follows it, if present.
    keep = lines[:start] + lines[end + 1:]
    if keep and start < len(keep) and not keep[start].strip():
        keep.pop(start)
    log("remove first-run notice", path, dry_run)
    if not dry_run:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.writelines(keep)
    return True


PRESETS = os.path.join(SKILL_ROOT, "assets", "presets")


def load_preset(name):
    path = os.path.join(PRESETS, name + ".json")
    if not os.path.isfile(path):
        available = sorted(os.path.splitext(f)[0] for f in os.listdir(PRESETS)
                           if f.endswith(".json")) if os.path.isdir(PRESETS) else []
        raise SystemExit("Unknown preset %r. Available: %s"
                         % (name, ", ".join(available) or "none"))
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("_note", None)
    return data


def build_config(master, preset=None):
    with open(TEMPLATE, encoding="utf-8") as fh:
        config = json.load(fh)
    for key, value in CONFIG_DEFAULTS.items():
        config[key] = value
    if master:
        config["master_csv"] = master.replace("\\", "/")
    if preset:
        config.setdefault("rules", {}).update(load_preset(preset))
    return config


def fill_unset_config(path, master, preset, dry_run):
    """Fill only fields a previous run left unset.

    On a first install without ``--master`` the config records
    ``master_csv: null``. A later ``--master`` should complete that without
    discarding manual edits, so only null/empty values are replaced.
    """
    with open(path, encoding="utf-8-sig") as fh:
        config = json.load(fh)
    changed = []
    if master and not config.get("master_csv"):
        config["master_csv"] = master.replace("\\", "/")
        changed.append("master_csv")
    if preset:
        wanted = load_preset(preset)
        rules = config.setdefault("rules", {})
        for key, value in wanted.items():
            if not rules.get(key):
                rules[key] = value
                changed.append("rules.%s" % key)
    if not changed:
        return False
    log("fill config: " + ", ".join(changed), path, dry_run)
    if not dry_run:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    return True


def main():
    ap = argparse.ArgumentParser(
        description="Install the localization framework into a project.")
    ap.add_argument("root", help="project root directory")
    ap.add_argument("--master", default=None,
                    help="path to the master CSV, relative to the project root")
    ap.add_argument("--force-skill", action="store_true",
                    help="replace an existing .claude/skills copy")
    ap.add_argument("--preset", default=None,
                    help="language preset to merge into rules (e.g. zh-hans)")
    ap.add_argument("--force-config", action="store_true",
                    help="rewrite the config inside the installed skill")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan without touching the filesystem")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        raise SystemExit("Project root does not exist: %s" % root)

    print("Installing localization framework into %s" % root)
    make_dirs(root, args.dry_run)
    install_skill(root, args.dry_run, args.force_skill)

    created = 0
    config_path = config_path_for(root)
    if args.force_config and os.path.exists(config_path) and not args.dry_run:
        os.remove(config_path)
    created += write_file(
        config_path,
        json.dumps(build_config(args.master, args.preset),
                   ensure_ascii=False, indent=2) + "\n",
        args.dry_run)
    if os.path.isfile(config_path):
        fill_unset_config(config_path, args.master, args.preset, args.dry_run)
    created += write_file(
        os.path.join(root, "localization", "csv", "skip.json"),
        json.dumps(SKIP_STARTER, ensure_ascii=False, indent=2) + "\n",
        args.dry_run)
    created += write_file(
        os.path.join(root, ".claude", "settings.local.json"),
        json.dumps(SETTINGS_STARTER, ensure_ascii=False, indent=2) + "\n",
        args.dry_run)

    # The project counts as configured once the skill's config names a master
    # table; dropping the first-run notice then keeps SKILL.md accurate.
    skill_dir = os.path.join(root, ".claude", "skills", SKILL_NAME)
    configured = False
    if os.path.isfile(config_path):
        try:
            with open(config_path, encoding="utf-8-sig") as fh:
                configured = bool((json.load(fh) or {}).get("master_csv"))
        except (ValueError, OSError):
            configured = False
    if configured:
        strip_first_run_notice(skill_dir, args.dry_run)

    print("\n%d new file(s). Next steps:" % created)
    print("  1. put text tables under localization/csv/ (and dumps under localization/txt/)")
    print("  2. add a glossary at %s"
          % os.path.join("localization", "csv", "terms.csv"))
    if args.master:
        print("  3. python .claude/skills/%s/scripts/extract.py %s"
              % (SKILL_NAME, args.master.replace("\\", "/")))
    else:
        print("  3. edit .claude/skills/%s/%s (set master_csv), then run extract.py"
              % (SKILL_NAME, CONFIG_NAME))


if __name__ == "__main__":
    main()
