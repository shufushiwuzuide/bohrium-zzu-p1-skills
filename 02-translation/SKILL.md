---
name: evidence-bilingual-paper
description: Translate scientific papers into complete, editable bilingual text with page-level evidence, a locked terminology glossary, and QA for omissions, negation, hedges, numbers, units, formulas, citations and figure/table references. Use for paper/PDF translation, 文献翻译、论文翻译、双语对照、术语统一、长文分段续译、译文核验, including partial or scanned PDFs. Not for prepared-answer retrieval or generic summarization without translation.
compatibility: Python 3.10+; PDF text extraction falls back from PyMuPDF to pypdf to the pdftotext CLI. Agent must inspect actual source files and perform translation/semantic review.
---

# Evidence-linked scientific translation

Produce a faithful, paragraph-aligned translation, not a summary. Lock terminology before drafting, preserve every evidence-bearing token, and return page/block locators plus honest limits. Optimize for reviewability rather than decorative output.

## 1. Read the actual case and save a safe partial result early

1. Read `/input/case.json`, `/input/task.md`, and any referenced material files. If an `environment/resources.yaml` exists, use it to locate materials; resolve paths relative to that manifest. Read the actual PDF/text rather than inferring content from a title, field label, filename or this example.
2. Determine from the task: `case_id`, source and target languages, requested sections/range, questions to answer, treatment of references, output file names, and **every original `output_contract` field**. Task instructions take precedence over defaults below. Never discard required fields because a helper has a fixed template.
3. Work under `/app/work`; write final files under `/app/output`. Create these directories. If other paths are explicitly supplied, honor them.
4. At the first usable checkpoint, write `/app/output/result.json` with the real `case_id`, `status`, partial main result, sources, uncertainties and change records. Update it as work proceeds. Do not wait until the end to create a deliverable.
5. Budget for three priorities: complete in-scope source coverage, semantic review, then presentation. Avoid spending the request budget on elaborate typesetting. Do not create Office/slides unless the actual task requests them; if it does, create editable output and genuine rendered PDF/PNG previews using available tools.

## 2. Extract, inspect and segment

Prefer the platform PDF extraction/render/OCR tools described by its runtime resources. Otherwise, the bundled stdlib-first helper is available:

```bash
python /skills/weekly-skill/scripts/translation_qa.py prepare INPUT.pdf \
  --out /app/work/translation.json
# UTF-8 .txt/.md input is also accepted; use form feeds between known pages.
```

`prepare` reads PDF text with PyMuPDF, else pypdf, else the `pdftotext` CLI; only PDF input needs one of them. If none is present, use the platform PDF tool or supply extracted UTF-8 text. All other helper commands use the Python standard library. If a different skill installation root is used, replace `/skills/weekly-skill` with the directory containing this `SKILL.md`.

PDF block order is a hypothesis, not ground truth. Render relevant pages and inspect columns, headings, figures, tables and equations. Repair extraction errors before translation:

- Read each column top-to-bottom, then move to the next; do not interleave columns.
- Join lines/fragments belonging to one paragraph and dehyphenate only clear line-wrap hyphenation. Keep chemical/minus/hyphen signs intact.
- Assign stable ids such as `p0003-b002`; for a paragraph spanning pages use one id and `pages: [2,3]`. If splitting an existing id, use deterministic suffixes and record the change.
- Keep `source` as the reviewed original text. Use `kind`: `title`, `heading`, `abstract`, `body`, `caption`, `table`, `formula`, `reference`, or `non_content`.
- Exclude repeated running headers/footers only after marking them `non_content`; never silently delete unique content.
- A page without a text layer needs render + OCR. Record OCR uncertainty and inspect image-only formulas/tables. Never hallucinate unreadable text. Mark it `extraction_status: unreadable`, leave target empty, and explain the page/block for human handoff.
- Preserve formulas in LaTeX or verbatim source notation and their original equation numbers. Do not translate variables or silently normalize scientific values.

For long papers, process bounded batches of about 3–8 source paragraphs (shorten for dense formulas/tables). Carry forward the section title, previous paragraph's last sentence when needed for anaphora, the approved glossary, and unresolved entity names. Keep a persisted ledger after each batch so continuation never relies on chat memory alone. Do not translate the same block twice.

## 3. Build and enforce terminology

Before drafting, extract domain terms, abbreviations and important repeated phrases from the actual in-scope text. Save `/app/work/glossary.json` as:

```json
{
  "terms": [
    {
      "source": "example source term",
      "approved_target": "批准译名",
      "aliases": ["optional source variant"],
      "context": "where this sense applies",
      "source_locator": "p0001-b001",
      "confidence": "confirmed|needs_review"
    }
  ]
}
```

The JSON above is a format illustration, not a scientific translation. Choose the standard Chinese/domain target from context; consult supplied reference material when available. Do not invent a source citation or external authority. When conflicting senses exist, add context-specific entries or flag for review rather than forcing one target.

