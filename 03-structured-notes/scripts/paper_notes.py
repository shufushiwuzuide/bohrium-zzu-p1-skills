#!/usr/bin/env python3
"""Section-aligned literature notes: extract, verify anchors, package results.

Stdlib only. PyMuPDF is imported only when the input is a PDF.

Commands
  extract  SOURCE --out work/source.json
  check    work/notes.json --source work/source.json --out work/qa.json
  finalize work/notes.json --source work/source.json --outdir /app/output [--case-id ID]
  selftest

Design goal: every note must be able to point back to a real paragraph, and the
quoted evidence must literally occur in that paragraph. The checker refuses notes
whose quote cannot be found, so a fabricated anchor cannot pass.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "section-notes/v1"
NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?%?")
CARD_FIELDS = ["research_question", "data", "methods", "key_findings", "limitations"]
HEADING = re.compile(
    r"^(?:(\d+(?:\.\d+)*)[.\s]+)?("
    r"abstract|introduction|background|related work|methods?|materials and methods|"
    r"experimental(?: section)?|results?|results and discussion|discussion|conclusions?|"
    r"limitations|acknowledg(?:e)?ments?|references|supplementary(?: material)?|"
    r"摘要|引言|前言|背景|相关工作|方法|材料与方法|实验|结果|讨论|结论|局限|致谢|参考文献"
    r")\s*$",
    re.I,
)


# ---------------------------------------------------------------- utilities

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
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*", "", text)          # de-hyphenate line wraps
    return re.sub(r"\s+", " ", text).strip()


def write_json(path: str | Path, value) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- extraction
def classify(text: str) -> str:
    stripped = text.strip()
    if HEADING.match(stripped) and len(stripped.splitlines()) <= 2:
        return "heading"
    if re.match(r"^(?:Fig(?:ure)?\.?|Table)\s+\d+", stripped, re.I):
        return "caption"
    if re.match(r"^(?:\[\d+\]|\d+\.\s+[A-Z])", stripped) and len(stripped) > 40:
        return "reference"
    return "body"


def extract(source: Path) -> dict:
    warnings: list[str] = []
    blocks: list[dict] = []

    if source.suffix.lower() == ".pdf":
        for page_no, page_text in enumerate(read_pdf_pages(source), start=1):
            if not page_text.strip():
                warnings.append(f"page {page_no}: no text layer")
                blocks.append({"id": f"p{page_no:04d}-b001", "page": page_no, "text": "",
                               "readable": False, "extraction_status": "unreadable", "kind": "unreadable"})
                continue
            parts = [p.strip() for p in re.split(r"\n\s*\n", page_text) if p.strip()] or [page_text]
            for idx, raw in enumerate(parts, start=1):
                blocks.append({"id": f"p{page_no:04d}-b{idx:03d}", "page": page_no,
                               "text": raw.strip(), "readable": True,
                               "extraction_status": "extracted", "kind": classify(raw) if "classify" in globals() else "body"})
    else:
        raw_text = source.read_text(encoding="utf-8-sig")
        pages = re.split(r"\f|\n\s*\[?PAGE\s+\d+\]?\s*\n", raw_text, flags=re.I)
        for page_no, page in enumerate(pages, start=1):
            for idx, para in enumerate(re.split(r"\n\s*\n", page), start=1):
                if para.strip():
                    blocks.append({"id": f"p{page_no:04d}-b{idx:03d}", "page": page_no,
                                   "text": para.strip(), "kind": classify(para)})
    if not blocks:
        raise RuntimeError("no text could be extracted from the source")

    assign_sections(blocks)
    for b in blocks:
        b["norm"] = norm(b["text"])
        b["n_numbers"] = sorted(set(NUMBER.findall(b["text"])))
        b["chars"] = len(b["text"])
    return {
        "schema": SCHEMA,
        "source_file": source.name,
        "source_sha256": sha256_bytes(source.read_bytes()),
        "blocks": blocks,
        "warnings": warnings,
        "note": "Section boundaries follow the paper's own headings. Verify multi-column order against page images.",
    }


def assign_sections(blocks: list[dict]) -> None:
    """Walk blocks in order, opening a new section at every heading."""
    current = {"id": "front-matter", "title": "Front matter"}
    counter = 0
    for b in blocks:
        if b["kind"] == "heading":
            counter += 1
            current = {"id": f"s{counter:02d}", "title": norm(b["text"])}
            b["section"] = current["id"]
            b["section_title"] = current["title"]
            continue
        b["section"] = current["id"]
        b["section_title"] = current["title"]


# ---------------------------------------------------------------- checking
def load_notes(path: Path) -> dict:
    return read_json(path)


def check(notes: dict, source: dict) -> list[dict]:
    issues: list[dict] = []
    blocks = {b["id"]: b for b in source.get("blocks", [])}
    sections = {b["section"] for b in source.get("blocks", []) if "section" in b}

    card = notes.get("paper_card") or {}
    for field in CARD_FIELDS:
        raw_value = card.get(field)
        if isinstance(raw_value, dict) and str(raw_value.get("status") or "").lower() == "not_reported":
            # 未报告 is a legitimate record; noteindex checks that a reason is given
            for anchor in card.get(f"{field}_anchors") or []:
                issues.extend(anchor_issues(anchor, blocks, f"paper_card.{field}"))
            continue
        value = (raw_value or "").strip() if isinstance(raw_value, str) else raw_value
        if not value:
            issues.append(issue("error", "paper_card", "missing_card_field", f"Paper card field '{field}' is empty"))
        else:
            for anchor in card.get(f"{field}_anchors") or []:
                issues.extend(anchor_issues(anchor, blocks, f"paper_card.{field}"))

    seen = set()
    for n in notes.get("notes", []):
        nid = n.get("id")
        if not nid:
            issues.append(issue("error", "?", "missing_note_id", "Every note needs a stable id"))
            continue
        if nid in seen:
            issues.append(issue("error", nid, "duplicate_note_id", "Duplicate note id"))
        seen.add(nid)

        section = n.get("section")
        if section not in sections:
            issues.append(issue("error", nid, "unknown_section",
                                f"Section '{section}' does not exist in the source"))
        if not (n.get("text") or "").strip():
            issues.append(issue("error", nid, "empty_note", "Note text is empty"))
        if "anchors" not in n:
            issues.append(issue("error", nid, "missing_anchors", "Every note needs an evidence anchor list"))
            continue
        if not n["anchors"]:
            issues.append(issue("warning", nid, "no_anchor", "Note has no anchor; a claim without evidence cannot be verified"))
        for anchor in n["anchors"]:
            issues.extend(anchor_issues(anchor, blocks, nid))

        # numbers asserted in the note must appear in at least one of its evidence quotes
        evidence_text = " ".join(norm(a.get("quote", "")) for a in n["anchors"])
        for num in sorted(set(NUMBER.findall(n.get("text", "")))):
            if num not in evidence_text:
                issues.append(issue("warning", nid, "number_not_in_evidence",
                                    f"Number '{num}' in the note does not appear in its evidence quotes"))

    for sec in notes.get("section_summaries", []):
        if sec.get("section") not in sections:
            issues.append(issue("error", sec.get("section"), "unknown_section_summary",
                                "Section summary points at a section that does not exist"))
        if not (sec.get("summary") or "").strip():
            issues.append(issue("warning", sec.get("section"), "empty_section_summary",
                                "Section summary is empty"))

    # rubric-shaped structure checks (对得上 / 留得住 / 用得上)
    try:
        from structure import check_all as structure_check
    except ImportError:
        from .structure import check_all as structure_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in structure_check(notes, source):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)

    # 找得回（图表锚点）/ 留得住（前提条件）/ 未报告状态 / 用得上（索引）
    try:
        from noteindex import check_all as noteindex_check
    except ImportError:
        from .noteindex import check_all as noteindex_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra in noteindex_check(notes, source):
        if (extra.get("owner"), extra.get("code")) not in existing:
            issues.append(extra)
    return issues


def anchor_issues(anchor: dict, blocks: dict, owner: str) -> list[dict]:
    out: list[dict] = []
    pid = anchor.get("paragraph_id") or anchor.get("para_id")
    quote = anchor.get("quote") or ""
    if not pid:
        return [issue("error", owner, "anchor_without_paragraph", "Anchor has no paragraph_id")]
    block = blocks.get(pid)
    if block is None:
        return [issue("error", owner, "anchor_paragraph_missing",
                      f"paragraph_id '{pid}' is not in the extracted source")]
    if block.get("kind") == "unreadable":
        return [issue("warning", owner, "anchor_on_unreadable",
                      f"paragraph '{pid}' has no text layer; anchor needs manual review")]
    if not quote.strip():
        out.append(issue("error", owner, "anchor_without_quote", f"Anchor '{pid}' has no quote"))
        return out
    if norm(quote) not in norm(block.get("text", "")):
        out.append(issue("error", owner, "quote_not_verbatim",
                         f"Quote does not occur verbatim in paragraph '{pid}'",
                         {"quote": quote[:160]}))
    return out


def issue(severity: str, owner: str, code: str, message: str, details=None) -> dict:
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def counts(issues: list[dict]) -> dict:
    by_code: dict[str, int] = {}
    for i in issues:
        by_code[i["code"]] = by_code.get(i["code"], 0) + 1
    return {"errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues),
            "by_code": by_code}


# ---------------------------------------------------------------- rendering
def render_markdown(notes: dict, source: dict) -> str:
    title = (notes.get("paper_card") or {}).get("title") or source.get("source_file", "")
    lines = [f"# Notes — {title}", "", f"Source: `{source.get('source_file')}`  ",
             f"SHA-256: `{source.get('source_sha256')}`", ""]

    lines += ["## Paper card", ""]
    card = notes.get("paper_card") or {}
    for field in CARD_FIELDS:
        value = card.get(field)
        if isinstance(value, dict):
            status = str(value.get("status") or "").lower()
            if status == "not_reported":
                reason = str(value.get("reason") or "").strip()
                rendered = "**not reported**" + (f" — {reason}" if reason else "")
            elif status == "partial":
                rendered = f"{value.get('value') or ''} _(partially reported)_"
            else:
                rendered = str(value.get("value") or "") or json.dumps(value, ensure_ascii=False)
        else:
            rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines += [f"**{field.replace('_', ' ').title()}**", "", rendered or "— not reported —", ""]
    if card.get("extra"):
        lines += ["**Other reported details**", "", json.dumps(card["extra"], ensure_ascii=False, indent=2), ""]

    summaries = notes.get("section_summaries") or []
    if summaries:
        lines += ["## Section summaries", ""]
        for s in summaries:
            lines += [f"### {s.get('title') or s.get('section')} (`{s.get('section')}`)", "",
                      s.get("summary", ""), ""]

    lines += ["## Notes", ""]
    current = None
    for n in notes.get("notes", []):
        if n.get("section") != current:
            current = n.get("section")
            lines += [f"### Section `{current}`", ""]
        lines.append(f"- **{n.get('id')}** {n.get('text')}")
        conditions = n.get("conditions")
        if isinstance(conditions, str):
            conditions = [conditions]
        if conditions:
            lines.append("  - holds when: " + "; ".join(str(c) for c in conditions if str(c).strip()))
        for a in n.get("anchors", []):
            loc = a.get("paragraph_id") or a.get("para_id")
            page = a.get("page")
            kind = str(a.get("kind") or "text").lower()
            label = a.get("label")
            where = f"{loc}" + (f" (p.{page})" if page else "")
            if what := (f"{kind}: {label}" if label else (kind if kind != "text" else "")):
                where += f" · {what}"
            lines.append(f"  - evidence @ `{where}`: “{a.get('quote', '')}”")
        if n.get("confidence"):
            lines.append(f"  - confidence: {n['confidence']}")
    lines.append("")
    return "\n".join(lines)


def finalize(args) -> int:
    notes = load_notes(Path(args.notes))
    source = read_json(args.source)
    issues = check(notes, source)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    card = notes.get("paper_card") or {}
    result = {
        "case_id": args.case_id or notes.get("case_id") or "unknown",
        "status": "failed" if stats["errors"] else ("partial" if args.status == "success" and stats["warnings"] else args.status),
        "summary": {
            "sections": len({b.get("section") for b in source.get("blocks", []) if b.get("section")}),
            "notes": len(notes.get("notes", [])),
            "anchored_notes": sum(1 for n in notes.get("notes", []) if n.get("anchors")),
            "source_sha256": source.get("source_sha256"),
            **stats,
        },
        "result": {
            "notes_file": "notes.md",
            "notes_json": "notes.json",
            "source_blocks": "source.json",
            "qa_file": "qa.json",
            "reuse_index": "index.md",
            "paper_card": card,
        },
        "evidence_index": _evidence_index(notes, source),
        "sources": [{
            "file": source.get("source_file"),
            "sha256": source.get("source_sha256"),
            "locator_scheme": "page + paragraph id (pNNNN-bNNN); section id assigned from the paper's own headings",
        }],
        "uncertainties": list(notes.get("uncertainties") or []) + list(source.get("warnings") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": notes.get("limitations") or [
            "Section boundaries come from extracted headings; check multi-column PDFs against page images.",
            "Quotes are verified verbatim, but whether a quote really supports the claim needs a human or model read.",
        ],
        "change_records": notes.get("change_records") or [],
        "qa": stats,
    }
    (out / "notes.md").write_text(render_markdown(notes, source), encoding="utf-8")
    try:
        from noteindex import build_index, render_index
    except ImportError:
        from .noteindex import build_index, render_index
    index = build_index(notes)
    (out / "index.md").write_text(render_index(notes, index), encoding="utf-8")
    notes["index"] = index
    write_json(out / "notes.json", notes)
    write_json(out / "source.json", source)
    write_json(out / "qa.json", {"issues": issues, **stats})
    write_json(out / "result.json", result)
    print(json.dumps({"outdir": str(out), "status": result["status"], **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


# ---------------------------------------------------------------- commands
def cmd_extract(args) -> int:
    data = extract(Path(args.source))
    write_json(args.out, data)
    print(json.dumps({"out": args.out, "blocks": len(data["blocks"]),
                      "sections": len({b.get("section") for b in data["blocks"]}),
                      "warnings": data["warnings"]}, ensure_ascii=False))
    return 0


def cmd_check(args) -> int:
    notes = load_notes(Path(args.notes))
    source = read_json(args.source)
    issues = check(notes, source)
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def _evidence_index(notes: dict, source: dict) -> dict:
    try:
        from noteindex import evidence_index
    except ImportError:
        from .noteindex import evidence_index
    try:
        return evidence_index(notes, source)
    except Exception as exc:
        return {"error": str(exc)}


def cmd_selftest(_args) -> int:
    source = {
        "source_file": "synthetic.txt",
        "source_sha256": "x",
        "blocks": [
            {"id": "p0001-b001", "page": 1, "text": "Abstract", "kind": "heading", "section": "s01", "section_title": "Abstract"},
            {"id": "p0001-b002", "page": 1, "text": "We measure a 2.5% gain on the held-out set.",
             "kind": "body", "section": "s01", "section_title": "Abstract"},
            {"id": "p0001-b003", "page": 1, "text": "Methods", "kind": "heading", "section": "s02", "section_title": "Methods"},
            {"id": "p0001-b004", "page": 1, "text": "We train a 12-layer encoder.",
             "kind": "body", "section": "s02", "section_title": "Methods"},
        ],
    }
    good = {
        "paper_card": {
            "title": "Synthetic",
            "research_question": "Whether a synthetic encoder improves held-out accuracy.",
            "data": "Held-out split of 1,000 synthetic rows, seed 1234.",
            "methods": "12-layer encoder versus a linear baseline.",
            "key_findings": "A 2.5% gain that was not significant.",
            "limitations": "Only one seeded split was evaluated, so variance is unknown.",
        },
        "notes": [{"id": "n1", "section": "s01", "kind": "finding",
                   "text": "The gain is 2.5% on the held-out set and was not significant (n=1000, seed 1234).",
                   "keywords": ["gain", "significance"],
                   "anchors": [{"paragraph_id": "p0001-b002", "quote": "a 2.5% gain", "page": 1}]}],
        "section_summaries": [{"section": "s01",
                                "summary": "States the question, the measured gain and its lack of "
                                           "statistical significance, which sets up the analysis that follows."},
                               {"section": "s02",
                                "summary": "Describes the 12-layer encoder used to produce the result "
                                           "reported above, so the following analysis can be attributed to it."}],
    }
    assert not [i for i in check(good, source) if i["severity"] == "error"], check(good, source)

    bad = json.loads(json.dumps(good))
    bad["notes"][0]["anchors"][0]["quote"] = "a 25% gain"
    codes = {i["code"] for i in check(bad, source)}
    assert "quote_not_verbatim" in codes, codes

    fabricated = json.loads(json.dumps(good))
    fabricated["notes"][0]["anchors"][0]["paragraph_id"] = "p0999-b001"
    assert "anchor_paragraph_missing" in {i["code"] for i in check(fabricated, source)}

    drifted = json.loads(json.dumps(good))
    drifted["notes"][0]["text"] = "Reported gain is 3.5%."
    assert "number_not_in_evidence" in {i["code"] for i in check(drifted, source)}

    reordered = json.loads(json.dumps(good))
    reordered["section_summaries"].append({"section": "s02", "summary": "x" * 50})
    reordered["section_summaries"].reverse()
    assert "section_order_mismatch" in {i["code"] for i in check(reordered, source)}

    no_condition = json.loads(json.dumps(good))
    no_condition["notes"][0]["text"] = "Accuracy reached 91.4%."
    assert "finding_without_condition" in {i["code"] for i in check(no_condition, source)}

    # --- 图表锚点 / 前提条件 / 索引（noteindex.py）
    try:
        from noteindex import build_index, check_all as index_check
    except ImportError:
        from .noteindex import build_index, check_all as index_check

    try:
        from compare import build_compare, check_compare as compare_check, render_compare
    except ImportError:
        from .compare import build_compare, check_compare as compare_check, render_compare

    src_ix = {"blocks": [
        {"id": "b1", "section": "s01", "kind": "caption", "text": "Table 2. Accuracy by split.",
         "caption_label": "table 2"},
        {"id": "b2", "section": "s01", "kind": "body",
         "text": "Accuracy reached 91.4% on the held-out split."},
    ]}
    notes_ix = {
        "paper_card": {"research_question": {"status": "not_reported", "reason": "searched abstract"},
                       "data": "split", "methods": "encoder", "key_findings": "91.4%",
                       "limitations": "one split"},
        "section_summaries": [{"section": "s01", "summary": "reports accuracy"}],
        "notes": [
            {"id": "n001", "section": "s01", "kind": "finding", "text": "Accuracy 91.4%",
             "keywords": ["accuracy"], "conditions": ["held-out split"],
             "anchors": [{"kind": "table", "label": "Table 2", "page": 3,
                          "paragraph_id": "b1", "quote": "Accuracy by split"}]},
            {"id": "n002", "section": "s01", "kind": "finding", "text": "A 3% gain",
             "keywords": ["gain"],
             "anchors": [{"kind": "figure", "label": "Figure 9", "page": 4,
                          "paragraph_id": "b2", "quote": "91.4%"}]},
        ],
    }
    codes_ix = {i["code"] for i in index_check(notes_ix, src_ix)}
    assert "figure_label_not_in_source" in codes_ix, codes_ix
    assert "finding_without_conditions" in codes_ix, codes_ix
    assert "table_label_not_in_source" not in codes_ix, codes_ix
    index = build_index(notes_ix)
    assert index["by_keyword"]["accuracy"] == ["n001"], index
    assert index["by_section"]["s01"] == ["n001", "n002"], index
    assert index["by_anchor_kind"].get("table") == ["n001"], index

    paper_a = {"case_id": "paper-a", "paper_card": {
        "research_question": "Does the encoder help?", "data": "1,000 rows", "methods": "encoder",
        "key_findings": "2.5% gain", "limitations": "one split"},
        "notes": [{"id": "n001", "section": "s01", "kind": "finding",
                   "text": "A gain of 2.5% was not significant.", "conditions": ["1,000 rows"]},
                  {"id": "n002", "section": "s02", "kind": "number",
                   "text": "Accuracy reached 91.4% on the test set.", "conditions": ["test set"]}]}
    paper_b = {"case_id": "paper-b", "paper_card": {
        "research_question": {"status": "not_reported", "reason": "searched abstract"},
        "data": "40 rows", "methods": "linear", "key_findings": "9% gain", "limitations": "tiny"},
        "notes": [{"id": "n001", "section": "s01", "kind": "finding",
                   "text": "A 9% gain on 40 rows.", "conditions": ["40 rows"]},
                  {"id": "n002", "section": "s02", "kind": "number",
                   "text": "Accuracy reached 120 cases."}]}
    comp = build_compare([paper_a, paper_b])
    comp_codes = {i["code"] for i in compare_check(comp)}
    assert "unit_mismatch" in comp_codes, comp_codes          # % vs cases is not one quantity
    assert "metric_without_condition" in comp_codes, comp_codes
    fix_comp = {row["metric"]: row for row in comp["papers"][0]["metrics"]}
    assert fix_comp["gain"]["value"] == "2.5", fix_comp   # "a 2.5% gain" keeps its name
    rendered_comp = render_compare(comp)
    assert "**not reported** — searched abstract" in rendered_comp
    assert "40 rows" in rendered_comp
    assert "single_paper" in {i["code"] for i in compare_check(build_compare([paper_a]))}

    print("selftest: PASS (verbatim quote, fabricated anchor, number drift, section order, "
          "finding without condition, figure/table anchor kinds, reuse index, "
          "cross-paper comparison and unit mismatch)")
    return 0


def cmd_compare(args) -> int:
    """用得上（可比较）: put the fixed papers side by side on the same rows."""
    try:
        from compare import build_compare, check_compare, render_compare
    except ImportError:
        from .compare import build_compare, check_compare, render_compare

    notes_list = [load_notes(Path(p)) for p in args.notes]
    comparison = build_compare(notes_list)
    issues = check_compare(comparison)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    single = len(comparison["papers"]) < 2 and not args.allow_single
    if single:
        # A one-column "comparison" is noise in the reviewer's output folder; say so and stop.
        print(json.dumps({"outdir": str(out), "status": "skipped",
                          "reason": "single_paper",
                          "hint": "pass --allow-single to write the table anyway",
                          "papers": 1}, ensure_ascii=False))
        return 0
    (out / "compare.md").write_text(render_compare(comparison), encoding="utf-8")
    write_json(out / "compare.json", {
        "papers": [{k: v for k, v in p.items() if k != "rows"} | {
            "rows": {label: {"cell": cell, "status": status}
                     for label, (cell, status) in p["rows"].items()}}
            for p in comparison["papers"]],
        "by_metric": comparison["by_metric"],
        "issues": issues,
    })
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    summary = {"outdir": str(out), "status": "success" if not errors else "partial",
               "errors": len(errors), "warnings": len(warnings),
               "papers": len(comparison["papers"]),
               "by_code": {}}
    for i in issues:
        summary["by_code"][i["code"]] = summary["by_code"].get(i["code"], 0) + 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not errors else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="Split a paper into section-aligned paragraph blocks")
    e.add_argument("source"); e.add_argument("--out", required=True); e.set_defaults(func=cmd_extract)

    c = sub.add_parser("check", help="Verify note anchors and paper-card fields")
    c.add_argument("notes"); c.add_argument("--source", required=True)
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)

    k = sub.add_parser("compare", help="Put several papers side by side (compare.md)")
    k.add_argument("notes", nargs="+"); k.add_argument("--outdir", required=True)
    k.add_argument("--allow-single", action="store_true",
                   help="Write the table even when only one paper is given")
    k.set_defaults(func=cmd_compare)

    f = sub.add_parser("finalize", help="Write notes.md, result.json, qa.json")
    f.add_argument("notes"); f.add_argument("--source", required=True)
    f.add_argument("--outdir", required=True); f.add_argument("--case-id")
    f.add_argument("--status", default="success",
                   choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=finalize)

    s = sub.add_parser("selftest", help="Run built-in checks on synthetic data")
    s.set_defaults(func=cmd_selftest)

    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"paper_notes: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())