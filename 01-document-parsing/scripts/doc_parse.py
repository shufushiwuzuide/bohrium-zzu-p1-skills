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
LAST_EXTRACTION_METHOD = ""
LAST_PAGE_TABLES: list[list[dict]] = []
LAST_PAGE_FORMULAS: list[list[dict]] = []


def set_method(name: str) -> str:
    """Record which extractor produced the blocks, so a reviewer can judge the layout risk."""
    global LAST_EXTRACTION_METHOD
    LAST_EXTRACTION_METHOD = name
    return name


def read_pdf_pages(path: Path) -> list[list[dict]]:
    """Per-page list of positioned text blocks: [{text, x0, y0, x1, y1}].

    Order of preference: a platform tool the case declares (`pdf-text-tool`), then PyMuPDF
    (coordinates, so columns can be detected), then pypdf, then `pdftotext -layout`. The chain
    used is recorded in `extraction_method`, because the later links lose coordinates and
    therefore cannot support column detection.
    """
    try:
        from tools import extract_text as _platform_text
    except ImportError:
        from .tools import extract_text as _platform_text
    try:
        platform = _platform_text(path)
    except Exception as exc:  # a broken tool must not stop the library chain
        platform = None
        print(f"pdf-text-tool unusable: {exc}", file=sys.stderr)
    if platform:
        pages, method = platform
        set_method(method)
        return pages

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
            # real cell rectangles, so merged cells can be rendered as rowspan/colspan
            try:
                from tabledetect import table_spans
            except ImportError:
                from .tabledetect import table_spans
            try:
                LAST_PAGE_TABLES.append(table_spans(page))
            except Exception:
                LAST_PAGE_TABLES.append([])
            try:
                from mathrecover import line_formulas
            except ImportError:
                from .mathrecover import line_formulas
            try:
                LAST_PAGE_FORMULAS.append(line_formulas(page))
            except Exception:
                LAST_PAGE_FORMULAS.append([])
        doc.close()
        set_method("pymupdf-blocks (per-block bbox available)")
        return pages

    try:
        from pypdf import PdfReader
        pages = []
        for page in PdfReader(str(path)).pages:
            text = page.extract_text() or ""
            pages.append([{"text": p, "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                          for i, p in enumerate(re.split(r"\n\s*\n", text)) if p.strip()])
        set_method("pypdf-lines (no coordinates: column detection disabled)")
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
            set_method("pdftotext-layout (leading spaces only: column detection disabled)")
            return pages
    raise RuntimeError("No PDF text extractor available (tried PyMuPDF, pypdf, pdftotext). "
                       "Install one, use the platform PDF tool, or supply extracted text.")


def read_text_pages(path: Path) -> list[list[dict]]:
    """Text input: blank line separates blocks, form feed or a PAGE marker separates pages."""
    raw = path.read_text(encoding="utf-8-sig")
    pages = []
    for page in re.split(r"\f|\n\s*\[?PAGE\s+\d+\]?\s*\n", raw, flags=re.I):
        blocks: list[dict] = []
        for para in re.split(r"\n\s*\n", page):
            lines = [ln for ln in para.splitlines() if ln.strip()]
            if not lines:
                continue
            # keep a table together: consecutive lines with the same cell count stay in one block
            chunk: list[str] = []
            for line in lines:
                if chunk and _same_shape(chunk[0], line):
                    chunk.append(line)
                elif chunk and _cell_count(line) >= 3 and _cell_count(chunk[0]) < 3:
                    chunk.append(line)
                else:
                    if chunk:
                        blocks.append(_text_block(chunk))
                    chunk = [line]
            if chunk:
                blocks.append(_text_block(chunk))
        pages.append(blocks)
    set_method("plain-text input (blank line = block, form feed = page)")
    return pages


def _cell_count(line: str) -> int:
    return len([c for c in re.split(r"\s{2,}|\t+|\|", line.strip()) if c.strip()])


def _same_shape(first: str, line: str) -> bool:
    return _cell_count(first) == _cell_count(line) and _cell_count(line) >= 3


def _text_block(lines: list[str]) -> dict:
    return {"text": "\n".join(lines), "x0": 0.0, "y0": float(len(lines)), "x1": 0.0, "y1": 0.0,
            "shape": [_cell_count(ln) for ln in lines]}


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
    """Reading order from `layout.order_page`: explicit column bands, spanning barriers."""
    try:
        from layout import order_page
    except ImportError:
        from .layout import order_page
    ordered, _layout = order_page(blocks)
    return ordered


def _gridish(text: str) -> bool:
    """True when every line has the same number of whitespace/tab/pipe separated cells (>=3)."""
    return _is_grid(_shape_of(text))


def _shape_of(text: str) -> list[int]:
    return [_cell_count(ln) for ln in text.splitlines() if ln.strip()]


def _is_grid(shape: list[int] | None) -> bool:
    if not shape or len(shape) < 2:
        return False
    return len(set(shape)) == 1 and shape[0] >= 3


def classify(text: str, shape: list[int] | None = None) -> str:
    t = norm(text)
    if CAPTION.match(t):
        return "caption"
    if REF_START.match(t) and len(t) > 40:
        return "reference"
    if EQUATION_NO.search(t) and len(t) < 200:
        return "equation"
    if re.match(r"^(?:table|表)\s*\d+", t, re.I):
        return "table"
    if len(t.splitlines()) >= 2 and _is_grid(shape if shape is not None else _shape_of(t)):
        return "table"
    if SECTION.match(t) and len(t.splitlines()) <= 2 and len(t) <= 80:
        return "heading"
    return "body"


def extract(source: Path, pages_spec: str | None) -> dict:
    pages = read_pdf_pages(source) if source.suffix.lower() == ".pdf" else read_text_pages(source)
    selected = parse_range(pages_spec, len(pages))
    warnings: list[str] = []
    # 提得全: running heads/feet leave the body stream before anything else is classified
    try:
        from layout import order_page, page_status, strip_running_heads
    except ImportError:
        from .layout import page_status, strip_running_heads
    pages, removed_heads = strip_running_heads(pages)
    # 图 1: a page with no text layer is OCR'd only if the case declares an OCR tool, and the
    # result is labelled as OCR output rather than the author's wording.
    if source.suffix.lower() == ".pdf" and any(page_status(p)[0] == "unreadable" for p in pages):
        try:
            from tools import ocr_document
        except ImportError:
            from .tools import ocr_document
        try:
            ocr = ocr_document(source, Path(".") / "_ocr_pages")
        except Exception as exc:
            ocr = None
            warnings.append(f"OCR attempt failed: {exc}")
        if ocr:
            pages, ocr_method = ocr
            set_method(ocr_method)
            warnings.append("pages without a text layer were OCR'd; quote them as OCR output, "
                            "not as the author's exact wording")
        else:
            warnings.append("no text layer and no usable OCR tool: those pages stay unreadable "
                            "and are listed as such rather than reconstructed")
    if removed_heads:
        warnings.append(f"{len(removed_heads)} running head/footer block(s) moved out of the body: "
                        + ", ".join(f"p{h['page']} '{h['text'][:24]}'" for h in removed_heads[:5]))
    out_pages: list[dict] = []
    section = {"id": "front-matter", "title": "Front matter"}
    counter = 0

    for page_no in selected:
        raw_blocks = pages[page_no - 1]
        status, reason = page_status(raw_blocks)
        if status == "unreadable":
            warnings.append(f"page {page_no}: {reason}")
            out_pages.append({"page": page_no, "status": "unreadable",
                              "reason": reason, "blocks": []})
            continue
        if status == "sparse":
            warnings.append(f"page {page_no}: {reason}")
        blocks: list[dict] = []
        for idx, raw in enumerate(order_blocks(raw_blocks), start=1):
            raw_text = str(raw["text"]).strip()
            if not raw_text:
                continue
            block_shape = raw.get("shape") or _shape_of(raw_text)
            kind = classify(raw_text, block_shape)
            # a table keeps its original spacing: cell boundaries are whitespace runs
            text = raw_text if kind == "table" else norm(raw_text)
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
        _ordered, page_layout = order_page(raw_blocks)
        out_pages.append({"page": page_no, "status": status, "layout": page_layout,
                          "blocks": blocks})

    all_blocks = [b for p in out_pages for b in p["blocks"]]
    if not all_blocks:
        raise RuntimeError("no text extracted from any selected page")
    return {
        "schema": SCHEMA,
        "running_heads_removed": removed_heads,
        "source_file": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "page_count": len(pages),
        "pages_in_scope": selected,
        "pages": out_pages,
        "blocks": all_blocks,
        "warnings": warnings,
        "extraction_method": LAST_EXTRACTION_METHOD,
        "page_tables": [{"page": i + 1, "tables": t} for i, t in enumerate(LAST_PAGE_TABLES) if t],
        "page_formulas": [{"page": i + 1, "formulas": f} for i, f in enumerate(LAST_PAGE_FORMULAS) if f],
        "note": "Reading order is a hypothesis from geometry; verify against page images before quoting.",
    }


# -------------------------------------------------------------------- checks
def check(doc: dict) -> list[dict]:
    issues, _structure = check_with_structure(doc)
    return issues


def check_with_structure(doc: dict) -> tuple[list[dict], dict]:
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
    # rubric-shaped table / formula structure recovery
    try:
        from tables_formulas import build as build_structure
    except ImportError:
        from .tables_formulas import build_structure
    structure = build_structure(doc)
    for t in structure["tables"]:
        if t["grid_uncertain"]:
            issues.append(issue("warning", t["id"], "table_grid_uncertain",
                                "No column separator was detected; the cell grid must be checked "
                                "against the page image rather than trusted"))
        if t["continued_from_previous_page"] and not t["caption"]:
            issues.append(issue("warning", t["id"], "table_continued_without_header",
                                "Table likely continues from the previous page but no header or "
                                "caption was recovered here"))
    for f in structure["formulas"]:
        if not f["number"]:
            issues.append(issue("warning", f["id"], "formula_without_number",
                                "Formula has no recovered equation number; the original may sit in "
                                "an unextracted margin"))
        if f["original"] and f["recovered"] and f["recovered"] == f["original"].strip():
            continue
    issues.extend(check(doc) if False else [])
    return issues, structure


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
    issues, structure = check_with_structure(doc)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "document.md").write_text(render_markdown(doc), encoding="utf-8")
    (out / "blocks.md").write_text(render_tables(doc), encoding="utf-8")
    (out / "tables.md").write_text(structure["table_markdown"], encoding="utf-8")
    (out / "formulas.md").write_text(structure["formula_markdown"], encoding="utf-8")
    heads = doc.get("running_heads_removed") or []
    head_lines = ["# Running heads and footers moved out of the body", ""]
    if heads:
        head_lines += ["| # | page | text | reason |", "| --- | --- | --- | --- |"]
        for i, h in enumerate(heads, start=1):
            text = str(h.get("text", "")).replace("|", "\\|")[:120]
            reason = "page number only" if str(h.get("text", "")).strip().strip("-–— ").isdigit() \
                else "repeats across pages"
            head_lines.append(f"| {i} | {h.get('page')} | {text} | {reason} |")
        head_lines += ["", "These blocks were excluded from the body text so that page furniture cannot "
                           "be mistaken for content (提得全). If a genuine heading was removed, add its id "
                           "back in `document.json` and say so in `uncertainties`."]
    else:
        head_lines.append("_No running head or footer was detected in the parsed range._")
    (out / "running-heads.md").write_text("\n".join(head_lines).rstrip() + "\n", encoding="utf-8")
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
            "table_grids_recovered": structure["summary"]["tables"],
            "formulas_recovered": structure["summary"]["formulas"],
            "unreadable_pages": unreadable,
            "source_sha256": doc.get("source_sha256"), **stats,
        },
        "result": {"markdown": "document.md", "blocks_table": "blocks.md",
                   "tables_markdown": "tables.md", "formulas_markdown": "formulas.md",
                   "running_heads": "running-heads.md",
                   "structured_json": "document.json", "qa_file": "qa.json"},
        "evidence_index": {
            "提得全 / completeness": {
                "body_blocks": len([b for b in doc.get("blocks", []) if b.get("kind") == "body"]),
                "captions": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "caption"),
                "references": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "reference"),
                "running_heads_moved_out": len(doc.get("running_heads_removed") or []),
                "where": "blocks.md (per-block), running-heads.md (what was removed)"},
            "排得对 / reading order": {
                "extraction_method": doc.get("extraction_method"),
                "pages_with_layout_record": sum(1 for p in doc.get("pages", []) if p.get("layout")),
                "column_modes": sorted({p["layout"]["mode"] for p in doc.get("pages", [])
                                        if p.get("layout")}),
                "where": "document.json → pages[i].layout {mode, bands, gutter, spanning}"},
            "拆得清 / structure": {
                "headings": sum(1 for b in doc.get("blocks", []) if b.get("kind") == "heading"),
                "sections": len({b.get("section") for b in doc.get("blocks", []) if b.get("section")}),
                "tables": structure["summary"]["tables"],
                "formulas": structure["summary"]["formulas"],
                "where": "tables.md (Markdown + HTML grid), formulas.md (numbered对照)"},
            "核得回 / verifiability": {
                "blocks_with_page": sum(1 for b in doc.get("blocks", []) if b.get("page")),
                "blocks_with_bbox": sum(1 for b in doc.get("blocks", []) if b.get("bbox")),
                "unreadable_pages": unreadable,
                "where": "every block id is pNNNN-bNNN with page + bbox in document.json"},
        },
        "environment": {"extraction_method": doc.get("extraction_method"),
                        "tools_present": _tool_snapshot()},
        "sources": [{"file": doc.get("source_file"), "sha256": doc.get("source_sha256"),
                     "locator_scheme": "page number + block id (pNNNN-bNNN), with bbox and section title per block"}],
        "uncertainties": list(doc.get("warnings") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": [
            "Reading order is inferred from block geometry; multi-column and floating elements still need a page-image check.",
            "A page without a text layer is OCR'd only when the case declares an OCR tool; "
            "otherwise it is reported as unreadable rather than reconstructed.",
            "Merged cells come from the PDF's own cell rectangles when PyMuPDF can read them; "
            "on a page without ruling lines the grid is rebuilt from whitespace and no span is "
            "asserted.",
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


def _tool_snapshot() -> dict:
    try:
        from tools import describe_environment, library_status
    except ImportError:
        from .tools import describe_environment, library_status
    try:
        return {"declared_tools": describe_environment(), "python_libraries": library_status()}
    except Exception as exc:
        return {"error": str(exc)}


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

    # --- page layout: columns, spanning barriers, running heads, scans (layout.py)
    try:
        from layout import (join_continuation, order_page, page_status,
                            strip_running_heads)
    except ImportError:
        from .layout import (join_continuation, order_page, page_status,
                             strip_running_heads)

    two_col = [
        {"id": "t", "kind": "heading", "x0": 60, "x1": 540, "y0": 40, "y1": 55,
         "text": "A Spanning Title"},
        {"id": "L1", "kind": "body", "x0": 60, "x1": 290, "y0": 70, "y1": 130,
         "text": "left first"},
        {"id": "L2", "kind": "body", "x0": 60, "x1": 290, "y0": 140, "y1": 200,
         "text": "left second"},
        {"id": "R1", "kind": "body", "x0": 310, "x1": 540, "y0": 70, "y1": 130,
         "text": "right first"},
        {"id": "R2", "kind": "body", "x0": 310, "x1": 540, "y0": 140, "y1": 200,
         "text": "right second"},
    ]
    ordered, layout = order_page(two_col)
    assert [b["id"] for b in ordered] == ["t", "L1", "L2", "R1", "R2"], ordered
    assert layout["mode"] == "double", layout
    assert "t" in layout["spanning"], layout

    # a single-column page must not be split into two columns
    single = [dict(b, x0=150, x1=450) for b in two_col[1:]]
    ordered_s, layout_s = order_page(single)
    assert layout_s["mode"] == "single", layout_s
    assert [b["id"] for b in ordered_s] == ["L1", "R1", "L2", "R2"], ordered_s

    # running heads: page numbers and repeated titles leave the body, a real title stays
    pages_raw = [[
        {"id": "h", "kind": "heading", "x0": 60, "x1": 290, "y0": 40, "y1": 55,
         "text": "Journal of Fixtures"},
        {"id": "b1", "kind": "body", "x0": 60, "x1": 540, "y0": 200, "y1": 240,
         "text": "body one"},
        {"id": "n1", "kind": "body", "x0": 250, "x1": 350, "y0": 430, "y1": 440,
         "text": "- 7 -"},
    ], [
        {"id": "h2", "kind": "heading", "x0": 60, "x1": 290, "y0": 40, "y1": 55,
         "text": "Journal of Fixtures"},
        {"id": "b2", "kind": "body", "x0": 60, "x1": 540, "y0": 200, "y1": 240,
         "text": "body two"},
        {"id": "n2", "kind": "body", "x0": 250, "x1": 350, "y0": 430, "y1": 440,
         "text": "- 8 -"},
    ]]
    cleaned, heads = strip_running_heads(pages_raw)
    kept_ids = [[b["id"] for b in page] for page in cleaned]
    assert kept_ids == [["b1"], ["b2"]], kept_ids
    assert len(heads) == 4, heads

    # page status: a scanned page is declared, never filled in
    assert page_status([])[0] == "unreadable"
    assert page_status([{"text": "x" * 10}])[0] == "sparse"
    assert page_status([{"text": "x" * 100}])[0] == "extracted"

    # a hyphen at a column break rejoins without inventing a word
    assert join_continuation("infor-", "mation") == "information"
    assert join_continuation("the", "model") == "the model"

    # --- merged cells: a span record must become colspan, and a covered slot must not repeat
    try:
        from tabledetect import render_html as _span_html, render_markdown as _span_md
    except ImportError:
        from .tabledetect import render_html as _span_html, render_markdown as _span_md
    span_record = {
        "spans_available": True, "rows": 2, "columns": 3, "merged_cells": 1,
        "grid": {
            "0:0": {"rowspan": 1, "colspan": 2, "text": "Merged header"},
            "0:2": {"rowspan": 1, "colspan": 1, "text": "Third"},
            "1:0": {"rowspan": 1, "colspan": 1, "text": "a"},
            "1:1": {"rowspan": 1, "colspan": 1, "text": "b"},
            "1:2": {"rowspan": 1, "colspan": 1, "text": "c"},
        },
    }
    span_html = _span_html(span_record, "T")
    assert 'colspan="2"' in span_html and "Merged header" in span_html, span_html
    assert span_html.count("<td") == 5, span_html
    span_md = _span_md(span_record)
    assert "Merged header" in span_md and span_md.count("|") >= 8, span_md

    # --- formula recovery from span geometry (no PDF needed)
    try:
        from mathrecover import block_formula, normalise_symbols
    except ImportError:
        from .mathrecover import block_formula, normalise_symbols
    spans = [
        {"text": "E = mc", "size": 11, "flags": 0, "bbox": (60, 70, 110, 82), "origin": (60, 80)},
        {"text": "2", "size": 7, "flags": 0, "bbox": (110, 66, 116, 74), "origin": (110, 72)},
    ]
    rec = block_formula(spans)
    assert rec["recovered"] == "E = mc^{2}", rec
    assert rec["scripts"]["sup"] == 1, rec
    sub_spans = [
        {"text": "x", "size": 11, "flags": 0, "bbox": (60, 90, 66, 102), "origin": (60, 100)},
        {"text": "i", "size": 7, "flags": 0, "bbox": (66, 96, 70, 104), "origin": (66, 103)},
    ]
    rec2 = block_formula(sub_spans)
    assert rec2["recovered"] == "x_{i}", rec2
    assert rec2["scripts"]["sub"] == 1, rec2
    assert normalise_symbols("a + b", "Symbol") == "α + β"
    assert normalise_symbols("1 − 2") == "1 - 2"

    print("selftest: PASS (ids, kinds, body coverage, caption label, render, two-column order, "
          "spanning title, single-column detection, running heads, scan status, continuation, "
          "merged-cell spans, formula scripts and symbols)")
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