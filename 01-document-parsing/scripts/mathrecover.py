#!/usr/bin/env python3
"""Recover formula notation that plain text extraction flattens.

A PDF stores `E = mc²` as two spans, or one span in a smaller raised font; text extraction
hands back `E = mc2`, and `x_{i}^{2}` becomes `xi2`. Quoting that as the formula is wrong, and
the rubric names it explicitly (拆得清：公式上下标与希腊字母能否还原；核得回：符号不失真).

PyMuPDF reports the flags and the bounding box of every span, so the structure is recoverable:

  * **superscript / subscript** — span flags carry TEXT_FONT_SUPERSCRIPT (1) and
    TEXT_FONT_SUBSCRIPT (2); a raised or lowered small font is used as a fallback signal;
  * **Greek and operators** — most PDFs already use Unicode (α, β, ×, ≤). A few embed the
    Symbol font, whose ASCII codes are not the letters they look like; that map is below;
  * **minus and dashes** — U+2212, en dash and hyphen must become one `-` so a value copied out
    of the formula still parses;
  * **numbering** — a trailing `(3)` at the right margin is the equation number, not maths.

Output is a linear form a reader can check: `^{...}` and `_{...}` for scripts, `\\alpha` for
Greek, and the original text kept beside it so nothing is silently replaced.

Stdlib only apart from the optional PyMuPDF import.
"""
from __future__ import annotations

import re

SUPERSCRIPT_FLAG = 1
SUBSCRIPT_FLAG = 2
ITALIC_FLAG = 2

# Symbol-font ASCII to the character it actually draws. Only the entries that would otherwise be
# silently wrong are mapped; unknowns keep their glyph.
SYMBOL_FONT_MAP = {
    "a": "α", "b": "β", "c": "χ", "d": "δ", "e": "ε", "f": "φ", "g": "γ", "h": "η",
    "i": "ι", "j": "φ", "k": "κ", "l": "λ", "m": "μ", "n": "ν", "o": "ο", "p": "π",
    "q": "θ", "r": "ρ", "s": "σ", "t": "τ", "u": "υ", "v": "ϖ", "w": "ω", "x": "ξ",
    "y": "ψ", "z": "ζ", "A": "Α", "B": "Β", "C": "Χ", "D": "Δ", "E": "Ε", "F": "Φ",
    "G": "Γ", "H": "Η", "I": "Ι", "K": "Κ", "L": "Λ", "M": "Μ", "N": "Ν", "O": "Ο",
    "P": "Π", "Q": "Θ", "R": "Ρ", "S": "Σ", "T": "Τ", "U": "Υ", "W": "Ω", "X": "Ξ",
    "Y": "Ψ", "Z": "Ζ",
    "S": "∑", "P": "∏", "ò": "∏", "Ö": "∑", "\u00a5": "∞", "\u00b3": "≥", "\u00b2": "≤",
    "\u00b4": "×", "\u00b8": "÷", "\u00b1": "±", "\u00d6": "√", "\u00e5": "≈", "\u00b9": "≠",
}

GREEK = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")
OPERATORS = re.compile(r"[×÷±≤≥≠≈∓∈∉⊂⊆∪∩→∞∂∇∑∏∫∮√·⋅°′″†‡]")
DASHES = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2010": "-",
                        "\u2011": "-", "\u00ad": ""})
NUMBERING = re.compile(r"\(\s*([0-9]{1,3}[a-z]?)\s*\)\s*$")


def _open_pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
            return pymupdf
        except ImportError:
            return None


def _symbol_font(font_name: str) -> bool:
    name = (font_name or "").lower()
    return "symbol" in name or "greek" in name or name.endswith("greek")


def normalise_symbols(text: str, font: str = "") -> str:
    """Fold dashes, and translate Symbol-font ASCII into the letters it draws."""
    out = text.translate(DASHES)
    if _symbol_font(font):
        out = "".join(SYMBOL_FONT_MAP.get(ch, ch) if ch.isascii() else ch for ch in out)
    return out