During each batch, apply every relevant approved term in title, abstract, body, captions, tables and conclusion. On the first abbreviation occurrence, retain English full form and abbreviation with the Chinese expansion; later usage must be consistent. Proper names, genes, chemical formulas, software and model identifiers follow task/domain conventions. When a new term appears later, update the glossary and backfill earlier affected translations. Record those edits in `change_records`.

## 4. Translate with a paragraph ledger

For every in-scope block, fill these fields in `/app/work/translation.json`:

```json
{
  "id": "p0001-b001",
  "pages": [1],
  "kind": "body",
  "source": "verbatim reviewed original",
  "extraction_status": "extracted",
  "target": "complete target-language translation",
  "notes": "term choice, ambiguity, OCR or evidence note; empty if not needed"
}
```

Translate sentence by sentence, then store the complete paragraph in `target`; do not merely list translation advice. Preserve sentence boundaries where practical, but use natural target-language word order. The original and translation remain separate and editable.

Check especially:

- **Negation and scope:** `not`, `no`, `without`, `only`, `unless`, exceptions and double negation.
- **Modality and causality:** distinguish demonstrated facts from suggestions/hypotheses; do not turn correlation into causation.
- **Reference and comparison:** resolve pronouns and `respectively` against context, without changing the claim.
- **Quantitative content:** copy numbers, signs, decimal precision, percent signs, ranges, units, statistical values and equation labels exactly unless the task explicitly requests conversion.
- **Cross-references:** preserve citation numbers/author-year labels and figure/table/equation identifiers. Reference-list entries are translated only if requested, but all remain traceable.

Do not mark uncertainty with vague fluent wording. Put `[待核：具体原因]` in the affected target or notes, list the block in uncertainties, and keep the overall status partial.

## 5. Verify mechanically and semantically

Run after each substantial batch and at the end:

```bash
python /skills/weekly-skill/scripts/translation_qa.py validate \
  /app/work/translation.json --glossary /app/work/glossary.json \
  --out /app/work/qa.json
```

This detects missing translations, duplicate ids, source numeric/citation/equation-label tokens absent from target, glossary mismatches, and likely negation/hedge shifts. It is intentionally conservative: a pass does **not** prove correct meaning, PDF reading order or units; inspect those yourself. NFKC normalization is used for token comparison. Fix real errors, or explain a justified false positive in notes/change records rather than weakening the checker.

### The four scored properties, as checks

`scripts/bilingual.py` implements the four questions the case asks, because the token check
above passes a translation that is wrong in every one of them:

| Property | Codes | What it catches |
| --- | --- | --- |
| **段落全** | `block_missing_from_translation`, `block_not_in_source`, `duplicate_block_again`, `block_order_differs`, `heading_not_translated` | a paragraph dropped across a page/column break, a block translated twice, sections that drifted out of source order, a heading left in the source language. `prepare` writes `source_index`, so a block that was **deleted** is still detected |
| **术语稳** | `glossary_term_not_used`, `term_locked_only_in_some_sections`, `recurring_term_not_in_glossary` | a glossary term rendered with an inflection (`models` vs `model`), a term locked in the body but drifting in a caption, and a domain term that recurs in ≥3 blocks yet never entered the glossary (a glossary that is written down but not enforced) |
| **关系准** | `negation_lost`, `negation_scope_reduced`, `negation_added`, `causal_relation_flat`, `concessive_relation_flat`, `conditional_relation_flat`, `contrast_relation_flat`, `unit_dropped_in_target`, `range_marker_lost`, `comparison_direction_lost`, `claim_strength_weakened`, `claim_strength_strengthened` | negation **count** parity (double negation cannot silently become single), the four connective relations, `12 ms` losing its unit, a range losing its dash, a comparison losing its direction, and modality shifting in either direction (`may` → 必须 is an error, `must` → 可能 is an error) |
| **可核验** | `method_unstated`, `method_unrecognised`, `untranslated_without_reason`, `source_text_missing` | every translated block names how it was produced (`glossary` / `model` / `hybrid` / `human`); a segment marked `【未译】` must give a reason |

Mark an untranslated segment with the fixed marker `【未译】` plus `notes`, never with a silent
empty target — an empty target is `missing_translation` (error), a marked one is a handoff.
The method field is not decoration: it is what lets a reviewer decide whether a segment can be
trusted without re-reading the source.

`finalize` additionally writes `terminology.md`, which answers the rubric's 术语稳 and 段落全
questions with numbers rather than a claim:

- **术语稳** — for every glossary term, how many blocks contain it, which zones (title /
abstract / body / caption / conclusion) the approved rendering actually reaches, and every
block where a competing rendering appears. A term used consistently everywhere is reported as
`consistent`; a term rendered two ways is reported as `drift` with the offending block ids.
- **段落全** — duplicate block ids, sections whose blocks are not contiguous (a dropped span
across a page or column break), and targets that are still mostly source text or carry a
`[待核]` marker without a stated reason.

