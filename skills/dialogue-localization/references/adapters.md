# Hooking up an engine toolchain

This skill owns one artifact: a CSV whose translation column is filled and
validated. Everything else is a different job. The notes below describe the
seams, not a required sequence.

## Where to put the handoff

Keep the engine pipeline in its own directory so a language pass does not touch
binaries:

```
project/
|-- localization.config.json     this skill
|-- .claude/skills/              installed skill, config lives here
|-- localization/csv/            master, glossary, skip, ledgers
|-- script/pack.*                engine tooling
|-- tool/                        unpackers, pak tools, font builders
`-- package/                     read-only game assets
```

The only contract between the two halves is the CSV. Anything that reads it
should read the configured translation column, not assume column 3.

## Typical engine shapes

| Engine format | Usual route | Watch out for |
| --- | --- | --- |
| Unreal `.locres` | export → CSV → translate → import | Some exporters put the rendered string in `source` and leave `target` empty; `import` may read `target`. Verify with a two-row round trip before touching a full file. |
| Unreal `.pak` | repack changed assets | Never extract over a destination pak; some builds truncate it. List/test read-only first. |
| Unity `.csv`/`.po` | often direct | Keys may be per-scene; duplicate keys are normal. |
| Custom binary with a JSON dump | dump → CSV → translate → rebuild | Rebuild tools may reorder or de-duplicate keys. Hash the output. |

Bracket syntax differs per engine and is the main thing to get right before
translating: add pairs to `protected_pairs`, then confirm with `validate.py`
that a round trip is byte-identical when no translation is applied.

## Round-trip check before mass translation

Do this once per project:

1. Extract with an empty translation column.
2. Apply the workbook unchanged.
3. Diff the output against the input.

The diff must be empty apart from the Excel guard apostrophes the writer adds to
cells starting with `= + - @`. If it is not, the config is wrong — most often a
missing protected pair or the wrong source column.

## Importing back

A safe importer is idempotent and read-only by default:

- dry run that reports how many rows would land
- write only rows whose translation is non-empty
- leave keys absent from the CSV untouched
- re-export afterwards and compare against the CSV, row by row

If the importer cannot re-export, hash the input and output files and confirm
that every unchanged row kept its original bytes.

## Fonts and layout

Translated text often needs more space than the source. Layout fixes belong to
the engine project, but two warnings are worth remembering:

- A font subset built from an earlier translation will drop glyphs added later.
  Rebuild it from the current strings each time.
- Font descriptors and atlases are usually keyed by font identity. Swapping the
  TTF name table can break references even when the glyphs look right.

Neither problem is fixable by editing the CSV; raise it with whoever owns the
engine side.

## Version control

Commit: config, master CSV, glossary, skip table, exemption file, ledgers.
Ignore: `temp_dir`, exported workbooks, packed binaries, tool logs.

Record the pack hash in the project notes for every release. When a bug is
reported, confirm which build the user actually ran before re-translating
anything.
