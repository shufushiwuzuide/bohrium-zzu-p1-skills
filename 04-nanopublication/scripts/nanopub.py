#!/usr/bin/env python3
"""Build and verify evidence-anchored scientific assertions (nanopublication units).

Stdlib only. PyMuPDF optional (PDF input).

Commands
  extract  SOURCE --out work/source.json
  check    work/nanopub.json --source work/source.json --out work/qa.json
  export   work/nanopub.json --source work/source.json --outdir /app/output [--case-id ID]
  selftest

An assertion passes only when: it has exactly one subject/relation/object, the relation
is in the controlled vocabulary, its evidence quote occurs verbatim in the cited
paragraph, and the source metadata carries a real identifier. Anything else is reported,
not silently dropped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "nanopub-units/v1"

# Controlled relation vocabulary. Extend deliberately, not per case.
RELATIONS = {
    "USES": "the subject method/study uses the object material, tool, dataset or model",
    "TRAINED_ON": "the subject model is trained on the object dataset",
    "EVALUATED_ON": "the subject is evaluated on the object dataset or benchmark",
    "OUTPERFORMS": "the subject achieves a better measured result than the object (state metric and margin in qualifiers)",
    "COMPARABLE_TO": "no significant or meaningful difference was reported",
    "UNDERPERFORMS": "the subject achieves a worse measured result than the object",
    "CAUSES": "the source states or supports a causal claim from subject to object",
    "CORRELATES_WITH": "association only, no causal claim in the source",
    "SUPPORTS": "the subject result supports the object hypothesis",
    "CONTRADICTS": "the subject result conflicts with the object claim",
    "PART_OF": "the subject is a component or subset of the object",
    "HAS_LIMITATION": "the subject is limited by the object condition or scope",
    "MEASURED_AS": "the subject is quantified by the object metric/value",
    "REPORTS": "the subject reports the object value or finding",
}
CONFIDENCE = {"direct": "the quoted sentence states it", "indirect": "requires one inference step",
              "inferred": "author's reading, not stated"}
UNITS = re.compile(r"^\S+$")

DEFAULT_FIELD_DICTIONARY = {
    "assertion.id": "stable identifier, unique within one export",
    "assertion.text": "the single checkable claim, one judgement per field",
    "assertion.subject": "the entity the claim is about, as named in the paper",
    "assertion.relation": "controlled vocabulary value, direction subject -> object",
    "assertion.object": "the other end of the relation",
    "assertion.confidence": "direct | indirect | inferred",
    "assertion.qualifiers": "dataset, metric, margin, significance, dose, temperature …",
    "assertion.evidence[].paragraph_id": "paragraph id in the extracted source",
    "assertion.evidence[].quote": "verbatim span, ideally one sentence",
    "assertion.evidence[].kind": "direct | indirect",
    "assertion.evidence[].source_id": "must equal provenance.identifier",
    "provenance.identifier": "DOI / PMID / PMCID / arXiv id of the paper",
    "provenance.version": "preprint | v1 | published",
}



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


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# ------------------------------------------------------------------ extract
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


# -------------------------------------------------------------------- check
def check(doc: dict, source: dict) -> list[dict]:
    issues: list[dict] = []
    blocks = {b["id"]: b for b in source.get("blocks", [])}

    prov = doc.get("provenance") or {}
    for field in ("paper_title", "authors", "year", "identifier"):
        if not str(prov.get(field) or "").strip():
            issues.append(issue("error", "provenance", "missing_provenance", f"provenance.{field} is required"))
    if prov.get("identifier") and not re.match(r"^(10\.\d{4,9}/\S+|PMID:\d+|PMC\d+|arXiv:\S+)$", str(prov["identifier"]).strip()):
        issues.append(issue("warning", "provenance", "identifier_not_canonical",
                            "identifier is not a DOI/PMID/PMCID/arXiv id; a downstream tool cannot resolve it"))

    seen = set()
    for a in doc.get("assertions", []):
        aid = a.get("id")
        if not aid:
            issues.append(issue("error", "?", "missing_assertion_id", "Assertion needs an id"))
            continue
        if aid in seen:
            issues.append(issue("error", aid, "duplicate_assertion_id", "Duplicate assertion id"))
        seen.add(aid)

        text = (a.get("text") or "").strip()
        if not text:
            issues.append(issue("error", aid, "empty_assertion", "Assertion text is empty"))
        elif len(text) > 400:
            issues.append(issue("warning", aid, "assertion_too_long",
                                "Assertion is long enough to hide several claims; split it"))
        # compound assertions defeat the single-checkable-claim rule
        if text.count(";") + text.count(" and ") + text.count("；") >= 2:
            issues.append(issue("warning", aid, "likely_compound_assertion",
                                "Looks like multiple claims in one assertion; split into one claim each"))

        for field in ("subject", "object"):
            value = str(a.get(field) or "").strip()
            if not value:
                issues.append(issue("error", aid, f"missing_{field}", f"assertion.{field} is empty"))
        if not str(a.get("relation") or "").strip():
            issues.append(issue("error", aid, "missing_relation", "assertion.relation is empty"))
        elif a["relation"] not in RELATIONS:
            issues.append(issue("error", aid, "relation_not_in_vocabulary",
                                f"relation '{a['relation']}' is not in the controlled vocabulary",
                                {"allowed": sorted(RELATIONS)}))

        if a.get("confidence") not in CONFIDENCE:
            issues.append(issue("error", aid, "invalid_confidence",
                                "confidence must be direct / indirect / inferred"))
        if a.get("confidence") == "inferred" and not (a.get("inference_note") or "").strip():
            issues.append(issue("warning", aid, "inferred_without_note",
                                "An inferred assertion needs the reasoning that connects evidence to claim"))

        ev = a.get("evidence")
        if not isinstance(ev, list) or not ev:
            issues.append(issue("error", aid, "missing_evidence", "Assertion needs at least one evidence entry"))
            continue
        for e in ev:
            issues.extend(evidence_issues(e, blocks, aid))
        if all(e.get("kind") == "indirect" for e in ev) and a.get("confidence") == "direct":
            issues.append(issue("warning", aid, "direct_claim_indirect_evidence",
                                "Evidence is marked indirect but confidence is direct"))

        for key in ("qualifiers", "scope"):
            if a.get(key) is not None and not isinstance(a[key], (list, dict)):
                issues.append(issue("error", aid, "invalid_" + key, f"{key} must be a list or object"))

    # rubric-shaped granularity / evidence / chain checks
    try:
        from granularity import check_all as granularity_check
    except ImportError:
        from .granularity import check_all as granularity_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in granularity_check(doc, source):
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
                      f"paragraph '{pid}' has no text; evidence must be reviewed by hand")]
    if not quote:
        return [issue("error", owner, "evidence_without_quote", f"Evidence '{pid}' has no quote")]
    if norm(quote) not in norm(block.get("text", "")):
        return [issue("error", owner, "quote_not_verbatim",
                      f"Quote does not occur verbatim in '{pid}'", {"quote": quote[:160]})]
    if e.get("kind") not in {"direct", "indirect"}:
        return [issue("error", owner, "invalid_evidence_kind", "evidence.kind must be direct or indirect")]
    return []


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


# ------------------------------------------------------------------- export
def to_trig(doc: dict) -> str:
    """Minimal TriG: one named graph per assertion, so it is parseable without extras."""
    prov = doc.get("provenance") or {}
    base = "urn:nanopub:"
    lines = []
    for a in doc.get("assertions", []):
        g = f"<{base}{a.get('id')}>"
        lines.append(f"{g} {{")
        lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#subject>   "{esc(a.get("subject"))}" .')
        lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#relation> "{esc(a.get("relation"))}" .')
        lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#object>   "{esc(a.get("object"))}" .')
        lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#text>     "{esc(a.get("text"))}" .')
        for e in a.get("evidence", []):
            lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#evidence> "{esc(e.get("quote"))}" .')
            lines.append(f'  <{base}assertion/{a.get("id")}> <{base}v#evidenceAt> "{esc(e.get("source_id", ""))}#{esc(e.get("paragraph_id"))}" .')
        lines.append(f'  <{base}{a.get("id")}> <{base}v#assertion> <{base}assertion/{a.get("id")}> .')
        lines.append(f'  <{base}{a.get("id")}> <{base}v#source> <{base}source/{esc(prov.get("identifier"))}> .')
        lines.append("}")
        lines.append("")
    lines.append(f"<{base}source/{esc(prov.get('identifier'))}> {{")
    for key in ("paper_title", "authors", "year", "identifier", "version"):
        if prov.get(key):
            raw = prov[key]
            val = raw if isinstance(raw, (str, int, float)) else "; ".join(map(str, raw))
            lines.append(f'  <{base}source> <{base}v#{key}> "{esc(val)}" .')
    lines.append("}")
    # declare the vocabulary so a downstream reader does not have to guess it
    vocab = doc.get("vocabulary") or sorted(RELATIONS)
    lines.append("")
    lines.append(f"<{base}vocabulary> {{")
    for relation in vocab:
        meaning = RELATIONS.get(relation, "")
        lines.append(f'  <{base}vocab#{relation}> <{base}v#description> "{esc(meaning)}" .')
    lines.append("}")
    return "\n".join(lines) + "\n"


def esc(value) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def to_tsv(doc: dict) -> str:
    rows = ["assertion_id\tsubject\trelation\tobject\tconfidence\tsource_id\tparagraph_id\tquote"]
    for a in doc.get("assertions", []):
        for e in a.get("evidence", []) or [{"paragraph_id": "", "quote": "", "source_id": ""}]:
            rows.append("\t".join([
                str(a.get("id")), str(a.get("subject")), str(a.get("relation")), str(a.get("object")),
                str(a.get("confidence")), str(e.get("source_id", "")), str(e.get("paragraph_id")),
                str(e.get("quote", "")).replace("\t", " ").replace("\n", " "),
            ]))
    return "\n".join(rows) + "\n"


def export(args) -> int:
    doc = read_json(args.doc)
    source = read_json(args.source)
    issues = check(doc, source)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "assertions.trig").write_text(to_trig(doc), encoding="utf-8")
    (out / "assertions.tsv").write_text(to_tsv(doc), encoding="utf-8")
    write_json(out / "field-dictionary.json", doc.get("field_dictionary") or DEFAULT_FIELD_DICTIONARY)
    write_json(out / "nanopub.json", doc)
    write_json(out / "qa.json", {"issues": issues, **stats})

    status = "failed" if stats["errors"] else args.status
    if status == "success" and stats["warnings"]:
        status = "partial"
    result = {
        "case_id": args.case_id or doc.get("case_id") or "unknown",
        "status": status,
        "summary": {
            "assertions": len(doc.get("assertions", [])),
            "with_direct_evidence": sum(
                1 for a in doc.get("assertions", [])
                if any(e.get("kind") == "direct" for e in a.get("evidence", []) or [])),
            "source_sha256": source.get("source_sha256"),
            **stats,
        },
        "result": {"assertions_json": "nanopub.json", "trig": "assertions.trig",
                   "tsv": "assertions.tsv", "qa_file": "qa.json"},
        "sources": [{"file": source.get("source_file"), "sha256": source.get("source_sha256"),
                     "locator_scheme": "page + paragraph id (pNNNN-bNNN) with a verbatim quote"}],
        "uncertainties": list(doc.get("uncertainties") or []) + list(source.get("warnings") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": doc.get("limitations") or [
            "Verbatim quote and vocabulary checks are mechanical; whether a quote entails the claim still needs review.",
            "Linearly serialized formulae and subscript/superscript loss can change a numeric claim; check the original typesetting.",
        ],
        "change_records": doc.get("change_records") or [],
        "qa": stats,
    }
    write_json(out / "result.json", result)
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


# ----------------------------------------------------------------- commands
def cmd_extract(args) -> int:
    data = extract(Path(args.source))
    write_json(args.out, data)
    print(json.dumps({"out": args.out, "blocks": len(data["blocks"]), "warnings": data["warnings"]},
                     ensure_ascii=False))
    return 0


def cmd_check(args) -> int:
    issues = check(read_json(args.doc), read_json(args.source))
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    source = {"source_file": "synthetic.txt", "source_sha256": "x", "blocks": [
        {"id": "p0001-b001", "page": 1, "text": "Model A outperforms Model B by 2.5% on set C.", "readable": True}]}
    good = {
        "provenance": {"paper_title": "T", "authors": ["A"], "year": 2024, "identifier": "10.1000/xyz"},
        "vocabulary": sorted(RELATIONS),
        "field_dictionary": {"assertion.id": "stable identifier",
                             "assertion.text": "the single checkable claim",
                             "evidence.quote": "verbatim supporting span"},
        "assertions": [{
            "id": "a1", "subject": "Model A", "relation": "OUTPERFORMS", "object": "Model B",
            "text": "Model A outperforms Model B by 2.5% on set C.", "confidence": "direct",
            "qualifiers": {"metric": "accuracy", "margin": "2.5%"},
            "evidence": [{"paragraph_id": "p0001-b001", "quote": "outperforms Model B by 2.5% on set C",
                          "kind": "direct", "source_id": "10.1000/xyz"}]}]}
    assert not [i for i in check(good, source) if i["severity"] == "error"], check(good, source)

    paraphrased = json.loads(json.dumps(good))
    paraphrased["assertions"][0]["evidence"][0]["quote"] = "Model A is better than Model B"
    assert "quote_not_verbatim" in {i["code"] for i in check(paraphrased, source)}

    bad_rel = json.loads(json.dumps(good))
    bad_rel["assertions"][0]["relation"] = "IS_BETTER"
    assert "relation_not_in_vocabulary" in {i["code"] for i in check(bad_rel, source)}

    no_prov = json.loads(json.dumps(good))
    no_prov["provenance"]["identifier"] = ""
    assert "missing_provenance" in {i["code"] for i in check(no_prov, source)}

    compound = json.loads(json.dumps(good))
    compound["assertions"][0]["text"] = ("Model A outperforms Model B by 2.5% on set C, and "
                                          "it is also cheaper to train, and it needs less memory.")
    assert "compound_assertion" in {i["code"] for i in check(compound, source)}

    no_scope = json.loads(json.dumps(good))
    no_scope["assertions"][0]["qualifiers"] = {}
    no_scope["assertions"][0]["text"] = "Model A outperforms Model B."
    assert "claim_without_scope" in {i["code"] for i in check(no_scope, source)}

    broken_chain = json.loads(json.dumps(good))
    broken_chain["assertions"][0]["evidence"][0]["source_id"] = "10.9999/other"
    assert "source_id_mismatch" in {i["code"] for i in check(broken_chain, source)}

    print("selftest: PASS (verbatim evidence, controlled relation, provenance, compound claim, "
          "missing scope, broken chain)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("source"); e.add_argument("--out", required=True)
    e.set_defaults(func=cmd_extract)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--source", required=True)
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    x = sub.add_parser("export"); x.add_argument("doc"); x.add_argument("--source", required=True)
    x.add_argument("--outdir", required=True); x.add_argument("--case-id")
    x.add_argument("--status", default="success", choices=["success", "partial", "failed", "unable_to_judge"])
    x.set_defaults(func=export)
    s = sub.add_parser("selftest"); s.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"nanopub: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())