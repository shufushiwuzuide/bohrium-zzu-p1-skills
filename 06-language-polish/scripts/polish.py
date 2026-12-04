#!/usr/bin/env python3
"""Verify an academic polish pass: preserved facts, preserved hedging, logged edits.

Stdlib only.

Commands
  split    draft.md --out work/segments.json
  check    work/segments.json --glossary work/glossary.json --out work/qa.json
  finalize work/segments.json --glossary work/glossary.json --outdir /app/output [--case-id ID]
  selftest

What it actually enforces: every source sentence has a target sentence; numbers, units,
citations and cross-references survive; negation survives; hedging strength is not raised
or lowered; approved terminology is used; and every changed sentence carries an edit type
and a reason. Fluency is not checked and cannot be — that needs a reader.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "polish-segments/v1"

NUM = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?")
UNIT = re.compile(r"\b(?:%|mg|kg|g|mL|L|µL|uL|mM|µM|nM|M|h|min|s|ms|nm|µm|um|mm|cm|m|km|"
                  r"K|°C|Pa|kPa|MPa|GPa|eV|keV|MeV|Hz|kHz|MHz|GHz|V|mV|mA|A|W|kW|J|kJ|"
                  r"mol|mmol|Da|kDa|bp|kb|rpm|g/L|mg/L|µg/mL|r\.p\.m\.)\b")
CITE = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]|\([A-Z][A-Za-z'’-]+(?:\s+et\s+al\.)?,?\s+\d{4}[a-z]?\)")
XREF = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?|Section|Sect\.|Supplementary)\s*"
                  r"(?:\d+|[A-Z]\d*)(?:[A-Za-z])?|(?:图|表|式|第)\s*(?:\d+(?:\.\d+)*|[A-Z]\d*)", re.I)
NEG = re.compile(r"\b(?:not|no|never|neither|nor|none|without|cannot|can't|did not|does not|"
                 r"do not|was not|were not|is not|are not|un(?:able|clear|likely|changed))\b", re.I)
NEG_ZH = re.compile(r"不|未|无|没有|非|无法|不能|并非|并未|从未")
HEDGE_STRONG = re.compile(r"\b(?:demonstrates?|proves?|establishes?|confirms?|shows? that|"
                          r"significantly|substantial(?:ly)?|clearly|always|all|every)\b|"
                          r"显著|明显|证明|证实|必然|完全|始终|所有|充分说明", re.I)
HEDGE_WEAK = re.compile(r"\b(?:may|might|could|suggests?|suggested|appears?|seems?|possibly|"
                        r"potentially|likely|tends? to|approximately|about|roughly|nearly|"
                        r"in some cases|partially)\b|可能|或许|提示|表明|看来|似乎|约|大约|"
                        r"部分|在一定程度上|倾向于", re.I)
CONDITIONAL = re.compile(r"\b(?:if|unless|provided that|assuming|under .{0,40}conditions?|"
                         r"in the presence of|only when)\b", re.I)

EDIT_TYPES = {"grammar", "spelling", "punctuation", "word_choice", "collocation",
              "tense", "voice", "article", "preposition", "plurality", "sentence_split",
              "sentence_join", "terminology", "register", "redundancy", "connector",
              "clarity", "structure", "agreement", "hedge", "no_change"}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").replace("\u00ad", "")
    return re.sub(r"\s+", " ", text).strip()


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_glossary(path):
    if not path or not Path(path).exists():
        return []
    value = read_json(path)
    return value.get("terms", value) if isinstance(value, dict) else value


# ------------------------------------------------------------------- splitting
def split_sentences(text: str) -> list[str]:
    text = norm(text)
    if not text:
        return []
    # keep known abbreviations and citation brackets from ending a sentence
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\u0001", text)
    for abbr in ("Fig", "Figs", "Eq", "Eqs", "Ref", "Refs", "Tab", "No", "Nos", "vs",
                 "approx", "ca", "resp", "et al", "e.g", "i.e", "cf", "Dr", "Prof", "St",
                 "Sec", "Sect", "Suppl", "min", "max", "avg", "std"):
        protected = re.sub(rf"\b({re.escape(abbr)})\.", lambda m: m.group(1) + "\u0002", protected)
    protected = re.sub(r"\b([A-Z][a-z]{0,3})\.(?=\s+[A-Z])", lambda m: m.group(1) + "\u0002", protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\u201c\"])|(?<=[。！？])\s*", protected)
    out = []
    for p in parts:
        p = p.replace("\u0001", ".").replace("\u0002", ".").strip()
        if p:
            out.append(p)
    return out


def cmd_split(args) -> int:
    text = Path(args.draft).read_text(encoding="utf-8-sig")
    segments = []
    index = 0
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        heading = re.match(r"^(#{1,6}\s+.+)$", block)
        if heading:
            title = heading.group(1)
            segments.append({"id": f"s{index:03d}", "kind": "heading",
                             "source": title, "target": title, "edits": []})
            index += 1
            continue
        for sentence in split_sentences(block):
            segments.append({"id": f"s{index:03d}", "kind": "sentence",
                             "source": sentence, "target": "", "edits": []})
            index += 1
    write_json(args.out, {"schema": SCHEMA, "segments": segments,
                          "note": "Fill target for every segment; a sentence split across two "
                                  "targets uses two segments with the same source_id prefix."})
    print(json.dumps({"out": args.out, "segments": len(segments)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------- checking
def xref_key(value: str) -> str:
    """Reduce a cross-reference to its identifier so 图 2 and Fig. 2 compare equal."""
    ids = re.findall(r"\d+(?:\.\d+)*|[A-Z]\d*[A-Za-z]?", value, re.I)
    return ids[-1].lower() if ids else re.sub(r"\s+", "", value).lower()


def features(text: str) -> dict:
    return {
        "numbers": NUM.findall(text),
        "units": UNIT.findall(text),
        "citations": [re.sub(r"\s+", "", c) for c in CITE.findall(text)],
        "xrefs": [xref_key(x) for x in XREF.findall(text)],
        "negation": bool(NEG.search(text) or NEG_ZH.search(text)),
        "strong": HEDGE_STRONG.findall(text),
        "weak": HEDGE_WEAK.findall(text),
        "conditional": bool(CONDITIONAL.search(text)),
    }


def multiset_missing(expected: list[str], actual: list[str]) -> list[str]:
    remaining = list(actual)
    missing = []
    for item in expected:
        if item in remaining:
            remaining.remove(item)
        else:
            missing.append(item)
    return missing


def check(doc: dict, glossary: list[dict]) -> list[dict]:
    issues: list[dict] = []
    seen = set()
    for seg in doc.get("segments", []):
        sid = seg.get("id")
        if not sid:
            issues.append(issue("error", "?", "segment_without_id", "Segment needs an id"))
            continue
        if sid in seen:
            issues.append(issue("error", sid, "duplicate_segment_id", "Duplicate segment id"))
        seen.add(sid)

        source = seg.get("source") or ""
        target = seg.get("target") or ""
        if seg.get("kind") == "heading":
            if source and not target.strip():
                issues.append(issue("warning", sid, "heading_not_translated",
                                    "Heading has no target text"))
            continue
        if not source.strip():
            continue
        if not target.strip():
            issues.append(issue("error", sid, "missing_target", "Sentence has no edited text"))
            continue

        fs, ft = features(source), features(target)
        for key, code in (("numbers", "number_lost_or_changed"), ("citations", "citation_lost_or_changed"),
                          ("xrefs", "cross_reference_lost_or_changed"), ("units", "unit_lost_or_changed")):
            missing = multiset_missing(fs[key], ft[key])
            if missing:
                issues.append(issue("error", sid, code, f"Source {key} not present in edit", missing))

        if fs["negation"] and not ft["negation"]:
            issues.append(issue("error", sid, "negation_dropped", "Negation in the source is missing from the edit"))
        if ft["negation"] and not fs["negation"]:
            issues.append(issue("warning", sid, "negation_added", "Edit introduces a negation the source did not have"))

        if fs["weak"] and not ft["weak"] and ft["strong"]:
            issues.append(issue("error", sid, "hedge_strengthened",
                                "A hedged claim was rewritten as a strong claim",
                                {"weak": fs["weak"][:4], "strong": ft["strong"][:4]}))
        elif fs["weak"] and not ft["weak"]:
            issues.append(issue("warning", sid, "hedge_dropped",
                                "Hedging word disappeared; confirm the claim strength is unchanged"))
        if ft["strong"] and not fs["strong"] and not fs["weak"]:
            issues.append(issue("warning", sid, "strength_added",
                                "Edit adds an absolute or emphatic expression"))
        if fs["conditional"] and not ft["conditional"]:
            issues.append(issue("warning", sid, "condition_dropped",
                                "Conditional or scoped condition no longer explicit"))

        changed = norm(source) != norm(target)
        edits = seg.get("edits") or []
        if changed and not edits:
            issues.append(issue("error", sid, "unlogged_change",
                                "Sentence changed without an edit record"))
        if changed and not edits and not (seg.get("kept") or []):
            issues.append(issue("warning", sid, "no_preservation_note",
                                "A changed sentence should state which elements were kept "
                                "(numbers, citations, hedges) so a reader can check the edit"))
        if not changed and edits:
            issues.append(issue("warning", sid, "logged_without_change",
                                "Edit recorded but the text is unchanged"))
        for e in edits:
            if e.get("type") not in EDIT_TYPES:
                issues.append(issue("error", sid, "invalid_edit_type",
                                    f"edit type '{e.get('type')}' is not allowed", {"allowed": sorted(EDIT_TYPES)}))
            if not (e.get("reason") or "").strip():
                issues.append(issue("error", sid, "edit_without_reason",
                                    "Every edit needs the reason it was made"))
            if e.get("type") == "no_change" and changed:
                issues.append(issue("warning", sid, "no_change_type_on_changed_text",
                                    "Text changed but the edit type says no_change"))

    for term in glossary or []:
        src = (term.get("source") or "").strip()
        approved = (term.get("approved_target") or "").strip()
        if not src or not approved:
            issues.append(issue("error", "glossary", "invalid_glossary_entry",
                                "Glossary entries need source and approved_target"))
            continue
        hits = [s for s in doc.get("segments", [])
                if re.search(re.escape(src), s.get("source") or "", re.I)]
        for seg in hits:
            if approved not in (seg.get("target") or ""):
                issues.append(issue("error", seg.get("id"), "terminology_deviation",
                                    f"Approved rendering for '{src}' is missing", {"approved": approved}))

    # 改得对 / 说得像: rule-based grammar and register signals (see grammar_rules.py)
    try:
        from grammar_rules import check_all as rule_check
    except ImportError:
        from .grammar_rules import check_all as rule_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in rule_check(doc.get("segments", []), glossary, doc.get("genre")):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)
    return issues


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
    lines = ["# Polished text with sentence-level edit log", ""]
    for seg in doc.get("segments", []):
        if seg.get("kind") == "heading":
            lines += [f"## {seg.get('target') or seg.get('source')}", ""]
            continue
        lines.append(seg.get("target", ""))
        if seg.get("kept"):
            lines.append("")
            lines.append("> `" + str(seg.get('id')) + "` · kept unchanged · "
                         + "; ".join(str(k) for k in seg["kept"]))
            lines.append("")
        if seg.get("edits"):
            lines.append("")
            for e in seg["edits"]:
                lines.append(f"> `{seg['id']}` · {e.get('type')} · {e.get('reason')}"
                             + (f" · was: {e['before']}" if e.get("before") else ""))
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_pair(doc: dict) -> str:
    rows = ["| id | original | edited | edit type | reason |", "| --- | --- | --- | --- | --- |"]
    for seg in doc.get("segments", []):
        if seg.get("kind") == "heading":
            continue
        types = ", ".join(sorted({e.get("type", "") for e in seg.get("edits", [])})) or "unchanged"
        reason = " / ".join(e.get("reason", "") for e in seg.get("edits", [])) or "—"
        rows.append(f"| {seg.get('id')} | {cell(seg.get('source'))} | {cell(seg.get('target'))} | {types} | {cell(reason)} |")
    return "\n".join(rows) + "\n"


def render_kept(doc: dict) -> str:
    """每一项改写旁边都写明哪些内容被原样保留，供第三方判断这处该不该改。"""
    rows = ["| id | preserved elements |", "| --- | --- |"]
    any_row = False
    for seg in doc.get("segments", []):
        if seg.get("kind") == "heading" or not seg.get("kept"):
            continue
        any_row = True
        rows.append(f"| {seg.get('id')} | {cell('; '.join(str(k) for k in seg['kept']))} |")
    return "\n".join(rows) + "\n" if any_row else ""


def cell(value) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def finalize(args) -> int:
    doc = read_json(args.doc)
    glossary = load_glossary(args.glossary)
    issues = check(doc, glossary)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    changed = sum(1 for s in doc.get("segments", []) if s.get("kind") != "heading"
                  and norm(s.get("source")) != norm(s.get("target")))
    total = sum(1 for s in doc.get("segments", []) if s.get("kind") != "heading")
    status = "failed" if stats["errors"] else args.status
    if status == "success" and stats["warnings"]:
        status = "partial"

    (out / "polished.md").write_text(render(doc), encoding="utf-8")
    (out / "sentence-pairs.md").write_text(render_pair(doc), encoding="utf-8")
    kept = render_kept(doc)
    if kept:
        (out / "preserved.md").write_text(kept, encoding="utf-8")
    write_json(out / "segments.json", doc)
    write_json(out / "glossary.json", {"terms": glossary})
    write_json(out / "qa.json", {"issues": issues, **stats})
    write_json(out / "result.json", {
        "case_id": args.case_id or doc.get("case_id") or "unknown",
        "status": status,
        "summary": {"sentences": total, "changed_sentences": changed,
                    "unchanged_sentences": total - changed,
                    "glossary_terms": len(glossary), **stats},
        "result": {"polished_file": "polished.md", "pairs_file": "sentence-pairs.md",
                   "segments_file": "segments.json", "qa_file": "qa.json",
                   **({"preserved_file": "preserved.md"} if kept else {})},
        "sources": [{"file": args.source_name or doc.get("source_file") or "input draft",
                     "locator_scheme": "sentence id (sNNN) with original text kept verbatim alongside the edit"}],
        "uncertainties": list(doc.get("uncertainties") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": doc.get("limitations") or [
            "Mechanical checks cover numbers, units, citations, negation and hedging; fluency and register need a reader.",
            "Glossary enforcement only proves the approved string appears, not that it is the right sense.",
        ],
        "change_records": doc.get("change_records") or [],
        "qa": stats,
    })
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_check(args) -> int:
    issues = check(read_json(args.doc), load_glossary(args.glossary))
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    doc = {"segments": [
        {"id": "s000", "kind": "sentence",
         "source": "The treatment may reduce pain by 30% [12] in adults.",
         "target": "该疗法在成人中可能使疼痛减轻 30% [12]。",
         "edits": [{"type": "word_choice", "reason": "领域惯用表达", "before": "reduce pain"}]},
        {"id": "s001", "kind": "sentence", "source": "No effect was observed.",
         "target": "观察到效应。", "edits": [{"type": "clarity", "reason": "简化"}]},
    ]}
    glossary = [{"source": "treatment", "approved_target": "疗法"}]
    codes = {i["code"] for i in check(doc, glossary)}
    assert "negation_dropped" in codes, codes

    mild = json.loads(json.dumps(doc))
    mild["segments"][1]["target"] = "未观察到效应。"
    assert "number_lost_or_changed" not in {i["code"] for i in check(mild, glossary)}

    strengthening = json.loads(json.dumps(doc))
    strengthening["segments"][1]["target"] = "未观察到效应，且疗法 30% [12] 有效。"
    strengthening["segments"][0]["target"] = "该疗法在成人中使疼痛显著减轻 30% [12]。"
    codes2 = {i["code"] for i in check(strengthening, glossary)}
    assert "hedge_strengthened" in codes2, codes2

    unlogged = json.loads(json.dumps(mild))
    unlogged["segments"][1]["edits"] = []
    assert "unlogged_change" in {i["code"] for i in check(unlogged, glossary)}

    drift = json.loads(json.dumps(mild))
    drift["segments"][0]["target"] = "该干预在成人中可能使疼痛减轻 30% [12]。"
    assert "terminology_deviation" in {i["code"] for i in check(drift, glossary)}

    print("selftest: PASS (negation, hedging, edit log, terminology)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split"); s.add_argument("draft"); s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_split)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--glossary")
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    f = sub.add_parser("finalize"); f.add_argument("doc"); f.add_argument("--glossary")
    f.add_argument("--outdir", required=True); f.add_argument("--case-id")
    f.add_argument("--source-name"); f.add_argument("--status", default="success",
                                                    choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=finalize)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"polish: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())