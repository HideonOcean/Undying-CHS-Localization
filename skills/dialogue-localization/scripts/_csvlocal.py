"""Shared, project-agnostic helpers for dialogue-localization scripts.

Everything that used to be hardcoded for one game lives in
``localization.config.json`` instead:

  * where the master CSV, glossary, skip table and ledgers live
  * which columns hold key / source / translation
  * which bracket pairs are protected from translation
  * which renderings are forbidden (hard errors) or discouraged (warnings)

The only non-negotiable conventions are the ones the pipeline itself needs:
UTF-8 (BOM optional) CSV, one row per string, key + source + translation.
"""
import csv
import glob
import io
import json
import os
import re

CONFIG_NAME = "localization.config.json"
SKILL_DIR_PARTS = (".claude", "skills")

DEFAULTS = {
    "master_csv": "csv/master.csv",
    "glossary": "csv/terms.csv",
    "glossary_pattern": "terms*.csv",
    "skip": "csv/skip.json",
    "exempt": None,
    "temp_dir": "csv/temp",
    "terms_dir": "csv/Terms",
    "slice_dir": "csv/slice",
    "columns": {"key": 0, "source": 1, "translation": 2},
    "protected_pairs": [["{", "}"], ["<", ">"], ["[", "]"]],
    # 没有括号包裹的控制码（`&n` / `~P` / `&i` / `&d=1.5`）用正则保护。
    # 每个元素是一条正则；命中的子串与括号令牌同等对待（多重集必须一致）。
    "protected_tokens": [],
    "glossary_layout": {"en": 0, "zh": 1, "note": 4},
    # 兜底默认只放「与本项目无关也必须成立」的最小规则。
    # 项目风格类规则（例如禁用某个黑帮称谓）属于客户决定，不进默认值——
    # 否则每个新项目都会凭空继承一条自己没要求的警告。
    "rules": {
        "forbidden": [],
        "banned": [],
        "punctuation": {"profile": "cjk", "zones": ["text"]},
        "consistency": {"severity": "warning"},
        "warn_untranslated": True,
    },
    "glossary_header": r"^(en|english|source|term|terms|术语|原文)$",
    "comment_prefixes": ["#"],
}


def deep_merge(base, override):
    """Recursively merge ``override`` into a copy of ``base``."""
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def find_config(start=None):
    """Walk up from ``start`` looking for a project configuration.

    Two locations are checked at each level, so a project can keep its config
    either at the root or inside the installed skill:

    * ``<dir>/.claude/skills/*/localization.config.json``
    * ``<dir>/localization.config.json``

    Keeping it inside the skill lets the project root stay clean: the skill is
    the only thing a reader has to open to see how it was configured.
    """
    cur = os.path.abspath(start or os.getcwd())
    while True:
        # The installed skill's config is canonical: it travels with the code
        # and keeps the project root free of framework files.
        for skill_config in _skill_configs(cur):
            return skill_config
        candidate = os.path.join(cur, CONFIG_NAME)
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _skill_configs(project_dir):
    """Configs stored inside ``<project>/.claude/skills/<name>/``, sorted."""
    base = os.path.join(project_dir, *SKILL_DIR_PARTS)
    if not os.path.isdir(base):
        return []
    found = []
    for name in sorted(os.listdir(base)):
        candidate = os.path.join(base, name, CONFIG_NAME)
        if os.path.isfile(candidate):
            found.append(candidate)
    return found


def project_root_of(config_path):
    """Project root for a config, whether at the root or inside a skill."""
    config_dir = os.path.dirname(os.path.abspath(config_path))
    parts = os.path.normpath(config_dir).split(os.sep)
    # .../<project>/.claude/skills/<skill>/localization.config.json
    if len(parts) >= 4 and parts[-1] and parts[-2] == "skills" \
            and parts[-3] == ".claude":
        return os.sep.join(parts[:-3])
    return config_dir


