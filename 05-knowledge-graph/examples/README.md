Minimal call example — two-paper graph, no real paper content

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Every sentence here is SYNTHETIC. Nothing comes from an official case, and no score is implied.

Files
  input/corpus-manifest.json   two synthetic papers, each with its own source_id
  input/primary.txt            paper 1: encoder, dataset, comparison
  input/secondary.txt          paper 2: a *different* encoder with the same generic term
  expected/                    the files produced by the commands below

Step 1 — extract each paper's paragraphs (JATS-style ids; no page numbers)
    python scripts/evidence_graph.py extract examples/input/primary.txt   --out /app/work/p1.json
    python scripts/evidence_graph.py extract examples/input/secondary.txt --out /app/work/p2.json
    # merge the two block lists into one source, keeping each paragraph id unique

Step 2 — write the graph: nodes and edges carry source_id + paragraph_id + verbatim quote;
         the two generic "12-layer encoder" nodes are kept apart via do_not_merge

Step 3 — export (runs the checks and executes the declared queries)
    python scripts/evidence_graph.py export /app/work/graph.json \
        --source /app/work/source.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output

What the example demonstrates
  * two papers keep separate `source_id` values, and every node/edge names one
  * the same generic term in two papers is **not** merged; the reason is recorded (对得齐)
  * locators are paragraph ids (`p0001-b001`), never invented PDF pages
  * three executed queries, one of which returns no match and says why
  * edges only exist where a verbatim span supports them (连得对)

示意输出（示例，非正式案例结果）—— excerpt of examples/expected/query-results.json:

    {"id": "q1", "question": "Which dataset is ENC-12 evaluated on?", "matches": 1}
    {"id": "q3", "question": "Is the second paper's encoder trained on set C?", "matches": 1}

and of examples/expected/graph.jsonl (one edge):

    {"kind": "edge", "id": "e2", "source": "n1", "relation": "OUTPERFORMS",
     "target": "n3", "conditions": ["on set C", "by 2.5%"],
     "evidence": [{"source_id": "10.1000/primary", "paragraph_id": "p0001-b002",
                   "quote": "outperformed the linear baseline by 2.5% on set C"}]}

This is an EXAMPLE. It is not a result for any official case, and the platform supplies the
real corpus.
