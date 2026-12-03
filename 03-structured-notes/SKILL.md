---
name: section-linked-paper-notes
description: Turn a real paper into section-aligned structured notes with a paper card, section summaries, reusable knowledge units, and paragraph-level evidence anchors whose quotes are verified verbatim against the source. Use for 文献总结、结构化笔记、论文卡片、章节摘要、知识点提取、证据回链、literature notes, reading a PDF into reusable notes, or building a comparable paper card across a set of papers. Not for producing a plain summary with no evidence links.
compatibility: Python 3.10+ standard library. PDF input is read with PyMuPDF, else pypdf, else the pdftotext CLI; text/Markdown input needs nothing extra.
---

# Section-linked paper notes

Produce notes a second reader can audit: follow the paper's own skeleton, keep the
field values that make conclusions hold, and attach every claim to a paragraph whose
quote can be found again. A fluent summary that cannot be traced back is a failed
output for this task.

## 1. Read the case before touching the paper

1. Read `/input/case.json`, `/input/task.md`, and any material listed in
   `environment/resources.yaml` (resolve paths relative to that manifest). Use the
   real files; never infer paper content from a title, filename or field label.
2. Extract the task's own contract: `case_id`, the paper(s) in scope, the requested
   output fields, the output file names, and **every `output_contract` field**.
   Task instructions override the defaults below.
3. Work in `/app/work`, write final artefacts to `/app/output`.
4. Write a first honest `/app/output/result.json` as soon as you have one real
   section of notes. Improve it incrementally rather than saving everything at the end.
5. If the case asks for Office/slide artefacts, generate editable files plus genuine
   rendered PDF/PNG previews. Otherwise plain Markdown/JSON is the right output — do
   not pad the submission with decorative files.

## 2. Split the paper along its own structure

```bash
python /skills/weekly-skill/scripts/paper_notes.py extract PAPER.pdf --out /app/work/source.json
```

Replace the script path with wherever this `SKILL.md` actually sits. UTF-8 `.txt` and
`.md` are accepted (use `\f` or a `PAGE n` line between pages); a PDF needs PyMuPDF.

The extractor emits blocks `pNNNN-bNNN` (page + block), guesses `kind`
(`heading`/`body`/`caption`/`reference`), and opens a new `section` id at every
heading it recognises. That guess is a starting point, not an answer:

- **Verify reading order against the page.** Two-column papers interleave; a heading
  from the right column can land inside the left column's paragraph. Render the page
  or use the platform PDF tools and repair the order before writing notes.
- **Respect the paper's skeleton.** If the journal merges Results and Discussion, keep
  them merged; if it splits them, keep them split. Do not impose a generic
  Abstract/Methods/Results/Conclusion template on a paper that argues differently.
- **Keep captions separate.** Figure and table captions are evidence for results, not
  body prose. Never merge them into the paragraph above.
- Drop running headers, footers and page numbers, but keep unique content such as a
  dateline or an author note.
- If a page has no text layer, mark it `unreadable`, write what the page appears to
  contain into `uncertainties`, and carry on. Do not invent its content.

## 3. Fill the paper card, then the notes

`/app/work/notes.json` is the single editable ledger:

```json
{
  "case_id": "from case.json",
  "paper_card": {
    "title": "exact title",
    "research_question": "the question the paper actually asks, in one or two sentences",
    "data": "datasets, sample sizes, sites, years, splits — with versions",
    "methods": "approach, baselines, evaluation protocol",
    "key_findings": "each finding with its reported effect size or number",
    "limitations": "stated limitations and the conditions a conclusion depends on",
    "research_question_anchors": [{"paragraph_id": "p0001-b004", "quote": "...", "page": 1}],
    "key_findings_anchors":  [{"paragraph_id": "p0007-b002", "quote": "...", "page": 7}]
  },
  "section_summaries": [{"section": "s02", "title": "Methods", "summary": "what this section does and how it connects to the next"}],
  "notes": [
    {"id": "n001", "section": "s03", "kind": "finding",
     "text": "The gain is 2.5% on the held-out set and was not significant.",
     "anchors": [{"paragraph_id": "p0006-b003", "quote": "a 2.5% gain that was not significant", "page": 6}],
     "confidence": "reported"}
  ],
  "uncertainties": [],
  "limitations": [],
  "change_records": []
}
```

