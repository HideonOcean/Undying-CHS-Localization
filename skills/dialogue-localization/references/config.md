# Configuration reference

`localization.config.json` is read by every script. Keys are merged over the
built-in defaults in `scripts/_csvlocal.py`, so a partial file is valid.
Relative paths resolve against the **project root**, not the config file's
directory.

The config ships inside the installed skill
(`.claude/skills/dialogue-localization/localization.config.json`) so the project
root stays free of framework files. Scripts walk up from the working directory
and accept either of these locations at each level:

```
<dir>/localization.config.json
<dir>/.claude/skills/*/localization.config.json
```

Deleting the skill folder therefore removes the framework completely. Pass
`--config <path>` to pin a specific file when several skills are installed.

## Full schema

```json
{
  "source_language": "en",
  "target_language": "zh-Hans",
  "master_csv": "localization/csv/master.csv",
  "glossary": "csv/terms.csv",
  "glossary_pattern": "terms*.csv",
  "skip": "csv/skip.json",
  "exempt": "csv/special_cases.json",
  "temp_dir": "csv/temp",
  "terms_dir": "csv/Terms",
  "slice_dir": "csv/slice",
  "columns": {"key": 0, "source": 1, "translation": 2},
  "protected_pairs": [["{", "}"], ["<", ">"], ["[", "]"]],
  "glossary_layout": {"en": 0, "zh": 1, "note": 4},
  "glossary_header": "^(en|english|source|term|terms)$",
  "rules": {
    "forbidden": [{"term": "咱们", "suggest": "我们", "severity": "error"}],
    "banned": [{"term": "黑帮", "suggest": "匪帮", "severity": "warning"}],
    "punctuation": {"profile": "cjk", "zones": ["text"]},
    "consistency": {"severity": "warning"},
    "warn_untranslated": true
  }
}
```

`source_language` / `target_language` are informational; the scripts do not
branch on them. They document intent and can drive future checks.

`master_csv` may be `null` right after installation: extraction, validation and
backfill then fail with a clear message until it is pointed at the project's
main table. That is deliberate — a wrong guess is worse than an explicit error.

## Columns

Zero-based. Duplicate keys are common in real tables (one key, several
contexts), so `apply.py` matches workbook rows to CSV rows by index and uses the
key only as a fallback. If a project stores context in column 3, leave it alone:
the scripts never rewrite columns they are not configured to touch.

## Protected pairs

Each entry is `[opener, closer]`. Defaults cover engine placeholders (`{}`),
markup (`<>`) and stage directions or timing cues (`[]`).

Nesting is tracked per pair, so `[[tier]]` and `{{[ns:key]}}` are captured whole;
mixed nesting such as `{[a] b}` treats only the outer pair as a token. An opener
with no closer degrades to the first available closer so malformed rows are
still protected.

Add pairs for other syntax, e.g. `["%(", ")"]` in some runtimes, or `["«", "»"]`.
Order matters only when several pairs share an opener.

## Glossary

`glossary` is a generic name. When that exact file is missing, the newest
`glossary_pattern` match in the same directory is used, ranked by numeric suffix
then modification time. Drop a new `terms-21050.csv` next to `terms-21047.csv`
and no script or command needs editing.

`glossary_layout` picks the English, translation and note columns. Header rows
matching `glossary_header` are skipped. Zero-width characters are stripped from
every cell: a `U+FEFF` glued to a term otherwise makes it permanently
unmatchable.

Matching is word-aware for single tokens (`Atlas` does not fire inside
`atlasapi`) and substring-based for phrases (`Crimson Lance`). A missing
glossary is not an error; it only disables consistency checks.

## Skip table

```json
{
  "skip_namespaces": ["Agreements", "UObjectToolTips"],
  "skip_key_prefixes": ["Legal/"],
  "skip_exact_keys": ["MainMenu/Title"],
  "skip_if_no_translatable_text": true,
  "keep_untranslated_terms": ["TAA", "HDR", "Steam"]
}
```