def _is_script(span: dict) -> tuple[str, bool]:
    """('sup'|'sub'|'', needs_review) for one span."""
    try:
        flags = int(span.get("flags", 0))
    except (TypeError, ValueError):
        flags = 0
    if flags & SUPERSCRIPT_FLAG:
        return "sup", False
    if flags & SUBSCRIPT_FLAG:
        return "sub", False
    return "", False


def _size_ratio(span: dict, body_size: float) -> float:
    size = float(span.get("size") or 0.0)
    return (size / body_size) if body_size else 1.0


def block_formula(spans: list[dict], body_size: float = 0.0) -> dict:
    """Reconstruct one formula from the spans inside a line or block.

    Scripts become `^{...}` / `_{...}`; a run of script spans is grouped. A small font that is
    raised or lowered but carries no flag is treated as a script only when the size ratio is
    clearly smaller, and the fact is recorded in `flags_used` so the reader knows why.
    """
    if not spans:
        return {"original": "", "recovered": "", "scripts": {"sup": 0, "sub": 0},
                "symbols": [], "flags_used": [], "review": []}

    if not body_size:
        sizes = [float(s.get("size") or 0) for s in spans]
        body_size = max(sizes) if sizes else 0.0

    original = "".join(normalise_symbols(str(s.get("text", "")), str(s.get("font", "")))
                       for s in spans)
    out: list[str] = []
    count = {"sup": 0, "sub": 0}
    review: list[str] = []
    flags_used: set[str] = set()
    pending: list[str] = []
    pending_kind = ""

    def flush():
        nonlocal pending, pending_kind
        if pending:
            joined = "".join(pending).strip()
            if joined:
                out.append(f"{'^' if pending_kind == 'sup' else '_'}{{{joined}}}")
            pending = []
            pending_kind = ""

    prev = None
    for span in spans:
        text = normalise_symbols(str(span.get("text", "")), str(span.get("font", "")))
        if not text:
            continue
        kind, needs_review = _is_script(span)
        if not kind and body_size:
            ratio = _size_ratio(span, body_size)
            if 0 < ratio <= 0.80:
                # No flag: decide by baseline against the previous span. A superscript sits
                # higher on the page, and PyMuPDF's y axis grows downwards.
                here = _baseline(span)
                there = _baseline(prev) if prev is not None else None
                if here is not None and there is not None and abs(here - there) > 1.0:
                    kind = "sup" if here < there else "sub"
                else:
                    box = span.get("bbox") or (0, 0, 0, 0)
                    kind = "sup" if (box and box[3] and here is not None and here < float(box[3])) else "sub"
                flags_used.add("baseline_shift")
        if kind:
            count[kind] += 1
            if pending and pending_kind != kind:
                flush()
            pending_kind = kind
            pending.append(text)
            if needs_review:
                review.append(text)
            continue
        flush()
        out.append(text)
        prev = span

    flush()
    recovered = "".join(out)
    # the equation number sits at the right margin in parentheses, not in the maths
    numbering = None
    m = NUMBERING.search(recovered.strip())
    if m:
        numbering = m.group(1)
        recovered = NUMBERING.sub("", recovered).strip()

    symbols = sorted(set(GREEK.findall(recovered)) | set(OPERATORS.findall(recovered)))
    return {"original": original, "recovered": recovered, "scripts": count,
            "symbols": symbols, "equation_number": numbering,
            "flags_used": sorted(flags_used), "review": review}


def _baseline(span: dict) -> float | None:
    """The span's baseline y, from `origin` when present, else the bottom of its box."""
    origin = span.get("origin")
    if origin and len(origin) >= 2:
        try:
            return float(origin[1])
        except (TypeError, ValueError):
            return None
    box = span.get("bbox")
    if box and len(box) >= 4:
        return float(box[3])
    return None


def _looks_raised(span: dict) -> bool:
    """A fallback test when no flag is set: is the span's baseline above its box bottom?"""
    bbox = span.get("bbox") or (0, 0, 0, 0)
    origin = span.get("origin")
    if not origin:
        return False
    return float(origin[1]) < float(bbox[3]) - 0.15 * max(1.0, float(bbox[3]) - float(bbox[1]))


