#!/usr/bin/env python3
"""Section alignment, field coverage and note reusability for the 文献总结 rubric.

The rubric names four properties, each with a measurable core:

    对得上 — 笔记骨架与论文自身章节和论证顺序一致，不套通用摘要模板
    留得住 — 研究问题、数据、方法条件、主要发现、局限都被记录，尤其前提条件
    找得回 — 每条笔记能指回章节/段落/页码/图表，而不是笼统出处
    用得上 — 可检索、可比较、可继续加工

`paper_notes.check` already enforces card fields, section existence, duplicate ids and
verbatim quotes. This module adds the structural properties it could not see:

  * **骨架对齐** — every source section must be represented by a section summary whose order
    matches the paper's own order; a summary list that reorders or drops sections is reported;
  * **章节承接** — a summary that is only a content label (no purpose / result / link to the
    next section) is reported, because the rubric asks for 承接关系;
  * **前提条件** — a finding note that carries a number but no condition (sample, split,
    dose, temperature, assumption) is reported, since that is what makes a conclusion valid;
  * **可检索** — every note needs a kind and at least one keyword or entity, otherwise the
    note cannot be found again or compared across papers.

Stdlib only, offline.
"""
from __future__ import annotations

import re

NOTE_KINDS = {"question", "data", "method", "condition", "finding", "limitation",
              "definition", "number"}

CONDITION_HINT = re.compile(
    r"\b(?:when|under|at|with|for|on|in|n\s*=|n=|seed|split|dose|concentration|"
    r"temperature|pressure|pH|budget|epochs?|dataset)\b|当|在|条件下|样本|n\s*=|剂量|浓度|"
    r"温度|压力|划分|批次|数据集", re.I)
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")
LABEL_ONLY = re.compile(r"^(?:this section|本节).{0,20}(?:describes|presents|introduces|describes|介绍|描述|说明).{0,40}$", re.I)


def check_section_alignment(notes: dict, source: dict) -> list[dict]:
    """摘要骨架必须与论文自身章节一一对应且顺序一致。"""
    issues: list[dict] = []
    sections = [b["section"] for b in source.get("blocks", []) if b.get("section")]
    ordered = list(dict.fromkeys(sections))          # paper order, first appearance
    titles = {b["section"]: b.get("section_title", "") for b in source.get("blocks", []) if b.get("section")}

    summaries = notes.get("section_summaries") or []
    if not summaries:
        issues.append(issue("error", "section_summaries", "no_section_summaries",
                            "A section-aligned note needs one summary per source section"))
        return issues

    covered = [s.get("section") for s in summaries]
    missing = [s for s in ordered if s not in covered]
    for sec in missing:
        issues.append(issue("error", sec, "section_without_summary",
                            f"Source section '{sec}' ({titles.get(sec,'')}) has no summary; the "
                            "note skeleton does not follow the paper"))
    extra = [s for s in covered if s not in ordered]
    for sec in extra:
        issues.append(issue("error", sec, "summary_without_section",
                            f"Summary names section '{sec}', which does not exist in the source"))

    # order: the summaries must appear in the paper's own order
    present = [s for s in covered if s in ordered]
    expected = [s for s in ordered if s in present]
    if present != expected:
        issues.append(issue("error", "section_summaries", "section_order_mismatch",
                            "Summaries are not in the paper's section order; this is a generic "
                            "template rather than the paper's own structure",
                            {"expected": expected, "found": present}))

    for s in summaries:
        text = str(s.get("summary") or "").strip()
        sec = s.get("section")
        if len(text) < 40:
            issues.append(issue("warning", sec, "summary_too_short",
                                "Summary is too short to carry purpose, method, result or link"))
        if LABEL_ONLY.match(text):
            issues.append(issue("warning", sec, "summary_labels_without_content",
                                "Summary only says what the section is about; state what it "
                                "establishes and how it leads into the next section"))
        if s.get("next_section") is not None and s["next_section"] not in ordered:
            issues.append(issue("warning", sec, "summary_points_to_unknown_section",
                                f"Summary links to unknown section '{s['next_section']}'"))
    return issues


def check_preconditions(notes: dict) -> list[dict]:
    """留得住: a numeric finding without its condition cannot be reused safely."""
    issues: list[dict] = []
    for n in notes.get("notes", []):
        nid = n.get("id")
        kind = n.get("kind")
        if kind not in NOTE_KINDS:
            issues.append(issue("error", nid, "note_kind_invalid",
                                f"kind '{kind}' is not one of the allowed note kinds",
                                {"allowed": sorted(NOTE_KINDS)}))
        text = str(n.get("text") or "")
        if kind == "finding" and NUMBER.search(text) and not CONDITION_HINT.search(text):
            issues.append(issue("warning", nid, "finding_without_condition",
                                "A numeric finding is recorded without the condition it holds "
                                "under (sample, split, dose, budget); the note cannot be reused safely"))
        if not (n.get("keywords") or n.get("entities")):
            issues.append(issue("warning", nid, "note_not_indexable",
                                "No keyword or entity on the note, so it cannot be searched or "
                                "compared across papers"))
        if kind == "finding" and not (n.get("anchors") or []):
            issues.append(issue("error", nid, "finding_without_anchor",
                                "A finding note must point at the paragraph that states it"))
    return issues


def check_card_comparability(notes: dict) -> list[dict]:
    """用得上: the card must be comparable — units/versions in data, baselines in methods."""
    issues: list[dict] = []
    card = notes.get("paper_card") or {}
    data = str(card.get("data") or "")
    if data and not re.search(r"\d", data):
        issues.append(issue("warning", "paper_card.data", "card_data_without_numbers",
                            "Data field has no size/version/split, so two papers cannot be "
                            "compared on it"))
    methods = str(card.get("methods") or "")
    if methods and not re.search(r"baseline|compared|control|对照|基线", methods, re.I):
        issues.append(issue("warning", "paper_card.methods", "card_methods_without_baseline",
                            "Methods field names no baseline or comparison, which the rubric lists "
                            "as a required element"))
    findings = str(card.get("key_findings") or "")
    if findings and not NUMBER.search(findings):
        issues.append(issue("warning", "paper_card.key_findings", "card_findings_without_numbers",
                            "Key findings carry no numbers; a comparable card reports effect sizes"))
    limitations = str(card.get("limitations") or "")
    if limitations and len(limitations) < 25:
        issues.append(issue("warning", "paper_card.limitations", "card_limitations_too_short",
                            "Limitations field is too short to state a condition the result depends on"))
    return issues


def check_all(notes: dict, source: dict) -> list[dict]:
    return (check_section_alignment(notes, source)
            + check_preconditions(notes)
            + check_card_comparability(notes))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    source = {"blocks": [
        {"section": "s01", "section_title": "Abstract"},
        {"section": "s02", "section_title": "Methods"},
        {"section": "s03", "section_title": "Results"},
    ]}
    notes = {
        "paper_card": {"data": "a dataset", "methods": "we trained a model",
                       "key_findings": "the model works", "limitations": "small"},
        "section_summaries": [
            {"section": "s03", "summary": "This section describes results."},
            {"section": "s01", "summary": "States the question and the headline result."},
        ],
        "notes": [{"id": "n001", "kind": "finding", "text": "Accuracy reached 91.4%.",
                   "anchors": []}],
    }
    for i in check_all(notes, source):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
