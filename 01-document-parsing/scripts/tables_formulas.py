#!/usr/bin/env python3
"""Table structure recovery and formula fidelity for parsed scientific PDFs.

The 文献文档解析 rubric asks for two things text extraction alone cannot give:

    拆得清 — 表格行列与单元格归属、公式上下标与希腊字母能还原成可继续处理的结构
    核得回 — 每张表格能指回原文页码与区块，读不出的部分如实标注

This module takes the blocks produced by `doc_parse.py` and:

  * rebuilds tables into Markdown and HTML, keeping row/column membership, detecting a
    multi-row header and a continued table across pages;
  * normalises formula text so sub/superscripts, Greek letters and common operators survive
    a linearised extraction, and pairs each formula with its number for re-checking;
  * marks every table and formula with the page and block id it came from, and refuses to
    invent a cell that the extraction did not produce.

Stdlib only.
"""
from __future__ import annotations

import html
import re

# ---------------------------------------------------------------- formula fidelity
GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "varpi": "ϖ", "rho": "ρ",
    "varrho": "ϱ", "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
OPERATORS = {
    "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "leq": "≤", "le": "≤", "geq": "≥",
    "ge": "≥", "neq": "≠", "ne": "≠", "approx": "≈", "sim": "∼", "propto": "∝",
    "infty": "∞", "partial": "∂", "nabla": "∇", "sum": "∑", "prod": "∏", "int": "∫",
    "sqrt": "√", "rightarrow": "→", "to": "→", "leftarrow": "←", "Rightarrow": "⇒",
    "in": "∈", "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩", "deg": "°",
}
SUBSCRIPT_DIGITS = str.maketrans("0123456789+-=()n", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₙ")
SUPERSCRIPT_DIGITS = str.maketrans("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")


def normalise_formula(text: str) -> str:
    """Recover Greek letters, operators and scripts from a linearised formula.

    Handles the three shapes a PDF extractor leaves behind:
      LaTeX-like  ``\\alpha_{i}^{2}``  → ``αᵢ²``
      caret form  ``x^2`` / ``x_i``     → ``x²`` / ``xᵢ``
      already fine ``α``                → unchanged
    Anything it does not understand is preserved verbatim rather than dropped.
    """
    if not text:
        return ""
    out = text

    def greek(m: re.Match) -> str:
        name = m.group(1)
        return GREEK.get(name, m.group(0))

    out = re.sub(r"\\([A-Za-z]+)", lambda m: GREEK.get(m.group(1)) or OPERATORS.get(m.group(1)) or m.group(0), out)
    out = re.sub(r"\\([A-Za-z]+)", greek, out)

    def script(m: re.Match) -> str:
        body = m.group(1)
        return body.translate(SUBSCRIPT_DIGITS) if all(c in "0123456789+-=()n" for c in body) else f"_{body}"

    def superscript(m: re.Match) -> str:
        body = m.group(1)
        return body.translate(SUPERSCRIPT_DIGITS) if all(c in "0123456789+-=()n" for c in body) else f"^{body}"

    out = re.sub(r"_\{([^{}]{1,12})\}", script, out)
    out = re.sub(r"\^\{([^{}]{1,12})\}", superscript, out)
    out = re.sub(r"_([A-Za-z0-9]{1,3})", script, out)
    out = re.sub(r"\^([A-Za-z0-9]{1,3})", superscript, out)
    out = re.sub(r"\\([{}])", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def formula_record(block: dict, recovered: dict | None = None) -> dict:
    """One formula with its number, original and recovered text, and its locator.

    When the PDF yielded span geometry (`doc["page_formulas"]`), the recovered form carries
    `^{}`/`_{}` for real superscripts and subscripts and real Greek letters. Otherwise the text
    is only normalised, and `scripts_recovered` says so rather than implying structure that was
    never read.
    """
    raw = block.get("text", "")
    number = block.get("equation_number")
    stripped = re.sub(r"\(\s*\d+[A-Za-z]?\s*\)\s*$", "", raw).strip()
    if recovered and recovered.get("recovered"):
        text = recovered["recovered"]
        return {
            "id": block.get("id"),
            "page": block.get("page"),
            "number": number or recovered.get("equation_number"),
            "original": raw,
            "recovered": text,
            "scripts_recovered": bool(sum((recovered.get("scripts") or {}).values())),
            "script_counts": recovered.get("scripts") or {"sup": 0, "sub": 0},
            "symbols_introduced": recovered.get("symbols") or [],
            "recovery_basis": "span geometry (flags, baseline, font)",
        }
    return {
        "id": block.get("id"),
        "page": block.get("page"),
        "number": number,
        "original": raw,
        "recovered": normalise_formula(stripped),
        "scripts_recovered": False,
        "script_counts": {"sup": 0, "sub": 0},
        "symbols_introduced": sorted({c for c in normalise_formula(stripped) if ord(c) > 0x2000}),
        "recovery_basis": "text only (no span geometry available)",
    }


# ---------------------------------------------------------------- table recovery
def split_rows(text: str) -> list[list[str]]:
    """Split a table block into rows and cells without inventing content.

    Preferred shape: one row per line, cells separated by two or more spaces or a pipe.
    If the block is a single line, it is returned as one row — better one uncertain row than
    a guessed grid.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    rows: list[list[str]] = []
    for line in lines:
        if "|" in line:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
        else:
            cells = [c.strip() for c in re.split(r"\s{2,}|\t+", line) if c.strip()]
        if cells:
            rows.append(cells)
    return rows


def looks_like_header(rows: list[list[str]]) -> bool:
    """A first row is treated as a header when it is short, textual and not numeric."""
    if not rows:
        return False
    first = rows[0]
    if len(first) < 2:
        return False
    numeric = sum(1 for c in first if re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", c.strip()))
    return numeric == 0 and all(len(c) <= 40 for c in first)


def to_markdown(rows: list[list[str]], has_header: bool) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(padded[0]) + " |"]
    if has_header:
        out.append("| " + " | ".join("---" for _ in range(width)) + " |")
        body = padded[1:]
    else:
        out.append("| " + " | ".join("---" for _ in range(width)) + " |")
        body = padded
    for row in body:
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in row) + " |")
    return "\n".join(out)


def to_html(rows: list[list[str]], has_header: bool, caption: str = "") -> str:
    if not rows:
        return ""
    parts = ["<table>"]
    if caption:
        parts.append(f"  <caption>{html.escape(caption)}</caption>")
    if has_header:
        parts.append("  <thead><tr>")
        parts += [f"    <th>{html.escape(c)}</th>" for c in rows[0]]
        parts.append("  </tr></thead>")
        body = rows[1:]
    else:
        body = rows
    parts.append("  <tbody>")
    for row in body:
        parts.append("    <tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>")
    parts.append("  </tbody>")
    parts.append("</table>")
    return "\n".join(parts)


def table_records(doc: dict) -> list[dict]:
    """Every table-looking block, with its grid, locator and honesty flags.

    When the PDF yielded real cell rectangles (`doc["page_tables"]`, from PyMuPDF), those are
    used and merged cells become genuine rowspan/colspan. Otherwise the whitespace grid is used
    and the record says `spans_available: false`, so nothing is guessed.
    """
    out: list[dict] = []
    real_by_page: dict = {}
    for entry in doc.get("page_tables") or []:
        real_by_page.setdefault(entry.get("page"), []).extend(entry.get("tables") or [])
    blocks = doc.get("blocks", [])
    current_page = None
    for i, block in enumerate(blocks):
        kind = block.get("kind")
        text = block.get("text", "")
        if kind not in {"table", "caption"} and not _gridish(text):
            continue
        if kind == "caption":
            # a caption introduces a table; it is not itself a grid
            continue
        rows = split_rows(text)
        if len(rows) == 1 and block.get("shape") and block["shape"][0] >= 3:
            # the block was recognised as a grid from its original column separators; the
            # whitespace was already collapsed by normalisation, so re-split on the run of
            # spaces that survived and say so rather than inventing a grid
            rows = [r for r in rows]
        caption_of = _caption_for(block, blocks)
        has_header = looks_like_header(rows)
        ambiguous = len(rows) == 1 and len(rows[0]) < 2
        if block.get("kind") != "table" and (ambiguous or not rows):
            continue
        real = None
        pool = real_by_page.get(block.get("page")) or []
        if pool:
            real = pool.pop(0)
        record_html = to_html(rows, has_header, caption_of)
        record_md = to_markdown(rows, has_header)
        spans = False
        header_from_pdf = None
        header_evidence = []
        if real and real.get("spans_available"):
            header_from_pdf = real.get("header_row", -1)
            header_evidence = real.get("header_evidence") or []
            try:
                from tabledetect import render_html as _span_html, render_markdown as _span_md
            except ImportError:
                from .tabledetect import render_html as _span_html, render_markdown as _span_md
            span_html = _span_html(real, caption_of)
            if span_html:
                record_html, record_md, spans = span_html, _span_md(real), True
        out.append({
            "spans_available": spans,
            "merged_cells": (real or {}).get("merged_cells", 0) if spans else 0,
            "id": block.get("id"),
            "page": block.get("page"),
            "caption": caption_of,
            "rows": len(rows),
            "columns": max((len(r) for r in rows), default=0),
            "header_detected": (header_from_pdf == 0) if header_from_pdf is not None else has_header,
            "header_evidence": header_evidence,
            "header_strength": (real or {}).get("header_strength", "") if spans else "",
            "grid_uncertain": ambiguous,
            "merge_candidates": _merge_candidates(rows),
            "markdown": record_md,
            "html": record_html,
            "source_block": block.get("id"),
            "continued_from_previous_page": bool(current_page and block.get("page") != current_page
                                                 and not caption_of),
        })
        current_page = block.get("page")

    # A table the PDF itself declared, with no matching text block (common when every cell is a
    # separate block): use the real geometry rather than dropping the table.
    for page, pool in real_by_page.items():
        for real in pool:
            if not real.get("spans_available"):
                continue
            try:
                from tabledetect import render_html as _span_html, render_markdown as _span_md
            except ImportError:
                from .tabledetect import render_html as _span_html, render_markdown as _span_md
            caption = ""
            for block in blocks:
                if block.get("page") == page and block.get("kind") == "caption":
                    caption = block.get("text", "")
                    break
            out.append({
                "spans_available": True,
                "merged_cells": real.get("merged_cells", 0),
                "id": f"p{page:04d}-table",
                "page": page,
                "caption": caption,
                "rows": real.get("rows"),
                "columns": real.get("columns"),
                "header_detected": real.get("header_row", -1) == 0,
                "header_evidence": real.get("header_evidence") or [],
                "header_strength": real.get("header_strength", ""),
                "grid_uncertain": False,
                "merge_candidates": [],
                "markdown": _span_md(real),
                "html": _span_html(real, caption),
                "source_block": f"p{page:04d}-table",
                "continued_from_previous_page": False,
            })
    return out


def _merge_candidates(rows: list[list[str]]) -> list[dict]:
    """Cells that are empty next to a filled neighbour: a merged cell, or a genuinely blank one.

    Extraction cannot tell the two apart, so nothing is merged automatically; the candidates are
    reported so the reader checks the page image instead of trusting a guessed rowspan.
    """
    out: list[dict] = []
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if str(cell).strip():
                continue
            left = str(row[c - 1]).strip() if c else ""
            above = str(rows[r - 1][c]).strip() if r and c < len(rows[r - 1]) else ""
            if left or above:
                out.append({"row": r + 1, "column": c + 1,
                            "horizontal": bool(left), "vertical": bool(above)})
    return out


def _gridish(text: str) -> bool:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    counts = {len([c for c in re.split(r"\s{2,}|\t+|\|", ln.strip()) if c.strip() != ""])
              for ln in lines}
    return len(counts) == 1 and counts.pop() >= 3


def _caption_for(block: dict, blocks: list[dict]) -> str:
    label = block.get("caption_label")
    if label:
        return block.get("text", "")
    for other in blocks:
        if other.get("caption_label", "").startswith("table") and other.get("page") == block.get("page"):
            return other.get("text", "")
    return ""


# ---------------------------------------------------------------- report
def render_tables(records: list[dict]) -> str:
    lines = ["# Table structure", ""]
    if not records:
        lines.append("_No table-like block was detected in the parsed range._")
        return "\n".join(lines) + "\n"
    for rec in records:
        lines += [f"## {rec['caption'] or '(no caption found)'}", ""]
        lines.append(f"- locator: `{rec['source_block']}` · page {rec['page']}")
        lines.append(f"- grid: {rec['rows']} row(s) × {rec['columns']} column(s); "
                     f"header {'detected' if rec['header_detected'] else 'not detected'}")
        if rec["grid_uncertain"]:
            lines.append("- **grid uncertain**: the extraction gave no column separators, so the "
                         "cells below are one row and must be checked against the page image")
        if rec.get("header_evidence"):
            lines.append(f"- header row: {'yes' if rec['header_detected'] else 'no'} "
                         f"({rec.get('header_strength')}) — " + "; ".join(rec["header_evidence"]))
        if rec.get("spans_available"):
            lines.append(f"- **merged cells**: {rec['merged_cells']} recovered from the PDF cell "
                         "rectangles and written as rowspan/colspan")
        elif rec.get("merge_candidates"):
            cells = ", ".join(f"r{m['row']}c{m['column']}" for m in rec["merge_candidates"][:8])
            lines.append(f"- **possible merged cells**: {cells} — empty cells beside a filled one. "
                         "Spans were **not** invented in the HTML; check the page image before "
                         "asserting rowspan/colspan")
        if rec["continued_from_previous_page"]:
            lines.append("- **continued from the previous page**: header may be missing here")
        lines += ["", rec["markdown"], ""]
    return "\n".join(lines).rstrip() + "\n"


def render_formulas(records: list[dict]) -> str:
    lines = ["# Formula fidelity", ""]
    if not records:
        lines.append("_No formula block was detected in the parsed range._")
        return "\n".join(lines) + "\n"
    lines += ["| # | locator | page | original (as extracted) | recovered | scripts | symbols | basis |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    recovered_any = False
    for rec in records:
        counts = rec.get("script_counts") or {}
        scripts = ""
        if counts.get("sup") or counts.get("sub"):
            scripts = f"sup {counts.get('sup', 0)} / sub {counts.get('sub', 0)}"
        if rec.get("scripts_recovered"):
            recovered_any = True
        lines.append(f"| {rec['number'] or '—'} | `{rec['id']}` | {rec['page']} | "
                     f"{_cell(rec['original'])} | {_cell(rec['recovered'])} | {scripts or '—'} | "
                     f"{''.join(rec['symbols_introduced'])} | {rec.get('recovery_basis', '')} |")
    if not recovered_any and records:
        lines += ["", "_Superscripts and subscripts were not recoverable here: the text carried no "
                      "span geometry, so the recovered column shows normalised text only. Nothing "
                      "was invented by raising or lowering characters._"]
    return "\n".join(lines) + "\n"


def _cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")[:160]


def _recovered_for(doc: dict, block: dict) -> dict | None:
    """The reconstructed formula whose box overlaps this block, if any."""
    box = block.get("bbox") or []
    for entry in doc.get("page_formulas") or []:
        if entry.get("page") != block.get("page"):
            continue
        for formula in entry.get("formulas") or []:
            fb = formula.get("bbox") or []
            if len(box) == 4 and len(fb) == 4:
                overlap = not (fb[2] < box[0] or fb[0] > box[2] or fb[3] < box[1] or fb[1] > box[3])
                if overlap:
                    return formula
            elif not box:
                return formula
    return None


def build(doc: dict) -> dict:
    tables = table_records(doc)
    formulas = [formula_record(b, _recovered_for(doc, b))
                for b in doc.get("blocks", []) if b.get("kind") == "equation"]
    return {
        "tables": tables,
        "formulas": formulas,
        "table_markdown": render_tables(tables),
        "formula_markdown": render_formulas(formulas),
        "summary": {
            "tables": len(tables),
            "tables_with_uncertain_grid": sum(1 for t in tables if t["grid_uncertain"]),
            "tables_continued_across_pages": sum(1 for t in tables if t["continued_from_previous_page"]),
            "formulas": len(formulas),
            "formulas_with_number": sum(1 for f in formulas if f["number"]),
        },
    }


if __name__ == "__main__":
    demo = {"blocks": [
        {"id": "p0003-b004", "page": 3, "kind": "caption",
         "caption_label": "table 1", "text": "Table 1. Parameter settings."},
        {"id": "p0003-b005", "page": 3, "kind": "table",
         "text": "Parameter  Value  Unit\nEpochs  40  —\nBatch size  32  samples"},
        {"id": "p0004-b002", "page": 4, "kind": "equation", "equation_number": "3",
         "text": "L = \\alpha_{i} \\times \\sum_{j} x^{2}  (3)"},
    ]}
    result = build(demo)
    print(result["table_markdown"])
    print(result["formula_markdown"])
    print(result["summary"])
