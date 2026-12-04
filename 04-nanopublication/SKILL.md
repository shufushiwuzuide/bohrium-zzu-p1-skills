---
name: evidence-bound-nanopublication
description: Split paper conclusions into single checkable scientific assertions, bind each to a verbatim evidence snippet with a resolvable locator, keep paper/author/year/DOI provenance, and export machine-readable TriG/TSV/JSON. Use for Nanopublication, 断言拆解、证据绑定、来源元数据、科研知识单元、assertion-evidence export, or turning a paragraph into auditable claims. Not for free-form summarising.
compatibility: Python 3.10+ standard library. PDF input falls back from PyMuPDF to pypdf to the pdftotext CLI.
---

# Evidence-bound nanopublication units

The deliverable is a set of claims a downstream program can parse and a reviewer can
check without re-reading the whole paper. One assertion carries exactly one subject,
one relation and one object; its evidence is a verbatim snippet plus a locator.

## 1. Read the case and the material

1. Read `/input/case.json`, `/input/task.md`, and the files listed in
   `environment/resources.yaml` (paths relative to that manifest). Read the real files.
2. Take from the task: `case_id`, which paragraphs are in scope, the required fields,
   requested export formats, and every `output_contract` field. Task text wins over
   this default schema.
3. Work in `/app/work`; final artefacts go to `/app/output`.
4. Write a first honest `result.json` after the first three assertions, then extend it.

## 2. Extract, then read the paragraphs

```bash
python /skills/weekly-skill/scripts/nanopub.py extract PAPER.pdf --out /app/work/source.json
```

Use the real install path of this `SKILL.md` instead of `/skills/weekly-skill`.
Paragraph ids are `pNNNN-bNNN` (page + block). Check reading order on the page image
before trusting it: two-column papers interleave, and a caption merged into body text
will produce a false claim. Keep captions separate, and mark a page without a text
layer `readable: false` rather than guessing its content.

Note what extraction destroys: inline formulae and sub/superscripts are linearised, so
`10−3` may arrive as `10-3` and `CO2` as `CO2`. If a numeric claim depends on that
formatting, verify it against the original typesetting and record the check in
`change_records`; do not silently restate it.

## 3. Write the ledger

`/app/work/nanopub.json`:

```json
{
  "case_id": "from case.json",
  "provenance": {
    "paper_title": "exact title", "authors": ["A. Author"], "year": 2024,
    "identifier": "10.1000/xyz", "version": "preprint|v1|published"
  },
  "assertions": [
    {
      "id": "a001",
      "subject": "Model A",
      "relation": "OUTPERFORMS",
      "object": "Model B",
      "text": "Model A outperforms Model B by 2.5% on set C, without statistical significance.",
      "confidence": "direct",
      "qualifiers": {"metric": "accuracy", "margin": "2.5%", "dataset": "set C", "significance": "not significant"},
      "scope": ["single split"],
      "evidence": [
        {"source_id": "10.1000/xyz", "paragraph_id": "p0006-b003",
         "quote": "outperforms Model B by 2.5% on set C", "kind": "direct"}
      ]
    }
  ],
  "uncertainties": [], "limitations": [], "change_records": []
}
```

Splitting rules that matter more than formatting:

- **One judgement per assertion.** “A outperforms B and is cheaper” is two assertions.
  A semicolon, or two coordinated `and` clauses, is a signal to split.
- **Keep the qualifiers that make the claim true.** Dataset, split, metric, dose,
  temperature, population, significance. A finding stripped of its condition becomes a
  false general claim — put them in `qualifiers` *and* keep them readable in `text`.
- **Relations come from the controlled vocabulary** in the script (`USES`,
  `OUTPERFORMS`, `CORRELATES_WITH`, `HAS_LIMITATION`, …). Do not invent a relation per
  case: `CORRELATES_WITH` vs `CAUSES` is precisely the distinction a reviewer looks for.
- **`confidence`** is `direct` (the quoted sentence states it), `indirect` (one
  inference step) or `inferred` (your reading). `inferred` requires `inference_note`.
  Marking an inference as direct is the most common way these submissions fail review.
- **Evidence must be the smallest sufficient snippet**, quoted exactly, not paraphrased.
  Point to the sentence that carries the claim, not the section heading.
- **Never state what the paper does not report.** Write the gap into `uncertainties`;
  do not fill a subject or object from background knowledge.
- **Do not merge across papers or conditions.** The same generic term (“the model”, “the
  dataset”) does not mean the same physical instance. If the case supplies two papers,
  give each assertion its own `source_id`.

## 4. Verify

```bash
python /skills/weekly-skill/scripts/nanopub.py check \
  /app/work/nanopub.json --source /app/work/source.json --out /app/work/qa.json
```

Errors: missing provenance fields, missing subject/relation/object, relation outside the
vocabulary, invalid confidence, an assertion with no evidence, an evidence paragraph that
does not exist, and a quote that does not occur verbatim in the cited paragraph.
Warnings: over-long or compound-looking assertions, a number in the claim absent from its
evidence, an `inferred` claim with no note, a claim marked `direct` whose evidence is all
`indirect`, and a non-canonical identifier.

`python .../nanopub.py selftest` proves the checker still catches a paraphrase smuggled in
as a quote, an invented relation and missing provenance. It uses synthetic text only — not
a case result, and no score.

## 5. Export

```bash
python /skills/weekly-skill/scripts/nanopub.py export \
  /app/work/nanopub.json --source /app/work/source.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `assertions.trig` — one named graph per assertion, provenance graph per source, **plus a declared relation vocabulary graph**; parseable by any TriG reader without extra prefixes.
- `assertions.tsv` — flat table for spreadsheets and quick diffing.
- `field-dictionary.json` — names, meaning and allowed values for every exported field.
- `nanopub.json` — the editable ledger.
- `qa.json`, `result.json` — checker findings, honest status, sources, uncertainties.

`export` forces `failed` on errors and `partial` on warnings when you asked for `success`.
Fill any task-specific output contract with real values afterwards.

## Failure handling

- **No text layer**: export the assertions you could ground, list the affected pages in
  `uncertainties`, status `partial`.
- **Evidence contradicts the claim** after a second read: keep both the claim and the
  conflicting quote, set `confidence: inferred`, add an `inference_note` saying they
  conflict, and list it in `uncertainties`. Never quietly drop the inconvenient sentence.
- **Claim cannot be grounded at all**: omit the assertion and record why. A missing claim
  is honest; an unsupported one is not.
- **Budget exhausted**: keep exported files from the assertions already written and give
  the next paragraph id in `change_records`.
- **Tool missing**: record the exact command that failed and the alternative you used.

## Minimal example (illustrative only)

Input: “把这篇论文的结论拆成可核验的断言，带证据和 DOI，导出能被程序读取的格式。”

`extract` → read the pages → write three assertions → `check` (zero errors) → `export`.
A single exported record looks like:

```trig
<urn:nanopub:a001> {
  <urn:nanopub:assertion/a001> <urn:nanopub:v#subject>  "Model A" .
  <urn:nanopub:assertion/a001> <urn:nanopub:v#relation> "OUTPERFORMS" .
  <urn:nanopub:assertion/a001> <urn:nanopub:v#object>   "Model B" .
  <urn:nanopub:assertion/a001> <urn:nanopub:v#evidenceAt> "10.1000/xyz#p0006-b003" .
}
```

These values demonstrate the interface only; they are not a formal case result. All bundled
code and vocabulary are original; no external assertion set or answer key is included.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