Precedence is exact key → prefix → namespace → no translatable text. Matched rows
are excluded from the workbook and are not reported as untranslated. If someone
edits one anyway, tag integrity is still checked.

`skip_if_no_translatable_text` drops rows that become empty once tags are
removed, which catches timing cards like `[1.5]`.

`keep_untranslated_terms` is documentation for the translator: brand and
acronym lists that should stay in Latin script. Validation does not treat them
as missing translations.

## Reference texts (翻译 / 一校 / 二校 的基准与参考)

`reference_eng` and `reference_fr` point at the English baseline and the French
reference. They are mandatory reading context for translation, 一校 and 二校,
not just for `scan_first_proof.py`. Either may be:

- a single CSV path, or
- a **directory** — the script then finds the counterpart by matching the
  target file's path tail (e.g. `CHS/Localization/Maps/M01_Bridge.csv` →
  `<reference>/Maps/M01_Bridge.csv`), falling back to a basename search.

```json
"reference_eng": "localization/csv/ENG/Localization",
"reference_fr":  "localization/csv/FR/Localization"
```

**English is the only semantic baseline; French is a mandatory reference** for
tone, ellipsis, person, pronouns, register and subtext. Every row must be read
in EN → FR → ZH order before any judgement. Where EN and FR disagree, English
wins and the conflict should be recorded. Leaving either `null` means the scan
skips the checks that need it, but it is not permission to review without that
language: the missing reference must be noted explicitly.

The pass is deliberately split into two questions. First read the English as
the factual authority: what happened, to whom, under which condition, and with
what strength. Then read the French for how that meaning is voiced: tone,
ellipsis, idiom, implied attitude and level of formality. Only then write or
judge Chinese. A French word may improve the Chinese phrasing, but it may never
introduce an object, action or fact absent from the English.

Neither language may be replaced by the other. Using French as the literal
source, or reviewing Chinese alone, is not a valid 一校/二校 pass.

## Context (二校 的上下文依据)

If the CSV has a context column, it is read-only review context: 二校 uses it to
resolve speaker, addressee, pronoun, scene, and implied meaning, but never
changes it. When context is empty, fall back to adjacent dialogue in the same
file, the same key family, the glossary, and the French reference. Do not invent
scene facts that are absent from those sources.

二校 may rewrite a whole sentence when the English meaning, French nuance and
available context support the change. Whole-sentence rewriting is not permission
to add information, change facts, soften the register, or introduce a regional
accent. Target dialogue is neutral Mandarin: no erhua and no northern-dialect
markers, and no other regional accent used as flavour.

二校's default scope is **quality review of the current file/batch**: wording,
sentence structure, register and naturalness under the available context. It is
not a punctuation-conversion pass and not a cross-file terminology rewrite.
Those are separate tasks and need their own approved plan. `validate.py` still
checks configured punctuation; use `normalise_punctuation.py --report` only to
inspect suspicious rows, never to batch-rewrite translations.

## First proof boundary (一校 的固定范围)

一校 has exactly five review items: mistranslation; omission (including
half-Chinese/half-English); protected-tag integrity; glossary alignment; and
duplicate-source conflicts within the same file. It fixes only the minimum
needed to restore those facts. If a sentence needs wholesale rephrasing for
naturalness, that belongs to 二校 rather than 一校.

## Exemptions

`exempt` points at a JSON file listing keys whose bracket content may
legitimately change. Both shapes are accepted:

```json
{
  "special_categories": {
    "bracketed_directive": {"keys": ["KEY_A", "KEY_B"]}
  },
  "exempt_keys": ["KEY_C"]
}
```

Use this for visible bracket text — choice prompts, `[LIE]` directives, sound
cues — where the brackets are literal UI, not engine syntax. Only the tag
multiset check is skipped; placeholders, punctuation and style rules still
apply.

## Style rules

`forbidden` entries are errors. One entry per banned string:

| Field | Purpose |
| --- | --- |
| `term` | Text that must not appear in a translation |
| `suggest` | Replacement to print in the report |
| `severity` | `error` or `warning`; `error` also works under `banned` |

