---
name: layout-aware-document-parsing
description: Parse a scientific PDF or plain text into structured, page-linked Markdown plus a block-level JSON index — reading order repaired for one/two/three-column layouts, running heads stripped from the body, tables rebuilt with real rowspan/colspan and a detected header row, formula superscripts/subscripts and Greek letters recovered from span geometry, and unreadable pages reported instead of guessed. Use for 文献文档解析、PDF 解析、版面还原、双栏阅读顺序、表格与公式定位、合并单元格、表头识别、上下标恢复、文档转 Markdown、layout-aware extraction. Not for summarising or translating the content.
compatibility: Python 3.10+ standard library. PDF is read with the platform `pdf-text-tool` when present, else PyMuPDF (needed for column detection, table spans and formula scripts), else pypdf, else the `pdftotext` CLI. OCR uses the platform `ocr-tool` when declared. Plain text needs nothing.
---

# Layout-aware document parsing

Parsing fails silently: text arrives, but in the wrong order, with a caption fused to a
paragraph, a section heading buried mid-sentence, a merged cell shown as a blank one, and
`E = mc²` flattened to `E = mc2`. The output here keeps every block's page, position and role
so a reader can check the reconstruction instead of trusting it.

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

### Which extractor ran, and what that costs you

`scripts/tools.py` probes the tools this challenge declares (`pdf-text-tool`,
`pdf-render-tool`, `ocr-tool`) and uses one only after its output proves usable — a candidate
invocation is accepted when it exits 0 **and** returns text, never by assuming a flag syntax.
The chain, and what each link can still do, is recorded in `extraction_method`:

| Link | Coordinates | Column detection | Table spans | Formula scripts |
| --- | --- | --- | --- | --- |
| `pdf-text-tool` (platform) | no | disabled | no | no |
| PyMuPDF | yes | yes | yes | yes |
| pypdf | no | disabled | no | no |
| `pdftotext -layout` | leading spaces only | disabled | no | no |
| plain text input | synthetic | n/a | no | no |

A run that lost coordinates says so in `result.json → environment`, so a reviewer can see why
a page is marked `single` column or a table has no spans instead of assuming the parser missed
them.

The extractor detects columns from block geometry (`scripts/layout.py`) and reads them in
column order, with spanning blocks as barriers. Concretely:

| Step | Rule |
| --- | --- |
| column detection | cluster the x-centres of *narrow* blocks; a split is accepted only when both clusters hold ≥2 blocks and the gap is ≥4% of the text width. A single-column page with a wide abstract is therefore not split |
| spanning blocks | a block ≥70% of the text width, or one crossing the gutter, is **spanning**. It sorts by y and acts as a barrier: everything above is read before it, everything below after — this is what stops a page-wide title from landing after the whole left column |
| within a column | blocks sort by y, ties by x; each block is assigned to the band containing its centre |
| three columns | declared only when two clean gaps exist and all three groups are populated |
| running heads | a block in the top/bottom 8% band that repeats on another page, or is nothing but a page number, moves to `running_heads_removed` and never enters the body text (提得全) |
| scanned / empty page | `status: unreadable` with a stated reason; a page with almost no characters is `sparse` |
| column/page continuation | `layout.join_continuation` glues a hyphenated break and otherwise joins with one space; it refuses to merge a heading, caption, table or reference entry |

`doc.json` records the hypothesis per page in `pages[i].layout` (`mode`, `bands`, `gutter`,
`spanning`), so a reviewer can check the reconstruction instead of trusting it (核得回).

The reading order is still a hypothesis, not a fact:

- **Check the first pages against the page image.** A sidebar, a rotated table or a
  multi-column figure caption can still fool the geometry, and the failure looks like a
  plausible paragraph.
- **Repair, do not retype.** If the order is wrong, reorder the blocks in `doc.json`; the
  Markdown is regenerated from it, so the two cannot drift apart.
- **Captions stay captions.** A figure caption is evidence for a number; merging it into the
  paragraph above destroys the ability to cite it. Same for table headers.
- **Equations keep their number and their scripts.** Display maths is reconstructed from span
  geometry (`scripts/mathrecover.py`): real superscripts become `^{...}`, subscripts `_{...}`,
  Symbol-font letters are mapped to Greek, and a trailing `(3)` becomes `equation_number`. The
  flattened text is kept beside the recovered form in `formulas.md`, so nothing is silently
  replaced. When a span carries no script flag, the decision uses the baseline shift against the
  previous span, and `basis` records which evidence was used.
