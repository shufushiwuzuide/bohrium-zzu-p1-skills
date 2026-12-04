Minimal call example — academic polish, synthetic text

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
All text below is SYNTHETIC. It is not an official case, and no score is implied.

## Input

`input/draft.json` — three sentences with three real faults:
| fault | sentence | class |
| --- | --- | --- |
| `encoder achieve` | s001 | subject–verb agreement |
| `a improvement` | s001 | article before a vowel sound |
| `groundbreaking`, `proves` | s002 | promotional register + overstated claim |
| `coder` | s003 | term outside the glossary |

`input/glossary.json` — one term: `encoder` approved, abbreviation `ENC-12`, `coder` rejected.
`input/draft-edited.json` — the same sentences after editing, in the shape the checks expect:
each edit has `type` / `before` / `after` / `reason`, and each changed sentence has a `kept`
list naming what was deliberately left alone.

## Commands

    python scripts/polish.py split   examples/input/draft.json --out /app/work/segments.json
    python scripts/polish.py check   examples/input/draft.json \
        --glossary examples/input/glossary.json --out /app/work/issues-before.json
    python scripts/polish.py finalize examples/input/draft-edited.json \
        --glossary examples/input/glossary.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output

`check` on the unedited draft reports, among others:

    a_an_mismatch (s001), register_promotional (s002), register_absolute (s002),
    terminology_variant_used (s003)   ← 改得对 / 说得像

`finalize` on the edited draft exits 0 with `{"status": "success", "errors": 0}` and writes
`polished.md`, `sentence-pairs.md`, `preserved.md`, `segments.json`, `glossary.json`,
`qa.json`, `result.json`.

## 示意输出（示例，非正式案例结果）

`expected/run/sentence-pairs.md` (excerpt):

    | id | original | edited | edit type | reason |
    | s002 | It is a groundbreaking method that proves the hypothesis. |
           This method supports the hypothesis. | hedge, register |
           promotional adjective is not academic register / one experiment cannot prove a hypothesis |

`expected/run/preserved.md` (excerpt):

    | id | preserved elements |
    | s003 | 'suggest'; 'may' — the claim strength is unchanged; accuracy as the outcome |

`expected/run/result.json` (excerpt):

    {"case_id": "EXAMPLE-NOT-A-CASE", "status": "success",
     "summary": {"sentences": 3, "changed_sentences": 3, "errors": 0, "warnings": 0}}

**This is an EXAMPLE.** The platform supplies the real cases; nothing here is a result for them.
