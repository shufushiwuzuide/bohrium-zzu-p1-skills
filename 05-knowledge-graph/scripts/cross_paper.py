#!/usr/bin/env python3
"""Cross-paper alignment and locator correctness for the 文献知识图谱 rubric.

The 阅读15 case adds an explicit input revision that the earlier version of this skill did
not handle at all:

    「现在提供两篇独立、真实且许可可再分发的论文文本……在一个图谱中保留两篇材料的
     节点、关系与来源……记录跨篇候选同一概念的合并依据与不得合并的冲突/不同对象；
     不能强迫每个别名都合并，也不能把不同论文的条件、样本和数值结果合成一个结论。
     相同通用方法/材料术语不代表两篇使用了相同物理样品、模型实例、数据集或实验条件。
     位置是组织方 JATS 段落 ID，不是实际 PDF 页码。」

`evidence_graph.check` enforces evidence on nodes and edges and merge basis. This module adds
the multi-paper properties it could not see:

  * **跨篇 ≠ 同物** — a node or edge that mixes paragraphs from two source papers without an
    explicit cross-paper justification is reported;
  * **每篇独立 source_id** — every node/edge evidence must carry the source_id of the paper it
    came from, and that id must appear in the corpus manifest;
  * **不得合并** — two nodes in different papers with the same generic label must either have a
    merge basis that names the evidence, or appear in `do_not_merge`;
  * **定位是 JATS 段落 ID** — a locator that invents a PDF page number is reported, because the
    package has no PDF;
  * **查询 ≥3 且带证据** — the rubric asks for at least three executed queries with result
    subgraph and evidence, plus the relations that could not be determined.

Stdlib only, offline.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PDF_PAGE = re.compile(r"\bpdf\s*page\b|\bpage\s*\d+\b|第\s*\d+\s*页", re.I)
GENERIC_TERMS = {"model", "method", "dataset", "sample", "material", "the model", "the method",
                 "the dataset", "the sample", "the material", "approach", "framework",
                 "模型", "方法", "数据集", "样本", "材料", "框架"}


def load_manifest(path: str | Path | None) -> dict:
    """corpus-manifest.json: {papers: [{source_id, doi, title, authors, sha256, license}]}."""
    if not path or not Path(path).exists():
        return {"papers": []}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return {"papers": data}
    return data


def paper_ids(manifest: dict) -> set[str]:
    ids: set[str] = set()
    for p in manifest.get("papers", []):
        for key in ("source_id", "doi", "id"):
            if p.get(key):
                ids.add(str(p[key]).strip())
    return ids


def check_source_ids(graph: dict, manifest: dict) -> list[dict]:
    """每篇独立 source_id，且必须出现在 corpus-manifest 中。"""
    issues: list[dict] = []
    known = paper_ids(manifest)
    if not known:
        issues.append(issue("warning", "manifest", "manifest_missing",
                            "No corpus-manifest.json was supplied; cross-paper provenance "
                            "cannot be checked and per-paper source_id cannot be validated"))
        return issues
    for item, kind in _all_units(graph):
        uid = item.get("id") or item.get("label") or kind
        for ev in item.get("evidence") or []:
            sid = str(ev.get("source_id") or "").strip()
            if not sid:
                issues.append(issue("error", uid, f"{kind}_evidence_without_source_id",
                                    "Each evidence entry must name the paper it came from"))
            elif sid not in known:
                issues.append(issue("error", uid, f"{kind}_source_id_unknown",
                                    f"source_id '{sid}' is not in corpus-manifest.json"))
    return issues


def _all_units(graph: dict):
    for n in graph.get("nodes", []):
        yield n, "node"
    for e in graph.get("edges", []):
        yield e, "edge"


def check_cross_paper_mixing(graph: dict) -> list[dict]:
    """不得把两篇论文的条件、样本或数值合成一个结论。"""
    issues: list[dict] = []
    for item, kind in _all_units(graph):
        uid = item.get("id") or item.get("label") or kind
        papers = {str(ev.get("source_id") or "").strip()
                  for ev in item.get("evidence") or [] if ev.get("source_id")}
        if len(papers) > 1:
            justified = item.get("cross_paper_basis") or item.get("merge_basis")
            if not justified:
                issues.append(issue("error", uid, f"{kind}_mixes_papers",
                                    "Evidence comes from more than one paper without stating why "
                                    "they may be joined; conditions and numeric results must not be "
                                    "combined into one claim",
                                    {"papers": sorted(papers)}))
    return issues


def check_generic_labels(graph: dict) -> list[dict]:
    """相同通用术语不代表同一对象：必须显式合并依据或列入 do_not_merge。"""
    issues: list[dict] = []
    nodes = graph.get("nodes", [])
    kept_apart = set()
    for pair in graph.get("do_not_merge") or []:
        for nid in pair.get("nodes") or []:
            kept_apart.add(str(nid))

    by_label: dict[str, list[dict]] = {}
    for n in nodes:
        label = str(n.get("label") or "").strip().lower()
        if label in GENERIC_TERMS:
            by_label.setdefault(label, []).append(n)

    for label, group in by_label.items():
        if len(group) < 2:
            continue
        for n in group:
            nid = str(n.get("id"))
            papers = {str(ev.get("source_id") or "") for ev in n.get("evidence") or []}
            if len(papers) > 1:
                if not (n.get("merge_basis") or "").strip():
                    issues.append(issue("error", nid, "generic_label_merged_without_basis",
                                        f"Node uses the generic label '{label}' and cites several "
                                        "papers without a merge basis"))
            else:
                if nid not in kept_apart and not (n.get("merge_basis") or "").strip():
                    issues.append(issue("warning", nid, "generic_label_not_disambiguated",
                                        f"Generic label '{label}' should either carry a merge basis "
                                        "or be listed in do_not_merge against the same label in the "
                                        "other paper"))
    return issues


def check_locators(graph: dict) -> list[dict]:
    """位置是 JATS 段落 ID，不是 PDF 页码。"""
    issues: list[dict] = []
    for item, kind in _all_units(graph):
        uid = item.get("id") or item.get("label") or kind
        for ev in item.get("evidence") or []:
            pid = str(ev.get("paragraph_id") or "")
            if not pid:
                issues.append(issue("error", uid, f"{kind}_evidence_without_paragraph_id",
                                    "Every evidence entry needs a JATS paragraph id"))
                continue
            if PDF_PAGE.search(pid) or re.fullmatch(r"\d+", pid.strip()):
                issues.append(issue("error", uid, "locator_is_page_not_paragraph",
                                    f"Locator '{pid}' looks like a page number; this package "
                                    "provides JATS paragraph ids and no PDF pages"))
    return issues


def check_queries(graph: dict) -> list[dict]:
    """至少 3 个真实查询，带结果、证据，并列出无法确定的关系。"""
    issues: list[dict] = []
    queries = graph.get("queries") or []
    if len(queries) < 3:
        issues.append(issue("error", "queries", "fewer_than_three_queries",
                            "The case asks for at least three executed queries",
                            {"found": len(queries)}))
    for q in queries:
        qid = q.get("id") or q.get("question") or "query"
        if not (q.get("question") or "").strip():
            issues.append(issue("error", qid, "query_without_question", "Query needs its question text"))
        if not (q.get("expression") or q.get("steps")):
            issues.append(issue("error", qid, "query_without_expression",
                                "Query needs an executable expression or steps"))
        if q.get("result") != "no_match" and not q.get("answer") and not q.get("expected_target"):
            issues.append(issue("warning", qid, "query_without_answer",
                                "Query has neither an answer nor an expected target"))
        if q.get("result") == "no_match" and not (q.get("why") or "").strip():
            issues.append(issue("warning", qid, "empty_result_without_reason",
                                "An empty query result must say why it is empty"))
    undetermined = graph.get("undetermined_relations")
    if undetermined is None:
        issues.append(issue("warning", "queries", "undetermined_not_declared",
                            "List the relations that could not be determined, so a reader knows "
                            "what the graph does not claim"))
    return issues


def check_all(graph: dict, manifest: dict) -> list[dict]:
    return (check_source_ids(graph, manifest)
            + check_cross_paper_mixing(graph)
            + check_generic_labels(graph)
            + check_locators(graph)
            + check_queries(graph))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    manifest = {"papers": [
        {"source_id": "10.1000/primary", "title": "Primary"},
        {"source_id": "10.1000/secondary", "title": "Secondary"},
    ]}
    graph = {
        "nodes": [
            {"id": "n1", "type": "method", "label": "the model",
             "evidence": [{"source_id": "10.1000/primary", "paragraph_id": "p-001"}]},
            {"id": "n2", "type": "method", "label": "the model",
             "evidence": [{"source_id": "10.1000/secondary", "paragraph_id": "p-101"}]},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "relation": "OUTPERFORMS", "target": "n2",
             "evidence": [{"source_id": "10.1000/primary", "paragraph_id": "p-002"},
                          {"source_id": "10.1000/unknown", "paragraph_id": "Page 3"}]},
        ],
        "queries": [{"id": "q1", "question": "Which model is compared?",
                     "expression": "n1 --OUTPERFORMS--> ?"}],
    }
    for i in check_all(graph, manifest):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
