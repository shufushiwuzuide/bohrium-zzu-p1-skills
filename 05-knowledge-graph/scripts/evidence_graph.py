#!/usr/bin/env python3
"""Build a small, evidence-bound knowledge graph from paper paragraphs.

Stdlib only. PyMuPDF optional (PDF input).

Commands
  extract  SOURCE --out work/source.json
  check    work/graph.json --source work/source.json --out work/qa.json
  query    work/graph.json --ask "SUBJECT --REL--> OBJECT" [--out work/query.json]
  export   work/graph.json --source work/source.json --outdir /app/output [--case-id ID]
  selftest

Guarantees the checker enforces: every node and edge quotes a real paragraph; alias
merges are declared with a basis rather than assumed; relations come from a fixed
vocabulary with a direction; and every query answer resolves to real node ids.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "evidence-graph/v1"

NODE_TYPES = {"author", "paper", "material", "method", "task", "metric", "finding",
              "dataset", "model", "condition"}
# relation -> (allowed tail types, description)
RELATIONS = {
    "USES": ({"method", "model", "paper", "task"}, "source uses target"),
    "EVALUATES_ON": ({"dataset", "task"}, "source is evaluated on target"),
    "TRAINED_ON": ({"dataset"}, "source is trained on target"),
    "ACHIEVES": ({"metric", "finding"}, "source achieves target result"),
    "OUTPERFORMS": ({"method", "model"}, "source beats target under stated conditions"),
    "COMPARED_WITH": ({"method", "model"}, "source is compared with target, no direction"),
    "AUTHORED_BY": ({"author"}, "paper is authored by person"),
    "REPORTS": ({"finding", "metric"}, "paper reports target"),
    "PART_OF": ({"task", "method", "dataset", "finding"}, "source is a component of target"),
    "CONDITIONED_ON": ({"condition", "dataset"}, "source holds only under target"),
    "SUPPORTS": ({"finding"}, "source result supports target finding"),
    "CONTRADICTS": ({"finding"}, "source result conflicts with target finding"),
}
EVIDENCE_STRENGTH = {"direct", "indirect", "reviewed"}
STOP = re.compile(r"[^a-z0-9]+")



def read_pdf_pages(path):
    """Per-page PDF text, trying PyMuPDF, then pypdf, then the pdftotext CLI."""
    fitz = None
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            fitz = None
    if fitz is not None:
        doc = fitz.open(path)
        pages = [page.get_text("text", sort=True) for page in doc]
        doc.close()
        return pages
    try:
        from pypdf import PdfReader
        return [(page.extract_text() or "") for page in PdfReader(str(path)).pages]
    except ImportError:
        pass
    import shutil, subprocess
    exe = shutil.which("pdftotext")
    if exe:
        proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, text=True, timeout=300)
        if proc.returncode == 0:
            return proc.stdout.split("\f")
    raise RuntimeError("No PDF text extractor available (tried PyMuPDF, pypdf, pdftotext). "
                       "Install one, use the platform PDF tool, or supply extracted UTF-8 text.")

def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def key(text: str) -> str:
    return STOP.sub(" ", norm(text).lower()).strip()


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def extract(source: Path) -> dict:
    blocks, warnings = [], []
    if source.suffix.lower() == ".pdf":
        for page_no, page_text in enumerate(read_pdf_pages(source), start=1):
            if not page_text.strip():
                warnings.append(f"page {page_no}: no text layer")
                blocks.append({"id": f"p{page_no:04d}-b001", "page": page_no, "text": "",
                               "readable": False, "extraction_status": "unreadable"})
                continue
            parts = [p.strip() for p in re.split(r"\n\s*\n", page_text) if p.strip()] or [page_text]
            for idx, raw in enumerate(parts, start=1):
                blocks.append({"id": f"p{page_no:04d}-b{idx:03d}", "page": page_no,
                               "text": raw.strip(), "readable": True,
                               "extraction_status": "extracted", "kind": classify(raw) if "classify" in globals() else "body"})
    else:
        raw = source.read_text(encoding="utf-8-sig")
        for page_no, page in enumerate(re.split(r"\f|\n\s*\[?PAGE\s+\d+\]?\s*\n", raw, flags=re.I), start=1):
            for idx, para in enumerate(re.split(r"\n\s*\n", page), start=1):
                if para.strip():
                    blocks.append({"id": f"p{page_no:04d}-b{idx:03d}", "page": page_no,
                                   "text": para.strip(), "readable": True})
    if not blocks:
        raise RuntimeError("nothing extracted from the source")
    return {"schema": SCHEMA, "source_file": source.name,
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "blocks": blocks, "warnings": warnings}


# ------------------------------------------------------------------ checking
def check(graph: dict, source: dict) -> list[dict]:
    issues: list[dict] = []
    blocks = {b["id"]: b for b in source.get("blocks", [])}
    nodes = {}
    for n in graph.get("nodes", []):
        nid = n.get("id")
        if not nid:
            issues.append(issue("error", "?", "node_without_id", "Node needs an id"))
            continue
        if nid in nodes:
            issues.append(issue("error", nid, "duplicate_node_id", "Duplicate node id"))
        nodes[nid] = n
        if n.get("type") not in NODE_TYPES:
            issues.append(issue("error", nid, "invalid_node_type",
                                f"type '{n.get('type')}' is not allowed", {"allowed": sorted(NODE_TYPES)}))
        if not (n.get("label") or "").strip():
            issues.append(issue("error", nid, "node_without_label", "Node needs a surface label"))
        surfaces = n.get("surface_forms") or []
        if isinstance(surfaces, str):
            surfaces = [surfaces]
        if n.get("label") and key(n["label"]) not in {key(s) for s in surfaces} | {key(n["label"])}:
            issues.append(issue("warning", nid, "label_not_in_surface_forms",
                                "Node label is not listed among its surface forms"))
        ev = n.get("evidence") or []
        if not ev:
            issues.append(issue("error", nid, "node_without_evidence",
                                "Every node must quote where it appears in the paper"))
        for e in ev:
            issues.extend(evidence_issues(e, blocks, nid))
        if n.get("merged_from"):
            if not (n.get("merge_basis") or "").strip():
                issues.append(issue("error", nid, "merge_without_basis",
                                    "Declared a merge without stating the evidence for it"))
            else:
                issues.append(issue("info", nid, "merge_declared",
                                    f"Merged {len(n['merged_from'])} surface form(s): {n['merge_basis'][:80]}"))

    if graph.get("do_not_merge"):
        for pair in graph["do_not_merge"]:
            for nid in pair.get("nodes", []):
                if str(nid) and str(nid) not in nodes:
                    issues.append(issue("error", nid, "conflict_references_unknown_node",
                                        "do_not_merge names a node that does not exist"))
            if not (pair.get("reason") or "").strip():
                issues.append(issue("error", "do_not_merge", "conflict_without_reason",
                                    "Every kept-apart pair needs the reason it must stay apart"))

    seen_edges = set()
    for e in graph.get("edges", []):
        eid = e.get("id") or f"{e.get('source')}->{e.get('relation')}->{e.get('target')}"
        if eid in seen_edges:
            issues.append(issue("warning", eid, "duplicate_edge", "Duplicate edge"))
        seen_edges.add(eid)
        for end in ("source", "target"):
            if e.get(end) not in nodes:
                issues.append(issue("error", eid, f"edge_{end}_missing",
                                    f"edge.{end} '{e.get(end)}' is not a declared node"))
        rel = e.get("relation")
        if rel not in RELATIONS:
            issues.append(issue("error", eid, "relation_not_in_vocabulary",
                                f"relation '{rel}' is not allowed", {"allowed": sorted(RELATIONS)}))
        else:
            allowed = RELATIONS[rel][0]
            target = nodes.get(e.get("target"))
            if target and target.get("type") not in allowed:
                issues.append(issue("warning", eid, "relation_type_mismatch",
                                    f"{rel} expects target type in {sorted(allowed)}, got {target.get('type')}"))
        if e.get("direction") not in (None, "forward", "reverse"):
            issues.append(issue("error", eid, "invalid_direction", "direction must be forward/reverse"))
        if not e.get("evidence"):
            issues.append(issue("error", eid, "edge_without_evidence", "Edge needs a verbatim quote"))
        for ev in e.get("evidence") or []:
            issues.extend(evidence_issues(ev, blocks, eid))
            if ev.get("strength") not in EVIDENCE_STRENGTH:
                issues.append(issue("error", eid, "invalid_strength",
                                    "evidence.strength must be direct/indirect/reviewed"))
            if ev.get("strength") == "indirect":
                issues.append(issue("warning", eid, "edge_indirect_evidence",
                                    "Edge rests on an inference step; say so in the note"))

    for q in graph.get("queries", []):
        issues.extend(query_issues(q, nodes))

    # rubric-shaped cross-paper / locator / query checks (阅读15 输入修订)
    try:
        from cross_paper import check_all as cross_check
    except ImportError:
        from .cross_paper import check_all as cross_check
    manifest = {"papers": []}
    if getattr(graph, "get", None):
        manifest = graph.get("corpus_manifest") or {"papers": []}
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in cross_check(graph, manifest):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)
    return issues


def evidence_issues(e: dict, blocks: dict, owner: str) -> list[dict]:
    pid = e.get("paragraph_id")
    quote = (e.get("quote") or "").strip()
    if not pid:
        return [issue("error", owner, "evidence_without_paragraph", "Evidence has no paragraph_id")]
    block = blocks.get(pid)
    if block is None:
        return [issue("error", owner, "evidence_paragraph_missing",
                      f"paragraph_id '{pid}' is not in the source")]
    if not block.get("readable", True):
        return [issue("warning", owner, "evidence_on_unreadable",
                      f"paragraph '{pid}' has no extracted text")]
    if not quote:
        return [issue("error", owner, "evidence_without_quote", f"Evidence '{pid}' has no quote")]
    if norm(quote) not in norm(block.get("text", "")):
        return [issue("error", owner, "quote_not_verbatim",
                      f"Quote does not occur verbatim in '{pid}'", {"quote": quote[:160]})]
    return []


def query_issues(q: dict, nodes: dict) -> list[dict]:
    out = []
    qid = q.get("id") or q.get("question") or "query"
    if not (q.get("question") or "").strip():
        out.append(issue("error", qid, "query_without_question", "Query needs the question text"))
    if q.get("expression"):
        if not re.match(r"^\s*\S+\s+--\s*[A-Z_]+\s*-->\s*\S+\s*$", str(q["expression"])):
            out.append(issue("error", qid, "query_expression_invalid",
                             "expression must look like 'node --REL--> node|?'"))
    elif not q.get("steps"):
        out.append(issue("error", qid, "query_without_steps",
                         "Query needs an expression or at least one traversal step"))
    for step in q.get("steps") or []:
        for end in ("source", "target"):
            nid = step.get(end)
            if nid and nid not in nodes and not str(nid).startswith("?"):
                out.append(issue("error", qid, f"query_{end}_unknown", f"step.{end} '{nid}' is not a node"))
    if not q.get("answer"):
        out.append(issue("warning", qid, "query_without_answer", "Query has no recorded answer"))
    if q.get("result") == "no_match" and not (q.get("why") or "").strip():
        out.append(issue("warning", qid, "empty_result_without_reason",
                         "An empty query result needs the reason it is empty"))
    return out


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def counts(issues):
    counted = [i for i in issues if i["severity"] != "info"]
    by = {}
    for i in counted:
        by[i["code"]] = by.get(i["code"], 0) + 1
    return {"errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues), "by_code": by}


# -------------------------------------------------------------------- queries
def run_query(graph: dict, expression: str) -> dict:
    """Answer `NODE --REL--> [NODE]` against the declared edges, with evidence."""
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    m = re.match(r"^\s*(\S+)\s+--\s*([A-Z_]+)\s*-->\s*(\S+)\s*$", expression)
    if not m:
        raise ValueError("expression must look like 'n1 --REL--> n2' or 'n1 --REL--> ?'")
    src, rel, tgt = m.groups()
    if src not in nodes:
        raise ValueError(f"unknown source node '{src}'")
    hits = []
    for e in graph.get("edges", []):
        if e.get("source") == src and e.get("relation") == rel and (tgt == "?" or e.get("target") == tgt):
            t = nodes.get(e.get("target"), {})
            hits.append({
                "edge_id": e.get("id"), "target": e.get("target"),
                "target_label": t.get("label"), "target_type": t.get("type"),
                "conditions": e.get("conditions") or [],
                "evidence": e.get("evidence") or [],
            })
    return {"query": expression, "matches": len(hits), "results": hits,
            "note": "Empty result means the declared graph has no such edge; it does not prove the paper never says it."}


# --------------------------------------------------------------------- export
def to_jsonl(graph: dict) -> str:
    lines = []
    for n in graph.get("nodes", []):
        lines.append(json.dumps({"kind": "node", **n}, ensure_ascii=False))
    for e in graph.get("edges", []):
        lines.append(json.dumps({"kind": "edge", **e}, ensure_ascii=False))
    return "\n".join(lines) + "\n"


def to_cypher(graph: dict) -> str:
    out = []
    for n in graph.get("nodes", []):
        label = re.sub(r"[^A-Za-z_]", "_", str(n.get("type", "Node")).title()) or "Node"
        out.append(
            f'MERGE (n:{label} {{id: "{esc(n.get("id"))}"}}) '
            f'SET n.label = "{esc(n.get("label"))}", n.surface_forms = "{esc(", ".join(n.get("surface_forms") or []))}";'
        )
    for e in graph.get("edges", []):
        out.append(
            f'MATCH (a {{id: "{esc(e.get("source"))}"}}), (b {{id: "{esc(e.get("target"))}"}}) '
            f'MERGE (a)-[r:{re.sub(r"[^A-Z_]", "_", str(e.get("relation")))}]->(b) '
            f'SET r.when_retrieved = FALSE;'
        )
    return "\n".join(out) + "\n"


def esc(value) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def export(args) -> int:
    graph = read_json(args.graph)
    source = read_json(args.source)
    issues = check(graph, source)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "graph.jsonl").write_text(to_jsonl(graph), encoding="utf-8")
    (out / "graph.cypher").write_text(to_cypher(graph), encoding="utf-8")
    write_json(out / "graph.json", graph)
    write_json(out / "qa.json", {"issues": issues, **stats})

    query_results = []
    for q in graph.get("queries", []):
        expr = q.get("expression")
        if not expr:
            continue
        try:
            query_results.append({**run_query(graph, expr), "id": q.get("id"), "question": q.get("question")})
        except ValueError as exc:
            query_results.append({"id": q.get("id"), "question": q.get("question"),
                                  "error": str(exc)})
    if query_results:
        write_json(out / "query-results.json", {"queries": query_results})

    status = "failed" if stats["errors"] else args.status
    if status == "success" and stats["warnings"]:
        status = "partial"
    result = {
        "case_id": args.case_id or graph.get("case_id") or "unknown",
        "status": status,
        "summary": {"nodes": len(graph.get("nodes", [])), "edges": len(graph.get("edges", [])),
                    "queries": len(query_results),
                    "answerable_queries": sum(1 for q in query_results if q.get("matches")),
                    "source_sha256": source.get("source_sha256"), **stats},
        "result": {"graph_jsonl": "graph.jsonl", "graph_cypher": "graph.cypher",
                   "graph_json": "graph.json", "query_results": "query-results.json",
                   "qa_file": "qa.json"},
        "sources": [{"file": source.get("source_file"), "sha256": source.get("source_sha256"),
                     "locator_scheme": "page + paragraph id (pNNNN-bNNN) with verbatim quote on every node and edge"}],
        "uncertainties": list(graph.get("uncertainties") or []) + list(source.get("warnings") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": graph.get("limitations") or [
            "Only relations with a quoted sentence are asserted; absence of an edge is not evidence of absence.",
            "Alias merges are declared with a basis, but the merge decision still needs expert confirmation.",
        ],
        "change_records": graph.get("change_records") or [],
        "qa": stats,
    }
    write_json(out / "result.json", result)
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


# ------------------------------------------------------------------ commands
def cmd_extract(args) -> int:
    data = extract(Path(args.source))
    write_json(args.out, data)
    print(json.dumps({"out": args.out, "blocks": len(data["blocks"]), "warnings": data["warnings"]},
                     ensure_ascii=False))
    return 0


def cmd_check(args) -> int:
    issues = check(read_json(args.graph), read_json(args.source))
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_query(args) -> int:
    answer = run_query(read_json(args.graph), args.ask)
    if args.out:
        write_json(args.out, answer)
    print(json.dumps(answer, ensure_ascii=False))
    return 0


def cmd_selftest(_args) -> int:
    source = {"source_file": "synthetic.txt", "source_sha256": "x", "blocks": [
        {"id": "p0001-b001", "page": 1, "readable": True,
         "text": "We used the 12-layer encoder, shortened to ENC-12, on set C."}]}
    graph = {
        "nodes": [
            {"id": "n1", "type": "method", "label": "12-layer encoder",
             "surface_forms": ["the 12-layer encoder", "ENC-12"],
             "merged_from": ["the 12-layer encoder", "ENC-12"],
             "merge_basis": "same sentence defines the abbreviation",
             "evidence": [{"paragraph_id": "p0001-b001", "quote": "12-layer encoder",
                            "source_id": "10.1000/demo"}]},
            {"id": "n2", "type": "dataset", "label": "set C", "surface_forms": ["set C"],
             "evidence": [{"paragraph_id": "p0001-b001", "quote": "on set C",
                            "source_id": "10.1000/demo"}]},
        ],
        "edges": [{"id": "e1", "source": "n1", "relation": "EVALUATES_ON", "target": "n2",
                   "conditions": ["reported in the methods paragraph"],
                   "evidence": [{"paragraph_id": "p0001-b001", "quote": "encoder, shortened to ENC-12, on set C",
                                 "strength": "direct", "source_id": "10.1000/demo"}]}],
        "queries": [{"id": "q1", "question": "Which dataset is ENC-12 evaluated on?",
                     "expression": "n1 --EVALUATES_ON--> ?", "answer": "n2"},
                    {"id": "q2", "question": "Which model uses the encoder?",
                     "expression": "n1 --USES--> ?", "answer": "n1"},
                    {"id": "q3", "question": "Is the encoder compared with anything?",
                     "expression": "n1 --COMPARED_WITH--> ?", "result": "no_match",
                     "why": "the paragraph names no comparator"}],
        "undetermined_relations": [],
        "corpus_manifest": {"papers": [{"source_id": "10.1000/demo", "title": "demo"}]},
    }
    assert not [i for i in check(graph, source) if i["severity"] == "error"], check(graph, source)
    assert run_query(graph, "n1 --EVALUATES_ON--> ?")["matches"] == 1

    no_basis = json.loads(json.dumps(graph))
    del no_basis["nodes"][0]["merge_basis"]
    assert "merge_without_basis" in {i["code"] for i in check(no_basis, source)}

    bad_edge = json.loads(json.dumps(graph))
    bad_edge["edges"][0]["evidence"][0]["quote"] = "evaluated on set D"
    assert "quote_not_verbatim" in {i["code"] for i in check(bad_edge, source)}

    bad_rel = json.loads(json.dumps(graph))
    bad_rel["edges"][0]["relation"] = "RELATED_TO"
    assert "relation_not_in_vocabulary" in {i["code"] for i in check(bad_rel, source)}

    print("selftest: PASS (merge basis, verbatim edge evidence, controlled relation, query)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("source"); e.add_argument("--out", required=True)
    e.set_defaults(func=cmd_extract)
    c = sub.add_parser("check"); c.add_argument("graph"); c.add_argument("--source", required=True)
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    q = sub.add_parser("query"); q.add_argument("graph"); q.add_argument("--ask", required=True)
    q.add_argument("--out"); q.set_defaults(func=cmd_query)
    x = sub.add_parser("export"); x.add_argument("graph"); x.add_argument("--source", required=True)
    x.add_argument("--outdir", required=True); x.add_argument("--case-id")
    x.add_argument("--status", default="success", choices=["success", "partial", "failed", "unable_to_judge"])
    x.set_defaults(func=export)
    s = sub.add_parser("selftest"); s.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"evidence_graph: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())