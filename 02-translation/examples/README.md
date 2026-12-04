Minimal call example — translator only, no paper content

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Everything here is SYNTHETIC. No sentence comes from any challenge case, and no score is implied.

Files
  input/example.txt      a two-sentence English pseudo-abstract
  input/glossary.json    two approved terms with context and a source locator
  expected/              the files produced by the commands below

Step 1 — parse into a block ledger
    python scripts/translation_qa.py prepare examples/input/example.txt --out /app/work/example.json

Step 2 — fill `target` and `notes` for every block (this is the translation step; the agent
         does it, the script does not translate)

Step 3 — package with the glossary
    python scripts/translation_qa.py finalize /app/work/example.json \
        --glossary examples/input/glossary.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output --status success

What the example demonstrates
  * every block keeps its source text and page, so the translation can be checked back
  * the glossary is enforced: a block that contains `molecular docking` must render `分子对接`
  * numbers, the citation marker `[12]`, the figure reference and the negation survive
  * `terminology.md` reports, per term, how many blocks use it and in which zones

示意输出（示例，非正式案例结果）—— excerpt of examples/expected/terminology.md:

    - terms checked: 2
    - consistent everywhere: 2
    - with drift: 0
    - consistency rate: 100.0%

    | source term | approved | occurrences | zones covered | verdict |
    | --- | --- | --- | --- | --- |
    | molecular docking | 分子对接 | 1 | body | consistent |
    | binding affinity | 结合亲和力 | 1 | body | consistent |

and of examples/expected/bilingual.md:

    ## p0001-b001 · body · PDF page(s) 1

    **Original**

    Molecular docking was used to estimate binding affinity (Fig. 1) [12].

    **Translation**

    采用分子对接估算结合亲和力（图 1）[12]。

This is an EXAMPLE. It is not a result for any official case, and the platform supplies the
real cases.
