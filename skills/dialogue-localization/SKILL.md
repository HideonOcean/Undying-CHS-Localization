---
name: dialogue-localization
description: Translate and review Clive Barker's Undying (UE1) localization CSV tables into Simplified Chinese. English is the sole semantic baseline, the official French is a mandatory reference, and the agent must reason row by row EN then FR then ZH before writing or judging any Chinese. 一校 checks exactly five things — mistranslation, omission (including half-Chinese and half-English), protected-markup integrity, glossary alignment, and same-file duplicate-source conflicts. 二校 runs after and reviews whole-sentence quality against available context, bans erhua, requires neutral Mandarin with no northern or regional accent, keeps uncensored profanity, sex and violence at the source register, and must reach both fidelity (信) and naturalness (达). Also covers the project's per-namespace CSV layout, terms glossary, skip.json, Undying control-code protection (&n, ~P, &i, &d=, journalart.*), ObjectivesText id guard, and a terms ledger regenerated every round. Use when the user asks to translate an Undying localization CSV, fill the translation column, proofread (一校 or 二校), rebuild the ledger, or scan a translated table. Do not use for font atlas baking, package edits, or engine hook builds.
---

# Dialogue Localization · Clive Barker's Undying (Renewal 1.5.3 → CHS)

A project-adapted copy of the `dialogue-localization` pipeline. The contracts
below are the authority for this project; the scripts implement them.

This skill stops at the translated CSV and the terms ledger. Baking glyphs into
`AeonsFonts.utx`, rebuilding packages, and the `winmm.dll` hook are **separate
downstream jobs** (see `scripts/font_charset.py`, `hook/`, `docs/01-workflow.md`).

## Project layout (already in place — do not restructure)

