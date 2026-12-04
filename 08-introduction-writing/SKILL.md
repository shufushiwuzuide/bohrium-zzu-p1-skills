---
name: evidence-anchored-introduction
description: Draft an Introduction and Related Work that is organised by problem and method family rather than by paper, derives the research gap from cited limitations, and maps every contribution to the figure/table/result that supports it — with a machine-checkable claim ledger. Use for 引言写作、相关工作、研究背景、研究空白、贡献表述、引用覆盖、introduction and related work drafting or repair. Not for writing sections that need no prior-work evidence.
compatibility: Python 3.10+ standard library; works offline. The citation library may be JSON, BibTeX, a directory, or text/PDF excerpts; a PDF without a text layer is reported as unread rather than summarised.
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
         "dimension": "sample size and runtime", "tradeoff": "accurate on small n, quadratic memory",
         "notes": [
           {"key": "1", "conclusion": "stable only above 30 cases",
            "condition": "dense features, single domain",
            "limitation": "no test below 30 cases", "locator": "Sec. 2"},
           {"key": "2", "conclusion": "accurate on large samples", "condition": "n > 100",
            "limitation": "quadratic memory", "locator": "Table 2"}]}
      ],
      "claims": [{"id": "r1", "text": "two families [1][2]", "cites": ["1", "2"],
                  "evidence_type": "review", "locator": "Sec. 3 of the review"}]
    },
    "gap": {
      "text": "Neither family tests the small-sample setting, so X remains open.",
      "derived_from": ["1", "2"],
      "claims": [{"id": "g1", "text": "no small-sample evaluation [1]", "cites": ["1"],
                  "evidence_type": "direct", "locator": "Table 4", "quote": "all experiments use n > 100"},
                 {"id": "g2", "text": "in our view this regime matters most in practice",
                  "cites": [], "evidence_type": "author_judgment"}]
    },
    "contributions": {
      "text": "We contribute a benchmark and an analysis of failure modes.",
      "items": [
        {"id": "C1", "text": "A small-sample benchmark covering three domains.",
         "addresses": ["g1"], "support": [{"kind": "table", "locator": "Table 1"}]}
      ]
    }
  },
  "available_artifacts": ["Table 1", "Fig. 2", "Sec. 4"],
  "uncertainties": [], "limitations": [], "change_records": []
}
```

Rules that make the draft defensible:

- **Related work is grouped and compared**, on explicit dimensions (problem setting, data,
  evaluation, cost). Each group says what the trade-off is. One paragraph per paper is a
  list, not a review. The checker requires, per group, `works` (at least two), a
  `dimension` and a `tradeoff`, and it fails when a work appears in two groups, when a group's
  key is never named in the prose, or when every group shares one dimension (a sign of
  chronological organisation).
- **每篇工作都要转述到**: every work listed in a group needs a `notes` entry with its
  `conclusion`, the `condition` it holds under, its `limitation`, and a `locator` in the
  cited work. A group of keys with no transcription is a list of citations, not a review.
  A note whose wording repeats the source abstract is reported as `note_copied_from_abstract`
  — paraphrase in your own sentence, keep the numbers.
- **Background states a problem, not a trend.** “Method X fails when the sample is small
  [1]” is a background; “this topic has attracted much attention” is flagged as
  `background_is_trend_phrase`, and a background with no stated problem is flagged as
  `background_without_problem`. It also needs at least two cited works and one concrete
  constraint or number, otherwise it cannot carry a research line.
- **The gap is derived, not asserted.** `derived_from` names the works whose limitation
  produces it, and the claim quotes the limitation. Those works must already have been
  introduced in the background or related work, or the reader cannot follow the derivation.
  If you cannot quote it, you do not yet have a gap — you have a hypothesis, so mark it
  `author_judgment`, and say so in the sentence (`we argue` / `我们认为`) or the checker
  reports `author_judgment_not_marked`.
- **Contributions map to evidence.** Each item carries `support` with a real locator
  (figure, table, section, result, dataset, code) and `addresses` naming the gap claim it
  answers. A contribution with no support is either not a contribution yet or belongs in
  Future Work. Two contributions pointing at the same single artefact are reported as
  `duplicate_contribution_support` — that is usually one contribution split in two.
  When the case tells you which figures/tables this paper actually has, put them in
  `available_artifacts`; every contribution locator is then resolved against that list and an
  invented `Table 9` is an error.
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

`--library` accepts whatever the case actually supplies, so the material does not have to be
converted by hand first (`scripts/library.py`):

| Input | Read as |
| --- | --- |
| `.json` | the ledger-shaped list already used |
| `.bib` / `.bibtex` | `@type{key, field = {...}}`, fields lowercased; `author`, `year`, `title`, `journal`/`booktitle`/`publisher`, `abstract`, `doi` |
| directory | every `.bib`/`.json`/`.txt`/`.pdf` inside it |
| `.txt` / `.md` | first line is the title, the rest is the abstract |
| `.pdf` | text layer via PyMuPDF, else `pdftotext`; if neither is available the work is listed as `pdf:unread` and reported, not summarised from its filename |

What could not be parsed appears as `library_source_unreadable` and in `result.json` →
`library.unreadable`, because a short library that looks complete is worse than a short library
that says it is short.

Use this skill's real install path. Errors: a missing or empty block, a direct claim with
no locator, a contribution with no support or support with no locator, a citation key that
is not in the library, an invalid evidence type, a gap with no `derived_from`, a group work
with no note, and a contribution locator that is not in `available_artifacts`.
Warnings: boilerplate openings, a block that cites nothing, a direct claim with no quote,
an overclaimed gap or contribution, a note missing condition or limitation, a note copied
from the abstract, a background with fewer than two cites or no constraint, a gap derived
from a work never introduced earlier, contributions that answer no gap claim, a universal
quantifier without a scope, an unmarked author judgement, and no work from the recent window
of the supplied library being cited.

### 事实与来源映射 — the paragraph and the ledger must agree

A perfect ledger beside a paragraph that says something else is the failure this check exists
for. `scripts/trace.py` compares the two in both directions and names the block:

| Code | What it catches |
| --- | --- |
| `number_not_ledgered` | `3.2%` appears in the prose but in no claim, note or contribution of that block — its source cannot be traced |
| `marker_without_claim` | `[chen2019]` is cited in the prose but no claim carries it |
| `claim_not_rendered` | the claim is in the ledger but most of its content is gone from the paragraph |
| `claim_cite_not_in_prose` | the claim cites a key the paragraph never marks, so the reader cannot find it |
| `unresolved_placeholder` | the prose still contains `[待补：key]` — honest, but must be reported |
| `judgement_phrase_without_claim` | the prose says “we argue” but no claim is recorded as `author_judgment` |

Rewording is expected, so `claim_not_rendered` uses content-word coverage rather than a substring
test: a claim whose nouns and numbers survive is carried by the paragraph.

### 引用元数据 — 作者、年份、来源

Metadata is half of “引用覆盖与元数据是否经得起逐条核对”. `check_library` reports
`metadata_missing_authors`, `metadata_missing_year`, `metadata_year_not_a_year`,
`duplicate_library_key` (error — the bibliography would not resolve deterministically),
`metadata_missing_venue` (info, fine for preprints) and `citation_style_mixed` when a draft uses
`[1]`, `[chen2019]` and `\cite{}` in different blocks.

`python .../intro_check.py selftest` proves the checker still catches a missing locator, an
unsupported contribution, an unknown key, boilerplate, an underived gap, per-work note
completeness, abstract copying, background depth, gap continuity, the contribution-gap
link, a fictional artefact, an unbounded scope, an unmarked judgement, stale coverage, a
`must_cite` work that was skipped, an untraced number, an orphan marker, a stale claim,
broken citation metadata and an artefact named but absent.

## Minimal example (full, runnable)

`examples/` contains a five-work synthetic library (four with abstracts and one without, so the
metadata check has something real to report; one `must_cite`), a
complete ledger, and the produced files — including the one warning it honestly leaves in.
See `examples/README.md`.

## 4. Package

```bash
python /skills/weekly-skill/scripts/intro_check.py finalize \
  /app/work/intro.json --library /app/work/library.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `introduction.md` — the section, with the group-comparison table and the
  contribution-to-evidence map.