class Project(object):
    """Loaded configuration plus resolved absolute paths."""

    def __init__(self, config_path=None):
        path = config_path or find_config()
        if path and not os.path.isfile(path):
            raise SystemExit("Config not found: %s" % path)
        data = {}
        if path:
            with io.open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        self.config = deep_merge(DEFAULTS, data)
        self.config_path = path
        self.root = project_root_of(path) if path else os.getcwd()
        self.columns = {
            "key": int(self.config["columns"].get("key", 0)),
            "source": int(self.config["columns"].get("source", 1)),
            "translation": int(self.config["columns"].get("translation", 2)),
        }
        self.pairs = [tuple(p) for p in self.config.get("protected_pairs") or []]
        self.tokens = list(self.config.get("protected_tokens") or [])

    # -- paths ------------------------------------------------------------
    def path(self, key):
        value = self.config.get(key)
        if not value:
            return None
        if os.path.isabs(value):
            return value
        return os.path.join(self.root, value)

    @property
    def master(self):
        path = self.path("master_csv")
        if not path:
            raise SystemExit(
                "master_csv is not configured. Edit %s and point master_csv at "
                "the project's main table." % (self.config_path or CONFIG_NAME))
        return path

    @property
    def temp_dir(self):
        return self.path("temp_dir")

    @property
    def terms_dir(self):
        return self.path("terms_dir")

    @property
    def slice_dir(self):
        return self.path("slice_dir")

    @property
    def skip_path(self):
        return self.path("skip")

    @property
    def exempt_path(self):
        return self.path("exempt")

    # -- rules ------------------------------------------------------------
    def rule(self, name, default=None):
        return (self.config.get("rules") or {}).get(name, default)

    def forbidden(self, severity=None):
        out = []
        for entry in self.rule("forbidden", []) or []:
            if severity and entry.get("severity", "error") != severity:
                continue
            out.append(entry)
        return out

    def banned(self):
        return list(self.rule("banned", []) or [])


# ---------------------------------------------------------------------------
# protected tags: {...} / <...> / [...] (configurable, nestable, balanced)
# ---------------------------------------------------------------------------
PLACEHOLDER_RE = re.compile("\u27e6(\\d+)\u27e7")


def find_tokens(text, pairs):
    """Return (start, end) spans of balanced bracket tokens.

    Depth is tracked per bracket type, so ``[[tier]]`` and ``{{[ns:key]}}`` are
    captured whole. Mixed nesting (``{[a] b}``) is content: only the outer pair
    counts. An opener that never closes falls back to its first closer so
    malformed data is still protected instead of swallowing the rest of the row.
    """
    if not text or not pairs:
        return []
    index = {}
    for opener, closer in pairs:
        index.setdefault(opener, []).append(closer)
    spans = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        closers = index.get(ch)
        if not closers:
            i += 1
            continue
        best = None
        for closer in closers:
            depth = 0
            j = i
            while j < n:
                if text[j] == ch:
                    depth += 1
                elif text[j] == closer:
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j < n and depth == 0:
                # Nearest balanced closer wins when a char opens several pairs.
                if best is None or j < best[1]:
                    best = (j, closer)
        if best is not None:
            spans.append((i, best[0] + 1))
            i = best[0] + 1
            continue
        closer = closers[0]
        k = text.find(closer, i + 1)
        if k >= 0:
            spans.append((i, k + 1))
            i = k + 1
            continue
        i += 1
    return spans


def find_regex_spans(text, patterns):
    """Spans matched by the configured ``protected_tokens`` regular expressions.

    Projects whose control codes are not bracketed (``&n``, ``~P``, ``&i``,
    ``&d=1.5``) list one regex per token instead of inventing fake bracket
    pairs. A bad regex is skipped, never fatal: a broken config must not make
    every row fail.
    """
    spans = []
    for pattern in patterns or []:
        try:
            rx = re.compile(pattern)
        except re.error:
            continue
        for match in rx.finditer(text or ""):
            if match.end() > match.start():
                spans.append((match.start(), match.end()))
    return spans


def _merge_spans(spans):
    """Sort spans and drop overlaps, keeping the earliest then longest."""
    if not spans:
        return []
    spans = sorted(spans, key=lambda s: (s[0], -s[1]))
    out = [spans[0]]
    for start, end in spans[1:]:
        last_start, last_end = out[-1]
        if start < last_end:                      # overlap: keep the wider one
            if end > last_end:
                out[-1] = (last_start, end)
            continue
        out.append((start, end))
    return out


