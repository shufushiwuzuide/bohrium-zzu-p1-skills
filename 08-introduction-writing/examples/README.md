Minimal call example — Introduction + Related Work ledger, all content synthetic

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Every paper, number and sentence here is SYNTHETIC. Nothing comes from an official case, and
no score is implied.

## Input

`input/library.json` — five synthetic prior works, four carrying an `abstract` (which is what the
"did you paraphrase or copy it?" check compares against) and one without, so the metadata check has
something real to report. `ferro2025` carries `must_cite: true`, which the required-coverage check
reads. `input/library.bib` is the same five works as BibTeX, so the two input paths can be compared:

    python scripts/intro_check.py finalize examples/input/intro.json \
        --library examples/input/library.json --case-id EXAMPLE --outdir /tmp/a
    python scripts/intro_check.py finalize examples/input/intro.json \
        --library examples/input/library.bib  --case-id EXAMPLE --outdir /tmp/b

`input/intro.json` — the ledger, i.e. the answer itself, in the shape the checker audits:

| block | what it must prove |
| --- | --- |
| `background` | four cited works and numeric constraints (30 / 40 cases) instead of "recent years" filler |
| `related_work` | two groups, each with its own `dimension` and a `tradeoff`, every work carrying a `notes` entry with conclusion / condition / limitation / locator |
| `gap` | `derived_from` lists only works already introduced above; claim `g1` quotes the limitation, claim `g2` is marked `author_judgment` and says so in the prose |
| `contributions` | each item says which gap claim it `addresses` and which artefact supports it (`available_artifacts` is the list from the material) |

## Commands

    python scripts/intro_check.py check    examples/input/intro.json \
        --library examples/input/library.json --out /app/work/qa.json
    python scripts/intro_check.py finalize examples/input/intro.json \
        --library examples/input/library.json --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output

Real output of `finalize` on this input:

    {"status": "success", "errors": 0, "warnings": 0, "by_code": {}}

Zero findings is a claim about this synthetic ledger, not about the checker being lenient: each
rule is exercised by `selftest` on a deliberately broken copy, including a fabricated `Table 9`, a
number that appears in the prose but in no claim, and a citation marker with no claim behind it.

## 示意输出（示例，非正式案例结果）

`expected/introduction.md`, two excerpted tables:

    | Group | Works | Comparison dimension | Trade-off observed |
    | Route 1: kernel smoothing | chen2016, chen2019 | cohort size, where each method stops working | accurate on small cohorts, single domain only |
    | Route 2: graph propagation | duan2019, duan2021 | graph size and the memory it costs | scales to large graphs, quadratic or half-quadratic memory |

    | work | conclusion | applies under | limitation | locator |
    | chen2019 | accurate above 30 cases | dense features, one domain | no evaluation below 30 cases; single domain | Sec. 3 |

    | # | Contribution | Answers gap claim | Supported by |
    | C1 | A measurement of both routes at 10-30 cases, in our evaluated setting. | g1 | table: Table 1 |

`expected/trace.md` — the new prose-to-ledger record, excerpted:

    | block | claim | statement | cites | type | locator | in prose | marker |
    | background | b3 | the earlier estimator had the same ceiling at 40 cases [chen2016] | chen2016 | direct | Sec. 2 | yes | yes |
    | gap | g2 | we argue it remains unresolved whether either route stays usable at that size | — | author_judgment | — | yes | — |

`expected/result.json` (excerpt):

    {"case_id": "EXAMPLE-NOT-A-CASE", "status": "success",
     "summary": {"blocks": 4, "claims": 11, "contributions": 3,
                 "library_entries": 5, "library_with_abstract": 4,
                 "errors": 0, "warnings": 0, "by_code": {}}}

**This is an EXAMPLE.** The platform supplies the real cases; nothing here is a result for them.
