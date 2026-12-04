# Rubric mapping — section-linked-paper-notes

How this skill answers each scoring dimension of 阅读10｜文献总结与结构化笔记, and where
the mechanism lives. Nothing here is a claimed score: it is a map from requirement to
implementation, so a reviewer can check a line of the rubric without reading every script.

Weights are the ones printed in the challenge statement (100 points, plus up to 5 for the
public GitHub link, which is a separate item and is handled by `GITHUB_URL.txt`).

## The four questions the case asks

| Question | What it demands | Mechanism | Where |
| --- | --- | --- | --- |
| **对得上** | The skeleton follows the paper's own sections and argument order, not a generic template | Sections are opened at the paper's own headings; the checker refuses a section summary for a section that does not exist, a missing section, or a summary list that is out of the source's order | `scripts/structure.py: check_section_alignment`; `paper_notes.py extract` |
| **留得住** | Research question, data, method conditions, findings and limitations are all recorded — **especially the preconditions that make a conclusion hold** | Five card fields, each optionally `not_reported` with a reason; every finding note carries `conditions`; a condition that is not in the quoted evidence must be marked `author_judgment` instead of being passed off as reported | `scripts/noteindex.py: check_conditions, check_card_status`; `paper_notes.py render_markdown` (`holds when:` line) |
| **找得回** | Every key note points at a section, paragraph, page **or chart**, not a vague attribution | Anchors carry `paragraph_id`, `page` and a verbatim quote; `kind` may be `text/figure/table/equation/footnote`, and a figure or table anchor must name a label that really occurs in the paper | `scripts/paper_notes.py: anchor_issues`; `scripts/noteindex.py: check_anchor_kinds` |
| **用得上** | The notes can be searched, compared and carried into the next reading or writing task | `index.md` indexes every note by keyword, section, kind and evidence kind; `compare.md` puts the fixed papers side by side on the same rows, with each number's condition attached | `scripts/noteindex.py: build_index, render_index`; `scripts/compare.py: build_compare, render_compare` |

## Scoring dimensions

| Dimension (points) | Sub-points | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 任务完成度 15 · 结果正确性 15 · 结果完整性 5 · 结果可核验性 5 | A real paper is turned into a card, section summaries and notes that each carry a paragraph id, a page and a verbatim quote. Correctness is enforced rather than asserted: a quote that is not literally in the cited paragraph, a drifted number, or an unknown section id is an error, not a warning. Completeness is checked against the paper's own section list. Verifiability is the point of `source.json` plus `check`, which a second reader can re-run | `scripts/paper_notes.py: extract / check / finalize / anchor_issues` |
| 使用增益 25 | 质量增益 15 · 效率增益 5 · 增益可验证性 5 | One command per stage (`extract` → `check` → `finalize` → `compare`), so the whole path is reproducible instead of hand-written. The structure that a plain summary lacks — card fields, per-note conditions, anchors, index — is produced mechanically, so a re-run on a second paper costs one command. `qa.json` records the real checker output for both runs, which is what makes an improvement comparable rather than claimed | `scripts/paper_notes.py: all subcommands`; `qa.json` |
| 创新增益 15 | 新增能力 5 · 方法改进 5 · 创新证据 5 | Four mechanisms a generic summariser does not have: chart-level anchors verified against the paper's own captions; a `conditions` field checked against the evidence; a reuse index over keyword/section/kind; a cross-paper table that refuses to rank a percentage against a count. The evidence is the selftest: it asserts that a fabricated figure label, a paraphrase, a drifted number and a unit mismatch are each still rejected | `scripts/noteindex.py`; `scripts/compare.py`; `paper_notes.py selftest` |
| 可靠体验 10 | 调用与易用性 3 · 运行稳定性 4 · 异常处理 3 | The skill states its trigger phrases, its inputs and outputs, and the exact command for each stage. Every stage exits non-zero on a real error and prints a JSON summary. Failure paths are named rather than improvised: no text layer → page list in `uncertainties` and `partial` status; two-column misorder → repair against the rendered page before writing notes; budget exhausted → keep what is written plus the next block id | `SKILL.md §1, §2, §Failure handling` |
| 生态贡献 10 | 文档完整性 3 · 资源可复用性 4 · 分享推广价值 3 | `notes.json` is the field dictionary; the anchor format and the section/paragraph id convention are written down; the scripts are stdlib-only and offline, so nothing has to be installed; the bundled example is a complete input → command → output triple that a stranger can run | `SKILL.md`; `examples/`; `scripts/` |

## What this skill deliberately does not do

- It does not invent a card value. A field the paper does not state is written as
  `not_reported` with the place that was searched, because a filled-in guess cannot be
  distinguished from a reading later.
- It does not compute or claim a score. There is no scoring logic in the bundle; `qa.json`
  holds checker findings only.
- It does not ship a prepared answer for any fixed case. The bundled example is synthetic
  text and is labelled as an example everywhere it appears.
- It does not merge papers into one ledger. One `notes.json` per paper, compared through
  `compare.md`, so that a disagreement between papers stays visible.

## Verification you can run

```bash
python scripts/paper_notes.py selftest
python scripts/paper_notes.py extract  examples/input/example.txt --out work/source.json
python scripts/paper_notes.py finalize examples/input/notes.json --source work/source.json \
       --case-id EXAMPLE-NOT-A-CASE --outdir work/out
python scripts/paper_notes.py compare  examples/input/notes.json examples/input/notes-b.json \
       --outdir work/out
```

The selftest uses synthetic text only: it proves the checker still rejects the failures it
is meant to catch, and produces no case result or score.