`banned` entries are warnings by default.

**These lists encode decisions, not taste.** Every entry must come from a
client/project instruction (a banned dialect, a faction term the client does not
want, a house-style preference). Do **not** add entries to sanitise profanity,
sex or violence: this pipeline translates *uncensored* content on purpose —
register and explicitness are set by the source, and "cleaner than the original"
is a translation defect, not an improvement. If a reviewer wants to soften a
line, the answer is no; `banned` is not the tool for it.

Validation is a substring check, so prefer terms that cannot appear inside a
legitimate word. If a rule needs boundaries, encode it in the term itself or
extend `validate.py` with a regex key.

### Every rule must actually take effect

An empty or disabled rule must produce **no** findings. Two settings are easy to
get wrong, and both used to be silently ignored:

| Setting | Off values | Effect when off |
| --- | --- | --- |
| `rules.punctuation.zones` | `[]` or a list without `"text"` | half-width punctuation is not checked at all |
| `rules.consistency.severity` | `"off"`, `"none"`, `"false"`, `"ignore"` | same-source conflicts are not reported |

`"error"` in `consistency.severity` promotes those conflicts from warnings to
errors. Any other non-empty value keeps them as warnings.

`banned: []` and `forbidden: []` mean "nothing banned" — they must not fall back
to a built-in default. The shipped `DEFAULTS` therefore contain **no style
terms**: a project only gets the bans it writes down itself.

Same-source conflicts are reported **one line per source string**, listing the
distinct renderings, not one line per offending row. A line of barks shared by
twenty characters is one defect, not twenty.

## Punctuation

`profile: "cjk"` converts prose punctuation to full-width and is the default for
Chinese, Japanese and Korean targets. `profile: "none"` disables the check.
Only the text outside protected tags is examined, which keeps
`|platform(pc=…,default=…)` and HTML attributes intact.

The check is intentionally conservative:

* decimals such as `2.5` and `i.e.` are not flagged
* `(` `)` `,` `;` `:` `?` `!` `"` `'` are flagged outside tags
* a lone `.` is flagged unless inside digits or an ellipsis

Anything the engine reads literally should live inside a protected pair instead
of being special-cased in code.

## Consistency

With `consistency.severity` set, two rows whose source strings are byte-identical
must carry identical translations. This is what makes duplicated strings —
`Yes.`, `Morning!`, `BANG!` — stable across chapters. Replacements are reported
with the first occurrence's line number.

## Extending

Every script re-reads the config, so new keys are additive. If a project needs a
different report format or an extra check:

1. add the option to the config with a default that preserves current behaviour
2. read it through `project.rule(...)`
3. keep the exit-code contract: errors → 1, warnings → 0

Avoid forking `_csvlocal.py`; it is the only place that knows how config paths,
CSV encoding and tag scanning fit together.

## Worked example: non-CJK target

For a Spanish target, punctuation conversion is off but term protection is not:

```json
{
  "source_language": "en",
  "target_language": "es",
  "protected_pairs": [["{", "}"], ["<", ">"], ["[", "]"], ["%", "%"]],
  "rules": {
    "punctuation": {"profile": "none"},
    "forbidden": [{"term": "vosotros", "suggest": "ustedes", "severity": "warning"}]
  }
}
```

`%` pairs are useful for `%PLAYER_NAME%` tokens, which must survive verbatim.

## Protected tokens for un-bracketed control codes

Some engines mark up text with bare tokens instead of brackets. Clive Barker's
Undying uses `&n`, `~P`, `&i`, `&d=1.5` and `journalart.<name>`; none of them is
wrapped, so `protected_pairs` cannot see them. List one **regular expression**
per token under `protected_tokens`:

```json
"protected_tokens": [
  "&n(?![A-Za-z])",
  "~ ?P",
  "&i",
  "&d=\d+(?:\.\d+)?",
  "journalart\.[A-Za-z0-9_]+"
]
```

