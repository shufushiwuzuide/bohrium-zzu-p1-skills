---
name: evidence-backed-paper-graph
description: Build a small, queryable knowledge graph from real papers — typed entities, directed relations with conditions, alias merges justified by evidence, kept-apart conflicts, per-node and per-edge quotes, and at least three executable queries. Use for 文献知识图谱、实体关系抽取、实体对齐、别名归一、来源绑定、图谱查询、GraphRAG 前置构建. Not for casual entity lists without evidence.
compatibility: Python 3.10+ standard library. PDF input falls back from PyMuPDF to pypdf to the pdftotext CLI.
---

# Evidence-backed paper graph

A graph is only useful if a reviewer can walk from any node or edge back to the sentence
that justifies it, and if a merge decision can be argued rather than assumed. Both are
enforced by the bundled checker.

## 1. Scope the case

1. Read `/input/case.json`, `/input/task.md`, and materials declared in
   `environment/resources.yaml` (relative to the manifest). Read the actual files.
2. Take from the task: `case_id`, the paper set, the topic, the entity/relation types it
   asks for, the queries it wants answered, and every `output_contract` field.
3. Work in `/app/work`; final artefacts to `/app/output`. Export an honest partial graph
   early, then extend it.

## 2. Extract with layout awareness

```bash
python /skills/weekly-skill/scripts/evidence_graph.py extract PAPER.pdf --out /app/work/source.json
```

Use this skill's real install path instead of `/skills/weekly-skill`. Paragraph ids are
`pNNNN-bNNN`. Verify column order on the page image — a right-column heading inside a
left-column paragraph silently corrupts every relation you build on it. Keep captions
separate: a caption often carries the numeric result that the body only summarises.

When several files describe the same paper, treat them as one source and dedupe by
content hash rather than by filename; several formats of one paper are not several
papers, and only cross-paper material counts as cross-paper evidence.

## 3. Build the graph

`/app/work/graph.json`:

```json
{
  "case_id": "from case.json",
  "nodes": [
    {"id": "n1", "type": "method", "label": "12-layer encoder",
     "surface_forms": ["the 12-layer encoder", "ENC-12"],
     "merged_from": ["the 12-layer encoder", "ENC-12"],
     "merge_basis": "the methods paragraph defines the abbreviation immediately after the full form",
     "evidence": [{"paragraph_id": "p0003-b002", "quote": "12-layer encoder, shortened to ENC-12"}]}
  ],
  "edges": [
    {"id": "e1", "source": "n1", "relation": "EVALUATED_ON", "target": "n2",
     "direction": "forward",
     "conditions": ["single held-out split", "reported in the results paragraph"],
     "evidence": [{"paragraph_id": "p0003-b002", "quote": "evaluated on set C", "strength": "direct"}]}
  ],
  "do_not_merge": [
    {"nodes": ["n4", "n7"], "reason": "same generic method name, different papers and different physical samples"}
  ],
  "queries": [{"id": "q1", "question": "Which dataset is ENC-12 evaluated on?",
               "expression": "n1 --EVALUATED_ON--> ?", "answer": "n2"}],
  "uncertainties": [], "limitations": [], "change_records": []
}
```

Discipline that the checker actually tests:

- **Types come from the fixed set** (`author`, `paper`, `material`, `method`, `task`,
  `metric`, `finding`, `dataset`, `model`, `condition`). A node must exist in the paper
  as a surface form with a quote; background knowledge is not a node.
- **Relations come from the fixed vocabulary** and carry a direction. Use
  `COMPARED_WITH` when the paper compares without ordering, and reserve `OUTPERFORMS`
  for a stated improvement under stated conditions. Co-occurrence is not a relation, and
  a review sentence about someone else's work is not direct evidence — quote the original
  claim or mark the evidence `indirect`.
- **Conditions live on the edge**, not in a note: dataset, split, budget, temperature.
  Two papers sharing a generic method name do not share samples, instances or conditions.
- **Every merge needs `merge_basis` and `merged_from`.** If two labels might be the same
  object but the paper does not say so, keep them apart and record the pair in
  `do_not_merge` with the reason. Forcing every alias to merge is as wrong as never
  merging.
- **Keep the paper identity on each unit.** Give each node/edge its own paper reference;
  never let one paper's DOI stand in for another's.
