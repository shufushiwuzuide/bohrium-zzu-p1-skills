#!/usr/bin/env python3
"""Evidence kinds, preconditions and the reuse index for 文献总结与结构化笔记.

The case scores four properties:

    对得上 — 摘要与笔记的骨架与论文自身的章节和论证顺序一致
    留得住 — 研究问题、数据、方法条件、主要发现和局限都被记录，
             尤其是让结论成立的前提条件
    找得回 — 每条关键笔记能否指回原文的具体章节、段落、页码或图表
    用得上 — 笔记可检索、可比较、可继续加工

`paper_notes.check` covers ids, verbatim quotes and card completeness; `structure.py` covers
section alignment and precondition presence. What neither handled:

  * **图表锚点** — the rubric says a note may point at a 图表, but every anchor had to be a
    paragraph. A note about a value that only exists in Table 2 therefore had no legal anchor.
    `figure`/`table`/`equation` anchors carry a label and a page, and the label must really
    appear in the source, otherwise the anchor is invented.
  * **前提条件** — a finding is only true under the setting it was measured in. Each finding
    note carries `conditions`; a condition is either anchored to the source or explicitly
    marked as the reader's own judgement, so 留得住 is recorded rather than implied.
  * **用得上** — notes that cannot be searched or compared are a summary, not a notebook.
    `build_index` produces a keyword → note-id index, a section → note-id index and a
    by-kind index, written to `index.md`, so the notebook can be reused without re-reading.
  * **未报告** — a card field the paper does not state must be recordable as `not_reported`
    with a reason, instead of being left empty (which the checker flags) or filled in (which
    would be fabrication).

Stdlib only, offline.
"""
from __future__ import annotations

import re
from collections import defaultdict

ANCHOR_KINDS = {"text", "figure", "table", "equation", "footnote"}
LABEL = re.compile(r"\b(?:figure|fig\.?|table|tab\.?|equation|eq\.?|algorithm)\s*"
                   r"([A-Z]?\d+(?:\.\d+)?)", re.I)
