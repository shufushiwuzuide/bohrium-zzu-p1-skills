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
    return issues


def claim_issues(claim: dict, keys: set, owner: str) -> list[dict]:
    out: list[dict] = []
    cid = claim.get("id") or (claim.get("text") or "")[:40]
    cites = claim.get("cites") or keys_of(claim.get("text") or "")
    if not cites:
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
        if name == "contributions" and block.get("items"):
            lines += ["### Contribution-to-evidence map", "",
                      "| # | Contribution | Supported by |", "| --- | --- | --- |"]
            for i, c in enumerate(block["items"], start=1):
                sup = "; ".join(f"{s.get('kind')}: {s.get('locator')}" for s in c.get("support") or [])
                lines.append(f"| C{i} | {cell(c.get('text'))} | {cell(sup)} |")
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
    library = read_json(args.library)["entries"] if args.library and Path(args.library).exists() else []
    issues = check(doc, library)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "introduction.md").write_text(render(doc), encoding="utf-8")
    (out / "evidence-map.md").write_text(render_evidence(doc), encoding="utf-8")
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
            "library_entries": len(library), **stats},
        "result": {"manuscript": "introduction.md", "evidence_map": "evidence-map.md",
                   "ledger": "intro.json", "qa_file": "qa.json"},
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
    library = read_json(args.library)["entries"] if args.library and Path(args.library).exists() else []
    issues = check(doc, library)
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    library = [{"key": "a", "title": "A", "authors": ["X"], "year": "2020"},
               {"key": "b", "title": "B", "authors": ["Y"], "year": "2021"}]
    doc = {"blocks": {
        "background": {"text": "Method A fails when the sample is small [a].",
                       "claims": [{"text": "Method A fails when the sample is small [a]", "cites": ["a"],
                                   "evidence_type": "direct", "locator": "Sec. 2, p.3",
                                   "quote": "A is unstable for n < 30"}]},
        "related_work": {"text": "Approaches split into two families [a] and [b].",
                         "claims": [{"text": "Two families [a][b]", "cites": ["a", "b"],
                                     "evidence_type": "review", "locator": "Sec. 3"}]},
        "gap": {"text": "No prior work tests this under small-sample conditions.",
                "derived_from": ["a"], "claims": []},
        "contributions": {"text": "We provide the first small-sample benchmark.",
                          "items": [{"id": "C1", "text": "A small-sample benchmark.",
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

    print("selftest: PASS (locator, support map, citation key, boilerplate, gap derivation)")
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