def find_all_tokens(text, pairs, patterns=None):
    """Bracket tokens and regex tokens, merged into non-overlapping spans."""
    return _merge_spans(list(find_tokens(text, pairs)) +
                        find_regex_spans(text, patterns))


def tokenize(text, pairs, patterns=None):
    return [text[s:e] for s, e in find_all_tokens(text, pairs, patterns)]


def strip_tokens(text, pairs, patterns=None):
    spans = find_all_tokens(text, pairs, patterns)
    if not spans:
        return text
    out, prev = [], 0
    for s, e in spans:
        out.append(text[prev:s])
        prev = e
    out.append(text[prev:])
    return "".join(out)


def protect(text, pairs, patterns=None):
    """Replace every balanced tag with a ``⟦n⟧`` placeholder."""
    spans = find_all_tokens(text, pairs, patterns)
    tokens, out, prev = [], [], 0
    for s, e in spans:
        tokens.append(text[s:e])
        out.append(text[prev:s])
        out.append("\u27e6%d\u27e7" % (len(tokens) - 1))
        prev = e
    out.append(text[prev:])
    return "".join(out), tokens


def restore(text, tokens):
    def repl(match):
        idx = int(match.group(1))
        return tokens[idx] if 0 <= idx < len(tokens) else match.group(0)

    return PLACEHOLDER_RE.sub(repl, text)


# ---------------------------------------------------------------------------
# CSV I/O: UTF-8 (BOM optional), original newline, minimal quoting, Excel guard
# ---------------------------------------------------------------------------
def read_text(path):
    if not os.path.isfile(path):
        raise SystemExit(
            "CSV not found: %s\n"
            "Pass a path relative to the project root, or set master_csv in "
            "the skill's localization.config.json." % path)
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8"), "utf-8-sig", "\r\n" if b"\r\n" in raw else "\n"
    return raw.decode("utf-8"), "utf-8", "\r\n" if b"\r\n" in raw else "\n"


def split_comments(text, prefixes=None):
    """Split a leading ``#`` comment block from the CSV body.

    Only the block at the top of the file is treated as comments: keys may
    legitimately start with ``#`` once data has begun. Returns
    ``(comment_lines, body)`` keeping the original line endings so they can be
    written back byte-for-byte.
    """
    prefixes = tuple(p for p in (prefixes or DEFAULTS["comment_prefixes"]) if p)
    if not prefixes:
        return [], text
    lines = text.splitlines(True)
    cut = 0
    for line in lines:
        if line.lstrip().startswith(prefixes):
            cut += 1
        else:
            break
    if not cut:
        return [], text
    return lines[:cut], "".join(lines[cut:])


def read_rows_with_comments(path, guard=True, prefixes=None):
    """Return ``(comment_lines, rows)`` for a localization CSV."""
    text, _, _ = read_text(path)
    comments, body = split_comments(text, prefixes)
    rows = list(csv.reader(io.StringIO(body, newline="")))
    if guard:
        for row in rows:
            for i, cell in enumerate(row):
                # "'=X" is our Excel guard; "'Cause" is real text.
                if len(cell) > 1 and cell[0] == "'" and cell[1] in "=+-@":
                    row[i] = cell[1:]
    return comments, rows


def read_rows(path, guard=True, prefixes=None):
    return read_rows_with_comments(path, guard, prefixes)[1]


# ---------------------------------------------------------------------------
# row-unique key suffixes
# ---------------------------------------------------------------------------
# A key may repeat inside one file (an .int keeps `Name` once per [ITEM]
# section). Some projects disambiguate by appending `#<line>` to every
# occurrence; a reference table (ENG/FR) usually keeps the bare key, so
# lookups must compare the base key, not the suffixed one.
KEY_SUFFIX_RE = re.compile(r"#\d+$")


def base_key(key):
    """Strip a trailing `#<line>` disambiguator: ``Name#17`` -> ``Name``."""
    return KEY_SUFFIX_RE.sub("", (key or "").strip())


