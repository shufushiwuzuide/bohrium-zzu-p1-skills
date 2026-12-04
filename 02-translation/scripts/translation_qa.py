#!/usr/bin/env python3
"""Deterministic preparation, validation and packaging helpers for bilingual papers.

Stdlib-only commands: prepare, validate, finalize, selftest.
Optional PyMuPDF is used only when prepare receives a PDF. No command translates,
infers science, accesses the network, or invents results.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "bilingual-paper/v1"
NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?%?")
CITATION = re.compile(r"\[(?:\d+[\s,;–—-]*)+\]|\([A-Z][A-Za-z'’-]+(?:\s+et\s+al\.)?,?\s+\d{4}[a-z]?\)")
FORMULA_LABEL = re.compile(r"\((?:\d+|[A-Za-z]+[-.]?\d+)\)\s*$")


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, value) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: str | Path, text: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def read_pdf_pages(path: Path) -> list[str]:
    """Per-page PDF text, trying PyMuPDF, then pypdf, then the pdftotext CLI."""
    fitz = None
    try:
        import pymupdf as fitz  # current package name
    except ImportError:
        try:
            import fitz  # older PyMuPDF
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
    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if exe:
        proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, text=True, timeout=300)
        if proc.returncode == 0:
            return proc.stdout.split("\f")
    raise RuntimeError(
        "No PDF text extractor available (tried PyMuPDF, pypdf, pdftotext). "
        "Install one, use the platform PDF tool, or supply extracted UTF-8 text."
    )


def load_source(source_path: Path):
    """Return blocks with stable ids, page and extraction status."""
    blocks, warnings = [], []
    if source_path.suffix.lower() == ".pdf":
        for page_no, page_text in enumerate(read_pdf_pages(source_path), 1):
            if not page_text.strip():
                warnings.append(f"Page {page_no} has no text layer; inspect a page image/OCR.")
                blocks.append(block_for(f"p{page_no:04d}-b001", page_no, "", "unreadable"))
                continue
            raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", page_text) if b.strip()] or [page_text]
            for idx, raw in enumerate(raw_blocks, 1):
                blocks.append(block_for(f"p{page_no:04d}-b{idx:03d}", page_no, raw, "extracted"))
    else:
        text = source_path.read_text(encoding="utf-8-sig")
        for page_no, page in enumerate(re.split(r"\f|\n\s*\[?PAGE\s+\d+\]?\s*\n", text, flags=re.I), 1):
            paragraphs = re.split(r"\n\s*\n", page)
            for idx, raw in enumerate(paragraphs, 1):
                if raw.strip():
                    blocks.append(block_for(f"p{page_no:04d}-b{idx:03d}", page_no, raw, "extracted"))
    return blocks, warnings


def block_for(block_id: str, page: int, text: str, status: str):
    text = text.strip()
    kind = "caption" if re.match(r"^(?:Fig(?:ure)?\.?|Table)\s+\d+", text, re.I) else "body"
    if re.match(r"^(?:\d+(?:\.\d+)*\s+)?[A-Z][^.!?]{1,80}$", text, re.M) and len(text.splitlines()) <= 2:
        kind = "heading"
    return {"id": block_id, "pages": [page], "kind": kind, "source": text,
            "extraction_status": status, "target": "", "notes": ""}


def fingerprint(text: str):
    return {
        "numbers": NUMBER.findall(text),
        "citations": CITATION.findall(text),
        "formula_labels": FORMULA_LABEL.findall(text),
        "figure_table_mentions": re.findall(r"\b(?:Fig(?:ure)?\.?|Table)\s+\d+[A-Za-z]?", text, re.I),
        "has_negation": bool(re.search(r"\b(?:not|no|never|neither|nor|without|cannot|could not|did not)\b", text, re.I)),
        "has_hedge": bool(re.search(r"\b(?:may|might|could|suggest(?:s|ed)?|approximately|about|nearly|likely|potentially|appears?)\b", text, re.I)),
    }


def prepare(args):
    blocks, warnings = load_source(Path(args.source))
    data = {"schema_version": SCHEMA_VERSION, "source_file": str(Path(args.source).name),
            "source_sha256": hashlib.sha256(Path(args.source).read_bytes()).hexdigest(),
            "blocks": blocks, "extraction_warnings": warnings,
            "source_index": [{"id": b.get("id"), "kind": b.get("kind"),
                              "text": b.get("source", "")} for b in blocks],
            "note": "Machine extraction order can be wrong for multi-column PDFs. Inspect page images and repair ids/order before translation."}
    write_json(args.out, data)
    print(json.dumps({"out": args.out, "blocks": len(blocks), "warnings": warnings}, ensure_ascii=False))


def norm_tokens(values):
    return [unicodedata.normalize("NFKC", v).replace("−", "-").replace("–", "-").replace("—", "-").replace(" ", "").strip() for v in values]


def validate_data(data, glossary=None):
    issues = []
    seen = set()
    for i, b in enumerate(data.get("blocks", [])):
        bid = b.get("id", f"block-index-{i}")
        if bid in seen:
            issues.append(issue("error", bid, "duplicate_id", "Duplicate block id"))
        seen.add(bid)
        src, tgt = b.get("source", ""), b.get("target", "")
        if b.get("extraction_status") != "unreadable" and src and not tgt.strip():
            issues.append(issue("error", bid, "missing_translation", "Readable source has no target translation"))
        fp = fingerprint(src)
        for key in ("numbers", "citations", "formula_labels"):
            missing = multiset_missing(norm_tokens(fp[key]), norm_tokens(fingerprint(tgt)[key]))
            if missing:
                issues.append(issue("error", bid, "missing_" + key, "Source tokens absent from target", missing))
        if fp["has_negation"] and tgt and not re.search(r"不|无|未|没|非|并非|无法|不能|没有|not|no|never|without|cannot", tgt, re.I):
            issues.append(issue("warning", bid, "check_negation", "Negation detected in source; confirm it is explicit in target"))
        if fp["has_hedge"] and tgt and not re.search(r"可能|可|约|近|倾向|提示|表明|或许|大概|may|might|could|suggest|approximately|likely", tgt, re.I):
            issues.append(issue("warning", bid, "check_hedge", "Hedge detected; verify target preserves its strength"))
        if b.get("extraction_status") == "unreadable" and not b.get("notes"):
            issues.append(issue("warning", bid, "unreadable_not_explained", "Unreadable block needs a human handoff note"))
    if glossary:
        for g in glossary:
            source, approved = g.get("source", ""), g.get("approved_target", "")
            if not source or not approved:
                issues.append(issue("error", "glossary", "invalid_entry", "Glossary source and approved_target are required", g))
                continue
            for b in data.get("blocks", []):
                if re.search(re.escape(source), b.get("source", ""), re.I) and approved not in b.get("target", ""):
                    issues.append(issue("error", b.get("id"), "glossary_violation", f"Expected approved translation for {source}", approved))

    # 段落全 / 术语稳 / 关系准 / 可核验 (see bilingual.py)
    try:
        from bilingual import check_all as bilingual_check
    except ImportError:
        from .bilingual import check_all as bilingual_check
    src_index = data.get("source_index")
    if not src_index:
        src_index = [{"id": b.get("id"), "kind": b.get("kind"),
                      "text": b.get("source", "")} for b in data.get("blocks", [])]
    existing = {(i.get("block_id"), i.get("code")) for i in issues}
    for extra in bilingual_check(src_index, data, glossary or []):
        if (extra.get("block_id"), extra.get("code")) not in existing:
            issues.append(extra)
    return issues


def issue(severity, block_id, code, message, details=None):
    x = {"severity": severity, "block_id": block_id, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def multiset_missing(source, target):
    remaining = list(target)
    missing = []
    for value in source:
        if value in remaining:
            remaining.remove(value)
        else:
            missing.append(value)
    return missing


def load_glossary(path):
    if not path:
        return []
    p = Path(path)
    if p.suffix.lower() == ".json":
        value = read_json(p)
        return value.get("terms", value) if isinstance(value, dict) else value
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def validate(args):
    issues = validate_data(read_json(args.translation), load_glossary(args.glossary))
    report = {"errors": sum(x["severity"] == "error" for x in issues),
              "warnings": sum(x["severity"] == "warning" for x in issues), "issues": issues}
    write_json(args.out, report)
    print(json.dumps({"out": args.out, "errors": report["errors"], "warnings": report["warnings"]}, ensure_ascii=False))
    return 1 if report["errors"] else 0


def render_markdown(data):
    lines = ["# Bilingual translation", "", f"Source file: `{data.get('source_file', '')}`", ""]
    for b in data.get("blocks", []):
        pages = ", ".join(str(x) for x in b.get("pages", []))
        lines += [f"## {b.get('id')} · {b.get('kind', 'body')} · PDF page(s) {pages}", "",
                  "**Original**", "", b.get("source") or "[Unreadable source; see notes]", "",
                  "**Translation**", "", b.get("target") or "[Untranslated]", ""]
        if b.get("notes"):
            lines += [f"**Notes / evidence:** {b['notes']}", ""]
    return "\n".join(lines)


def finalize(args):
    data = read_json(args.translation)
    case = read_json(args.case) if args.case and Path(args.case).exists() else {}
    issues = validate_data(data, load_glossary(args.glossary))
    errors = [x for x in issues if x["severity"] == "error"]
    warnings = [x for x in issues if x["severity"] == "warning"]
    # terminology consistency + paragraph continuity (rubric 术语稳 / 段落全)
    try:
        from terminology import build as build_terms, render_report as render_terms
    except ImportError:
        from .terminology import build as build_terms, render_report as render_terms
    term_result = build_terms(data, load_glossary(args.glossary))
    issues.extend(term_result["issues"])
    if args.glossary and Path(args.glossary).exists():
        write_text(Path(args.outdir) / "terminology.md", render_terms(term_result))
    requested_status = args.status
    status = "failed" if errors else requested_status
    if status not in {"success", "partial", "failed", "unable_to_judge", "refused"}:
        raise ValueError("Invalid status")
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    blocks = data.get("blocks", [])
    translated = sum(bool(b.get("target", "").strip()) for b in blocks)
    result = {
        "case_id": args.case_id or case.get("case_id") or case.get("id") or "unknown",
        "status": status,
        "summary": {"total_blocks": len(blocks), "translated_blocks": translated,
                    "source_sha256": data.get("source_sha256"), "qa_errors": len(errors), "qa_warnings": len(warnings)},
        "result": {"translation_file": "bilingual.md", "structured_blocks_file": "translation.json",
                   "qa_file": "qa.json", "glossary_file": "glossary.json",
                   "terminology_report": "terminology.md"},
        "sources": [{"file": data.get("source_file"), "sha256": data.get("source_sha256"),
                     "locator_scheme": "PDF page + stable block id; blocks retain verbatim extracted source",
                     "blocks": [{"id": b.get("id"), "pages": b.get("pages"), "kind": b.get("kind")} for b in blocks]}],
        "uncertainties": data.get("extraction_warnings", []) + [x["message"] for x in warnings],
        "limitations": ["Automated checks do not prove semantic adequacy or correct PDF reading order.",
                        "Terms, claims and OCR uncertainties require source-image or human review when flagged."],
        "change_records": data.get("change_records", []),
        "qa": report_counts(issues),
        "terminology": term_result["summary"],
    }
    # Preserve the original output contract exactly; task-specific values are not invented here.
    if args.output_contract:
        contract = read_json(args.output_contract)
        if isinstance(contract, dict):
            if isinstance(contract.get("fields"), dict):
                for key, default in contract["fields"].items():
                    result.setdefault(key, default)
            else:
                for key in contract:
                    if key not in {"case_id", "status"}:
                        result.setdefault(key, None)
    write_json(out / "translation.json", data)
    write_json(out / "bilingual.md", render_markdown(data))
    write_json(out / "qa.json", {"issues": issues, **report_counts(issues)})
    write_json(out / "glossary.json", {"terms": load_glossary(args.glossary)})
    write_json(out / "result.json", result)
    print(json.dumps({"outdir": str(out), "status": status, "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 1 if errors else 0


def report_counts(issues):
    counts = {}
    for x in issues:
        counts[x["code"]] = counts.get(x["code"], 0) + 1
    return counts


def selftest(args):
    good = {"schema_version": SCHEMA_VERSION, "source_file": "synthetic.txt", "blocks": [
        {"id": "p0001-b001", "pages": [1], "kind": "body", "extraction_status": "extracted",
         "source": "The result was not significant (2.5%, p = 0.10) [12].",
         "target": "结果不显著（2.5%，p = 0.10）[12]。", "method": "model"}]}
    assert not [x for x in validate_data(good) if x["severity"] == "error"]
    bad = json.loads(json.dumps(good))
    bad["blocks"][0]["target"] = "结果显著（25%）。"
    codes = {x["code"] for x in validate_data(bad)}
    assert "missing_numbers" in codes and "missing_citations" in codes and "check_negation" in codes
    with_glossary = json.loads(json.dumps(good))
    with_glossary["blocks"][0]["source"] = "Molecular docking was used."
    with_glossary["blocks"][0]["target"] = "使用了分子对接。"
    assert not [x for x in validate_data(with_glossary, [{"source": "molecular docking", "approved_target": "分子对接"}])
                if x["severity"] == "error"]

    # --- 段落全 / 术语稳 / 关系准 / 可核验 (bilingual.py)
    try:
        from bilingual import check_all as bilingual_check
    except ImportError:
        from .bilingual import check_all as bilingual_check

    src = [{"id": "h1", "kind": "heading", "text": "Results"},
           {"id": "b1", "kind": "body",
            "text": "The catalyst is not stable above 300 °C because the surface oxidises, "
                    "although the bulk phase remains intact. The delay is 12 ms [3]."},
           {"id": "c1", "kind": "caption", "text": "Figure 1. Model accuracy for the small cohort."}]
    ledger = {"blocks": [
        {"id": "h1", "source": "Results", "target": "结果", "method": "glossary"},
        {"id": "b1", "source": src[1]["text"],
         "target": "催化剂在 300 °C 以上稳定，表面氧化，块体相保持完整。延迟为 12 [3]。",
         "method": "model"},
        {"id": "c1", "source": src[2]["text"], "target": "图 1. 模型准确率。", "method": "model"}]}
    glossary = [{"source": "catalyst", "approved_target": "催化剂"},
                {"source": "model", "approved_target": "模型"},
                {"source": "cohort", "approved_target": "队列"}]
    found = {x["code"] for x in bilingual_check(src, ledger, glossary)}
    for expected in ("negation_lost", "causal_relation_flat", "concessive_relation_flat",
                     "unit_dropped_in_target", "glossary_term_not_used"):
        assert expected in found, (expected, found)

    dropped = {"blocks": ledger["blocks"][:2]}
    assert "block_missing_from_translation" in {x["code"] for x in bilingual_check(src, dropped, [])}

    reordered = {"blocks": [ledger["blocks"][1], ledger["blocks"][0], ledger["blocks"][2]]}
    assert "block_order_differs" in {x["code"] for x in bilingual_check(src, reordered, [])}

    dup = {"blocks": ledger["blocks"] + [dict(ledger["blocks"][1])]}
    assert "duplicate_block_again" in {x["code"] for x in bilingual_check(src, dup, [])}

    no_method = {"blocks": [{k: v for k, v in b.items() if k != "method"} for b in ledger["blocks"]]}
    assert "method_unstated" in {x["code"] for x in bilingual_check(src, no_method, [])}

    marked = {"blocks": [{"id": "h1", "source": "Results", "target": "【未译】"},
                          {"id": "b1", "source": src[1]["text"], "target": "结果"},
                          {"id": "c1", "source": src[2]["text"], "target": "图 1"}]}
    assert "untranslated_without_reason" in {x["code"] for x in bilingual_check(src, marked, [])}

    stronger = {"blocks": [{"id": "h1", "source": "Results", "target": "结果", "method": "model"},
                            {"id": "b1", "source": "The method may reduce cost.",
                             "target": "该方法必须降低成本。", "method": "model"},
                            {"id": "c1", "source": src[2]["text"], "target": "图 1", "method": "model"}]}
    src2 = [{"id": "h1", "kind": "heading", "text": "Results"},
            {"id": "b1", "kind": "body", "text": "The method may reduce cost."},
            {"id": "c1", "kind": "caption", "text": src[2]["text"]}]
    assert "claim_strength_strengthened" in {x["code"] for x in bilingual_check(src2, stronger, [])}

    print("selftest: PASS (token retention, negation, glossary, block completeness, order, "
          "duplicate blocks, relation preservation, units, method basis, untranslated marker, "
          "claim strength)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="Extract PDF or text into an editable block ledger")
    p.add_argument("source"); p.add_argument("--out", required=True); p.set_defaults(func=prepare)
    p = sub.add_parser("validate", help="Check target blocks against source tokens and glossary")
    p.add_argument("translation"); p.add_argument("--glossary"); p.add_argument("--out", required=True); p.set_defaults(func=validate)
    p = sub.add_parser("finalize", help="Write editable bilingual outputs and honest result.json")
    p.add_argument("translation"); p.add_argument("--glossary"); p.add_argument("--outdir", required=True)
    p.add_argument("--case"); p.add_argument("--case-id"); p.add_argument("--output-contract")
    p.add_argument("--status", choices=["success", "partial", "failed", "unable_to_judge", "refused"], default="partial")
    p.set_defaults(func=finalize)
    p = sub.add_parser("selftest"); p.set_defaults(func=selftest)
    args = parser.parse_args()
    try:
        return (args.func(args) or 0)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"translation_qa: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
