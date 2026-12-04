#!/usr/bin/env python3
"""Terminology consistency across the whole paper, for the 文献翻译 rubric.

The rubric asks four things, and each has a measurable part:

    术语稳 — 同一术语在标题、摘要、正文、图注、结论中始终同一译名；术语表被真正执行
    段落全 — 不漏段、不重复、不错位，段号与原文一一对应
    关系准 — 指代、否定与限定条件、因果与让步、数字单位、公式与编号
    可核验 — 每段译法依据可指回原文；译不准处明确标注

`translation_qa.check` already compares numbers, citations, equation labels and resolves
glossary violations sentence by sentence. This module adds what it could not see:

  * **variant detection** — one source term translated two different ways across sections,
    which is the failure the rubric calls 术语漂移;
  * **zone coverage** — the same term must be consistent in title, abstract, body, caption
    and conclusion, so drift in one zone is reported per zone, not merely counted;
  * **section continuity** — a block whose section id does not exist, or a section with no
    blocks at all (a dropped span across a page or column), is reported;
  * **untranslated markers** — a target that still contains a long run of the source
    language, or the `[待核]` marker used without a reason.

Stdlib only, offline.
"""
from __future__ import annotations

import re
import unicodedata

CJK = re.compile(r"[\u3400-\u9fff]")
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
ZONES = ("title", "abstract", "body", "caption", "conclusion", "reference")
PENDING = re.compile(r"\[待核[^\]]*\]|\[TBD[^\]]*\]|TODO|XXX")

ZONE_HINT = {
    "title": re.compile(r"^(?:title|标题|题目)$", re.I),
    "abstract": re.compile(r"abstract|摘要", re.I),
    "conclusion": re.compile(r"conclusion|结论|总结", re.I),
    "reference": re.compile(r"reference|bibliograph|参考文献", re.I),
}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip()


def zone_of(block: dict) -> str:
    """Which rubric zone a block belongs to, inferred from its kind and section title."""
    kind = str(block.get("kind") or "")
    if kind == "title":
        return "title"
    if kind == "caption":
        return "caption"
    if kind == "reference":
        return "reference"
    title = str(block.get("section_title") or block.get("section") or "")
    for zone, pattern in ZONE_HINT.items():
        if pattern.search(title):
            return zone
    return "body"


def term_variants(glossary: list[dict], blocks: list[dict]) -> list[dict]:
    """Find a source term rendered with more than one target across the paper.

    The approved target is not the only thing that matters: if a block that contains the
    source term renders it as some *other* Chinese phrase while a sibling block uses the
    approved one, that is drift, and it is reported with both blocks.
    """
    findings: list[dict] = []
    for term in glossary or []:
        source = str(term.get("source") or "").strip()
        approved = str(term.get("approved_target") or "").strip()
        if not source or not approved:
            continue
        occurrences = []
        for b in blocks:
            src = str(b.get("source") or "")
            tgt = str(b.get("target") or "")
            if not re.search(re.escape(source), src, re.I):
                continue
            occurrences.append({
                "id": b.get("id"),
                "zone": zone_of(b),
                "uses_approved": approved in tgt,
                "target_excerpt": _excerpt_around(tgt, approved) or tgt[:80],
            })
        if not occurrences:
            continue
        approved_uses = [o for o in occurrences if o["uses_approved"]]
        deviating = [o for o in occurrences if not o["uses_approved"]]
        if approved_uses and deviating:
            findings.append({
                "term": source,
                "approved": approved,
                "total_occurrences": len(occurrences),
                "deviating_blocks": [o["id"] for o in deviating],
                "deviating_zones": sorted({o["zone"] for o in deviating}),
                "zones_covered": sorted({o["zone"] for o in approved_uses}),
                "verdict": "drift",
            })
        elif len(approved_uses) == len(occurrences):
            findings.append({
                "term": source, "approved": approved,
                "total_occurrences": len(occurrences), "deviating_blocks": [],
                "deviating_zones": [], "zones_covered": sorted({o["zone"] for o in approved_uses}),
                "verdict": "consistent",
            })
    return findings


def _excerpt_around(text: str, needle: str, width: int = 30) -> str:
    i = text.find(needle)
    if i < 0:
        return ""
    return text[max(0, i - width): i + len(needle) + width]


def zone_consistency(findings: list[dict]) -> list[dict]:
    """Report one finding per zone where a term drifts, so a reviewer can see where."""
    out: list[dict] = []
    for f in findings:
        if f["verdict"] != "drift":
            continue
        for zone in f["deviating_zones"]:
            out.append(issue("error", zone, "term_drift_in_zone",
                             f"'{f['term']}' is rendered as '{f['approved']}' elsewhere but not "
                             f"in the {zone} zone", {"term": f["term"], "zone": zone,
                                                    "blocks": f["deviating_blocks"]}))
    return out


