Minimal call example — a synthetic LaTeX project, audited and packaged

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
The project is SYNTHETIC. It is not an official case, and no score is implied.

## Input

`input/main.tex` — a small `article` with an abstract, one numbered equation carrying
`\label{eq:rate}`, a booktabs table with three columns, `\cref` cross-references and one
`\cite`. It is written the way a correct paper should be, so the audit has something to pass.
`input/refs.bib` — one synthetic entry `demo2020`.

`input/main-edited.tex` — the same project after two edits, used to demonstrate the provenance
record: `0.91` became `0.94` (a correction, with a basis), and a sentence containing `0.88`
was added (no basis, so it is flagged). `input/original/main-edited.tex` is the untouched
snapshot the diff is taken against. `input/basis.txt` holds the one recorded reason, in the line
format:

    # file:line   [was ->] now   reason
    main-edited.tex:36   0.91 -> 0.94   Table 2 of the draft lists 0.94; 0.91 was a transcription error

## Commands

    python scripts/latex_audit.py check    examples/input/main.tex --bib examples/input/refs.bib \
        --out /app/work/qa.json
    python scripts/latex_audit.py finalize examples/input/main.tex --outdir /app/work/example-output \
        --bib examples/input/refs.bib --case-id EXAMPLE-NOT-A-CASE \
        --template-version "article 2023/05/17 v1.4n" --required '\keywords'

And with the edited version, so the provenance record and the diff are produced:

    python scripts/latex_audit.py finalize examples/input/main-edited.tex \
        --outdir examples/expected/run --bib examples/input/refs.bib \
        --original examples/input/original --basis examples/input/basis.txt \
        --case-id EXAMPLE-LATEX-DEMO

Real output of `finalize` on this input, on a machine **with no TeX engine installed**:

    {"status": "partial", "compile": "unavailable", "errors": 0, "warnings": 2,
     "by_code": {"missing_section": 2}}

That is the honest result and the example keeps it: the two warnings are “no `\section`
containing *method*/*result*”, which this synthetic two-section document really does not have,
and compilation was **not** verified because no engine was found. A skill that reported
`success` here would be lying about a PDF it never produced.

## 示意输出（示例，非正式案例结果）

`expected/run/build-manifest.md` — what a second person needs in order to rebuild:

    | Item | Value |
    | Engine | — |
    | Distribution | — |
    | Template / class | article 2023/05/17 v1.4n |
    | Command | — |
    | Bibliography tool | bibtex |
    | Output | document.pdf |

`expected/run/reproduce.sh`:

    #!/bin/sh
    set -e
    cd "$(dirname "$0")"
    pdflatex main.tex
    bibtex main
    pdflatex main.tex
    pdflatex main.tex

`expected/run/result.json` (excerpt):

    {"case_id": "EXAMPLE-NOT-A-CASE", "status": "partial",
     "summary": {"compile_status": "unavailable", "compile_runs": 0, "pdf_bytes": 0,
                 "errors": 0, "warnings": 2},
     "uncertainties": ["compile: unavailable",
                       "no TeX engine found on PATH (looked for latexmk, xelatex, pdflatex, tectonic)"]}

`expected/run/changes.diff` — a real unified diff, not a description of one:

    -B & 12 & 0.91 \\
    +B & 12 & 0.94 \\
    -Nothing is concluded here.
    +Run C gave 0.88 under the same setting.

`expected/run/provenance.md` (excerpt) — the same two edits read as claims:

    | file:line | kind | value | status | was | basis |
    | `main-edited.tex:36` | number | `0.94` | changed | 0.91 | Table 2 of the draft lists 0.94… |
    | `main-edited.tex:42` | number | `0.88` | added | — | — |

`expected/run/human-review.md` carries that second row as an item the author must confirm,
because a number that exists only in the result is either a legitimate addition with a missing
reason or a fact the source never had — and a compiler cannot tell the two apart.

`expected/run/basis-pending.txt` is the same gap written as a ready-to-fill line, which is how
the loop closes: run, answer the stub, run again.

    # main-edited.tex:42  Run C gave 0.88 under the same setting.
    main-edited.tex:42   0.88   <reason>

## What the checks look like when the source is wrong

`scripts/texcheck.py` and `scripts/repro.py` each print their own demo (`python
scripts/texcheck.py`, `python scripts/repro.py`). Those demos, all synthetic:

    table_column_count_mismatch        a row with 2 cells under a 3-column spec — every value
                                       after it shifts one column, and no log reports it
    table_scaled_to_fit               \resizebox hiding an overflow instead of fixing it
    unit_in_math_italic               $10 ms$ — unit rendered italic
    numbered_equation_without_label   a numbered equation nobody can reference
    manifest_engine_contradicts_log   the record says xelatex, the log came from pdfTeX
    not_converged_rerun_requested     the last pass still asks for a rerun

**This is an EXAMPLE.** The platform supplies the real cases; nothing here is a result for them.
