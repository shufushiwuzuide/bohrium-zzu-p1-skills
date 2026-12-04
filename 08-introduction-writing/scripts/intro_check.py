#!/usr/bin/env python3
"""Assemble and audit an Introduction / Related Work section against its evidence.

Stdlib only, offline.

Commands
  check    work/intro.json --library work/library.json --out work/qa.json
  finalize work/intro.json --library work/library.json --outdir /app/output [--case-id ID]
  selftest

The ledger is the answer: every cited claim points at a citation key plus a locator,
every contribution points at the figure/table/section that supports it, and the gap must
be derived from cited work rather than asserted.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA = "intro-ledger/v1"

REQUIRED_BLOCKS = {"background": "why this problem, and why now",
                   "related_work": "grouped comparison of prior approaches",
                   "gap": "what the cited work leaves unresolved",
                   "contributions": "what this paper adds, each mapped to evidence"}

CITE = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]|\[\s*[a-z][a-z0-9_-]*(?:\s*,\s*[a-z][a-z0-9_-]*)*\s*\]|"
                  r"\\(?:no)?cite[a-zA-Z]*\{([^}]*)\}", re.I)
BOILERPLATE = re.compile(
    r"in recent years[^.]{0,60}?(?:attracted|received)\s+(?:much|considerable|increasing)\s+attention|"
    r"has\s+attracted\s+(?:widespread|extensive|increasing)\s+attention|"
    r"with the development of (?:society|science and technology)|"
    r"近年来[^。]{0,40}?(?:受到|引起)[^。]{0,20}?(?:广泛|极大|越来越多)[^。]{0,10}?关注|"
    r"随着(?:社会|科技|科学技术的)发展", re.I)
OVERCLAIM = re.compile(r"\b(?:first|novel|unprecedented|revolutionary|state[- ]of[- ]the[- ]art|"
                       r"significantly better|substantially improves|perfect|always|never)\b|"
                       r"首次|首创|突破性|革命性|显著优于|大幅提升|完美|始终|从未", re.I)
HEDGE = re.compile(r"\b(?:may|might|could|suggest|indicates?|likely|in this setting|"
                   r"under .{0,30}conditions?)\b|可能|或许|提示|在一定条件下", re.I)


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def read_library(path: str | None) -> tuple[list[dict], dict]:
    """Load the citation library from JSON, BibTeX, a directory, or a text/PDF excerpt.

    Returns (entries, report). The report says what was read and what could not be, so a case
    that supplies PDFs without a text layer produces an honest note instead of a short library.
    """
    if not path:
        return [], {"source": "", "entries": 0, "unreadable": []}
    target = Path(path)
    if not target.exists():
        return [], {"source": str(target), "entries": 0,
                   "unreadable": [{"file": target.name, "reason": "not found"}]}
    if target.suffix.lower() == ".json":
        data = read_json(target)
        entries = data.get("entries") if isinstance(data, dict) else data
        entries = [{"source": "json", **e} if "source" not in e else e for e in entries or []]
        # same counts as the BibTeX/PDF path, so the summary never overstates what was read
        return entries, {
            "source": str(target),
            "entries": len(entries),
            "with_abstract": sum(1 for e in entries if str(e.get("abstract") or "").strip()),
            "with_year": sum(1 for e in entries if str(e.get("year") or "").strip()),
            "with_authors": sum(1 for e in entries if str(e.get("authors") or "").strip()),
            "unreadable": [],
        }
    try:
        from library import load as load_library, summarise
    except ImportError:
        from .library import load as load_library, summarise
    result = load_library(target)
    return result["entries"], {**summarise(result), "unreadable": result["unreadable"]}


def keys_of(text: str) -> list[str]:
    out: list[str] = []
    for m in CITE.finditer(text or ""):
        if m.group(1):
            out.extend(k.strip() for k in m.group(1).split(",") if k.strip())
        elif not m.group(0).strip("[] \t").isdigit():
            inner = m.group(0).strip().strip("[]")
            out.extend(k.strip() for k in inner.split(",") if k.strip())
    return out


def markers(text: str) -> list[str]:
    return [m.group(0) for m in CITE.finditer(text or "")]


# ------------------------------------------------------------------- checking
def check(doc: dict, library: list[dict]) -> list[dict]:
    issues: list[dict] = []
    keys = {e.get("key") for e in library}
    blocks = doc.get("blocks") or {}

    for name, purpose in REQUIRED_BLOCKS.items():
        block = blocks.get(name)
        if block is None:
            issues.append(issue("error", name, "missing_block", f"Missing '{name}' block: {purpose}"))
            continue
        if not (block.get("text") or "").strip():
            issues.append(issue("error", name, "empty_block", f"Block '{name}' has no text"))

    for name, block in blocks.items():
        text = block.get("text") or ""
        if BOILERPLATE.search(text):
            issues.append(issue("warning", name, "boilerplate_opening",
                                "Generic 'recent years attracted attention' phrasing; state the concrete problem instead"))
        cites_ok = markers(text) or (name == "gap" and (block.get("derived_from") or []))
        if name in {"background", "related_work", "gap"} and not cites_ok:
            issues.append(issue("warning", name, "block_without_citation",
                                f"'{name}' asserts things about prior work without citing any of it"))

        for claim in block.get("claims") or []:
            issues.extend(claim_issues(claim, keys, name))
        if name == "contributions":
            for c in block.get("items") or []:
                issues.extend(contribution_issues(c))
            if not block.get("items"):
                issues.append(issue("error", name, "no_contributions",
                                    "Contributions block needs at least one item"))

    gap = blocks.get("gap") or {}
    if gap and not (gap.get("derived_from") or []):
        issues.append(issue("error", "gap", "gap_not_derived",
                            "The gap must name the cited works whose limitation it comes from"))
    stated = (gap.get("text") or "")
    if OVERCLAIM.search(stated):
        issues.append(issue("warning", "gap", "gap_overclaimed",
                            "Gap statement contains an absolute or promotional phrase"))

    for c in blocks.get("contributions", {}).get("items") or []:
        text = c.get("text") or ""
        if OVERCLAIM.search(text) and not HEDGE.search(text):
            issues.append(issue("warning", c.get("id"), "contribution_overclaimed",
                                "Contribution asserts an absolute novelty or superiority without scope"))
    # rubric-shaped coverage and comparison checks (写作08 分组比较 / 引用覆盖)
    try:
        from coverage import check_all as coverage_check
    except ImportError:
        from .coverage import check_all as coverage_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    library_keys = {str(e.get("key")) for e in library if e.get("key")}
    for extra in coverage_check(doc, library_keys):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)

    # 立得住 / 分得清 / 说得实 / 对得上 at argument level (see argument.py)
    try:
        from argument import check_all as argument_check
    except ImportError:
        from .argument import check_all as argument_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in argument_check(doc, library, doc.get("available_artifacts") or []):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)

    # 事实与来源映射: the prose itself, and the citation metadata (see trace.py)
    try:
        from trace import check_all as trace_check
    except ImportError:
        from .trace import check_all as trace_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in trace_check(doc, library):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)
    return issues


def claim_issues(claim: dict, keys: set, owner: str) -> list[dict]:
    out: list[dict] = []
    cid = claim.get("id") or (claim.get("text") or "")[:40]
    cites = claim.get("cites") or keys_of(claim.get("text") or "")
    if not cites and claim.get("evidence_type") != "author_judgment":
        out.append(issue("warning", cid, "claim_without_citation",
                         "Claim about prior work has no citation"))
    for k in cites:
        if k not in keys:
            out.append(issue("error", cid, "unknown_citation",
                             f"citation key '{k}' is not in the library"))
    kind = claim.get("evidence_type")
    if kind not in {"direct", "review", "author_judgment"}:
        out.append(issue("error", cid, "invalid_evidence_type",
                         "evidence_type must be direct / review / author_judgment"))
    if kind == "direct":
        if not (claim.get("locator") or "").strip():
            out.append(issue("error", cid, "direct_claim_without_locator",
                             "A direct claim needs a locator (section, page, figure or quote) in the cited work"))
        if not (claim.get("quote") or "").strip():
            out.append(issue("warning", cid, "direct_claim_without_quote",
                             "Add the sentence from the cited work that supports this claim"))
    if kind == "review" and not (claim.get("locator") or "").strip():
        out.append(issue("warning", cid, "review_claim_without_locator",
                         "A claim about a review needs where in that review it appears"))
    return out


def contribution_issues(c: dict) -> list[dict]:
    out: list[dict] = []
    cid = c.get("id") or (c.get("text") or "")[:40]
    if not (c.get("text") or "").strip():
        out.append(issue("error", cid, "empty_contribution", "Contribution needs text"))
    support = c.get("support") or []
    if not support:
        out.append(issue("error", cid, "contribution_without_support",
                         "Every contribution must point at the figure/table/section/result that shows it"))
    for s in support:
        if not (s.get("locator") or "").strip():
            out.append(issue("error", cid, "support_without_locator", "Support entry needs a locator"))
        if s.get("kind") not in {"figure", "table", "section", "result", "dataset", "code"}:
            out.append(issue("warning", cid, "support_kind_unclear",
                             "support.kind should be figure/table/section/result/dataset/code"))
    return out


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def counts(issues):
    by = {}
    for i in issues:
        by[i["code"]] = by.get(i["code"], 0) + 1
    return {"errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues), "by_code": by}


# --------------------------------------------------------------------- output
def render(doc: dict) -> str:
    blocks = doc.get("blocks") or {}
    lines = [f"# {doc.get('title') or 'Introduction and Related Work'}", ""]
    order = [("background", "1. Background"), ("related_work", "2. Related work"),
             ("gap", "3. Research gap"), ("contributions", "4. Contributions")]
    for name, heading in order:
        block = blocks.get(name) or {}
        lines += [f"## {heading}", "", (block.get("text") or "").strip(), ""]
        if name == "related_work" and block.get("groups"):
            lines += ["### Comparison groups", "",
                      "| Group | Works | Comparison dimension | Trade-off observed |",
                      "| --- | --- | --- | --- |"]
            for g in block["groups"]:
                lines.append(f"| {cell(g.get('name'))} | {cell(', '.join(g.get('works') or []))} | "
                             f"{cell(g.get('dimension'))} | {cell(g.get('tradeoff'))} |")
            lines.append("")
            notes = [n for g in block["groups"] for n in (g.get("notes") or [])]
            if notes:
                lines += ["### What each work concluded, and where it stops", "",
                          "| work | conclusion | applies under | limitation | locator |",
                          "| --- | --- | --- | --- | --- |"]
                for n in notes:
                    lines.append(f"| {cell(n.get('key'))} | {cell(n.get('conclusion'))} | "
                                 f"{cell(n.get('condition'))} | {cell(n.get('limitation'))} | "
                                 f"{cell(n.get('locator'))} |")
                lines.append("")
        if name == "contributions" and block.get("items"):
            lines += ["### Contribution-to-evidence map", "",
                      "| # | Contribution | Answers gap claim | Supported by |",
                      "| --- | --- | --- | --- |"]
            for i, c in enumerate(block["items"], start=1):
                sup = "; ".join(f"{s.get('kind')}: {s.get('locator')}" for s in c.get("support") or [])
                lines.append(f"| C{i} | {cell(c.get('text'))} | "
                             f"{cell(', '.join(c.get('addresses') or []) or '—')} | {cell(sup)} |")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def cell(value) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def render_evidence(doc: dict) -> str:
    rows = ["| claim | citation | evidence type | locator | quote |",
            "| --- | --- | --- | --- | --- |"]
    for name, block in (doc.get("blocks") or {}).items():
        for claim in block.get("claims") or []:
            rows.append(f"| {cell((claim.get('text') or '')[:90])} | {cell(', '.join(claim.get('cites') or []))} | "
                        f"{cell(claim.get('evidence_type'))} | {cell(claim.get('locator'))} | {cell(claim.get('quote'))} |")
    return "\n".join(rows) + "\n"


def finalize(args) -> int:
    doc = read_json(args.doc)
    library, library_report = read_library(args.library)
    issues = check(doc, library)
    if library_report.get("unreadable"):
        issues.append(issue("warning", "library", "library_source_unreadable",
                            f"{len(library_report['unreadable'])} supplied item(s) could not be read; "
                            "the citation check covers only what was parsed",
                            {"items": library_report["unreadable"][:5]}))
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "introduction.md").write_text(render(doc), encoding="utf-8")
    (out / "evidence-map.md").write_text(render_evidence(doc), encoding="utf-8")
    try:
        from trace import evidence_index, human_review, render_trace
    except ImportError:
        from .trace import evidence_index, human_review, render_trace
    (out / "trace.md").write_text(render_trace(doc), encoding="utf-8")
    (out / "human-review.md").write_text(human_review(doc, issues), encoding="utf-8")
    write_json(out / "intro.json", doc)
    write_json(out / "qa.json", {"issues": issues, **stats})

    status = "failed" if stats["errors"] else args.status
    if status == "success" and stats["warnings"]:
        status = "partial"
    write_json(out / "result.json", {
        "case_id": args.case_id or doc.get("case_id") or "unknown",
        "status": status,
        "summary": {
            "blocks": len(doc.get("blocks") or {}),
            "claims": sum(len(b.get("claims") or []) for b in (doc.get("blocks") or {}).values()),
            "contributions": len((doc.get("blocks") or {}).get("contributions", {}).get("items") or []),
            "library_entries": len(library),
            "library_with_abstract": library_report.get("with_abstract", len(library)),
            "library_unreadable": len(library_report.get("unreadable") or []), **stats},
        "result": {"manuscript": "introduction.md", "evidence_map": "evidence-map.md",
                   "prose_trace": "trace.md", "human_review": "human-review.md",
                   "ledger": "intro.json", "qa_file": "qa.json"},
        "evidence_index": evidence_index(doc),
        "library": {k: v for k, v in library_report.items() if k != "unreadable"}
                   | {"unreadable": (library_report.get("unreadable") or [])[:10]},
        "sources": [{"file": args.source_name or doc.get("source_name") or "case material",
                     "locator_scheme": "citation key + section/page/figure locator; contribution -> evidence table"}],
        "uncertainties": list(doc.get("uncertainties") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": doc.get("limitations") or [
            "Citations are checked for existence in the supplied library, not for whether the cited work says this.",
            "Grouping and gap derivation are editorial judgements; the ledger exposes them for review.",
        ],
        "change_records": doc.get("change_records") or [],
        "qa": stats,
    })
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_check(args) -> int:
    doc = read_json(args.doc)
    library, report = read_library(args.library)
    issues = check(doc, library)
    if report.get("unreadable"):
        issues.append(issue("warning", "library", "library_source_unreadable",
                            f"{len(report['unreadable'])} supplied item(s) could not be read"))
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    library = [{"key": "a", "title": "A", "authors": ["X"], "year": "2020"},
               {"key": "b", "title": "B", "authors": ["Y"], "year": "2021"}]
    doc = {"available_artifacts": ["Table 1", "Fig. 2"],
           "blocks": {
        "background": {"text": "Method A fails when the sample is below 30 cases [a], while B needs "
                                  "a 100-case budget [b].",
                       "claims": [{"text": "Method A fails when the sample is small [a]", "cites": ["a"],
                                   "evidence_type": "direct", "locator": "Sec. 2, p.3",
                                   "quote": "A is unstable for n < 30"}]},
        "related_work": {"text": "Approaches split into two families [a] and [b].",
                         "groups": [{"name": "Family 1", "works": ["a", "b"],
                                     "dimension": "sample size",
                                     "tradeoff": "accurate on small n, quadratic memory",
                                     "notes": [
                                         {"key": "a", "conclusion": "stable only above 30 cases",
                                          "condition": "dense features, single domain",
                                          "limitation": "no test below 30 cases", "locator": "Sec. 2"},
                                         {"key": "b", "conclusion": "accurate on large samples",
                                          "condition": "n > 100",
                                          "limitation": "quadratic memory", "locator": "Table 2"}]}],
                         "claims": [{"text": "Two families [a][b]", "cites": ["a", "b"],
                                     "evidence_type": "review", "locator": "Sec. 3"}]},
        "gap": {"text": "No prior work tests this under small-sample conditions [a].",
                "derived_from": ["a"],
                "claims": [{"id": "g1", "text": "all experiments use n > 100 [a]", "cites": ["a"],
                            "evidence_type": "direct", "locator": "Table 4",
                            "quote": "all experiments use n > 100"}]},
        "contributions": {"text": "We provide the first small-sample benchmark.",
                          "items": [{"id": "C1", "text": "A small-sample benchmark.",
                                     "addresses": ["g1"],
                                     "support": [{"kind": "table", "locator": "Table 1"}]}]},
    }}
    assert not [i for i in check(doc, library) if i["severity"] == "error"], check(doc, library)

    missing_quote = json.loads(json.dumps(doc))
    del missing_quote["blocks"]["background"]["claims"][0]["locator"]
    assert "direct_claim_without_locator" in {i["code"] for i in check(missing_quote, library)}

    no_support = json.loads(json.dumps(doc))
    no_support["blocks"]["contributions"]["items"][0]["support"] = []
    assert "contribution_without_support" in {i["code"] for i in check(no_support, library)}

    bad_key = json.loads(json.dumps(doc))
    bad_key["blocks"]["related_work"]["claims"][0]["cites"] = ["zzz"]
    assert "unknown_citation" in {i["code"] for i in check(bad_key, library)}

    boiler = json.loads(json.dumps(doc))
    boiler["blocks"]["background"]["text"] = "In recent years, this topic has attracted much attention."
    assert "boilerplate_opening" in {i["code"] for i in check(boiler, library)}

    no_gap = json.loads(json.dumps(doc))
    no_gap["blocks"]["gap"]["derived_from"] = []
    assert "gap_not_derived" in {i["code"] for i in check(no_gap, library)}

    no_groups = json.loads(json.dumps(doc))
    del no_groups["blocks"]["related_work"]["groups"]
    assert "no_comparison_groups" in {i["code"] for i in check(no_groups, library)}

    no_tradeoff = json.loads(json.dumps(doc))
    del no_tradeoff["blocks"]["related_work"]["groups"][0]["tradeoff"]
    assert "group_without_tradeoff" in {i["code"] for i in check(no_tradeoff, library)}

    trend = json.loads(json.dumps(doc))
    trend["blocks"]["background"]["text"] = "In recent years, this has attracted much attention [a]."
    assert "background_is_trend_phrase" in {i["code"] for i in check(trend, library)}

    same_support = json.loads(json.dumps(doc))
    same_support["blocks"]["contributions"]["items"].append(
        {"id": "C2", "text": "Another claim.",
         "support": [{"kind": "table", "locator": "Table 1"}]})
    assert "duplicate_contribution_support" in {i["code"] for i in check(same_support, library)}

    # --- argument-level checks (argument.py)
    no_note = json.loads(json.dumps(doc))
    no_note["blocks"]["related_work"]["groups"][0]["notes"] = [
        no_note["blocks"]["related_work"]["groups"][0]["notes"][0]]
    assert "work_without_note" in {i["code"] for i in check(no_note, library)}

    thin_note = json.loads(json.dumps(doc))
    del thin_note["blocks"]["related_work"]["groups"][0]["notes"][0]["limitation"]
    assert "note_without_limitation" in {i["code"] for i in check(thin_note, library)}

    copied = json.loads(json.dumps(doc))
    long_abs = ("We find that the method remains stable above thirty cases in dense feature "
                "single domain benchmarks and degrades sharply below that threshold")
    copied_lib = json.loads(json.dumps(library))
    copied_lib[0]["abstract"] = long_abs
    copied["blocks"]["related_work"]["groups"][0]["notes"][0]["conclusion"] = long_abs
    assert "note_copied_from_abstract" in {i["code"] for i in check(copied, copied_lib)}

    one_cite = json.loads(json.dumps(doc))
    one_cite["blocks"]["background"]["text"] = "Method A fails below 30 cases [a]."
    one_cite["blocks"]["background"]["claims"] = one_cite["blocks"]["background"]["claims"][:1]
    assert "background_cites_too_few" in {i["code"] for i in check(one_cite, library)}

    no_constraint = json.loads(json.dumps(doc))
    no_constraint["blocks"]["background"]["text"] = "Methods a [a] and b [b] are both used in practice."
    assert "background_without_constraint" in {i["code"] for i in check(no_constraint, library)}

    gap_late = json.loads(json.dumps(doc))
    gap_late["blocks"]["gap"]["derived_from"] = ["a", "b"]
    gap_late["blocks"]["related_work"]["groups"][0]["works"] = ["a"]
    gap_late["blocks"]["related_work"]["claims"] = [
        {"text": "One family [a]", "cites": ["a"], "evidence_type": "review", "locator": "S3"}]
    assert "gap_work_not_cited_earlier" in {i["code"] for i in check(gap_late, library)}

    unaddressed = json.loads(json.dumps(doc))
    unaddressed["blocks"]["contributions"]["items"][0].pop("addresses")
    assert "contributions_do_not_address_gap" in {i["code"] for i in check(unaddressed, library)}

    fake_artefact = json.loads(json.dumps(doc))
    fake_artefact["blocks"]["contributions"]["items"][0]["support"][0]["locator"] = "Table 9"
    assert "support_locator_not_in_material" in {i["code"] for i in check(fake_artefact, library)}

    universal = json.loads(json.dumps(doc))
    universal["blocks"]["contributions"]["items"][0]["text"] = "A benchmark for all settings."
    assert "contribution_scope_unbounded" in {i["code"] for i in check(universal, library)}

    judgement = json.loads(json.dumps(doc))
    judgement["blocks"]["gap"]["claims"].append(
        {"id": "g2", "text": "Small samples are the most useful regime.",
         "cites": [], "evidence_type": "author_judgment"})
    assert "author_judgment_not_marked" in {i["code"] for i in check(judgement, library)}

    stale_lib = [{"key": "a", "year": "2001"}, {"key": "b", "year": "2002"},
                 {"key": "c", "year": "2025"}]
    assert "no_recent_work_cited" in {i["code"] for i in check(doc, stale_lib)}

    must = [{"key": "a", "year": "2020"}, {"key": "b", "year": "2021"},
            {"key": "c", "year": "2021", "must_cite": True}]
    assert "required_work_not_cited" in {i["code"] for i in check(doc, must)}

    # --- 事实与来源映射 / 引用元数据 (trace.py)
    try:
        from trace import check_all as trace_check
    except ImportError:
        from .trace import check_all as trace_check
    library_ok = [
        {"key": "a", "authors": "A. Author", "year": "2019", "venue": "J. X"},
        {"key": "b", "authors": "B. Author", "year": "2021", "venue": "Conf. Y"},
    ]
    traced = {"blocks": {
        "background": {
            "text": "Smoothing degrades below 30 cases [a], and propagation pays 3.2% overhead [b].",
            "claims": [
                {"id": "t1", "text": "Smoothing degrades below 30 cases [a]", "cites": ["a"],
                 "evidence_type": "direct", "locator": "Sec. 2", "quote": "degrades below 30"},
                {"id": "t2", "text": "propagation pays overhead [b]", "cites": ["b"],
                 "evidence_type": "direct", "locator": "Sec. 4", "quote": "overhead"}]},
        "gap": {"text": "Neither route measures below 30 cases [a][b].", "derived_from": ["a", "b"],
                "claims": [{"id": "t3", "text": "Neither route measures below 30 cases [a][b]",
                            "cites": ["a", "b"], "evidence_type": "direct", "locator": "Sec. 2"}]}}}
    codes_trace = {i["code"] for i in trace_check(traced, library_ok)}
    assert "number_not_ledgered" in codes_trace, codes_trace   # 3.2% is in no claim
    assert not ({"marker_without_claim", "claim_cite_not_in_prose"} & codes_trace), codes_trace

    library_d = library_ok + [{"key": "d", "authors": "D. Author", "year": "2022",
                              "venue": "Conf. Z"}]
    orphan = json.loads(json.dumps(traced))
    orphan["blocks"]["background"]["text"] += " A further claim [d]."
    assert "marker_without_claim" in {i["code"] for i in trace_check(orphan, library_d)}

    stale = json.loads(json.dumps(traced))
    stale["blocks"]["gap"]["text"] = "Nothing is said about the small-sample regime at all."
    assert "claim_not_rendered" in {i["code"] for i in trace_check(stale, library_ok)}

    bad_lib = library_ok + [{"key": "c", "title": "no metadata"},
                           {"key": "a", "authors": "A. Author", "year": "20xx"}]
    meta = {i["code"] for i in trace_check(traced, bad_lib)}
    assert {"metadata_missing_authors", "metadata_missing_year",
            "metadata_year_not_a_year", "duplicate_library_key"} <= meta, meta

    mixed = json.loads(json.dumps(traced))
    mixed["blocks"]["gap"]["text"] = "Neither route measures below 30 cases \\cite{a}."
    assert "citation_style_mixed" in {i["code"] for i in trace_check(mixed, library_ok)}

    # --- 引用库读取: BibTeX, directory, missing metadata (library.py)
    try:
        from library import load as load_library, parse_bib
    except ImportError:
        from .library import load as load_library, parse_bib
    bib = ("@article{a, author={A. Author}, title={T}, journal={J. X}, year={2019},\n"
           "  abstract={We show it degrades.}}\n"
           "@inproceedings{b, author={B. Author}, title={U}, booktitle={Conf. Y}, year={2021}}\n"
           "@misc{c, title={No fields}}\n")
    parsed = parse_bib(bib)
    assert [e["key"] for e in parsed] == ["a", "b", "c"], parsed
    assert parsed[0]["venue"] == "J. X" and parsed[0]["year"] == "2019", parsed[0]
    import tempfile
    tmp_bib = Path(tempfile.mkdtemp())
    (tmp_bib / "lib.bib").write_text(bib, encoding="utf-8")
    loaded = load_library(tmp_bib / "lib.bib")
    assert len(loaded["entries"]) == 3 and not loaded["unreadable"], loaded
    assert sum(1 for e in loaded["entries"] if e.get("abstract")) == 1, loaded
    entries_bib, report_bib = read_library(str(tmp_bib / "lib.bib"))
    assert len(entries_bib) == 3 and report_bib["with_year"] == 2, report_bib
    weak = {i["code"] for i in trace_check(traced, entries_bib)}
    assert "metadata_missing_authors" in weak or "citation_key_unknown" in weak, weak

    # the same work from two files is merged, not counted twice; a real clash is reported
    (tmp_bib / "also.json").write_text(json.dumps({"entries": [
        {"key": "a", "authors": "A. Author", "title": "T", "year": "2019"},
        {"key": "b", "authors": "B. Author", "title": "Different title", "year": "1999"}]}),
        encoding="utf-8")
    merged_entries, merged_report = read_library(str(tmp_bib))
    assert len(merged_entries) == 3, [e["key"] for e in merged_entries]
    assert merged_report["merged_from_two_sources"] == 1, merged_report
    assert merged_report["metadata_conflicts"] == 1, merged_report

    phantom = json.loads(json.dumps(traced))
    phantom["available_artifacts"] = ["Table 1"]
    phantom["blocks"]["background"]["text"] += " See Table 9."
    assert "prose_artifact_not_available" in {i["code"] for i in trace_check(phantom, library_ok)}

    import tempfile as _tempfile
    _entries_missing, report_missing = read_library(str(Path(tempfile.mkdtemp()) / "nope.bib"))
    assert report_missing["unreadable"], report_missing

    print("selftest: PASS (locator, support map, citation key, boilerplate, gap derivation, "
          "comparison groups, trend phrasing, duplicated support, per-work notes, abstract copying, "
          "background depth, gap continuity, contribution-gap link, artefact resolution, "
          "scope, author judgement, recency, must-cite, prose-ledger alignment, "
          "untraced numbers, orphan markers, stale claims, citation metadata, artefact mentions, "
          "bibtex library, missing library, cross-file merge)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--library")
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    f = sub.add_parser("finalize"); f.add_argument("doc"); f.add_argument("--library")
    f.add_argument("--outdir", required=True); f.add_argument("--case-id")
    f.add_argument("--source-name"); f.add_argument("--status", default="success",
                                                    choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=finalize)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"intro: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())