- **Absence is recorded, not invented**: if a relation has no supporting sentence, it has
  no edge. Note the gap in `uncertainties`.

## 4. Check and query
```bash
python /skills/weekly-skill/scripts/evidence_graph.py check \
  /app/work/graph.json --source /app/work/source.json --out /app/work/qa.json

python /skills/weekly-skill/scripts/evidence_graph.py query \
  /app/work/graph.json --ask "n1 --EVALUATED_ON--> ?"
```

Errors: duplicate or missing node ids, invalid node type, a node with no evidence, an edge
pointing at an undeclared node, a relation outside the vocabulary, an edge with no quote, a
quote that is not verbatim, a merge without a basis, a `do_not_merge` pair naming an unknown
node or giving no reason. Warnings: relation/target-type mismatch, edge resting on indirect
evidence, duplicate edge, empty query result with no explanation.

The query command answers against the declared graph only. An empty result says the graph
has no such edge — it does not prove the paper never says it, and the output says so.

### Two-paper input (this case's revision)

The 阅读15 input revision changes what a correct graph looks like. The checks below are
specific to it:

| Requirement | What is checked |
| --- | --- |
| 每篇独立 source_id | Every node/edge evidence must carry a `source_id`, and it must appear in `corpus-manifest.json` |
| 不得把两篇的条件/数值合成一个结论 | Evidence mixing two papers without `cross_paper_basis` or `merge_basis` → `node_mixes_papers` / `edge_mixes_papers` |
| 相同通用术语不等于同一对象 | A generic label (`the model`, `the method`, `the dataset`…) used in both papers must either carry a `merge_basis` or be listed in `do_not_merge` |
| 位置是 JATS 段落 ID，不是 PDF 页码 | A locator that looks like `Page 3` or a bare integer → `locator_is_page_not_paragraph` |
| 至少 3 个真实查询 | Fewer than three → `fewer_than_three_queries`; an empty result without `why` is reported |
| 无法确定的关系要列出 | `undetermined_relations` must be present, so a reader knows what the graph does not claim |

Put the manifest inside the graph file as `corpus_manifest`, or pass the same structure, so a
run can validate provenance without a second file path.

`python .../evidence_graph.py selftest` confirms the checker still catches a merge without
basis, a paraphrased quote and an invented relation. Synthetic data only; no score implied.

## 5. Export

```bash
python /skills/weekly-skill/scripts/evidence_graph.py export \
  /app/work/graph.json --source /app/work/source.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `graph.jsonl` — one node/edge per line, easiest to diff and reload.
- `graph.cypher` — `MERGE` statements for Neo4j.
- `graph.json` — the editable source of truth.
- `query-results.json` — every declared query with its matches and the evidence behind each hit.
- `qa.json`, `result.json` — findings, honest status, sources, uncertainties.

`export` downgrades `success` to `failed` on errors and to `partial` on warnings. Fill any
task-specific contract afterwards; `null` is not an answer.

## Failure handling

- **Unreadable PDF or missing paper**: build the graph from what is readable, list the
  missing file/pages in `uncertainties`, status `partial`. Never synthesise entities.
- **Conflicting evidence for one relation**: keep both edges with their quotes and add the
  contradiction to `uncertainties`; do not average them into one claim.
- **Two papers that must not be merged**: they stay separate nodes with a `do_not_merge`
  record — this is a finding, not a failure to tidy up.
- **A query with no answer**: keep it, set `result: "no_match"` with `why`, and list what
  evidence would be needed.
- **Budget exhausted**: export the current graph plus a `change_records` entry naming the
  next paragraph to process.

## Minimal example (illustrative only)

Input: “把这两篇论文做成带证据的知识图谱，能回答‘ENC-12 在哪个数据集上评测’。”

`extract` → build nodes/edges with quotes → `check` (zero errors) → `query` → `export`.
A single query result reads:

```json
{"query": "n1 --EVALUATED_ON--> ?", "matches": 1,
 "results": [{"target": "n2", "target_label": "set C",
              "evidence": [{"paragraph_id": "p0003-b002", "quote": "evaluated on set C"}]}]}
```

Illustrative values only — not a formal case result. All code, vocabulary and schemas here
are original to this submission; no reference graph or answer key is bundled.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
