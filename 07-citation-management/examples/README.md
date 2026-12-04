Minimal call example — citation management on a RIS export, all text synthetic

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Every sentence and record here is SYNTHETIC. Nothing comes from an official case, and no
score is implied.

## Input

`input/library-ris.txt` — a RIS export with three records (`.txt` because the submission
preflight only accepts text resources; the parser sniffs the format from the content, not the
suffix):
| record | content | the point |
| --- | --- | --- |
| 1 | Zhang, *A 12% yield gain…*, DOI `10.1000/fixture-a` | the real entry |
| 2 | Li, *Medieval poetry and its metre* | cited for something unrelated to the numbers |
| 3 | Zhang, *A 12 percent yield gain…*, same DOI | a duplicate that a second database export produced |

`input/manuscript.md` — three body paragraphs plus a reference list:
1. two claims, with the only marker at the end of the second sentence → 挂得对 problem;
2. a marker on a sentence making no claim → informational finding;
3. a numeric result with no source at all → 无源论断.

## Commands

    python scripts/citations.py parse  examples/input/library-ris.txt --out /app/work/library.json
    python scripts/citations.py scan   examples/input/manuscript.md \
        --library /app/work/library.json --out /app/work/citations.json
    python scripts/citations.py apply  examples/input/manuscript.md \
        --map /app/work/citations.json --library /app/work/library.json \
        --style gbt7714 --outdir /app/work/example-output
    python scripts/citations.py check  /app/work/example-output/manuscript.md \
        --map /app/work/citations.json --library /app/work/library.json --out /app/work/qa.json
    python scripts/citations.py convert /app/work/library.json --to bibtex --out /app/work/library.bib

Real output of the three commands above (this is what `expected/` contains):

    parse   → {"entries": 3, "format": "ris", "parse_warnings": 0}
    scan    → {"occurrences": 4, "renumbered": 2, "uncited": 1, "unresolved": 0}
    apply   → {"style": "gbt7714", "errors": 0, "warnings": 6}

## 示意输出（示例，非正式案例结果）

`expected/run/qa.json`, abbreviated:

    duplicate_reference              zhang2020percent  Merged into zhang2020yield by identical DOI
    citation_lumped_at_paragraph_end p002:s02          the only marker is on the last sentence
    claim_without_citation           p002:s01          numeric claim with no citation
    claim_without_citation           p004:s01          numeric claim with no citation
    claim_citation_no_shared_term    zhang2020yield    cited paper shares no term with the claim

`expected/run/manuscript.md` keeps the original text and rebuilds the list in GB/T 7714 order:

    ## References

    [1] Zhang San. A 12% yield gain for the same reaction[J]. Journal of Synthetic Fixtures, 2020, 4: 11-19. DOI: 10.1000/fixture-a.
    [2] Li Si. Medieval poetry and its metre[J]. Journal of Synthetic Fixtures, 2021, 5: 21-29. DOI: 10.1000/fixture-b.

Note what the example deliberately shows: record 3 is dropped as a duplicate *and* listed as
warnings rather than deleted silently, and the two `claim_without_citation` findings are left
for the author to resolve — the skill reports them, it does not invent a source.

**This is an EXAMPLE.** The platform supplies the real cases; nothing here is a result for them.
