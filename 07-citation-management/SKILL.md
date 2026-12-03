---
name: citation-integrity-manager
description: Manage references in a real manuscript — renumber in-text citations by first appearance, rebuild the reference list to match, detect duplicate entries by DOI or normalised title, convert between BibTeX/JSON and GB/T 7714 or APA, and report uncited or unresolvable entries instead of inventing metadata. Use for 参考文献、引用管理、编号重排、文献去重、格式转换、正文与文献表一致性检查. Not for fabricating citations or resolving DOIs (no network here).
compatibility: Python 3.10+ standard library; works offline by design.
---

# Citation integrity manager

Two failures matter here: a citation that points at nothing, and a reference list that
silently drifts out of step with the text. Both are caught mechanically, so use the
checker rather than trusting a read-through.

## 1. Establish the contract

1. Read `/input/case.json`, `/input/task.md`, and the material in
   `environment/resources.yaml` (resolve against that manifest). The manuscript and the
   bibliography are the ground truth — never reconstruct an entry from memory.
2. Take from the task: `case_id`, manuscript path, library path, target style and version,
   citation form (numeric / author–year / footnote), whether the reference list is to be
   regenerated, and every `output_contract` field.
3. Work in `/app/work`; final files to `/app/output`.

## 2. Parse the library

```bash
python /skills/weekly-skill/scripts/citations.py parse refs.bib --out /app/work/library.json
```

Use this skill's real install path. `.bib` and a JSON `{"entries": [...]}` form are both
accepted; each entry keeps `key, type, title, authors, year, journal, volume, issue, pages,
doi, url, publisher, language`.

If the library is a database export (RIS/EndNote/CNKI), convert it to that JSON shape first
and keep the original file untouched so a reviewer can compare. Never fill a missing field
by guessing: a missing DOI is reported as `no_identifier`, not patched from a similar title.

## 3. Locate every citation

```bash
python /skills/weekly-skill/scripts/citations.py scan manuscript.md \
  --library /app/work/library.json --out /app/work/citations.json
```

It recognises `[1]`, `[1–3]`, `[1,4]`, `\cite{a,b}`, `\citep[...]{a}` and `(Author, 2020)`.
The result records, per occurrence, its offset and resolved key; it also lists
`unresolved` markers (a citation pointing at nothing) and `uncited` entries (a library
entry the text never uses), plus the first-appearance order and the new numbering.

Read the `unresolved` list before doing anything else: either the manuscript's numbering
assumed a different reference order, or the entry genuinely is missing. Decide which, and
say which it was.

## 4. Renumber, deduplicate, reformat

```bash
python /skills/weekly-skill/scripts/citations.py apply manuscript.md \
  --map /app/work/citations.json --library /app/work/library.json \
  --style gbt7714 --outdir /app/output
```

- **Renumbering follows first appearance**, which is what numeric styles require. Insert
  a citation in the middle and every later number shifts — the script does that for both
  the in-text markers and the list, so they cannot diverge.
- **Duplicates** are detected by identical DOI, else by normalised title. Each merge is
  reported with the basis (`same DOI` / `same normalised title`) so a reviewer can reject
  a wrong merge. Two different papers by the same author in the same year are *not*
  duplicates — do not merge on author+year alone.
- **Styles**: `gbt7714` (Chinese sequential style, `[J]` type marker, `等` for four or more
  authors) and `apa` (author–year, italic journal, DOI link). `numeric` keeps a plain list.
  If the task asks for another style, add it in `format_entry` rather than hand-editing the
  output, so the change is reproducible.
- **Output**: `manuscript.md` (text plus a rebuilt `## References`), `references.md`,
  `citation-map.json` (the mapping and evidence), `library.json`, `qa.json`.
- Keep the original manuscript untouched; editing in place destroys the audit trail.

## 5. Check the result

```bash
python /skills/weekly-skill/scripts/citations.py check /app/output/manuscript.md \
  --map /app/work/citations.json --library /app/work/library.json --out /app/work/qa.json
```

Errors: an in-text marker with no library entry, a missing title/author/year, a non-year
`year`, in-text numbers that are not continuous `1..N`, reference-list numbering with gaps,
and markers with no list entry.
Warnings: an uncited entry, a duplicate, a missing DOI/URL, a malformed DOI, and list
entries that are never cited.

`python .../citations.py selftest` proves the checker still catches broken list numbering,
an unresolved marker, a DOI duplicate, and APA formatting. Synthetic entries only.

**What this cannot do**: verify that a DOI resolves, that a quoted paper says what the
sentence claims, or that an entry is not fabricated wholesale with a plausible DOI. Those
need a database lookup or a human. Say so in `result.json` instead of implying verification.

## 6. Report

Write `result.json` with: `case_id`; honest `status` (`success` needs zero errors and no
unresolved items); counts (occurrences, renumbered, merged duplicates, uncited); the style
and its version; `sources` (manuscript + library with hashes); `uncertainties` (every
unresolved marker, every suspected fabricated or mismatched entry); `change_records` (each
renumber or merge, with its basis).

## Failure handling

- **Library entry missing for a cited work**: leave the marker unchanged, list it in
  `uncertainties` with the sentence it appears in, status `partial`. Do not create an entry.
- **Two entries look like the same paper but differ in year or pages**: report the
  difference and keep both; the merge needs a human decision.
- **Manuscript uses author–year but the task wants numeric**: convert only after resolving
  every author–year marker; unresolved ones stay and are reported.
- **Malformed bibliography (unclosed braces, mixed encodings)**: report the parse failure
  and the offset; do not silently drop entries.
- **Task asks to add references you cannot verify**: refuse that part explicitly — inventing
  a citation is worse than a missing one.

## Minimal example (illustrative only)

Input: “把这篇稿子的引用按出现顺序重排，合并重复文献，改成 GB/T 7714。”

`parse refs.bib` → `scan manuscript.md` (0 unresolved) → `apply --style gbt7714` → `check`
(0 errors). Resulting text:

```markdown
The first study reported a gain [1], later extended [2].

## References

[1] Carol Coder. A synthetic second study[J]. Journal of Fixtures, 2021. DOI: 10.1000/b.
```

Illustrative entries invented for this example; not a formal case result. No reference
database, answer key or third-party style file is bundled.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