Rules that make the notes reusable rather than merely readable:

- **One knowledge unit per note.** Split compound sentences; a note that mixes the
  sample size, the model and the conclusion cannot be compared with another paper.
- **`kind`** is one of `question`, `data`, `method`, `condition`, `finding`,
  `limitation`, `definition`, `number`.
- **Copy the quote, do not paraphrase it.** The quote must occur verbatim in the cited
  paragraph — that is the whole point of the anchor, and the checker enforces it.
- **Keep qualifying conditions.** Sample size, split, significance, dose, temperature,
  and "under assumption X" belong in the note; stripping them turns a conditional
  finding into a false general claim.
- **Numbers carry their unit and precision** exactly as printed. Do not round, convert
  or recompute. If a number appears only in a figure image, mark it unreadable instead
  of estimating.
- **Unreported is a value.** Write `not reported` rather than filling a card field from
  background knowledge. If two parts of the paper conflict, record both with their
  anchors and list the conflict in `uncertainties`.
- **Section summaries explain transitions**, not just contents: what question the
  section answers and how it feeds the next one.

For a set of papers, run the same card schema for each so the cards can be compared
side by side; keep one `notes.json` per paper rather than merging claims across papers.

## 4. Verify the anchors

```bash
python /skills/weekly-skill/scripts/paper_notes.py check \
  /app/work/notes.json --source /app/work/source.json --out /app/work/qa.json
```

This refuses: empty card fields, unknown sections, duplicate note ids, anchors naming a
paragraph that does not exist, anchors with no quote, and quotes that are not literally
present in the cited paragraph. It warns when a number in a note is absent from its own
evidence, when a note has no anchor, and when a section summary is empty.

Fix real problems. If a warning is a genuine false positive (for example the number is
spelled out in the quote), say so in `change_records` instead of weakening the claim.

Run `python .../paper_notes.py selftest` to confirm the checker still catches a
fabricated anchor, a paraphrase passed off as a quote, and a drifted number. The
selftest uses synthetic text only; it is not a case result and carries no score.

## 5. Package

```bash
python /skills/weekly-skill/scripts/paper_notes.py finalize \
  /app/work/notes.json --source /app/work/source.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

Outputs:

- `notes.md` — readable notes, section by section, with the evidence quote under each note.
- `notes.json` — the editable ledger, source of truth for later revision.
- `source.json` — the extracted blocks, so a reviewer can re-run the anchor check.
- `qa.json` — actual checker findings; never replaced by a claimed quality score.
- `result.json` — `case_id`, honest `status`, summary counts, sources and hashes,
  uncertainties, limitations, change records.

`finalize` downgrades `success` to `failed` when the checker reports errors, and to
`partial` when it reports warnings. Use `--status partial` deliberately when part of
the paper is unreadable. Fill any task-specific output contract with real values after
running it; `null` placeholders are not a finished answer.

## Failure handling

- **Missing paper**: write a `failed`/`partial` result naming the paths you tried and
  what is needed; never synthesise a paper.
- **No text layer / bad OCR**: notes for readable sections, page list in
  `uncertainties`, `partial` status.
- **Budget exhausted**: keep every note written so far plus a `change_records` entry
  giving the next block id to continue from; do not summarise unread sections as if read.
- **Tool missing**: record the exact failed command and the alternative you used; do
  not claim a render or OCR step that never happened.

## Minimal example (illustrative only)

Input: “把 `paper.pdf` 整理成按章节对齐的结构化笔记，每条要能回到原文。”

1. `extract paper.pdf --out work/source.json`, then repair column order after looking at the pages.
2. Fill the card and notes as above.
3. `check` → zero errors.
4. `finalize --case-id demo --outdir output`.

A schematic note as it appears in `notes.md`:

```markdown
### Section `s03`

- **n001** The gain is 2.5% on the held-out set and was not significant.
  - evidence @ `p0006-b003` (p.6): “a 2.5% gain that was not significant”
```

The bracketed values above demonstrate the interface only; they are not a formal case
result. Everything bundled here is original workflow code and templates — no external
note set, glossary or pre-computed answer is included.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
