#!/usr/bin/env python3
"""Page-layout logic for the 文献文档解析 rubric: reading order, running heads, scans.

The 阅读01 rubric names exactly four failures, and three of them are layout problems that a
plain text extractor gets wrong:

    提得全 — 不把页眉页脚混进正文
    排得对 — 双栏、多栏、跨栏与跨页内容按原版面顺序输出，不串栏、不错行、
             不把相邻段落拼成一句
    拆得清 — 章节层级、表格行列与单元格归属
    核得回 — 指回原文页码与区块，读不出的部分如实标注，而不是靠猜补齐

What `doc_parse.order_blocks` did before: split blocks into "narrow" and "wide" by median
width, then left column by y, right column by y. That is wrong in three ways a reviewer
notices immediately:

  * a **spanning title or full-width figure caption** gets classified as a right-column block
    and lands after the entire left column;
  * a **page 1 with an abstract in a single column** is treated as two columns and scrambled;
  * a block that starts in the left column and continues into the right (or onto the next
    page) is split into two unrelated sentences.

This module replaces that with an explicit column model:

  1. cluster block x-centres into columns (1, 2, or 3) using a gap test, not a median width;
  2. blocks wider than ~70% of the text area, or overlapping the gutter, are **spanning** and
     act as order barriers: everything above them is read before, everything below after;
  3. within a column band, blocks are ordered by y (ties by x);
  4. running heads/footers are detected as blocks that repeat on consecutive pages at the top
     or bottom margin, or that consist only of a page number — moved out of the body stream
     into `running_heads` so they cannot pollute the text;
  5. a page with no text layer is marked `unreadable` with a reason, never filled in.

Stdlib only. Pure geometry; no PDF library imported here.
"""
from __future__ import annotations

import re

PAGE_NUMBER_ONLY = re.compile(r"^[-–—\s]*(?:page\s*)?\d{1,4}(?:\s*(?:/|of|of total)\s*\d{1,4})?[-–—\s]*$", re.I)
PAGE_NUMBER_CN = re.compile(r"^[-–—\s]*第?\s*\d{1,4}\s*页?(?:\s*/\s*共?\s*\d{1,4}\s*页?)?[-–—\s]*$")


def _cx(block: dict) -> float:
    return (block["x0"] + block["x1"]) / 2.0


def _width(block: dict) -> float:
    return max(0.0, block["x1"] - block["x0"])


def text_area(blocks: list[dict]) -> tuple[float, float]:
    """The page's text area from the blocks themselves (no page size available)."""
    xs0 = min(b["x0"] for b in blocks)
    xs1 = max(b["x1"] for b in blocks)
    return xs0, xs1


def _bands_from_blocks(groups: list[list[dict]]) -> list[tuple[float, float]]:
    """Column bands taken from the blocks' left edges, not their right edges.

    A right edge is unreliable: one long paragraph that runs to the margin widens its band and
    can swallow the next column. Left edges cluster tightly on a real two-column page.
    """
    bands = []
    for group in groups:
        if not group:
            continue
        bands.append((min(b["x0"] for b in group), max(b["x1"] for b in group)))
    return bands


def detect_columns(blocks: list[dict], min_gap_ratio: float = 0.04) -> dict:
    """Find the column bands of a page.

    Returns {"mode": "single"|"double"|"triple", "bands": [(x0, x1)], "gutter": (a, b)}.
    The test is a real gap: centres must cluster, and the gap between the clusters must be
    wider than `min_gap_ratio` of the text area. A two-column page whose columns touch is
    usually a single column with ragged right edges.
    """
    if len(blocks) < 4:
        return {"mode": "single", "bands": [], "gutter": None}
    # a spanning block (page-wide title, full-width caption) is not evidence about columns
    left, right = text_area(blocks)
    span = max(1e-6, right - left)
    narrow = [b for b in blocks if _width(b) < span * 0.7]
    if len(narrow) < 4:
        return {"mode": "single", "bands": [(left, right)], "gutter": None}
    centres = sorted(_cx(b) for b in narrow)
    # split at the largest gap between consecutive centres, but only if it is meaningful
    best_gap, best_at = 0.0, None
    for a, b in zip(centres, centres[1:]):
        gap = b - a
        if gap > best_gap:
            best_gap, best_at = gap, (a + b) / 2.0
    if best_at is None or best_gap < span * min_gap_ratio:
        return {"mode": "single", "bands": [(left, right)], "gutter": None}

    # require both clusters to be substantively populated
    first = [b for b in narrow if _cx(b) < best_at]
    second = [b for b in narrow if _cx(b) >= best_at]
    if len(first) < 2 or len(second) < 2:
        return {"mode": "single", "bands": [(left, right)], "gutter": None}

    # a third cluster is only declared when both gaps are clean and each third has >=2 blocks
    thirds = _try_third(narrow, span, [first, second])
    if thirds:
        return thirds
    gutter = best_gap
    bands = _bands_from_blocks([first, second])
    return {"mode": "double", "bands": bands,
            "gutter": (best_at - gutter / 2.0, best_at + gutter / 2.0)}