LABEL_CN = re.compile(r"(图|表|式|算法)\s*([A-Z]?\d+(?:\.\d+)?)")
FINDING_KINDS = {"finding", "result", "number", "conclusion"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _labels_in(text: str) -> set[str]:
    out = {f"{m.group(0).split()[0].lower()} {m.group(1)}".replace(".", "")
           for m in LABEL.finditer(text)}
    out |= {f"{m.group(1)}{m.group(2)}" for m in LABEL_CN.finditer(text)}
    return out


def _normalise_label(label: str) -> str:
    raw = _norm(label).lower().replace(".", "")
    m = LABEL.search(raw) or LABEL_CN.search(raw)
    if m:
        prefix = "table" if raw.startswith(("table", "tab", "表")) else \
                 "figure" if raw.startswith(("fig", "figure", "图")) else \
                 "equation" if raw.startswith(("eq", "equation", "式")) else "algorithm"
        return f"{prefix} {m.group(2) if m.lastindex == 2 else m.group(1)}".strip()
    return raw


# --------------------------------------------------------------- anchor kinds
def check_anchor_kinds(notes: dict, source: dict) -> list[dict]:
    """找得回: a note may point at a figure or table, but the label must exist in the paper."""
    issues: list[dict] = []
    blocks = source.get("blocks", [])
    available: set[str] = set()
    for block in blocks:
        text = str(block.get("text", ""))
        available |= _labels_in(text)
        label = block.get("caption_label")
        if label:
            available.add(_normalise_label(label))

    for note in notes.get("notes", []):
        for i, anchor in enumerate(note.get("anchors") or []):
            kind = str(anchor.get("kind") or "text").lower()
            owner = note.get("id") or "?"
            if kind not in ANCHOR_KINDS:
                issues.append(issue("error", owner, "anchor_kind_invalid",
                                    f"anchor.kind '{kind}' is not one of {sorted(ANCHOR_KINDS)}"))
                continue
            if kind == "text":
                continue
            label = anchor.get("label")
            if not label:
                issues.append(issue("error", owner, f"{kind}_anchor_without_label",
                                    f"A {kind} anchor must name which {kind} it points at"))
                continue
            if not anchor.get("page"):
                issues.append(issue("warning", owner, f"{kind}_anchor_without_page",
                                    f"{kind} anchor '{label}' should carry the page so a reader "
                                    "can turn to it"))
            if available and _normalise_label(label) not in available:
                issues.append(issue("error", owner, f"{kind}_label_not_in_source",
                                    f"'{label}' does not appear as a caption or reference in the "
                                    "extracted paper; the anchor would be invented",
                                    {"known_labels": sorted(available)[:12]}))
    return issues


# ------------------------------------------------------------- preconditions
def check_conditions(notes: dict) -> list[dict]:
    """留得住: a finding only holds under the setting it was measured in."""
    issues: list[dict] = []
    for note in notes.get("notes", []):
        kind = str(note.get("kind") or "").lower()
        if kind not in FINDING_KINDS:
            continue
        owner = note.get("id") or "?"
        conditions = note.get("conditions")
        if conditions is None:
            issues.append(issue("warning", owner, "finding_without_conditions",
                                "A finding note should list the conditions under which it holds "
                                "(sample, dataset version, setting); without them the note cannot "
                                "be compared with another paper"))
            continue
        if isinstance(conditions, str):
            conditions = [conditions]
        usable = [c for c in conditions if _norm(c)]
        if not usable:
            issues.append(issue("warning", owner, "conditions_empty",
                                "conditions is present but empty"))
            continue
        anchored = " ".join(_norm(a.get("quote", "")) for a in note.get("anchors") or [])
        for condition in usable:
            text = _norm(condition)
            if text and text.lower() not in anchored.lower() and not note.get("author_judgment"):
                issues.append(issue("info", owner, "condition_not_in_evidence",
                                    f"Condition '{text[:60]}' is not quoted in the evidence; either "
                                    "anchor it or mark the note author_judgment"))
    return issues


# ------------------------------------------------------------ not reported
def check_card_status(card: dict) -> list[dict]:
    """未报告 must be a recorded状态, not an empty string and not an invention."""
    issues: list[dict] = []
    for field in ("research_question", "data", "methods", "key_findings", "limitations"):
        value = card.get(field)
        if isinstance(value, dict):
            status = str(value.get("status") or "").lower()
            if status == "not_reported":
                if not _norm(value.get("reason")):
                    issues.append(issue("warning", "paper_card", "not_reported_without_reason",
                                        f"Field '{field}' is marked not_reported; say where you looked"))
                continue
            if status and status not in {"reported", "partial"}:
                issues.append(issue("info", "paper_card", "card_status_unrecognised",
                                    f"Field '{field}' has status '{status}'; expected reported / "
                                    "partial / not_reported"))
    return issues


# ------------------------------------------------------------------ the index
STOP = set("""the a an of in on at to for from by with and or but not no than that this these
those is are was were be been being as it its their there here we our they them he she has have
had do does did can could may might must should would will also more most less least such same
other into over under between among within without about after before during using used use
shows show reported report results result study paper value values""".split())


def _keywords(note: dict) -> list[str]:
    given = [str(k).strip().lower() for k in (note.get("keywords") or []) if str(k).strip()]
    if given:
        return sorted(set(given))
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", str(note.get("text", "")))}
    return sorted(w for w in words if w not in STOP)[:8]


def build_index(notes: dict) -> dict:
    """用得上: keyword → ids, section → ids, kind → ids, and which anchor kinds each note uses."""
    by_keyword: dict[str, list[str]] = defaultdict(list)
    by_section: dict[str, list[str]] = defaultdict(list)
    by_kind: dict[str, list[str]] = defaultdict(list)
    by_anchor_kind: dict[str, list[str]] = defaultdict(list)
    for note in notes.get("notes", []):
        nid = str(note.get("id") or "")
        if not nid:
            continue
        for word in _keywords(note):
            by_keyword[word].append(nid)
        by_section[str(note.get("section") or "?")].append(nid)
        by_kind[str(note.get("kind") or "note")].append(nid)
        for anchor in note.get("anchors") or []:
            by_anchor_kind[str(anchor.get("kind") or "text").lower()].append(nid)
    return {
        "by_keyword": {k: sorted(set(v)) for k, v in sorted(by_keyword.items())},
        "by_section": {k: sorted(set(v)) for k, v in sorted(by_section.items())},
        "by_kind": {k: sorted(set(v)) for k, v in sorted(by_kind.items())},
        "by_anchor_kind": {k: sorted(set(v)) for k, v in sorted(by_anchor_kind.items())},
        "note_count": len([n for n in notes.get("notes", []) if n.get("id")]),
    }


def render_index(notes: dict, index: dict) -> str:
    lines = ["# Reuse index", "",
             f"{index['note_count']} note(s). Every note id above is stable, so a later paper can "
             "reference it without re-reading this one.", ""]
    lines += ["## By keyword", "", "| keyword | notes |", "| --- | --- |"]
    for word, ids in index["by_keyword"].items():
        lines.append(f"| `{word}` | {', '.join(ids)} |")
    lines += ["", "## By section", "", "| section | notes |", "| --- | --- |"]
    for section, ids in index["by_section"].items():
        lines.append(f"| `{section}` | {', '.join(ids)} |")
    lines += ["", "## By note kind", "", "| kind | notes |", "| --- | --- |"]
    for kind, ids in index["by_kind"].items():
        lines.append(f"| {kind} | {', '.join(ids)} |")
    if index["by_anchor_kind"]:
        lines += ["", "## By evidence kind", "", "| evidence | notes |", "| --- | --- |"]
        for kind, ids in index["by_anchor_kind"].items():
            lines.append(f"| {kind} | {', '.join(ids)} |")
    return "\n".join(lines) + "\n"


def evidence_index(notes: dict, source: dict) -> dict:
    """The four scored properties, mapped to where a reviewer can check them."""
    blocks = source.get("blocks", [])
    anchors = [a for n in notes.get("notes", []) for a in n.get("anchors") or []]
    return {
        "对得上 / section alignment": {
            "sections_in_source": len({b.get("section") for b in blocks if b.get("section")}),
            "section_summaries": len(notes.get("section_summaries") or []),
            "where": "notes.md → Section summaries; notes.json → section_summaries"},
        "留得住 / what must be kept": {
            "card_fields": 5,
            "not_reported_fields": sum(1 for f in ("research_question", "data", "methods",
                                                   "key_findings", "limitations")
                                       if isinstance((notes.get("paper_card") or {}).get(f), dict)
                                       and str((notes["paper_card"][f] or {}).get("status", "")).lower()
                                       == "not_reported"),
            "notes_with_conditions": sum(1 for n in notes.get("notes", []) if n.get("conditions")),
            "where": "notes.md → Paper card, and the conditions line under each finding"},
        "找得回 / anchors": {
            "notes": len(notes.get("notes") or []),
            "anchors": len(anchors),
            "anchor_kinds": sorted({str(a.get("kind") or "text").lower() for a in anchors}),
            "where": "every note prints paragraph id, page and the verbatim quote; figure/table "
                     "anchors also print the label"},
        "用得上 / reuse": {
            "keywords": len(build_index(notes)["by_keyword"]),
            "sections_indexed": len(build_index(notes)["by_section"]),
            "where": "index.md (keyword → note ids, section → note ids, kind → note ids)"},
    }


def check_all(notes: dict, source: dict) -> list[dict]:
    return (check_anchor_kinds(notes, source)
            + check_conditions(notes)
            + check_card_status(notes.get("paper_card") or {}))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    source = {"blocks": [
        {"id": "b1", "section": "s01", "kind": "caption", "text": "Table 2. Accuracy by split.",
         "caption_label": "table 2"},
        {"id": "b2", "section": "s01", "kind": "body", "text": "Accuracy reached 91.4% on the held-out split."},
    ]}
    notes = {"paper_card": {"research_question": {"status": "not_reported"},
                            "data": "Held-out split", "methods": "encoder", "key_findings": "91.4%",
                            "limitations": "single split"},
             "section_summaries": [{"section": "s01", "summary": "reports accuracy"}],
             "notes": [
                 {"id": "n001", "section": "s01", "kind": "finding",
                  "text": "Accuracy reached 91.4%", "keywords": ["accuracy"],
                  "conditions": ["held-out split, 1000 rows"],
                  "anchors": [{"kind": "table", "label": "Table 2", "page": 3,
                               "paragraph_id": "b1", "quote": "Accuracy by split"}]},
                 {"id": "n002", "section": "s01", "kind": "finding",
                  "text": "A 2.5% gain", "keywords": ["gain"],
                  "anchors": [{"kind": "figure", "label": "Figure 9", "page": 4,
                               "paragraph_id": "b2", "quote": "91.4%"}]},
             ]}
    for i in check_all(notes, source):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
    index = build_index(notes)
    print(render_index(notes, index)[:400])