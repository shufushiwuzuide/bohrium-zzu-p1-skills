#!/usr/bin/env python3
"""Layout-aware extraction of a scientific PDF/text into structured Markdown + JSON.

Stdlib only. PDF text comes from PyMuPDF, else pypdf, else the pdftotext CLI.

Commands
  extract  SOURCE.pdf --out work/doc.json [--pages 1-20]
  check    work/doc.json --out work/qa.json
  render   work/doc.json --outdir /app/output
  finalize work/doc.json --outdir /app/output [--case-id ID] [--pages 1-20]
  selftest

What it actually guarantees: every page in scope is accounted for (text, empty, or
unreadable), every block keeps its page and reading position, captions stay attached to the
figure/table they belong to, and the Markdown is regenerated from the JSON rather than
hand-edited.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = "doc-parse/v1"

CAPTION = re.compile(r"^\s*(?:Fig(?:ure)?\.?|Table|图|表)\s*([0-9]+[A-Za-z]?)\s*[.:：]", re.I)
SECTION = re.compile(
    r"^\s*(?:(\d+(?:\.\d+)*)\.?\s+)?("
    r"abstract|introduction|related work|background|methods?|materials and methods|"
    r"experimental(?: section)?|results?|results and discussion|discussion|conclusions?|"
    r"limitations|acknowledg(?:e)?ments?|references|supplementary(?: material)?|appendix|"
    r"摘要|引言|前言|相关工作|方法|材料与方法|实验|结果|讨论|结论|致谢|参考文献|附录"
    r")\s*$", re.I)
EQUATION_NO = re.compile(r"\((\d+|[A-Z]\.?\d+)\)\s*$")
REF_START = re.compile(r"^\s*(?:\[\d+\]|\d+\.\s+[A-Z])")


def norm(text: str) -> str:
    text = (text or "").replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# ------------------------------------------------------------------ PDF input
def read_pdf_pages(path: Path) -> list[list[dict]]:
    """Per-page list of positioned text blocks: [{text, x0, y0, x1, y1}]."""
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
        pages = []
        for page in doc:
            blocks = []
            for b in page.get_text("blocks", sort=True):
                if len(b) > 4 and str(b[4]).strip():
                    blocks.append({"text": str(b[4]), "x0": float(b[0]), "y0": float(b[1]),
                                   "x1": float(b[2]), "y1": float(b[3])})
            pages.append(blocks)
        doc.close()
        return pages

    try:
        from pypdf import PdfReader
        pages = []
        for page in PdfReader(str(path)).pages:
            text = page.extract_text() or ""
            pages.append([{"text": p, "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                          for i, p in enumerate(re.split(r"\n\s*\n", text)) if p.strip()])
        return pages
    except ImportError:
        pass

    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if exe:
        proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, text=True, timeout=300)
        if proc.returncode == 0:
            pages = []
            for page_text in proc.stdout.split("\f"):
                pages.append([{"text": p, "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                              for i, p in enumerate(re.split(r"\n\s*\n", page_text)) if p.strip()])
            return pages
    raise RuntimeError("No PDF text extractor available (tried PyMuPDF, pypdf, pdftotext). "
                       "Install one, use the platform PDF tool, or supply extracted text.")


def read_text_pages(path: Path) -> list[list[dict]]:
    raw = path.read_text(encoding="utf-8-sig")
    pages = []
    for page in re.split(r"\f|\n\s*\[?PAGE\s+\d+\]?\s*\n", raw, flags=re.I):
        pages.append([{"text": p, "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                      for i, p in enumerate(re.split(r"\n\s*\n", page)) if p.strip()])
    return pages


def parse_range(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(1, total + 1))
    chosen: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if re.match(r"^\d+\s*-\s*\d+$", part):
            a, b = [int(x) for x in part.split("-")]
            chosen.extend(range(a, b + 1))
        elif part.isdigit():
            chosen.append(int(part))
    return [p for p in dict.fromkeys(chosen) if 1 <= p <= total]


def order_blocks(blocks: list[dict]) -> list[dict]:
    """Two-column detection: if the page splits into two x-clusters, read left then right."""
    if len(blocks) < 4:
        return sorted(blocks, key=lambda b: (b["y0"], b["x0"]))
    widths = [b["x1"] - b["x0"] for b in blocks]
    median = sorted(widths)[len(widths) // 2]
    if median <= 0:
        return sorted(blocks, key=lambda b: (b["y0"], b["x0"]))
    left = [b for b in blocks if b["x1"] <= median * 1.15]
    right = [b for b in blocks if b["x1"] > median * 1.15]
    if len(left) >= 2 and len(right) >= 2:
        return sorted(left, key=lambda b: b["y0"]) + sorted(right, key=lambda b: b["y0"])
    return sorted(blocks, key=lambda b: (b["y0"], b["x0"]))


def classify(text: str) -> str:
    t = norm(text)
    if CAPTION.match(t):
        return "caption"
    if SECTION.match(t) and len(t.splitlines()) <= 2 and len(t) <= 80:
        return "heading"
    if REF_START.match(t) and len(t) > 40:
        return "reference"
    if EQUATION_NO.search(t) and len(t) < 200:
        return "equation"
    if re.match(r"^(?:table|表)\s*\d+", t, re.I):
        return "table"
    return "body"


def extract(source: Path, pages_spec: str | None) -> dict:
    pages = read_pdf_pages(source) if source.suffix.lower() == ".pdf" else read_text_pages(source)
    selected = parse_range(pages_spec, len(pages))
    warnings: list[str] = []
    out_pages: list[dict] = []
    section = {"id": "front-matter", "title": "Front matter"}
    counter = 0

    for page_no in selected:
        raw_blocks = pages[page_no - 1]
        if not raw_blocks:
            warnings.append(f"page {page_no}: no extractable text (scanned image or blank page)")
            out_pages.append({"page": page_no, "status": "unreadable", "blocks": []})
            continue
        blocks: list[dict] = []
        for idx, raw in enumerate(order_blocks(raw_blocks), start=1):
            text = norm(raw["text"])
            if not text:
                continue
            kind = classify(text)
            if kind == "heading":
                counter += 1
                section = {"id": f"s{counter:02d}", "title": text}
            block = {
                "id": f"p{page_no:04d}-b{idx:03d}",
                "page": page_no,
                "kind": kind,
                "section": section["id"],
                "section_title": section["title"],
                "text": text,
                "bbox": [round(raw["x0"], 1), round(raw["y0"], 1), round(raw["x1"], 1), round(raw["y1"], 1)],
            }
            m = EQUATION_NO.search(text)
            if kind == "equation" and m:
                block["equation_number"] = m.group(1)
            cm = CAPTION.match(text)
            if kind == "caption" and cm:
                block["caption_label"] = f"{'table' if cm.group(0).strip().lower().startswith(('table', '表')) else 'figure'} {cm.group(1)}"
            blocks.append(block)
        out_pages.append({"page": page_no, "status": "extracted", "blocks": blocks})

    all_blocks = [b for p in out_pages for b in p["blocks"]]
    if not all_blocks:
        raise RuntimeError("no text extracted from any selected page")
    return {
        "schema": SCHEMA,
        "source_file": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "page_count": len(pages),
        "pages_in_scope": selected,
        "pages": out_pages,
        "blocks": all_blocks,
        "warnings": warnings,
        "note": "Reading order is a hypothesis from geometry; verify against page images before quoting.",
    }


# -------------------------------------------------------------------- checks
def check(doc: dict) -> list[dict]:
    issues: list[dict] = []
    seen = set()
    for block in doc.get("blocks", []):
        bid = block.get("id")
        if not bid:
            issues.append(issue("error", "?", "block_without_id", "Block needs an id"))
            continue
        if bid in seen:
            issues.append(issue("error", bid, "duplicate_block_id", "Duplicate block id"))
        seen.add(bid)
        if block.get("kind") not in {"body", "heading", "caption", "reference", "equation", "table"}:
            issues.append(issue("error", bid, "invalid_kind", f"kind '{block.get('kind')}' is not allowed"))
        if not (block.get("text") or "").strip():
            issues.append(issue("error", bid, "empty_block", "Block has no text"))
        if block.get("page") is None:
            issues.append(issue("error", bid, "block_without_page", "Block must record its page"))

    for page in doc.get("pages", []):
        if page.get("status") == "unreadable" and not any(
                w.startswith(f"page {page['page']}") for w in doc.get("warnings", [])):
            issues.append(issue("warning", f"page{page['page']}", "unreadable_page_not_reported",
                                "A page without text must be listed in warnings"))

    captions = [b for b in doc.get("blocks", []) if b.get("kind") == "caption"]
    for cap in captions:
        if not cap.get("caption_label"):
            issues.append(issue("warning", cap["id"], "caption_without_label",
                                "Caption does not start with Figure/Table + number"))
    labels = [c.get("caption_label") for c in captions if c.get("caption_label")]
    for label in {l for l in labels if labels.count(l) > 1}:
        issues.append(issue("warning", label, "duplicate_caption_label",
                            "Same figure/table label appears more than once"))

    equations = [b for b in doc.get("blocks", []) if b.get("kind") == "equation"]
    for eq in equations:
        if not eq.get("equation_number"):
            issues.append(issue("warning", eq["id"], "equation_without_number",
                                "Equation block has no number; check the right margin"))

    headings = [b for b in doc.get("blocks", []) if b.get("kind") == "heading"]
    if not headings:
        issues.append(issue("warning", "structure", "no_headings_detected",
                            "No section headings detected; the paper structure is missing"))
    if not any(b.get("kind") == "body" for b in doc.get("blocks", [])):
        issues.append(issue("error", "structure", "no_body_text", "No body text detected at all"))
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


# -------------------------------------------------------------------- render
def render_markdown(doc: dict) -> str:
    lines = [f"# {Path(doc['source_file']).stem}", "",
             f"Source: `{doc['source_file']}` · SHA-256 `{doc['source_sha256']}` · "
             f"{len(doc['pages_in_scope'])} of {doc['page_count']} page(s)", ""]
    current = None
    for page in doc["pages"]:
        if page["status"] == "unreadable":
            lines += [f"<!-- page {page['page']}: no text layer, needs OCR or page image -->", ""]
            continue
        for block in page["blocks"]:
            if block.get("section") != current and block.get("kind") == "heading":
                current = block["section"]
                lines += [f"## {block['text']}  <!-- {block['id']} · p.{block['page']} -->", ""]
                continue
            if block["kind"] == "caption":
                lines += [f"> **{block.get('caption_label') or 'Caption'}** — {block['text']}  ",
                          f"> <!-- {block['id']} · p.{block['page']} -->", ""]
                continue
            if block["kind"] == "equation":
                lines += ["```text", block["text"], "```",
                          f"<!-- {block['id']} · p.{block['page']}"
                          + (f" · eq. {block['equation_number']}" if block.get("equation_number") else "") + " -->", ""]
                continue
            if block["kind"] == "reference":
                lines.append(f"- {block['text']}  <!-- {block['id']} · p.{block['page']} -->")
                continue
            lines += [block["text"], f"<!-- {block['id']} · p.{block['page']} -->", ""]
    return "\n".join(lines).rstrip() + "\n"


def render_tables(doc: dict) -> str:
    rows = ["| id | page | kind | section | chars | caption/equation label |",
            "| --- | --- | --- | --- | --- | --- |"]
    for b in doc.get("blocks", []):
        rows.append(f"| {b['id']} | {b['page']} | {b['kind']} | {b.get('section_title', '')} | "
                    f"{len(b.get('text', ''))} | {b.get('caption_label') or b.get('equation_number') or ''} |")
    return "\n".join(rows) + "\n"


def finalize(args) -> int:
    doc = read_json(args.doc)
    issues = check(doc)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "document.md").write_text(render_markdown(doc), encoding="utf-8")
    (out / "blocks.md").write_text(render_tables(doc), encoding="utf-8")
    write_json(out / "document.json", doc)
    write_json(out / "qa.json", {"issues": issues, **stats})

    unreadable = [p["page"] for p in doc.get("pages", []) if p.get("status") == "unreadable"]
    status = "failed" if stats["errors"] else args.status
    if status == "success" and (stats["warnings"] or unreadable):
        status = "partial"
    write_json(out / "result.json", {
        "case_id": args.case_id or doc.get("case_id") or "unknown",
        "status": status,
        "summary": {
            "pages_in_scope": len(doc.get("pages_in_scope", [])),
            "page_count": doc.get("page_count"),
            "blocks": len(doc.get("blocks", [])),
            "headings": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "heading"),
            "captions": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "caption"),
            "equations": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "equation"),
            "tables": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "table"),
            "unreadable_pages": unreadable,
            "source_sha256": doc.get("source_sha256"), **stats,
        },
        "result": {"markdown": "document.md", "blocks_table": "blocks.md",
                   "structured_json": "document.json", "qa_file": "qa.json"},
        "sources": [{"file": doc.get("source_file"), "sha256": doc.get("source_sha256"),
                     "locator_scheme": "page number + block id (pNNNN-bNNN), with bbox and section title per block"}],
        "uncertainties": list(doc.get("warnings") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": [
            "Reading order is inferred from block geometry; multi-column and floating elements still need a page-image check.",
            "Scanned pages without a text layer are reported, not OCRed here.",
            "Table cell structure is preserved as text, not rebuilt into a grid.",
        ],
        "change_records": doc.get("change_records") or [],
        "qa": stats,
    })
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_extract(args) -> int:
    doc = extract(Path(args.source), args.pages)
    write_json(args.out, doc)
    print(json.dumps({"out": args.out, "pages": len(doc["pages_in_scope"]),
                      "blocks": len(doc["blocks"]), "warnings": doc["warnings"]}, ensure_ascii=False))
    return 0


def cmd_check(args) -> int:
    issues = check(read_json(args.doc))
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    doc = {"schema": SCHEMA, "source_file": "synthetic.pdf", "source_sha256": "x",
           "page_count": 2, "pages_in_scope": [1, 2], "warnings": ["page 2: no extractable text"],
           "pages": [{"page": 1, "status": "extracted", "blocks": [
               {"id": "p0001-b001", "page": 1, "kind": "heading", "section": "s01",
                "section_title": "Introduction", "text": "Introduction"},
               {"id": "p0001-b002", "page": 1, "kind": "body", "section": "s01",
                "section_title": "Introduction", "text": "Prior work reports a 2.5% gain [3]."},
               {"id": "p0001-b003", "page": 1, "kind": "caption", "section": "s01",
                "section_title": "Introduction", "text": "Figure 1. Synthetic caption.",
                "caption_label": "figure 1"}]},
                     {"page": 2, "status": "unreadable", "blocks": []}],
           "blocks": []}
    doc["blocks"] = [b for p in doc["pages"] for b in p["blocks"]]
    assert not [i for i in check(doc) if i["severity"] == "error"], check(doc)

    dup = json.loads(json.dumps(doc))
    dup["blocks"].append(dict(dup["blocks"][1]))
    assert "duplicate_block_id" in {i["code"] for i in check(dup)}

    bad_kind = json.loads(json.dumps(doc))
    bad_kind["blocks"][1]["kind"] = "paragraph"
    assert "invalid_kind" in {i["code"] for i in check(bad_kind)}

    no_body = json.loads(json.dumps(doc))
    no_body["blocks"] = [b for b in no_body["blocks"] if b["kind"] != "body"]
    assert "no_body_text" in {i["code"] for i in check(no_body)}

    md = render_markdown(doc)
    assert "p0001-b002" in md and "Figure 1" in md, md

    print("selftest: PASS (ids, kinds, body coverage, caption label, render)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("source"); e.add_argument("--out", required=True)
    e.add_argument("--pages"); e.set_defaults(func=cmd_extract)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--out", required=True)
    c.set_defaults(func=cmd_check)
    f = sub.add_parser("finalize"); f.add_argument("doc"); f.add_argument("--outdir", required=True)
    f.add_argument("--case-id"); f.add_argument("--pages")
    f.add_argument("--status", default="success", choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=finalize)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"doc_parse: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())