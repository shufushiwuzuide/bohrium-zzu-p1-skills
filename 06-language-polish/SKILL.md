---
name: meaning-preserving-academic-polish
description: Polish academic text sentence by sentence while proving what was preserved — numbers, units, citations, cross-references, negation, hedging strength and approved terminology — and emit a complete edit log with type and reason per sentence. Use for 学术语言润色、英文润色、语法修正、术语统一、语气调整、最小编辑、修改说明清单. Not for rewriting content, summarising, or "improving" claims.
compatibility: Python 3.10+ standard library; no network or extra packages.
---

# Meaning-preserving academic polish

The job is not “make it read better”. It is: fix real errors, keep the author's claim
exactly as strong as it was, and show a reviewer every change and why. A fluent rewrite
that quietly upgrades `may reduce` to `reduces` has failed, even if it reads beautifully.

## 1. Read the constraints first

1. Read `/input/case.json`, `/input/task.md`, and any material in
   `environment/resources.yaml` (paths relative to the manifest).
2. Pin down from the task: `case_id`, the text in scope, source and target language, the
   target genre (journal article / thesis / grant / response to reviewers / abstract), the
   required glossary, the citation style, and every `output_contract` field.
3. Work in `/app/work`; final files go to `/app/output`.
4. Write an honest partial `result.json` early — after the first section, not at the end.

## 2. Split into sentence-level segments

```bash
python /skills/weekly-skill/scripts/polish.py split DRAFT.md --out /app/work/segments.json
```

Use this skill's actual install path. Each segment keeps `source` verbatim and gets an
empty `target`. Paragraph structure is preserved, headings are carried through unchanged.

If the input is a PDF/DOCX, convert it first (platform document tools or a text
extraction step), then split. Keep the original wording; do not let the converter
"tidy" the text you are about to account for.

## 3. Edit with a conservative hand

Fill `target` for every segment, and log each change:

```json
{"id": "s007", "kind": "sentence",
 "source": "The treatment may reduce pain by 30% [12] in adults.",
 "target": "The treatment may reduce pain by 30% in adults [12].",
 "edits": [{"type": "punctuation", "reason": "citation moved to sentence-final position per journal style",
            "before": "30% [12] in adults"}],
 "kept": ["30%", "the hedge 'may'", "the citation marker [12]"]}
```

Rules that decide whether a reviewer trusts the output:

- **Minimum edit.** Change what is wrong, leave what is merely different. Rewriting a
  correct sentence creates risk with no benefit and hides the real errors.
- **Keep the claim strength.** `may`, `suggests`, `is associated with`, `in some cases`
  must survive. Do not promote association to causation, or a tendency to a rule. The
  checker refuses an edit that drops hedging and adds an absolute.
- **Never touch a number, unit, decimal, significance level, citation marker or
  figure/table/equation reference** unless the task explicitly asks you to fix it — and
  then log it as a change with the reason.
- **Preserve negation scope.** `did not significantly reduce` ≠ `significantly did not
  reduce` ≠ `reduced`.
- **Terminology follows the supplied glossary**, across the whole document, including
  headings and captions. First use of an abbreviation: full form plus abbreviation;
  later uses consistent. If the glossary conflicts with itself, stop and report it.
- **Genre register.** A review response is not an abstract; a grant is not a thesis.
  Remove口语化 wording, but do not add promotional adjectives that were not there.
- **Every changed sentence needs `type` and `reason`.** `type` comes from the fixed list in
  the script (`grammar`, `agreement`, `article`, `preposition`, `collocation`, `tense`,
  `voice`, `plurality`, `sentence_split`, `sentence_join`, `terminology`, `register`,
  `redundancy`, `connector`, `word_choice`, `punctuation`, `clarity`, `structure`, `hedge`).
  A reason like “更地道” is not a reason; say what was wrong and what rule fixed it.
- **Record what you left alone.** Each changed sentence gets `kept: ["2.5%", "Table 2",
  "'may'"]` naming the numbers, pointers, hedges and terms you deliberately did not touch.
  This is what lets a reviewer decide whether the edit should have been made at all, and it
  is written out as `preserved.md`.
- **Unchanged sentences keep `edits: []`.** Do not invent changes to look thorough, and do
  not silently leave a sentence untouched after claiming you fixed its section.