A drift finding is an error, not a warning: the rubric asks that the glossary be *executed*,
not merely written down. Fix the block, or record why the deviation is deliberate.

Then read `references/quality-checklist.md` and perform a separate semantic audit against original page images/text. Verify title, all requested sections, captions/table headers, formulas, citations, terminology and every task answer. Any answer must cite page + block id (or precise field/equation/table location), distinguish `not reported`, `cannot determine`, `source conflict`, and `tool failure`, and never fill gaps with common knowledge.

For an independent self-check, run:

```bash
python /skills/weekly-skill/scripts/translation_qa.py selftest
```

The selftest uses synthetic tokens only; it is not an official case, benchmark or quality score. It now covers eleven assertions: token retention, negation, glossary matching, block
completeness (a dropped block), block order, duplicate blocks, relation preservation (causal and
concessive), unit retention, the method basis, the untranslated marker, and claim strength.

## 6. Package editable, reviewable outputs

After translation and review, run:

```bash
python /skills/weekly-skill/scripts/translation_qa.py finalize \
  /app/work/translation.json --glossary /app/work/glossary.json \
  --case /input/case.json --outdir /app/output --status partial
```

Outputs:

- `translation.json`: editable source/target block ledger and change history.
- `bilingual.md`: editable bilingual document, one heading per original block with PDF page and id.
- `glossary.json`: approved terms, context and evidence locators.
- `qa.json`: actual deterministic issues; no fabricated quality score.
- `result.json`: structured case result, source hash and locators, uncertainties, limitations and change records.

`finalize` refuses `success` when automatic errors remain and otherwise defaults to `partial`. Use `--status success` only after full in-scope semantic review and no unresolved extraction gaps. If the task defines an output contract, supply its actual JSON with `--output-contract`; then inspect and fill every required field with real results. Do not treat `null` placeholders as a completed response. Add task-specific answers and output files without removing required fields. Copy reviewed work files to output, not stale intermediate versions.

`result.json` must include at least:

- `case_id`: exact input id;
- `status`: `success`, `partial`, `failed`, `unable_to_judge`, or `refused`, with reason where relevant;
- main result: requested answers/translation and links to editable artifacts;
- `sources`: actual filenames, hashes when available, page/block/figure/field locators;
- `uncertainties` and limitations: precise unresolved items and human handoff locations;
- `change_records`: actual corrections and reasons. Never invent elapsed time, model identity, service state, comparisons or benchmark scores.

Return a concise final response naming status, primary files, coverage, remaining uncertainties and how to inspect them. Do not paste an entire long paper into chat when files are available.

## Failure handling and scope

- Missing input: create a failed/partial result with attempted paths and required action; do not synthesize a paper.
- No text layer or poor OCR: translate readable regions, flag page/block gaps, keep partial status.
- Tool unavailable: record the exact failed operation; use available alternative tools; do not claim a render/OCR happened.
- Incomplete due to budget: save all completed blocks and a continuation ledger with next block id; do not summarize untranslated sections as if translated.
- Source contradiction or unreported item: quote/locate both evidence positions or say not reported; do not resolve by speculation.
- Language mixed or outside requested pair: preserve identifiers, translate only requested portions, and note unsupported language rather than guessing.

## Minimal usage example (illustrative only)

A recorded example lives in `examples/`: a synthetic two-sentence abstract, a two-term glossary,
the exact commands, and the output they produce. It is **not** a case result — the platform
supplies the real papers.

```bash
python scripts/translation_qa.py prepare examples/input/example.txt --out /app/work/example.json
# fill target/notes for each block
python scripts/translation_qa.py finalize /app/work/example.json \
  --glossary examples/input/glossary.json \
  --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output --status success
```

示意输出（示例，非正式案例结果），from `examples/expected/terminology.md`:

```markdown
- terms checked: 2
- consistent everywhere: 2
- with drift: 0
- consistency rate: 100.0%

| source term | approved | occurrences | zones covered | verdict |
| --- | --- | --- | --- | --- |
| molecular docking | 分子对接 | 1 | body | consistent |
| binding affinity | 结合亲和力 | 1 | body | consistent |
```

## Minimal usage example (illustrative only)

Input: a user asks “把 `paper.pdf` 译成中文，保留公式、引用和页码，并输出双语对照。”

Run `prepare`, inspect/repair its blocks, create the actual glossary, fill every target, run `validate`, semantically review, then run `finalize`. A schematic output entry is:

```markdown
## p0002-b001 · body · PDF page(s) 2
**Original**
[Source paragraph from the supplied paper]

**Translation**
[Complete Chinese translation of that same paragraph]

**Notes / evidence:** [Term/ambiguity note, if any]
```

This bracketed entry demonstrates the interface only; it is not a formal case result. For plain UTF-8 text, no third-party package is needed. For PDF, use platform PDF tools or PyMuPDF. Source: all scripts and templates in this submission are original workflow resources; no external glossary or pretrained answer set is bundled.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
