---
name: evidence-anchored-introduction
description: Draft an Introduction and Related Work that is organised by problem and method family rather than by paper, derives the research gap from cited limitations, and maps every contribution to the figure/table/result that supports it — with a machine-checkable claim ledger. Use for 引言写作、相关工作、研究背景、研究空白、贡献表述、引用覆盖、introduction and related work drafting or repair. Not for writing sections that need no prior-work evidence.
compatibility: Python 3.10+ standard library; works offline with a citation library in JSON or BibTeX.
---

# Evidence-anchored introduction and related work

Reviewers reject two shapes of introduction: the “recent years have attracted wide
attention” opening, and a related-work section that walks paper by paper. Both are
avoidable if the structure comes from the argument and every claim carries a locator.

## 1. Fix the contract

1. Read `/input/case.json`, `/input/task.md`, and the material in
   `environment/resources.yaml` (resolve against that manifest).
2. Extract: `case_id`, the target venue and genre, language, citation style, word limit,
   which prior works must be covered, and every `output_contract` field.
3. Work in `/app/work`; final files go to `/app/output`.

Read the actual prior-work material you were given (abstracts, full texts, a library
export). Do not describe a cited paper from its title alone — that is how misattributed
claims get into an introduction.

## 2. Plan before drafting

Write the plan into `/app/work/intro.json` first; the text goes inside it.

```json
{
  "case_id": "from case.json",
  "title": "paper or section title",
  "blocks": {
    "background": {
      "text": "The concrete problem, the setting it appears in, and the constraint that makes it hard [1].",
      "claims": [
        {"id": "b1", "text": "prior method fails when n < 30 [1]", "cites": ["1"],
         "evidence_type": "direct", "locator": "Sec. 2, p. 3", "quote": "unstable for n < 30"}
      ]
    },
    "related_work": {
      "text": "Grouped comparison in prose, citing the groups rather than listing papers.",
      "groups": [
        {"name": "Family 1: kernel methods", "works": ["1", "2"],
         "dimension": "sample size and runtime", "tradeoff": "accurate on small n, quadratic memory"}
      ],
      "claims": [{"id": "r1", "text": "two families [1][2]", "cites": ["1", "2"],
                  "evidence_type": "review", "locator": "Sec. 3 of the review"}]
    },
    "gap": {
      "text": "Neither family tests the small-sample setting, so X remains open.",
      "derived_from": ["1", "2"],
      "claims": [{"id": "g1", "text": "no small-sample evaluation [1]", "cites": ["1"],
                  "evidence_type": "direct", "locator": "Table 4", "quote": "all experiments use n > 100"}]
    },
    "contributions": {
      "text": "We contribute a benchmark and an analysis of failure modes.",
      "items": [
        {"id": "C1", "text": "A small-sample benchmark covering three domains.",
         "support": [{"kind": "table", "locator": "Table 1"}]}
      ]
    }
  },
  "uncertainties": [], "limitations": [], "change_records": []
}
```

Rules that make the draft defensible:

- **Background states a problem, not a trend.** “Method X fails when the sample is small
  [1]” is a background; “this topic has attracted much attention” is filler and is flagged.
- **Related work is grouped and compared**, on explicit dimensions (problem setting, data,
  evaluation, cost). Each group says what the trade-off is. One paragraph per paper is a
  list, not a review.
- **The gap is derived, not asserted.** `derived_from` names the works whose limitation
  produces it, and the claim quotes the limitation. If you cannot quote it, you do not yet
  have a gap — you have a hypothesis, so mark it `author_judgment`.
- **Contributions map to evidence.** Each item carries `support` with a real locator
  (figure, table, section, result, dataset, code). A contribution with no support is either
  not a contribution yet or belongs in Future Work.
- **Scope your claims.** Avoid `first`, `novel`, `significantly better` unless the case
  material proves it; say "in our evaluated setting" instead. The checker flags unsupported
  absolutes.
- **Do not invent references.** Citation keys must exist in the supplied library; if a work
  you want to cite is missing, say so in `uncertainties` rather than adding an entry.
- Keep the ledger and the prose in sync: if you rewrite a sentence, update its claim entry.
  Where an inline marker is used, cite in place (`[1]`, `\cite{a}`) so the checker can see it.

## 3. Check

```bash
python /skills/weekly-skill/scripts/intro_check.py check \
  /app/work/intro.json --library /app/work/library.json --out /app/work/qa.json
```

Use this skill's real install path. Errors: a missing or empty block, a direct claim with
no locator, a contribution with no support or support with no locator, a citation key that
is not in the library, an invalid evidence type, a gap with no `derived_from`.
Warnings: boilerplate openings, a block that cites nothing, a direct claim with no quote,
an overclaimed gap or contribution.

`python .../intro_check.py selftest` proves the checker still catches a missing locator, an
unsupported contribution, an unknown key, boilerplate, and an underived gap.

## 4. Package

```bash
python /skills/weekly-skill/scripts/intro_check.py finalize \
  /app/work/intro.json --library /app/work/library.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `introduction.md` — the section, with the group-comparison table and the
  contribution-to-evidence map.
- `evidence-map.md` — claim | citation | evidence type | locator | quote.
- `intro.json`, `qa.json`, `result.json` — ledger, findings, honest status.

`finalize` forces `failed` on errors, `partial` on warnings. Fill any task-specific output
contract with real values afterwards.

## Failure handling

- **No library supplied**: build a key→metadata list from whatever the case provides, keep
  it in `library.json`, and state in `result.json` that citation verification was limited to
  the supplied set.
- **A required prior work is missing from the material**: write the sentence with a
  `[待补：key]` placeholder, list it in `uncertainties`, status `partial`. Never fabricate
  authors or years.
- **Two sources disagree** about a prior result: report both with their locators; do not
  pick one silently.
- **Word limit reached before all blocks**: keep background, gap and contributions; move the
  fuller related-work grouping into an appendix and say so.
- **Task asks for claims the material does not support**: refuse that sentence and explain
  what evidence would be needed.

## Minimal example (illustrative only)

Input: “给这篇论文写引言和相关工作，要求工作空白出自已引文献的局限，贡献能对上图表。”

Fill `intro.json` → `check` (0 errors) → `finalize`. Rendered fragment:

```markdown
## 4. Contributions

| # | Contribution | Supported by |
| --- | --- | --- |
| C1 | A small-sample benchmark | table: Table 1 |
```

Illustrative only; not a formal case result. No sample paper, review or answer key is
bundled with this skill.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