They behave exactly like bracket tokens: `extract.py` replaces them with `⟦n⟧`,
`apply.py` restores them, and `validate.py` compares them as a multiset, so a
dropped `&n` or a renamed `journalart.x` is an error. An invalid regex is
skipped with no effect — a broken config never fails every row.

Notes:

- Keep the regex narrow. `&n` must not swallow `&Next` (a Windows accelerator),
  hence the `(?![A-Za-z])` guard and the lowercase-only match.
- Overlaps are merged, earliest then longest, so `journalart.x` wins over a
  broader pattern that would only cover `journalart`.
- `&X` uppercase is **not** a token: menu accelerators are translatable and
  only the `&` must survive. That is what `rules.accelerator` checks.

## Objectives / id-prefixed values

Values whose translation must keep a leading numeric id (Undying's
`ObjectivesText` rows look like `17,Meet with your old friend`):

```json
"objectives": {"key_pattern": "ObjectivesText\[[0-9]+\]", "severity": "error"}
```

When the key matches, the source's leading `<digits>,` must appear identically at
the start of the translation. `severity: "error"` fails validation;
`"warning"` only reports.

## Accelerator ampersand

```json
"accelerator": {"enabled": true, "severity": "warning"}
```

After protected tokens are stripped, every remaining `&` is a menu accelerator
marker. Source and translation must carry the same count; losing one breaks
keyboard navigation. Defaults to disabled for projects without accelerators.

## Punctuation exemptions by key

`rules.punctuation.exempt_key_patterns` is a list of regexes matched against the
**key**. Use it when an ASCII delimiter is required by the data model rather than
being prose, e.g. the `17,` separator above. `exempt_key_prefixes` still works
for literal prefixes; `exempt_patterns` matches the stripped *text*.

## The terms ledger

`scripts/ledger.py` writes `<terms_dir>/Terms_<Name>.md` per input plus
`Terms_Total.md`, and **overwrites them on every run**. Its purpose is a review
snapshot, not a growing archive: each file carries the input's sha1 and the
generation timestamp, so a ledger that no longer matches the CSV is obvious.

Columns: `术语 | 规定译名 | 出现 | 已译 | 已对齐 | 未对齐 | 未译`, followed by a
per-line 未对齐 list for first proof. `update_terms.py --merge` and
`merge_terms.py` accumulate instead, which is the opposite behaviour; they are
kept only for projects that want an archive.

## Review-language rules: dialect, translationese, erhua

Two rule lists serve second proof. Both are **review lists**, not auto-rewrites:
the scanner prints them with EN/FR/context and a human decides.

```json
"rules": {
  "dialect": [
    {"term": "甭", "suggest": "不用"},
    {"term": "俺", "suggest": "我"}
  ],
  "translationese": [
    {"term": "作为", "note": "英文 as/being 的硬译"},
    {"term": "进行", "note": "perform/conduct 的硬译"}
  ]
}
```

- **erhua** rides on `rules.forbidden` (severity `error`), because a shipped
  erhua is a defect, not a preference. `scan_second_proof.py` reuses the entries
  whose term contains 儿, and additionally flags a word-final 儿 that is not a
  real morpheme (孤儿/婴儿/儿子/女儿/儿童/儿歌/胎儿/患儿/少儿 are excluded).
- **dialect** entries are also listed in `forbidden` so `validate.py` fails on
  them; the separate list exists so second proof can report them by category.
- **translationese** entries never fail validation. `作为`/`进行` are sometimes
  correct; the point is that every occurrence gets read against EN and context.

`scan_second_proof.py` prints, per hit: `EN`, `FR`, `ZH`, and the neighbouring
source lines (`--context-lines`, default 2). Context priority when no
`上下文` column exists: adjacent rows → same key family → glossary → French.

## Bilingual echo in the scanners

`scan_first_proof.py` and `scan_second_proof.py` echo `EN` and `FR` for every
finding. This is deliberate: a review that only looks at Chinese is not a valid
一校/二校 pass. `--no-bilingual` exists for piping into other tools; using it to
review is not allowed.