def has_key_suffix(key):
    return bool(KEY_SUFFIX_RE.search((key or "").strip()))


def load_reference_rows(path, cols):
    """``base key -> [source text, ...]`` in file order.

    Reference tables repeat keys too (the ENG file has the same 232 duplicate
    rows), so the value is a list: occurrence *n* of a key in the translated
    file corresponds to occurrence *n* in the reference.
    """
    out = {}
    if not path or not os.path.isfile(path):
        return out
    for index, row in enumerate(read_rows(path), start=1):
        if index == 1 and is_header_row(row, cols):
            continue
        k = row[cols["key"]] if len(row) > cols["key"] else ""
        k = base_key(k)
        if not k:
            continue
        value = row[cols["source"]] if len(row) > cols["source"] else ""
        out.setdefault(k, []).append(value)
    return out


def ensure_parent(path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


def write_rows(rows, path, encoding="utf-8-sig", newline="\r\n", guard=True,
               comments=None):
    ensure_parent(path)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator=newline, quoting=csv.QUOTE_MINIMAL)
    out_rows = []
    for row in rows:
        if guard:
            out_rows.append(["'" + c if c and c[0] in "=+-@" else c for c in row])
        else:
            out_rows.append(row)
    writer.writerows(out_rows)
    # Comments are re-emitted verbatim ahead of the table, so a documented CSV
    # keeps its header block after a round trip.
    data = ("".join(comments or []) + buf.getvalue()).encode("utf-8")
    if encoding == "utf-8-sig":
        data = b"\xef\xbb\xbf" + data
    ensure_parent(path)
    with open(path, "wb") as fh:
        fh.write(data)


# ---------------------------------------------------------------------------
# glossary
# ---------------------------------------------------------------------------
ZERO_WIDTH = "\ufeff\u200b\u200c\u200d"
VERSIONED_RE = re.compile(r"^(.+?)(?:-(\d+))?\.csv$", re.I)


def clean_cell(value):
    for ch in ZERO_WIDTH:
        value = value.replace(ch, "")
    return value.strip()


def _glossary_rank(path):
    m = VERSIONED_RE.match(os.path.basename(path))
    number = int(m.group(2)) if m and m.group(2) else -1
    return (number, os.path.getmtime(path))


def resolve_glossary(project, requested=None):
    """Resolve ``csv/terms.csv`` to the newest ``terms-<id>.csv`` sibling.

    An explicit, existing path always wins. A missing literal path is retried
    against ``glossary_pattern`` in the same directory, newest numeric id first;
    if nothing matches, the original path is returned so callers can no-op.
    """
    path = requested or project.path("glossary")
    if path and os.path.exists(path):
        return path
    if not path:
        return None
    parent = os.path.dirname(path) or "."
    pattern = project.config.get("glossary_pattern") or "terms*.csv"
    candidates = sorted(glob.glob(os.path.join(parent, pattern)),
                        key=_glossary_rank, reverse=True)
    return candidates[0] if candidates else path


def load_glossary(project, requested=None):
    path = resolve_glossary(project, requested)
    if not path or not os.path.exists(path):
        return [], path
    layout = project.config.get("glossary_layout") or {}
    en_col = int(layout.get("en", 0))
    zh_col = int(layout.get("zh", 1))
    note_col = layout.get("note")
    header_re = re.compile(project.config.get("glossary_header") or "^$", re.I)
    text, _, _ = read_text(path)
    entries = []
    for idx, row in enumerate(csv.reader(io.StringIO(text, newline=""))):
        if len(row) <= max(en_col, zh_col):
            continue
        en = clean_cell(row[en_col])
        zh = clean_cell(row[zh_col])
        if not en or not zh:
            continue
        if idx == 0 and header_re.match(en):
            continue
        note = ""
        if note_col is not None and len(row) > int(note_col):
            note = clean_cell(row[int(note_col)])
        entries.append({
            "en": en,
            "en_lower": en.lower(),
            "zh": zh,
            "note": note,
            "single_word": " " not in en,
        })
    return entries, path


