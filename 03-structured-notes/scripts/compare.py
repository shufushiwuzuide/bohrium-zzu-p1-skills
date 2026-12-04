#!/usr/bin/env python3
"""Cross-paper comparison for 文献总结与结构化笔记.

The case fixes **three** research papers and asks for notes that are 可比较. A notebook that
summarises each paper separately is not comparable: the reader still has to hold three documents
in their head to see that paper A reports a 2.5% gain on a 1,000-row split while paper B reports a
9% gain on 40 rows. `build_compare` puts the three cards side by side on the same rows, and
`metric_rows` pulls the numbers out with their unit and the condition they were measured under, so
"9% is bigger" cannot be said without also seeing that the samples differ by two orders of
magnitude.

What this module refuses to do:

  * invent a cell. A paper that does not state its data gets `not reported` with the reason the
    card already recorded — the gap is part of the comparison, not a hole to be filled.
  * compare numbers with different units silently. `check_compare` reports a metric that appears in
    one paper as a percentage and in another as an absolute count, because the two are not the same
    quantity and should not be read as one.
  * drop the condition. Every metric row carries the conditions attached to the note it came from,
    since a number without its setting is not comparable with anything.

Stdlib only, offline.
"""
from __future__ import annotations

import re
from collections import defaultdict

CARD_ROWS = [
    ("research_question", "research question"),
    ("data", "data"),
    ("methods", "methods"),
    ("key_findings", "key findings"),
    ("limitations", "limitations"),
]
NUMBER = re.compile(r"(-?\d+(?:\.\d+)?)\s*(%|percent|×|x\b|ms\b|s\b|samples?|rows?|docs?|"
                    r"points?|pp\b|GB\b|MB\b|hours?|min)?", re.I)
UNIT = (r"(%|percent|×|x\b|ms\b|s\b|samples?|rows?|docs?|cases?|examples?|tasks?|points?|pp\b|"
        r"epochs?|params?|GB\b|MB\b|hours?|min|images?|pages?)")
METRIC_HINT = re.compile(r"([A-Za-z][A-Za-z \-]{2,40}?)\s*(?:of|=|was|reached|attained)\s*"
                         rf"(-?\d+(?:\.\d+)?)\s*{UNIT}", re.I)
ARTICLES = ("a ", "an ", "the ", "its ", "their ")
# "A 2.5% gain" names the quantity *after* the number; without this the row loses its name.
METRIC_AFTER = re.compile(rf"(-?\d+(?:\.\d+)?)\s*{UNIT}\s+([A-Za-z][A-Za-z \-]{{2,30}}?)(?=[\s,.;:)]|$)",
                          re.I)
# "91.4% on the same split" would otherwise yield a metric called "on the".
PREPOSITIONS = {"of", "on", "in", "at", "to", "by", "from", "with", "for", "than", "and", "or",
                 "was", "is", "were", "are", "across", "per", "over", "under", "after", "before"}


def paper_id(notes: dict, fallback: str) -> str:
    card = notes.get("paper_card") or {}
    for key in ("short_id", "paper_id", "case_id"):
        value = notes.get(key) or card.get(key)
        if value:
            return str(value)
    title = str(card.get("title") or "").strip()
    if title:
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:24]
        return slug or fallback
    return fallback


def _cell(value) -> tuple[str, str]:
    """Return (rendered cell, status) where status is reported / partial / not_reported."""
    if isinstance(value, dict):
        status = str(value.get("status") or "reported").lower()
        if status == "not_reported":
            reason = str(value.get("reason") or "").strip()
            return (f"**not reported**" + (f" — {reason}" if reason else ""), "not_reported")
        text = str(value.get("value") or "").strip()
        return (text or "—", status)
    text = str(value or "").strip()
    return (text or "—", "reported" if text else "empty")


