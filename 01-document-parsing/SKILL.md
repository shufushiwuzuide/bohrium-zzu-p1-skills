---
name: layout-aware-document-parsing
description: Parse a scientific PDF or plain text into structured, page-linked Markdown plus a block-level JSON index — reading order repaired for two-column layouts, headings sequenced into sections, captions and equation numbers kept with their blocks, unreadable pages reported instead of guessed. Use for 文献文档解析、PDF 解析、版面还原、双栏阅读顺序、表格与公式定位、文档转 Markdown、layout-aware extraction. Not for summarising or translating the content.
compatibility: Python 3.10+ standard library. PDF text is read with PyMuPDF, else pypdf, else the pdftotext CLI; plain text needs nothing.
---

# Layout-aware document parsing

Parsing fails silently: text arrives, but in the wrong order, with a caption fused to a
paragraph and a section heading buried mid-sentence. The output here keeps every block's
page, position and role so a reader can check the reconstruction instead of trusting it.

## 1. Read the contract

1. Read `/input/case.json`, `/input/task.md`, and the material in
   `environment/resources.yaml` (resolve against that manifest).
2. Fix: `case_id`, the source file, the page range in scope, the required output fields and
   file names, and every `output_contract` field.
3. Work in `/app/work`; final artefacts to `/app/output`.
4. Write an honest partial `result.json` after the first pages, then extend it.

## 2. Extract

```bash
python /skills/weekly-skill/scripts/doc_parse.py extract PAPER.pdf \
  --out /app/work/doc.json --pages 1-12
```

Use this skill's real install path. `--pages` is optional (omit for the whole document;
`1-6,9` is also accepted). Every block gets `pNNNN-bNNN` (page + reading position), a
`kind` (`heading` / `body` / `caption` / `reference` / `equation` / `table`), its
`section` id, and a `bbox`.

The extractor detects a two-column page from block geometry and reads the left column
before the right. That is a hypothesis, not a fact:

- **Check the first pages against the page image.** A wide figure spanning both columns, a
  full-width abstract, or a sidebar breaks the split, and the failure looks like a plausible
  paragraph.
- **Repair, do not retype.** If the order is wrong, reorder the blocks in `doc.json`; the
  Markdown is regenerated from it, so the two cannot drift apart.
- **Captions stay captions.** A figure caption is evidence for a number; merging it into the
  paragraph above destroys the ability to cite it. Same for table headers.
- **Equations keep their number** in `equation_number`. Inline mathematics is linearised by
  every extractor — superscripts and subscripts may be lost, so check any value you quote.
- **A page with no text layer** is recorded as `status: unreadable` and listed in
  `warnings`. Render it, OCR it with the platform tool, and say what you did; never
  reconstruct a scanned page from the surrounding text.

## 3. Check

```bash
python /skills/weekly-skill/scripts/doc_parse.py check /app/work/doc.json --out /app/work/qa.json
```

Errors: a block without an id or page, duplicate ids, an unknown `kind`, an empty block, and
a document with no body text at all (a sign the extraction picked up only furniture).
Warnings: an unreadable page that was not reported, a caption without a Figure/Table label,
a duplicated caption label, an equation without a number, and no headings detected.

`python .../doc_parse.py selftest` proves the checker still rejects duplicate ids, an
invented block kind and a body-less parse. Synthetic text only — no case result, no score.

## 4. Package

```bash
python /skills/weekly-skill/scripts/doc_parse.py finalize /app/work/doc.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `document.md` — the readable reconstruction; each block carries an HTML comment with its
  id and page, so a reviewer can jump back without a second file.
- `blocks.md` — the block index (id, page, kind, section, length, caption/equation label).
- `document.json` — the structured result a downstream program consumes.
- `qa.json`, `result.json` — findings, honest status, page list, counts, limitations.

`finalize` forces `failed` on errors and `partial` when any page is unreadable or a warning
remains. Fill any task-specific output contract with real values afterwards; keep text
resources only (`.md`, `.json`, `.py`, `.txt`) — binary assets fail the submission preflight.

## Failure handling

- **Scanned PDF**: extract what is readable, list the pages needing OCR in `uncertainties`,
  status `partial`. Do not paraphrase a page you could not read.
- **No extractor available**: report the exact three failures (PyMuPDF, pypdf, pdftotext)
  and use the platform PDF tool; do not claim a parse that did not run.
- **Overlapping or rotated text**: keep both blocks, flag the page, and let a human decide.
- **Budget exhausted**: keep the pages already parsed plus a `change_records` entry naming
  the next page to process.
- **Table structure lost**: state it in `limitations`; a text dump is not a table.

## Minimal example (illustrative only)

Input: “把这份 PDF 解析成带页码的结构化 Markdown。”

`extract --pages 1-12` → inspect page 1 against the image → `check` (0 errors) →
`finalize`. Rendered fragment:

```markdown
> **figure 1** — Figure 1. Synthetic caption.
> <!-- p0001-b003 · p.1 -->
```

Illustrative only; not a formal case result. No paper, figure or answer key is bundled.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension to the code path that implements it.