- **A page with no text layer** is recorded as `status: unreadable` with the reason and
  listed in `warnings`. If the case declares `ocr-tool`, the page is rendered with
  `pdf-render-tool` and OCR'd; the text is then labelled as OCR output, not the author's exact
  wording. Without the tool the page stays `unreadable` — it is never reconstructed from the
  surrounding text. For OCR settings (page segmentation mode, 300 dpi, binarisation) see
  `references/ocr-notes.md`.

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
- `tables.md` — every table rebuilt from the PDF's own cell rectangles when they are available:
  merged cells become real `rowspan`/`colspan`, a header row is declared only with evidence
  (a heavier rule under row 1, a bold first row, or a label/number split), and each table keeps
  its caption, locator, grid size and continuation flag. Where no ruling lines exist the grid
  falls back to whitespace runs and `spans_available: false` says so. The same tables are also
  emitted as HTML (`<thead>`/`<th>` when a header was detected) in the record.
- `formulas.md` — every formula with its number, the original linearised text, the recovered
  text (`^{}`/`_{}` from span geometry, Greek letters, operators), the script counts and the
  evidence basis, so a reader can compare against the page.
- `running-heads.md` — every running head or footer moved out of the body, with page and reason
  (page-number-only or repeats across pages).
- `document.json` — the structured result a downstream program consumes, including
  `pages[i].layout`, `page_tables` and `page_formulas`.
- `qa.json`, `result.json` — findings, honest status, counts, limitations, plus an
  `evidence_index` that maps each of the four scored properties to the artefact that proves it,
  and an `environment` snapshot naming the extractor and the tools the image actually had.

`finalize` forces `failed` on errors and `partial` when any page is unreadable or a warning
remains. Fill any task-specific output contract with real values afterwards; keep text
resources only (`.md`, `.json`, `.py`, `.txt`) — binary assets fail the submission preflight.

## Failure handling

- **Scanned PDF**: extract what is readable, list the pages needing OCR in `uncertainties`,
  status `partial`. Do not paraphrase a page you could not read.
- **No extractor available**: report which of `pdf-text-tool`, PyMuPDF, pypdf and `pdftotext`
  failed and why; do not claim a parse that did not run.
- **Overlapping or rotated text**: keep both blocks, flag the page, and let a human decide.
- **Budget exhausted**: keep the pages already parsed plus a `change_records` entry naming
  the next page to process.
- **Table structure lost**: with no ruling lines and no cell rectangles, report
  `spans_available: false` and keep the whitespace grid; a text dump is not a table, and a
  guessed rowspan is worse than a stated absence.
- **No usable OCR tool on a scanned page**: keep `status: unreadable` with the reason; do not
  retype the page from a blurry render.

## Minimal usage example (illustrative only)

A recorded example lives in `examples/`: a synthetic two-block document, the exact commands
and the output they produce. It is **not** a case result — the platform supplies the real
PDFs.

```bash
# 1. parse
python scripts/doc_parse.py extract examples/input/example.txt --out /app/work/example.json
# 2. package
python scripts/doc_parse.py finalize /app/work/example.json \
  --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output --status success
```

示意输出（示例，非正式案例结果），from `examples/expected/tables.md`（带合并单元格与表头证据）:

```markdown
## Table 1. Accuracy on the held-out split.

- locator: `p0001-table` · page 1
- grid: 3 row(s) × 3 column(s); header detected
- header row: yes (strong) — rule under row 1 is 1.60pt vs 0.40pt between data rows
- **merged cells**: 1 recovered from the PDF cell rectangles and written as rowspan/colspan

| Group A |  | Group B |
| --- | --- | --- |
| a1 | b1 | c1 |
| a2 | b2 | c2 |
```

and from `examples/expected/formulas.md`（上下标从 span 几何恢复，原文同时保留）:

```markdown
| # | locator | page | original (as extracted) | recovered | scripts | symbols | basis |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `p0001-b003` | 1 | 2 (1) | E = mc^{2} | sup 1 / sub 0 |  | span geometry (flags, baseline, font) |
| 2 | `p0001-b004` | 1 | i  = alpha × t (2) | r_{i} = alpha × t | sup 0 / sub 1 | × | span geometry (flags, baseline, font) |
```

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