def metric_rows(notes: dict) -> list[dict]:
    """Every number a note reports, with the unit and the conditions it was measured under."""
    rows: list[dict] = []
    for note in notes.get("notes", []):
        text = str(note.get("text") or "")
        conditions = note.get("conditions")
        if isinstance(conditions, str):
            conditions = [conditions]
        condition = "; ".join(str(c).strip() for c in (conditions or []) if str(c).strip())
        found: list[dict] = []
        for metric, value, unit in METRIC_HINT.findall(text):
            # "accuracy was 91.4%" — the quantity comes before the number
            found.append({"note": note.get("id"), "metric": clean_metric(metric),
                          "value": value, "unit": (unit or "").strip().lower(),
                          "condition": condition, "section": note.get("section")})
        for m in METRIC_AFTER.finditer(text):
            # "a 2.5% gain" — the quantity comes after the number
            value, unit, noun = m.group(1), m.group(2), clean_metric(m.group(3))
            if noun.split()[0] in PREPOSITIONS if noun else True:
                continue
            found.append({"note": note.get("id"), "metric": noun, "value": value,
                          "unit": (unit or "").strip().lower(), "condition": condition,
                          "section": note.get("section")})
        if not found:
            for m in NUMBER.finditer(text):
                value, unit = m.group(1), (m.group(2) or "").strip()
                if not unit:
                    continue
                found.append({"note": note.get("id"), "metric": "", "value": value,
                              "unit": unit.lower(), "condition": condition,
                              "section": note.get("section")})
        rows.extend(found)
    return rows


def clean_metric(name: str) -> str:
    """'A gain of' → 'gain'. The word before the number is the quantity; articles are noise."""
    text = str(name or "").strip().lower()
    for article in ARTICLES:
        if text.startswith(article):
            text = text[len(article):]
    text = re.sub(r"\b(of|by|to|is|are|was|were)\b\s*$", "", text).strip()
    return re.sub(r"\s+", " ", text)


def build_compare(notes_list: list[dict]) -> dict:
    papers = []
    for i, notes in enumerate(notes_list):
        card = notes.get("paper_card") or {}
        papers.append({
            "paper": paper_id(notes, f"paper{i + 1}"),
            "rows": {label: _cell(card.get(field)) for field, label in CARD_ROWS},
            "conditions": sorted({c for n in notes.get("notes", [])
                                  for c in ([n["conditions"]] if isinstance(n.get("conditions"), str)
                                            else (n.get("conditions") or []))
                                  if str(c).strip()}),
            "metrics": metric_rows(notes),
            "note_count": len([n for n in notes.get("notes", []) if n.get("id")]),
        })

    # metrics grouped by name so a reader can see the same quantity measured in several papers
    by_metric: dict[str, list[dict]] = defaultdict(list)
    for paper in papers:
        for row in paper["metrics"]:
            key = row["metric"] or f"(unnamed, {row['unit']})"
            by_metric[key].append({"paper": paper["paper"], **row})
    return {"papers": papers, "by_metric": dict(sorted(by_metric.items()))}


def check_compare(comparison: dict) -> list[dict]:
    issues: list[dict] = []
    papers = comparison.get("papers", [])
    if len(papers) < 2:
        issues.append(issue("info", "compare", "single_paper",
                            "Only one paper is present, so the comparison is degenerate; add the "
                            "other fixed cases to make the table do its job"))
    for paper in papers:
        for label, (_, status) in paper["rows"].items():
            if status == "empty":
                issues.append(issue("warning", paper["paper"], "compare_cell_empty",
                                    f"'{label}' is empty and not marked not_reported; a reader "
                                    "cannot tell 'the paper does not say' from 'you did not look'"))
        if not paper["conditions"]:
            issues.append(issue("warning", paper["paper"], "compare_without_conditions",
                                "No conditions recorded, so this paper's numbers cannot be read "
                                "next to another paper's"))
    units: dict[str, set[str]] = defaultdict(set)
    for metric, rows in comparison.get("by_metric", {}).items():
        for row in rows:
            units[metric].add(row["unit"])
    for metric, seen in units.items():
        seen = {u for u in seen if u}
        if len(seen) > 1:
            issues.append(issue("warning", "compare", "unit_mismatch",
                                f"'{metric}' is reported in {sorted(seen)}; the values are not the "
                                "same quantity and must not be ranked as if they were",
                                {"metric": metric, "units": sorted(seen)}))
    for metric, rows in comparison.get("by_metric", {}).items():
        if len({r["paper"] for r in rows}) > 1 and any(not r["condition"] for r in rows):
            issues.append(issue("info", "compare", "metric_without_condition",
                                f"'{metric}' appears in several papers but at least one value has no "
                                "condition; the comparison would be unsupported"))
    return issues


