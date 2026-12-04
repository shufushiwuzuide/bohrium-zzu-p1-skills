Minimal call example — notes plus a two-paper comparison, no paper content

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Everything here is SYNTHETIC. No sentence comes from any challenge case, and no score is implied.

Files
  input/example.txt     pseudo-paper A: two sections (Abstract + Results)
  input/notes.json      the ledger for paper A (card, summaries, notes with conditions)
  input/notes-b.json    the ledger for pseudo-paper B, used so the comparison has two rows
  expected/             what paper A produces, plus compare.md for A against B
  expected-b/           what paper B produces on its own

Step 1 — split each paper along its own headings
    python scripts/paper_notes.py extract examples/input/example.txt --out /app/work/a-source.json

Step 2 — fill the paper card, one summary per section, and the notes ledger
         (this is the reading step; the agent does it, the script does not summarise)

Step 3 — verify anchors, conditions and section alignment
    python scripts/paper_notes.py check /app/work/a-notes.json \
        --source /app/work/a-source.json --out /app/work/qa.json

Step 4 — package
    python scripts/paper_notes.py finalize /app/work/a-notes.json \
        --source /app/work/a-source.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/out --status success

Step 5 — put the papers side by side (only meaningful with two or more papers)
    python scripts/paper_notes.py compare src/examples/input/notes.json \
        src/examples/input/notes-b.json --outdir /app/work/out

What the example demonstrates
  * one summary per source section, in the paper's own order (对得上)
  * the card records data size, seed, baseline and the condition behind the finding (留得住)
  * a card field the paper never states is written as `not_reported` plus where it was
    searched, instead of being filled in
  * every note carries a verbatim quote, a paragraph id and a page (找得回)
  * `index.md` indexes the notes by keyword, section, kind and evidence kind (用得上)
  * `compare.md` places the two papers on the same rows, with each number's condition, so
    "9% beats 2.5%" cannot be read without also seeing "40 records" next to "1,000 rows"

示意输出（示例，非正式案例结果）—— excerpt of examples/expected/notes.md:

    ### Section `s01`

    - **n001** A 2.5% gain on a 1,000-row held-out split (seed 1234) was not statistically significant.
      - holds when: held-out split; 1,000 rows; seed 1234
      - evidence @ `p0001-b002 (p.1)`: “2.5% gain on a held-out split of 1,000 rows (seed 1234)”
      - confidence: reported

excerpt of examples/expected/index.md:

    ## By keyword
    | keyword | notes |
    | `gain` | n001 |

excerpt of examples/expected/compare.md:

    | metric | paper | value | condition | note |
    | gain | EXAMPLE-NOT-A-CASE | 2.5% | held-out split; 1,000 rows; seed 1234 | `n001` |
    | gain | EXAMPLE-PAPER-B     | 9%   | 40 records; manually annotated; no significance test | `n001` |

and of examples/expected/result.json:

    "status": "success",
    "summary": { "sections": 2, "notes": 2, "anchored_notes": 2, "errors": 0, "warnings": 0 },
    "evidence_index": { "找得回 / anchors": { "notes": 2, "anchors": 2, "anchor_kinds": ["text"] } }

This is an EXAMPLE. It is not a result for any official case, and the platform supplies the
real papers.