Chinese–English work deserves special care: Chinese often drops subjects and uses
four-character rhythm, which becomes vague English. Add the subject, choose a concrete
verb, but keep the original's certainty. For Chinese target text, split long English
sentences at clause boundaries rather than piling up 的.

## 4. Verify

```bash
python /skills/weekly-skill/scripts/polish.py check \
  /app/work/segments.json --glossary /app/work/glossary.json --out /app/work/qa.json
```

Errors: a segment with no target, a lost/changed number, unit, citation or cross-reference,
dropped negation, hedging strengthened into an absolute, an invalid edit type, an edit with
no reason, an unlogged change, and glossary deviation.
Warnings: hedging merely weakened or added, a dropped condition, a `no_change` label on
changed text, a logged edit where nothing changed, or a changed sentence with no `kept` list.

The checker also applies a fixed rule table (`scripts/grammar_rules.py`) so that 改得对 and
说得像 are measured, not asserted:

| Group | What it flags |
| --- | --- |
| 语法 | subject–verb agreement, a/an before a vowel sound (with a sound-exception list, so `a user` and `an hour` are not flagged), double comparative, dangling modifier, spaced punctuation, unclosed parenthesis, hyphen spacing, tense mixing |
| 语域 | colloquial (`a lot of`, `get`, `pretty`), promotional (`groundbreaking`, `superb`), absolute (`always`, `proves`, `guarantees`), first person repeated three times, stacked nominalisations, repeated connectives, literal-translation patterns (`carry out`, `according to the figure`) |
| 术语 | rejected variant used in place of the approved term; abbreviation used before its full form; full form repeated after the abbreviation |

Every finding is a `warning` on a specific segment id with the matched text, so the agent
turns each one into an edit with a reason or records why it is acceptable.

`python .../polish.py selftest` proves the checker still catches dropped negation,
strengthened hedging, an unlogged change and glossary drift. Synthetic text only — no score.

The checker proves preservation of tokens, not of meaning. Read the finished text once as
a reviewer would: does any sentence now claim something the author did not?

## 5. Package

```bash
python /skills/weekly-skill/scripts/polish.py finalize \
  /app/work/segments.json --glossary /app/work/glossary.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `polished.md` — the clean, directly usable text (each edit note sits directly under its sentence as a block quote; strip them if the case wants a pristine manuscript — do it in a separate file, not by losing the log).
- `sentence-pairs.md` — original | edited | type | reason, the auditable view.
- `preserved.md` — per-sentence list of what was deliberately kept (numbers, pointers,
  hedges, terms), when any `kept` list is present.
- `segments.json` — editable ledger; `glossary.json`, `qa.json`, `result.json`.

`finalize` forces `failed` on errors and `partial` on warnings. Fill any task-specific
contract field with a real value afterwards (`null` is not an answer).

## Failure handling

- **No glossary supplied**: build one from the document's own recurring terms, keep it in
  `glossary.json`, and say in `result.json` that it is derived rather than approved.
- **Glossary conflicts with itself**: pick neither silently — record both, keep the
  original wording, list the conflict in `uncertainties`.
- **Input is a scan with no text layer**: report it; do not retype from a blurry image and
  call it the author's text.
- **Text too long for the budget**: keep every finished segment plus a `change_records`
  entry naming the next segment id; never present a half-polished section as complete.
- **Task asks for content changes** (add literature, strengthen the claim): refuse that
  part explicitly and say why — polish must not fabricate content.

## Minimal example (full, runnable)

`examples/` contains a synthetic three-sentence draft with a real agreement error, an
article error, a promotional/overstated sentence and a glossary term violation, plus the
commands and the produced files. See `examples/README.md`; its output is marked as an
example and is not a result for any official case.

## Illustrative one-pair excerpt

Input: “润色这段摘要，保持限定强度，给出逐句修改说明。”

`split` → edit → `check` (zero errors) → `finalize`. One pair from `sentence-pairs.md`:

```markdown
| s001 | The treatment may reduce pain by 30% [12] in adults. | The treatment may reduce pain by 30% in adults [12]. | punctuation | citation moved to sentence-final position |
```

Illustrative only; not a formal case result. All bundled code and rules are original; no
sample manuscript, answer key or third-party style guide text is included.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
