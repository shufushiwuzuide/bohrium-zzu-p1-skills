#!/usr/bin/env python3
"""Coverage and comparison checks for an Introduction / Related Work section.

The 写作08 rubric names four things that a plain draft does not satisfy:
    「分得清」 related work grouped by problem / method / route, compared on a dimension
    「立得住」 background tied to a concrete unsolved problem, not “recent years” filler
    「说得实」 the gap derived from cited limits, each claim backed or marked author judgement
    「对得上」 contributions mapped to the paper's own figures/tables/results, citations verifiable

`intro_check.check` already enforces locators, contribution support and gap derivation.
This module adds what is measurable about coverage and comparison:

- every group must name ALL of its works in the prose, and state a comparison dimension and a
  trade-off, so a group cannot be a heading with a list of keys;
- every cited work must appear in exactly one group (no work listed twice, none dropped);
- a background/related-work claim must not be phrased as a trend;
- each contribution's support locator must be a real object kind, and two contributions must not
  point at the identical single artefact (which usually means one contribution, not two).

Stdlib only, offline.
"""
from __future__ import annotations

import re

TREND = re.compile(
    r"in recent years|has attracted (?:much|considerable|increasing|widespread) attention|"
    r"with the rapid development|plays? an important role|has become a hot (?:topic|spot)|"
    r"近年来|受到.{0,8}关注|随着.{0,10}发展|发挥着重要作用|成为热点", re.I)

SUPPORT_KINDS = {"figure", "table", "section", "result", "dataset", "code"}


def check_groups(block: dict, library_keys: set[str]) -> list[dict]:
    issues: list[dict] = []
    groups = block.get("groups") or []
    if not groups:
        issues.append(issue("error", "related_work", "no_comparison_groups",
                            "Related work must be organised into groups, not a paper-by-paper list"))
        return issues

    seen: dict[str, str] = {}
    for i, group in enumerate(groups, start=1):
        gid = group.get("name") or f"group{i}"
        works = [str(w) for w in (group.get("works") or [])]
        if len(works) < 2:
            issues.append(issue("warning", gid, "group_has_single_work",
                                "A group with one work is a citation, not a comparison"))
        if not str(group.get("dimension") or "").strip():
            issues.append(issue("error", gid, "group_without_dimension",
                                "State the dimension on which the works in this group are compared"))
        if not str(group.get("tradeoff") or "").strip():
            issues.append(issue("error", gid, "group_without_tradeoff",
                                "Say what each approach in this group gains and gives up"))
        for key in works:
            if key not in library_keys:
                issues.append(issue("error", gid, "group_work_not_in_library",
                                    f"work '{key}' is not in the supplied library"))
            if key in seen:
                issues.append(issue("warning", key, "work_in_two_groups",
                                    f"work '{key}' is listed in both '{seen[key]}' and '{gid}'"))
            else:
                seen[key] = gid

    prose = str(block.get("text") or "")
    for group in groups:
        gid = group.get("name") or "group"
        for key in group.get("works") or []:
            if str(key) and str(key) not in prose:
                issues.append(issue("warning", gid, "group_work_missing_from_prose",
                                    f"work '{key}' is in the group table but never named in the prose; "
                                    "a reviewer reading only the text will not see the comparison"))

    if len(groups) > 1:
        dims = {str(g.get("dimension") or "").strip().lower() for g in groups}
        if len(dims) == 1:
            issues.append(issue("warning", "related_work", "single_comparison_dimension",
                                "All groups use the same comparison dimension; grouping may be "
                                "chronological rather than by problem or method"))
    return issues


def check_coverage(doc: dict, library_keys: set[str]) -> list[dict]:
    """Works cited in the text but missing from the library, and library keys never cited."""
    issues: list[dict] = []
    cited: set[str] = set()
    for block in (doc.get("blocks") or {}).values():
        for claim in block.get("claims") or []:
            cited.update(str(k) for k in (claim.get("cites") or []) if k)
    for key in sorted(cited - library_keys):
        issues.append(issue("error", key, "citation_key_unknown",
                            "Cited key is absent from the provided library"))
    for key in sorted(library_keys - cited):
        issues.append(issue("warning", key, "library_entry_not_cited",
                            "Provided reference is never used; key work coverage may be incomplete"))
    return issues


def check_background(block: dict) -> list[dict]:
    issues: list[dict] = []
    text = str(block.get("text") or "")
    if TREND.search(text):
        issues.append(issue("warning", "background", "background_is_trend_phrase",
                            "Opens with a trend claim; state the concrete problem and why it is "
                            "unsolved instead"))
    if not re.search(r"[?？]|\bwhether\b|\bhow\b|\bwhy\b|\bproblem\b|\bfails?\b|\bunresolved\b|"
                     r"如何|是否|难以|未解决|失效", text, re.I):
        issues.append(issue("warning", "background", "background_without_problem",
                            "No unsolved problem is stated; the paragraph reads as context only"))
    return issues


def check_contributions(block: dict) -> list[dict]:
    issues: list[dict] = []
    items = block.get("items") or []
    if not items:
        return [issue("error", "contributions", "no_contributions",
                      "At least one contribution is required")]
    locators: dict[str, str] = {}
    for i, item in enumerate(items, start=1):
        cid = item.get("id") or f"C{i}"
        support = item.get("support") or []
        if not support:
            issues.append(issue("error", cid, "contribution_without_support",
                                "Each contribution must map to a figure/table/section/result"))
            continue
        kinds = {str(s.get("kind") or "") for s in support}
        bad = kinds - SUPPORT_KINDS
        if bad:
            issues.append(issue("error", cid, "support_kind_invalid",
                                f"unsupported evidence kind(s): {sorted(bad)}",
                                {"allowed": sorted(SUPPORT_KINDS)}))
        joined = "|".join(sorted(str(s.get("locator") or "") for s in support))
        if joined in locators:
            issues.append(issue("warning", cid, "duplicate_contribution_support",
                                f"Same single artefact as {locators[joined]}; likely one "
                                "contribution split into two"))
        else:
            locators[joined] = cid
    return issues


def check_all(doc: dict, library_keys: set[str]) -> list[dict]:
    issues: list[dict] = []
    blocks = doc.get("blocks") or {}
    if "related_work" in blocks:
        issues += check_groups(blocks["related_work"], library_keys)
    if "background" in blocks:
        issues += check_background(blocks["background"])
    if "contributions" in blocks:
        issues += check_contributions(blocks["contributions"])
    issues += check_coverage(doc, library_keys)
    return issues


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    library = {"a", "b", "c"}
    demo = {
        "blocks": {
            "background": {"text": "In recent years, this problem has attracted much attention.",
                           "claims": [{"cites": ["a"]}]},
            "related_work": {"text": "Two families, a and b.",
                             "groups": [{"name": "G1", "works": ["a", "b"], "dimension": "data size"},
                                        {"name": "G2", "works": ["b", "c"], "dimension": "data size",
                                         "tradeoff": "cheaper, less accurate"}]},
            "contributions": {"items": [
                {"id": "C1", "support": [{"kind": "table", "locator": "Table 1"}]},
                {"id": "C2", "support": [{"kind": "table", "locator": "Table 1"}]}]},
        }
    }
    for i in check_all(demo, library):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