def _visual_lines(block: dict) -> list[list[dict]]:
    """Group the block's lines into visual rows.

    A superscript created with a separate text insertion often becomes its own *line* object
    sitting above the baseline. Grouping by vertical centre puts it back beside the characters it
    belongs to, so `mc` + raised `2` reads as one formula instead of two fragments.
    """
    lines = [ln for ln in block.get("lines", []) if ln.get("spans")]
    if not lines:
        return []
    rows: list[dict] = []
    for line in lines:
        bbox = line.get("bbox") or (0, 0, 0, 0)
        centre = (bbox[1] + bbox[3]) / 2.0
        height = max(1.0, bbox[3] - bbox[1])
        placed = False
        for row in rows:
            if abs(row["centre"] - centre) <= row["height"] * 0.6:
                row["lines"].append(line)
                placed = True
                break
        if not placed:
            rows.append({"centre": centre, "height": height, "lines": [line]})
    out: list[list[dict]] = []
    for row in rows:
        spans = [sp for ln in row["lines"] for sp in ln.get("spans", [])
                 if str(sp.get("text", "")).strip()]
        spans.sort(key=lambda sp: (sp.get("bbox") or (0, 0, 0, 0))[0])
        out.append(spans)
    return out


def line_formulas(page, min_size: float = 6.0) -> list[dict]:
    """Every visual line on a page that looks like display maths, reconstructed span by span."""
    if page is None:
        return []
    try:
        data = page.get_text("dict")
    except Exception:
        return []
    # A superscript inserted as its own text object can land in a different *block*; cluster
    # every line on the page by vertical centre, keeping only lines that are horizontally close.
    rows: list[dict] = []
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
            if not spans:
                continue
            bbox = line.get("bbox") or (0, 0, 0, 0)
            centre = (bbox[1] + bbox[3]) / 2.0
            height = max(1.0, bbox[3] - bbox[1])
            for row in rows:
                close_y = abs(row["centre"] - centre) <= max(row["height"], height) * 0.7
                close_x = (bbox[0] <= row["x1"] + 250) and (bbox[2] >= row["x0"] - 250)
                if close_y and close_x:
                    row["spans"].extend(spans)
                    row["x0"] = min(row["x0"], bbox[0])
                    row["x1"] = max(row["x1"], bbox[2])
                    break
            else:
                rows.append({"centre": centre, "height": height, "x0": bbox[0], "x1": bbox[2],
                             "spans": list(spans)})

    out: list[dict] = []
    for row in rows:
        if True:
            spans = sorted(row["spans"], key=lambda sp: (sp.get("bbox") or (0, 0, 0, 0))[0])
            if not spans:
                continue
            text = "".join(str(s.get("text", "")) for s in spans)
            if len(text.strip()) < 3:
                continue
            looks_math = ("=" in text or GREEK.search(text) or OPERATORS.search(text)
                          or re.search(r"[_^]", text))
            has_script = any(_is_script(s)[0] for s in spans)
            if not (looks_math or has_script):
                continue
            record = block_formula(spans)
            xs = [(sp.get("bbox") or (0, 0, 0, 0)) for sp in spans]
            record["bbox"] = [min(b[0] for b in xs), min(b[1] for b in xs),
                              max(b[2] for b in xs), max(b[3] for b in xs)]
            if max((float(sp.get("size") or 0) for sp in spans), default=0) < min_size:
                continue
            out.append(record)
    return out


if __name__ == "__main__":
    pymupdf = _open_pymupdf()
    if not pymupdf:
        print("PyMuPDF unavailable")
        raise SystemExit(0)
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=220)
    # E = mc^2 written with a real superscript, then x_i with a subscript
    page.insert_text((60, 80), "E = mc", fontsize=11)
    page.insert_text((120, 74), "2", fontsize=7)          # raised, smaller
    page.insert_text((60, 120), "x", fontsize=11)
    page.insert_text((70, 126), "i", fontsize=7)          # lowered, smaller
    page.insert_text((85, 120), " = \u03b1 \u00d7 t", fontsize=11)
    page.insert_text((330, 120), "(3)", fontsize=11)
    for formula in line_formulas(page):
        print({k: formula[k] for k in ("original", "recovered", "scripts", "symbols",
                                       "equation_number")})
    doc.close()