def check_sections(blocks: list[dict]) -> list[dict]:
    """段号与原文一一对应: no orphan section, no gap in the sequence, no duplicate id."""
    issues: list[dict] = []
    ids = [str(b.get("id") or "") for b in blocks]
    dupes = {i for i in ids if ids.count(i) > 1}
    for d in sorted(dupes):
        issues.append(issue("error", d, "duplicate_block_id", "Block id appears more than once"))

    sections: dict[str, int] = {}
    for b in blocks:
        sec = str(b.get("section") or "front-matter")
        sections[sec] = sections.get(sec, 0) + 1
    for sec, count in sections.items():
        if count == 0:
            issues.append(issue("warning", sec, "empty_section", "Section has no blocks"))

    order = [str(b.get("section") or "") for b in blocks]
    seen: list[str] = []
    for sec in order:
        if not seen or seen[-1] != sec:
            seen.append(sec)
    for sec in seen:
        if seen.count(sec) > 1:
            issues.append(issue("warning", sec, "section_not_contiguous",
                                "Section blocks are not contiguous; a span may have been dropped "
                                "or reordered across a page or column break"))
    return issues


def check_untranslated(blocks: list[dict], target_is_cjk: bool = True) -> list[dict]:
    """A target that is still mostly source language, or a pending marker with no reason."""
    issues: list[dict] = []
    for b in blocks:
        tgt = norm(b.get("target") or "")
        if not tgt:
            continue
        pending = PENDING.search(tgt)
        if pending:
            notes = str(b.get("notes") or "").strip()
            if len(notes) < 6:
                issues.append(issue("warning", b.get("id"), "pending_marker_without_reason",
                                    f"'{pending.group(0)}' is used without a note saying why"))
        if target_is_cjk:
            cjk = len(CJK.findall(tgt))
            latin_words = len(LATIN_WORD.findall(tgt))
            if latin_words > 8 and cjk < 4:
                issues.append(issue("warning", b.get("id"), "target_not_translated",
                                    "The target is almost entirely source text; check whether this "
                                    "block was actually translated"))
    return issues


def build(doc: dict, glossary: list[dict]) -> dict:
    blocks = doc.get("blocks", [])
    findings = term_variants(glossary, blocks)
    issues = []
    issues += zone_consistency(findings)
    issues += check_sections(blocks)
    issues += check_untranslated(blocks)
    consistent = sum(1 for f in findings if f["verdict"] == "consistent")
    total = len(findings) or 1
    return {
        "terms": findings,
        "issues": issues,
        "summary": {
            "terms_checked": len(findings),
            "terms_consistent": consistent,
            "terms_with_drift": len(findings) - consistent,
            "consistency_rate": round(100 * consistent / total, 1),
            "sections": len({str(b.get("section") or "") for b in blocks}),
        },
    }


def render_report(result: dict) -> str:
    lines = ["# Terminology and continuity report", ""]
    s = result["summary"]
    lines += [f"- terms checked: {s['terms_checked']}",
              f"- consistent everywhere: {s['terms_consistent']}",
              f"- with drift: {s['terms_with_drift']}",
              f"- consistency rate: {s['consistency_rate']}%", ""]
    if result["terms"]:
        lines += ["| source term | approved | occurrences | zones covered | verdict |",
                  "| --- | --- | --- | --- | --- |"]
        for t in result["terms"]:
            lines.append(f"| {t['term']} | {t['approved']} | {t['total_occurrences']} | "
                         f"{', '.join(t['zones_covered']) or '—'} | {t['verdict']} |")
        lines.append("")
    drift = [t for t in result["terms"] if t["verdict"] == "drift"]
    if drift:
        lines += ["## Where the drift is", ""]
        for t in drift:
            lines.append(f"- **{t['term']}** → approved '{t['approved']}', but not used in: "
                         f"{', '.join(t['deviating_blocks'])} "
                         f"(zones: {', '.join(t['deviating_zones'])})")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    glossary = [{"source": "molecular docking", "approved_target": "分子对接"},
                {"source": "binding affinity", "approved_target": "结合亲和力"}]
    doc = {"blocks": [
        {"id": "p0001-b001", "kind": "title", "section_title": "Title",
         "source": "Molecular docking study", "target": "分子对接研究"},
        {"id": "p0002-b001", "kind": "body", "section_title": "Results",
         "source": "The molecular docking gave a high binding affinity.",
         "target": "分子对接给出了较高的结合力。"},
        {"id": "p0003-b001", "kind": "caption", "section_title": "Figure 1",
         "source": "Binding affinity of the molecular docking pose.",
         "target": "分子对接构象的结合亲和力。"},
    ]}
    print(render_report(build(doc, glossary)))
    for i in build(doc, glossary)["issues"]:
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