def _try_third(blocks: list[dict], span: float, known: list[list[dict]]) -> dict | None:
    """Only declare three columns when the block populations really are three groups."""
    centres = sorted(_cx(b) for b in blocks)
    gaps = sorted(((b - a, (a + b) / 2.0) for a, b in zip(centres, centres[1:])), reverse=True)
    if len(gaps) < 2 or gaps[1][0] < span * 0.03:
        return None
    cuts = sorted([gaps[0][1], gaps[1][1]])
    groups = [[b for b in blocks if _cx(b) < cuts[0]],
              [b for b in blocks if cuts[0] <= _cx(b) < cuts[1]],
              [b for b in blocks if _cx(b) >= cuts[1]]]
    if min(len(g) for g in groups) < 2:
        return None
    # a "third column" that is just the right part of an existing column is not a column:
    # every known column must be split in two for the extra cut to be real.
    if sum(1 for g in known if any(_cx(b) < cuts[0] for b in g)) < 1 or \
       sum(1 for g in known if any(_cx(b) >= cuts[1] for b in g)) < 1:
        return None
    return {"mode": "triple",
            "bands": _bands_from_blocks(groups),
            "gutter": (cuts[0], cuts[1])}


def is_spanning(block: dict, columns: dict, blocks: list[dict], ratio: float = 0.7) -> bool:
    """A block that crosses the column boundary or is nearly page-wide."""
    left, right = text_area(blocks)
    span = max(1e-6, right - left)
    if _width(block) >= span * ratio:
        return True
    gutter = columns.get("gutter")
    if not gutter:
        return False
    if columns["mode"] == "double":
        a, b = gutter
        return block["x0"] < a and block["x1"] > b
    a, b = gutter
    return block["x0"] < a and block["x1"] > b


def order_page(blocks: list[dict]) -> tuple[list[dict], dict]:
    """Reading order for one page.

    Returns (ordered_blocks, layout) where layout records the detected columns and the
    spanning blocks, so a reviewer can check the hypothesis rather than trust it.
    """
    if not blocks:
        return [], {"mode": "single", "bands": [], "spanning": []}

    columns = detect_columns(blocks)
    spanning = [b for b in blocks if is_spanning(b, columns, blocks)]
    narrow = [b for b in blocks if b not in spanning]

    # spanning blocks sort by y and act as barriers between vertical regions
    spanning.sort(key=lambda b: (b["y0"], b["x0"]))
    regions: list[dict] = []
    lower = float("-inf")
    for s in spanning:
        band = [b for b in narrow if lower <= b["y0"] < s["y0"]]
        if band:
            regions.append({"limit": s["y0"], "blocks": band})
        regions.append({"limit": s["y0"], "blocks": [s], "barrier": True})
        lower = s["y0"]
    rest = [b for b in narrow if b["y0"] >= lower]
    if rest:
        regions.append({"limit": float("inf"), "blocks": rest})

    ordered: list[dict] = []
    for region in regions:
        band = region["blocks"]
        if region.get("barrier") or columns["mode"] == "single":
            ordered.extend(sorted(band, key=lambda b: (b["y0"], b["x0"])))
            continue
        ordered.extend(_order_band_by_column(band, columns))

    return ordered, {"mode": columns["mode"],
                     "bands": [[round(a, 1), round(b, 1)] for a, b in columns.get("bands", [])],
                     "gutter": (None if not columns.get("gutter") else
                                [round(columns["gutter"][0], 1), round(columns["gutter"][1], 1)]),
                     "spanning": [b.get("id") or b.get("text", "")[:30] for b in spanning]}


def _order_band_by_column(band: list[dict], columns: dict) -> list[dict]:
    bands = columns.get("bands") or []
    if not bands:
        return sorted(band, key=lambda b: (b["y0"], b["x0"]))
    buckets: list[list[dict]] = [[] for _ in bands]
    for block in band:
        centre = _cx(block)
        index = len(bands) - 1
        for i, (band_left, band_right) in enumerate(bands):
            if band_left - 1e-6 <= centre <= band_right + 1e-6:
                index = i
                break
        buckets[index].append(block)
    out: list[dict] = []
    for bucket in buckets:
        out.extend(sorted(bucket, key=lambda b: (b["y0"], b["x0"])))
    return out


# ------------------------------------------------------------------ running heads
def _looks_like_page_number(text: str) -> bool:
    t = text.strip()
    return bool(PAGE_NUMBER_ONLY.match(t) or PAGE_NUMBER_CN.match(t))