```
<project-root>/
|-- localization/
|   |-- csv/
|   |   |-- CHS/<Name>.csv      3 columns 键值,原文,译文   ← the only writable table
|   |   |-- ENG/<Name>.csv      2 columns 键值,原文        ← English baseline (read-only)
|   |   |-- FR/<Name>.csv       2 columns 键值,原文        ← official French (read-only)
|   |   |-- terms-21153.csv     glossary (术语,释义,词性,变体,备注)
|   |   |-- skip.json           skip table
|   |   `-- Terms/              generated ledgers (auto, rewritten every round)
|   |-- txt/CHS|ENG|FR/System/  source .chs/.int dumps (upstream of the CSVs)
|   `-- ...
|-- scripts/                    durable workflow scripts (font_charset.py, loc_csv_bridge.py)
|-- temp/                       scratch; temp/loc/ holds workbooks and probes
`-- docs/01-workflow.md / docs/02-bug-log.md
```

There is **no single master CSV**: the unit of work is one namespace file
(`Aeons.csv`, `Subtitles.csv`, `Engine.csv`, …). Pass the file path explicitly.

Only 13 namespaces are translated. The 10 driver/network/editor files
(`D3DDrv`, `Editor`, `Galaxy`, `GlideDrv`, `IpDrv`, `IpServer`, `SoftDrv`,
`UnrealEd`, `VulkanDrv`, `WinDrv`) exist under `csv/ENG` but deliberately have
no CHS counterpart.

## ★★ 三个阶段共同的核心：英文为基准，法语为参考，逐行双语思考

翻译、一校、二校不是三套标准，而是同一条判断链的三次执行。**每一次、每一行**
都必须按下面三步想完，再写或判中文：

1. **EN（唯一语义基准）** — 原文说了什么：动作、对象、否定、数量、条件、时态、
   人称、指代、语域、潜台词。
2. **FR（强制参考，非第二事实来源）** — 官方法语怎么表达：语气、省略、人称、
   口语度、习语、潜台词。
3. **ZH（判定）** — 拿中文对照两者。EN 与 FR 冲突时**以 EN 为准**并记录冲突；
   FR 可以指导措辞，**不得引入 EN 没有的动作、对象或事实**。

**只读中文写译文、只读中文改译文、跳过 FR 参考、把法语当事实来源，都算未完成。**
FR 缺键时记 `FR 无此键`，退回只读 EN，不得静默跳过。

每轮改动的每一行都要留一条审计行：
`EN: … | FR: … | ZH: … | 决策: …`。未改的行也必须完成同样的阅读，只是不必写审计行。

**脚本只负责把可疑行挑出来，并把 EN/FR 一起摆到你面前；判定必须由人逐行做。**
`scan_first_proof.py` / `scan_second_proof.py` 都会为每个命中行回显 EN、FR、ZH
（二校还回显相邻上下文）—— 关掉这个回显（`--no-bilingual`）视同未完成双语阅读。

## Core review contract

These rules apply to translation, first proof (一校) and second proof (二校).
They are not style preferences and may not be skipped because a file is large,
repetitive, already reviewed, or previously passed validation.

- **Read EN and official FR for every row before writing or judging ZH.**
  English is the sole semantic baseline. French is a mandatory reference for
  tone, omission, person, pronoun, register, implication and idiom. Read both,
  then decide the Chinese. If EN and FR conflict, EN wins and the conflict is
  recorded in the review report. If FR has no matching key, record
  `FR 无此键`, fall back to EN alone, and never silently skip the row.
- **One row is one review unit.** A repeated source string may be reviewed once
  as a group only after the group mapping is verified, but every occurrence in
  the file must be checked for the same source, key, translation and protected
  markup.
- **Scripts scan and validate; they never decide or rewrite translations.**
  Script output is a list of things to inspect. Any edit to the translation
  column is made row by row after reading EN, FR and the available context.
  Batch replacement, majority-vote normalisation and automatic punctuation or
  vocabulary rewrites are prohibited.
- **Only the translation column may change.** Key, source, context, row count,
  row order, quoting, encoding, skip rules, glossary, configuration and scripts
  are read-only unless the user explicitly widens the scope.
- **The change gate is mandatory.** Any out-of-plan change must stop the work
  and be reported with `改动前 / 改动后 / 原因 / 影响效果与范围`; continue only
  after explicit user approval. This applies to translation, 一校 and 二校.
- **Every review round writes a CSV containing only that round's changed
  translations.** 一校 and 二校 are separate rounds; each re-review is a new
  round. Unchanged rows are not included; a zero-change round writes no file.
  Never overwrite a previous round's file.
- **The terms ledger is regenerated, never accumulated.** `ledger.py` rewrites
  `localization/csv/Terms/` from the current CSVs on every run. Do not hand-edit
  a ledger, do not merge rounds into it, and do not treat a stale ledger as
  evidence of the current state.

### Stage contract

| Stage | Mandatory responsibility | Must not do |
| --- | --- | --- |
| 翻译 | 逐行读 EN → FR → ZH；以 EN 为唯一语义基准，FR 为语气、省略、人称、语域和潜台词参考 | 只读中文写译文；把 FR 当第二事实来源；跳过任何一行 |
| 一校 | 只查五项：① 错译 ② 漏译（含半中半英）③ 标签/控制码保护 ④ 对齐术语 ⑤ 同文异键（**同一个文件内**） | 以"润色""更自然""全库统一"为理由扩大范围；跨文件统一术语；整句重写只属于二校 |
| 二校 | 一校之后，**按上下文（如果有）**审查整句质量；**禁止儿化音**；**中性口音（禁止北方口音及任何地域腔）**；**允许未经审查的内容**；达到「信」与「达」 | 不读 EN/FR 只改中文；添加原文没有的事实；为了体面磨平语域；把润色做成净化 |

### Bilingual row pass（逐行双语思考）

1. **EN**: literal facts, action, object, negation, quantity, condition, tense,
   person, reference, register, subtext.
2. **FR**: what the official French reveals about tone, omission, person,
   register, implication or idiom. Never a second source of facts.
3. **ZH**: compare against both. EN wins on conflict; FR may guide wording but
   may not add a fact.
4. **Decision**: for every changed row record
   `EN: ... | FR: ... | ZH: ... | 决策: ...`.

## Protected markup — what must survive translation

This is the part that most often breaks Undying text. The config lists five
**regex tokens** (`protected_tokens`) in addition to the bracket pairs
`{}` `<>` `[]`:

| Token | Meaning | Rule |
| --- | --- | --- |
| `&n` | line break | keep verbatim, same count. Small `n` only — `&N` is a menu accelerator |
| `~P` / `~ P` | page break | keep verbatim (the source itself is inconsistent about the space; reproduce what the row has) |
| `&i` | journal-art delimiter, always in pairs `&i journalart.x &i` | keep both, keep the filename |
| `&d=1.5` | subtitle display duration | keep the exact number |
| `journalart.<name>` | journal illustration filename | never translate or rename |

**`&X` (uppercase) is a Windows menu accelerator**, not markup: `&File` marks
the underlined F. It *is* translatable, but the `&` must survive — one `&` in,
one `&` out. `validate.py` reports a mismatch as a warning.

**`ObjectivesText[N]=<id>,<text>`**: the leading number is the quest-objective
id. Translate only the text after the comma; a changed id is a hard error.

**Journal entry length**: a single `Lines[i]` value is capped at **511 bytes**
(512 truncates, and truncation is not GBK-aligned). Ship at **≤500 bytes**;
汉字/全角标点 = 2 B, ASCII = 1 B. Split into `Lines[i+1]`, `Lines[i+2]`, …
contiguously — never leave a gap, `PostBeginPlay` stops at the first empty line.

## Install / configuration

The skill is already installed at `<project>/.claude/skills/dialogue-localization/`
with this project's `localization.config.json`. It is safe to re-run
`scripts/install_framework.py`; it never overwrites existing work
(`--force-skill` refreshes code only, `--force-config` rewrites config only).

Scripts locate the config by walking up and reading
`<dir>/.claude/skills/*/localization.config.json`, so they run from anywhere in
the project. Pass `--config <path>` to pin one.

## Workflow

```
- [ ] 1. Extract a workbook            (one namespace file)
- [ ] 2. Translate every row           (EN → FR → ZH, per row)
- [ ] 3. Apply into the CSV
- [ ] 4. Validate (0 errors)
- [ ] 4a. 一校 — 只查五项 → <file>.round-p1NN.csv（仅本轮变动行；零变动不建文件）
- [ ] 4b. 二校 — 按上下文审查整句质量（信 + 达）→ <file>.round-p2NN.csv
      扫描：python scripts/scan_second_proof.py <已译.csv> --json temp/loc/p2_<file>.json
- [ ] 5. Apply round output to the working copy (never to the baseline without approval)
- [ ] 6. Regenerate the terms ledger    (ALWAYS, every round)
- [ ] 7. Clean temp/loc/
```

### Step 1 — Extract

```bash
python .claude/skills/dialogue-localization/scripts/extract.py localization/csv/CHS/Aeons.csv
```

Writes `<temp_dir>/workbook.json` (`temp/loc/workbook.json`). Protected tags
become `⟦n⟧` so they cannot be edited by accident. Skip-table rows and rows
that already have a translation are dropped; pass `--include-translated` when
reviewing existing work.

### Step 2 — Translate

Fill each `translation` field. Rules that matter more than style:

- **Every row is judged from EN and FR together before writing ZH.**
- **Faithful first.** Do not add, drop or soften content.
- **Never touch `⟦n⟧`.** Keep trailing tags trailing.
- **Use the glossary** for every term it contains; the glossary wins over prose.
- **Keep deliberate errors** (misheard names, malapropisms, aliases).
- **Honour `rules.forbidden` / `rules.banned`** — these encode project
  decisions, not taste.
- **中性普通话**: no erhua (`这儿`/`事儿`/`一点儿`…), no northern dialect
  (`咱们`/`甭`/`咋`), no regional accent used as flavour. The real morpheme 儿 in
  孤儿/婴儿/儿子/女儿/儿童/儿歌 stays.
- **允许并鼓励「未经审查」的内容。** 粗口、性、暴力、黑暗幽默照原文强度译，
  不净化、不回避、不加警示；也不得为了接地气添加原文没有的脏话。
  「未审查」不等于自由发挥——不补戏、不加语气词撑长度。
- **标点**: full-width for prose (`，。！？：；（）`), keep ASCII inside
  protected tokens; `&d=1.5` keeps its half-width decimal.

Work in batches of ~300 rows. For large namespaces:

```bash
python .claude/skills/dialogue-localization/scripts/slice_csv.py localization/csv/CHS/Aeons.csv --by-size 300
```

### Step 3 — Apply

```bash
python .claude/skills/dialogue-localization/scripts/apply.py localization/csv/CHS/Aeons.csv temp/loc/workbook.json
```

Omitting `--out` overwrites the input. Pass `--out <target.csv>` to keep the
original untouched.

### Step 4 — Validate

```bash
python .claude/skills/dialogue-localization/scripts/validate.py localization/csv/CHS/Aeons.csv
```

Errors: protected-token damage, leftover `⟦n⟧`, `forbidden` terms, changed
`ObjectivesText` id. Warnings: untranslated rows, glossary misses, half-width
punctuation, accelerator `&` loss, same-source inconsistency.
Do not report success while errors remain. `--strict` in CI.

### Step 4a — 一校（信）：只回答「原文有没有准确落地」

一校固定只做**五件事**，一次一个文件，每行先完成 EN → FR → ZH 双语思考，再逐项判定：

1. **错译** — 动作、对象、否定、数量、条件、时态、人称、因果或态度是否译反、译偏。
2. **漏译（含半中半英）** — 分句、插入语、限定语、语气，以及未完工的英文残留是否丢失。
3. **标签保护** — `{}` / `<>` / `[]` 与 `&n` / `~P` / `&i` / `&d=` / `journalart.x`
   的数量、内容、位置必须与原文完全一致；`ObjectivesText` 的数字 ID 不得改动。
4. **对齐术语** — 术语表规定的译名必须出现；冲突时改译文，**绝不改术语表**。
5. **同文异键（同一个文件内）** — 同一文件里同一句原文出现两种以上译文时，逐组判定并统一。
   跨文件统一属于二校或单独立项，不在 一校 范围内。

一校只做**最小必要修正**：改词、补漏、纠错、恢复标签、按术语表对齐。
句式不自然、口语度不足、翻译腔留给二校。**不得以「不雅」为由改稿。**

```bash
python .claude/skills/dialogue-localization/scripts/scan_first_proof.py \
    localization/csv/CHS/Aeons.csv --json temp/loc/first_proof_Aeons.json
```

脚本输出待查清单，并为每个命中行回显 **EN / FR / ZH** —— 这不是装饰：
判定必须基于回显的三行，只看中文不构成一校。

一校做完的标志：清单逐条有结论、改过的行复扫不再出现、`validate.py` 0 error。

### Step 4b — 二校（信 + 达）：一校之后，按上下文审查整句质量

二校必须逐行**重新**完成 EN → FR → ZH，不得因为一校已通过就只读中文润色。
在双语之外再引入**上下文（如果有）**。可用上下文按此优先级取，取到即止：

1. CSV 的 `上下文` 列（本项目 3 列布局没有该列，通常为空）；
2. **同文件相邻行**（`scan_second_proof.py` 默认前后各 2 行）；
3. 同一场景 / 同一 key 族（`[JE_*]`、`[AeonsPlayer]` 这类前缀）；
4. 术语表；
5. 官方法语。

**没有上下文就只按 EN + FR 判断，不得补设场景、人物关系或前因后果。**

二校的五条硬要求：

1. **结合上下文审查整句质量**，必要时整句重译；扫翻译腔特征词
   （`作为` / `进行` / `将会` / `被…的` / `它的` / `似乎` / `我认为` / `位于` / `给予`），
   能换成更口语的说法就换。**雅不作要求**，口语与角色腔调优先于「好看」。
2. **禁止儿化音**：`这儿`→这里、`事儿`→事、`玩意儿`→东西、`一点儿`→一点、
   `一会儿`→一会、`地儿`→地方、`味儿`→味道。真语素里的「儿」保留：
   孤儿、婴儿、儿子、女儿、儿童、儿歌、胎儿、患儿、少儿。
3. **中性口音，禁止北方口音**：`咱们`→我们、`甭`→不用、`咋`→怎么、`俺`→我、
   `得嘞`/`成嘞`→好的。也不得引入川渝、东北、粤语、台湾腔等任何地域腔来「加味道」。
   角色粗粝靠用词、句法和语气实现，不靠口音。
4. **允许未经审查的内容**：粗口、性、暴力、黑暗幽默照原文强度译，不软化、不回避、
   不加警示、不删句；不「净化」角色。**润色不是净化** —— 改完若读起来比原文更文雅，
   就是改错。同时「未审查」不等于自由发挥：不加原文没有的信息、动作、吐槽或语气词。
5. **达到「信」与「达」**：信 = EN 的事实、动作、否定、数量、条件、指代、时态、态度、
   语域完整落地；达 = 在可用上下文里，这是角色能直接说出的自然中文，
   不是逐词搬移的翻译腔。

```bash
python .claude/skills/dialogue-localization/scripts/scan_second_proof.py \
    localization/csv/CHS/Aeons.csv --json temp/loc/second_proof_Aeons.json
python .claude/skills/dialogue-localization/scripts/normalise_punctuation.py \
    localization/csv/CHS/Aeons.csv --report
```

`scan_second_proof.py` 只列三类硬问题（儿化音 / 方言口音 / 翻译腔），并为每行回显
EN、FR、ZH 与相邻上下文 —— **判定仍是逐行阅读，脚本不下结论**。

二校做完的标志：`validate.py` 0 error，且 warning 数不高于基线。

### 一校 / 二校 分工速查

| | 一校 | 二校 |
| --- | --- | --- |
| 核心问题 | **信**：错译、漏译（含半中半英）、标签、术语、同文件内同文异键 | **信 + 达**：按上下文审查整句质量，必要时整句重译 |
| 逐行方法 | EN 事实 → FR 语感 → ZH 判定 | EN 事实 → FR 语感 → 可用上下文 → ZH 整句判定 |
| 范围 | 一次一个文件；只查上述五项 | 一校之后；只查当前文件/批次 |
| 能否改原意 | 不能 | 不能（先保信） |
| 同文异键 | **同一个文件内**统一 | 跨文件统一不是默认职责，需另行批准 |
| 儿化音 / 北方口音 | 不处理（除非顺带改到） | **必须清零**；中性普通话 |
| 粗口/性/暴力 | 不得以「不雅」为由改 | 润色不得磨平语域；允许未经审查内容 |
| 收尾 | 清单逐条有结论；`validate.py` 0 error | `validate.py` 0 error；warning 不高于基线 |
| 产物 | `<file>.round-p1NN.csv`（仅本轮变动行） | `<file>.round-p2NN.csv`（仅本轮变动行） |

### Round output

Each round writes only the rows whose translation changed, to
`localization/csv/CHS/review_rounds/<Name>.round-<stage><NN>.csv`, with the
baseline's first four columns plus a trailing `行号` (1-based, header = 1).
`<stage>` is `t` / `p1` / `p2`; `<NN>` increments per stage and never restarts.
Zero changes → no file. Previous rounds are read-only.

Replay validates `行号 + 键值 + 原文` together — never position by key alone,
because keys repeat within a file (`[Public].Preferences`, `#N` suffixes).

### Step 6 — Terms ledger (regenerated every round)

```bash
python .claude/skills/dialogue-localization/scripts/ledger.py --all
# or a single namespace:
python .claude/skills/dialogue-localization/scripts/ledger.py localization/csv/CHS/Aeons.csv
```

Writes `localization/csv/Terms/Terms_<Name>.md` for each input plus
`Terms_Total.md`. **Every run overwrites them** — the ledger is a snapshot of
the current CSVs, carrying the input sha1 and generation time so a stale ledger
is visible. Columns: 术语 / 规定译名 / 出现 / 已译 / 已对齐 / 未对齐 / 未译,
plus a per-line 未对齐明细 list for 一校.

`update_terms.py` / `merge_terms.py` still exist for compatibility but are not
the project path: they accumulate across rounds, which is exactly what a review
snapshot must not do.

### Step 7 — Clean up

Delete scratch files under `temp/loc/` after validation passes. Never delete the
CSVs, glossary, skip table or the current ledger.

## Change gate

Before starting any translation or review round, state the plan: which files,
which fields may change (`译文` only by default), which rules apply, what is
off-limits. Anything outside it needs `改动前 / 改动后 / 原因 / 影响效果与范围`
and explicit approval — including editing `skip.json`, the glossary, the config,
or unifying terminology across files.

## Scripts

| Script | Purpose |
| --- | --- |
| `extract.py` | CSV → workbook with `⟦n⟧` placeholders, skip filtering |
| `apply.py` | workbook → CSV, restoring tags |
| `validate.py` | protected tokens, glossary, punctuation, accelerator, objectives-id, consistency |
| `scan_first_proof.py` | 一校待查清单（只统计不判定），每个命中行回显 EN/FR/ZH |
| `scan_second_proof.py` | 二校待查清单：儿化音 / 方言口音 / 翻译腔，回显 EN/FR/ZH + 相邻上下文 |
| `normalise_punctuation.py` | 二校标点报告（不得批量改写） |
| `ledger.py` | **重新生成**术语台账（覆盖写入；每轮必跑） |
| `slice_csv.py` | 大文件切片 + manifest |
| `backfill.py` | 切片译文回填（非空才写） |
| `update_terms.py`, `merge_terms.py` | 旧版累积式台账，本项目不用 |
| `init_project.py`, `install_framework.py` | 脚手架（本项目已装好） |
| `_csvlocal.py` | 共享配置/CSV/令牌/术语/跳过逻辑 |

All scripts use the Python standard library only (3.8+). Verify with:

```bash
python -m py_compile .claude/skills/dialogue-localization/scripts/*.py
```