def term_in_text(entry, text_lower):
    """Case-insensitive presence test covering single words and phrases."""
    en = entry.get("en_lower") or entry["en"].lower()
    if entry.get("single_word", True):
        pattern = r"(?<![0-9a-z])%s(?![0-9a-z])" % re.escape(en)
    else:
        pattern = re.escape(en)
    return re.search(pattern, text_lower) is not None


# ---------------------------------------------------------------------------
# skip table
# ---------------------------------------------------------------------------
class SkipTable(object):
    """Matcher built from the project skip JSON. Missing/empty matches nothing."""

    def __init__(self, data=None):
        data = data or {}
        self.namespaces = set(data.get("skip_namespaces", []))
        self.prefixes = tuple(data.get("skip_key_prefixes", []))
        self.exact = set(data.get("skip_exact_keys", []))
        self.keep_terms = list(data.get("keep_untranslated_terms", []))
        self.no_text = bool(data.get("skip_if_no_translatable_text", True))

    @staticmethod
    def namespace_of(key):
        key = (key or "").strip()
        for sep in ("/", "::"):
            if sep in key:
                return key.split(sep, 1)[0]
        return key

    def reason(self, key, source, pairs, patterns=None):
        key = (key or "").strip()
        # 重复键可能带 `#行号` 唯一化后缀；跳过规则按裸键写，两种都认。
        if key in self.exact or base_key(key) in self.exact:
            return "skip_exact_keys"
        if self.prefixes and key.startswith(self.prefixes):
            return "skip_key_prefixes"
        if self.namespace_of(key) in self.namespaces:
            return "skip_namespaces"
        if self.no_text and not strip_tokens(source or "", pairs, patterns).strip():
            return "no_translatable_text"
        return None

    def is_skipped(self, key, source, pairs, patterns=None):
        return self.reason(key, source, pairs, patterns) is not None


def load_skip(project, pairs, requested=None):
    path = requested or project.skip_path
    if not path or not os.path.exists(path):
        return SkipTable(), path
    if os.path.getsize(path) == 0:
        # An empty file is nearly always an unfinished scaffold. Say so rather
        # than silently skipping nothing while the user believes it is active.
        _warn("skip table %s is empty; no rows will be skipped" % path)
        return SkipTable(), path
    try:
        text, _, _ = read_text(path)
        return SkipTable(json.loads(text)), path
    except (ValueError, OSError) as exc:
        _warn("skip table %s is not valid JSON (%s); no rows will be skipped"
              % (path, exc))
        return SkipTable(), path


def _warn(message):
    """Report a non-fatal configuration problem without aborting the run."""
    import sys
    sys.stderr.write("WARNING: %s\n" % message)


# ---------------------------------------------------------------------------
# language helpers
# ---------------------------------------------------------------------------
CJK_RE = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

KEY_HEADERS = {"key", "id", "name", "namespace", "keyid", "key_id",
               "键", "键值", "键名", "标识"}
SOURCE_HEADERS = {"source", "original", "text", "english", "en", "src",
                  "message", "原文", "英文", "源文"}


def is_header_row(row, cols):
    """True only for an unambiguous key/source header pair.

    Locale tables often ship a header; engine exports often do not. Requiring
    BOTH cells to look like headers keeps real first rows (for example a key
    literally named ``Name`` with dialogue in the source column) untouched.
    """
    def cell(index):
        if len(row) <= index:
            return ""
        return clean_cell(row[index]).strip("\"'").lower()

    return cell(cols["key"]) in KEY_HEADERS and \
        cell(cols["source"]) in SOURCE_HEADERS


def has_cjk(text):
    return bool(CJK_RE.search(text or ""))


def count_term(texts, term):
    """Number of rows in ``texts`` that contain ``term`` (word-aware)."""
    if not term:
        return 0
    escaped = re.escape(term)
    if re.match(r"^[0-9A-Za-z]", term) and re.search(r"[0-9A-Za-z]$", term):
        pattern = re.compile(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % escaped, re.I)
    else:
        pattern = re.compile(escaped, re.I)
    return sum(1 for text in texts if pattern.search(text))