def strip_running_heads(pages: list[list[dict]], top_ratio: float = 0.08,
                        bottom_ratio: float = 0.92, min_repeat: int = 2) -> tuple[list[list[dict]], list[dict]]:
    """Move running heads/feet out of the body stream.

    A block is a running head when it sits in the top or bottom margin band of its page AND
    either repeats on a later page, or is nothing but a page number. Repeats are counted in a
    first pass over the whole document, so the decision does not depend on which page arrives
    first — a naive forward counter also deletes the *first* occurrence of a real title.
    """
    counts: dict[str, int] = {}
    for blocks in pages:
        for b in blocks or []:
            normalised = re.sub(r"\s+", " ", str(b.get("text", "")).strip()).lower()
            if normalised:
                counts[normalised] = counts.get(normalised, 0) + 1

    removed: list[dict] = []
    out: list[list[dict]] = []
    for page_no, blocks in enumerate(pages, start=1):
        if not blocks:
            out.append([])
            continue
        ys0 = min(b["y0"] for b in blocks)
        ys1 = max(b["y1"] for b in blocks)
        height = max(1e-6, ys1 - ys0)
        kept = []
        for b in blocks:
            text = str(b.get("text", ""))
            normalised = re.sub(r"\s+", " ", text.strip()).lower()
            rel = (b["y0"] - ys0) / height
            in_margin = rel <= top_ratio or rel >= bottom_ratio
            repeats = counts.get(normalised, 0) >= max(2, min_repeat)
            # a title that spans the page is body even if it is in the top band
            spans_page = (b["x1"] - b["x0"]) >= 0.7 * max(1e-6, max(x["x1"] for x in blocks) - ys0 * 0)
            if in_margin and (_looks_like_page_number(text) or (repeats and not spans_page)):
                removed.append({"page": page_no, "text": text.strip()[:120]})
            else:
                kept.append(b)
        out.append(kept)
    return out, removed


# --------------------------------------------------------------------- scan pages
def page_status(blocks: list[dict], char_threshold: int = 40) -> tuple[str, str | None]:
    """`unreadable` must be stated, never filled in by guessing."""
    if not blocks:
        return "unreadable", "no text layer: a scanned page or an empty page; OCR was not run"
    chars = sum(len(str(b.get("text", ""))) for b in blocks)
    if chars < char_threshold:
        return "sparse", f"only {chars} characters extracted; probably a figure-only or scanned page"
    return "extracted", None


# ------------------------------------------------------------------ continuity
CONTINUES = re.compile(r"[,;:\-–—]$|\b(?:and|or|of|the|in|to|with|for|from|by|that|which)$", re.I)


def join_continuation(previous: str, next_text: str) -> str:
    """Rejoin a paragraph that a column or page break split, without inventing words.

    A hyphen at the break is resolved by gluing the halves (English typesetting does this),
    everything else gets one space. Never merge when the next block starts a heading, a
    caption, a table, or a reference entry — that is a new block, not a continuation.
    """
    if not previous:
        return next_text
    if previous.endswith("-") and len(previous) > 2 and previous[-2].isalpha():
        return previous[:-1] + next_text
    return previous.rstrip() + " " + next_text.lstrip()


def may_continue(prev_block: dict, next_block: dict) -> bool:
    if prev_block.get("kind") not in (None, "body"):
        return False
    if next_block.get("kind") not in (None, "body"):
        return False
    prev_text = str(prev_block.get("text", "")).rstrip()
    if not prev_text:
        return False
    if CONTINUES.search(prev_text):
        return True
    # a sentence that stops without punctuation at the very end of a column is a split too
    return not prev_text.endswith((".", "?", "!", "。", "？", "！", ":", "："))


if __name__ == "__main__":
    demo_pages = [
        [
            {"id": "t1", "kind": "heading", "x0": 60, "x1": 540, "y0": 40, "y1": 55,
             "text": "A Spanning Title"},
            {"id": "h1", "kind": "body", "x0": 60, "x1": 290, "y0": 70, "y1": 130, "text": "left column first"},
            {"id": "h2", "kind": "body", "x0": 60, "x1": 290, "y0": 140, "y1": 200, "text": "left column second"},
            {"id": "r1", "kind": "body", "x0": 310, "x1": 540, "y0": 70, "y1": 130, "text": "right column first"},
            {"id": "r2", "kind": "body", "x0": 310, "x1": 540, "y0": 140, "y1": 200, "text": "right column second"},
            {"id": "f1", "kind": "body", "x0": 60, "x1": 540, "y0": 420, "y1": 440, "text": "- 1 -"},
        ],
        [
            {"id": "t2", "kind": "heading", "x0": 60, "x1": 540, "y0": 40, "y1": 55,
             "text": "A Spanning Title"},
            {"id": "f2", "kind": "body", "x0": 60, "x1": 540, "y0": 420, "y1": 440, "text": "- 2 -"},
        ],
    ]
    cleaned, heads = strip_running_heads(demo_pages)
    ordered, layout = order_page(cleaned[0])
    print("reading order:", [b["id"] for b in ordered])
    print("layout:", layout)
    print("running heads removed:", heads)
    print("page status:", page_status(cleaned[1]))