def render_compare(comparison: dict) -> str:
    papers = comparison.get("papers", [])
    names = [p["paper"] for p in papers]
    lines = ["# Paper comparison", "",
             f"{len(papers)} paper(s) on the same rows. Cells are copied from each paper's card, so "
             "a **not reported** cell is the paper's gap, not a missing entry.", ""]

    lines += ["## Cards side by side", "",
              "| dimension | " + " | ".join(names) + " |",
              "| --- | " + " | ".join("---" for _ in names) + " |"]
    for _, label in CARD_ROWS:
        cells = [p["rows"].get(label, ("—", "empty"))[0].replace("|", "\\|") for p in papers]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    lines += ["", "## Conditions each result holds under", "",
              "| paper | conditions |", "| --- | --- |"]
    for paper in papers:
        cond = "; ".join(paper["conditions"]) or "**none recorded**"
        lines.append(f"| {paper['paper']} | {cond} |")

    if comparison.get("by_metric"):
        lines += ["", "## Numbers, with the setting they were measured in", "",
                  "| metric | paper | value | condition | note |",
                  "| --- | --- | --- | --- | --- |"]
        for metric, rows in comparison["by_metric"].items():
            for row in rows:
                value = f"{row['value']} {row['unit']}".strip()
                value = value.replace(" %", "%").replace(" ×", "×")
                lines.append(f"| {metric} | {row['paper']} | {value} | "
                             f"{row['condition'] or '—'} | `{row['note']}` |")
        lines += ["", "Read a row only against another row with the same unit and a comparable "
                  "condition; otherwise the two numbers are not the same quantity."]

    lines += ["", "## Size of each notebook", "",
              "| paper | notes |", "| --- | --- |"]
    for paper in papers:
        lines.append(f"| {paper['paper']} | {paper['note_count']} |")
    return "\n".join(lines) + "\n"


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    a = {"case_id": "paper-a", "paper_card": {
        "title": "Paper A", "research_question": "Does the encoder help?",
        "data": "1,000 rows", "methods": "encoder", "key_findings": "2.5% gain",
        "limitations": "one split"},
        "notes": [{"id": "n001", "section": "s01", "kind": "finding",
                   "text": "A gain of 2.5% was not significant.", "conditions": ["1,000 rows"]},
                  {"id": "n002", "section": "s02", "kind": "number",
                   "text": "Accuracy reached 91.4% on the test set.", "conditions": ["test set"]}]}
    b = {"case_id": "paper-b", "paper_card": {
        "title": "Paper B", "research_question": {"status": "not_reported", "reason": "searched abstract"},
        "data": "40 rows", "methods": "linear", "key_findings": "9% gain", "limitations": "tiny sample"},
        "notes": [{"id": "n001", "section": "s01", "kind": "finding",
                   "text": "A gain of 9% on 40 rows.", "conditions": ["40 rows"]},
                  {"id": "n002", "section": "s02", "kind": "number",
                   "text": "Accuracy reached 120 cases."}]}
    comp = build_compare([a, b])
    for i in check_compare(comp):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
    print()
    print(render_compare(comp))