- `evidence-map.md` — claim | citation | evidence type | locator | quote.
- `trace.md` — block | claim | statement | cites | type | locator | in prose | marker. The two
  right-hand columns catch a record and a paragraph drifting apart.
- `human-review.md` — the assertions the tool cannot verify (`author_judgment` claims), open
  placeholders, open findings, and the three decisions that stay editorial.
- `intro.json`, `qa.json`, `result.json` — ledger, findings, honest status, plus an
  `evidence_index` mapping each of the four scored questions to the file that answers it.

`finalize` forces `failed` on errors, `partial` on warnings. Fill any task-specific output
contract with real values afterwards.

## Failure handling

- **No library supplied**: build a key→metadata list from whatever the case provides, keep
  it in `library.json`, and state in `result.json` that citation verification was limited to
  the supplied set. `.bib` files can be passed directly — `--library refs.bib`.
- **Full texts supplied as PDFs**: pass the directory or the file; a PDF without a text layer
  is listed but marked `pdf:unread`, so the draft cannot claim to have read it.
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

Scripts in this bundle:

```
scripts/intro_check.py  check / finalize / selftest
scripts/coverage.py     grouping, coverage, comparison
scripts/argument.py     per-work notes, gap continuity, artefacts, recency, scope
scripts/trace.py        prose-to-ledger alignment, citation metadata, human-review list
scripts/library.py      citation library from JSON / BibTeX / directory / PDF
```

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
