Minimal call example — parser only, no paper content

This directory exists to satisfy the 交付要求 item「最小调用示例：至少一组输入、调用方式
和示意输出；示意输出须标明为示例」. Everything here is SYNTHETIC. No page, table or
formula below comes from any challenge case, and no score is implied.

Files
  input/example.txt   a two-page pseudo-document written for this example
  expected/           the output produced by running the commands below on that input

Step 1 — parse
    python scripts/doc_parse.py extract examples/input/example.txt \
        --out /app/work/example.json

Step 2 — inspect and, if needed, repair reading order in example.json

Step 3 — package
    python scripts/doc_parse.py finalize /app/work/example.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output --status success

Step 4 — tables and formulas only
    python scripts/tables_formulas.py    # prints the same structure on its own demo record

What the example demonstrates
  * a heading starts a new section id, so the Markdown has a hierarchy
  * a caption stays separate from the table it introduces
  * a table is rebuilt as a Markdown grid with header detection
  * a formula keeps its number and its Greek/script symbols after recovery
  * a page with no text layer is reported, not guessed

示意输出（示例，非正式案例结果）—— see examples/expected/ for the full files. Excerpt:

    # example
    Source: `example.txt` · SHA-256 `…` · 2 of 2 page(s)

    ## 1 Introduction  <!-- p0001-b001 · p.1 -->

    This synthetic paragraph exists only to exercise the parser.
    <!-- p0001-b002 · p.1 -->

    > **table 1** — Table 1. Synthetic parameters.
    > <!-- p0001-b003 · p.1 -->

    | Parameter | Value | Unit |
    | --- | --- | --- |
    | Epochs | 40 | — |

    <!-- page 2: no text layer, needs OCR or page image -->

This excerpt is an EXAMPLE. It is not a result for any official case, and the platform
supplies the real cases.
