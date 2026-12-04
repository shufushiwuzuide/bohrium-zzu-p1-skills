#!/usr/bin/env python3
"""Argument-level checks for an Introduction / Related Work section.

`intro_check.check` enforces structure (four blocks, locators, contribution support, derived
gap) and `coverage.py` enforces grouping and citation coverage. What neither can see is
whether the *argument holds together*, which is what 写作08 actually scores:

    立得住 — 背景指向真实研究脉络与具体未解决问题（rather than 泛泛的重要性叙述）
    分得清 — 相关工作按维度比较，且「准确转述各工作的结论、适用条件和局限」
    说得实 — 空白由已引文献的缺口推出，断言处有证据或明确标注为作者判断
    对得上 — 贡献与实际方法/图表/结果一一对应，引用覆盖经得起逐条核对

So this module adds:

  * per-work notes: conclusion / condition / limitation / locator, so a group cannot be a
    list of keys with no transcription of what each work actually found — and a note whose
    wording is lifted from the source abstract instead of paraphrased is reported;
  * background depth: at least two cited works and one concrete constraint;
  * argument continuity: the gap must be derived from works cited *earlier*, and some
    contribution must answer a named gap claim;
  * artefact resolution: every contribution locator must exist in the material the case
    supplied, when that list is available;
  * recency and required-work coverage;
  * author judgement visibly marked as such.

Stdlib only, offline.
"""
from __future__ import annotations

import re

MARKERS = re.compile(r"\b(?:we argue|we believe|we take the view|in our view|our view is|"
                     r"we hypothesise|we hypothesize|we expect|in our experience)\b|"
                     r"我们认为|本文认为|笔者以为|我们推测", re.I)
CONSTRAINT = re.compile(r"\b(?:constraint|budget|limit(?:ed|ation)?|latency|memory|cost|"
                        r"requirement|under \d|below \d|fewer than \d|at most \d)\b|"
                        r"\d|约束|预算|时延|开销|限制|规模", re.I)
UNIVERSAL = re.compile(r"\b(?:all|any|every|universal|arbitrary|regardless of)\b|所有|任意|任何|无论", re.I)
SCOPE = re.compile(r"\b(?:in our (?:evaluated )?setting|on (?:the )?(?:tested|three|two)|"
                   r"for the \d+ (?:cases|datasets|domains)|within \w+)\b|在.{0,12}(?:范围内|条件下)", re.I)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", str(text or "").lower())


def _shingles(text: str, n: int = 8) -> set[str]:
    words = re.findall(r"[a-z0-9\u3400-\u9fff]+", str(text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


# ------------------------------------------------------------------ per-work notes
def check_work_notes(block: dict, library_by_key: dict) -> list[dict]:
    """分得清: each work in a group must be transcribed with conclusion, condition, limitation."""
    issues: list[dict] = []
    for group in block.get("groups") or []:
        gid = group.get("name") or "group"
        notes = {str(n.get("key")): n for n in (group.get("notes") or []) if n.get("key")}
        for key in group.get("works") or []:
            key = str(key)
            note = notes.get(key)
            if note is None:
                issues.append(issue("error", f"{gid}:{key}", "work_without_note",
                                    "This work is listed in the group but never described; a reviewer "
                                    "cannot tell what it concluded, where it applies, or what it costs"))
                continue
            for field, code, hint in (
                ("conclusion", "note_without_conclusion", "what the work found"),
                ("condition", "note_without_condition", "the setting or condition under which it holds"),
                ("limitation", "note_without_limitation", "what it does not cover"),
            ):
                if not str(note.get(field) or "").strip():
                    issues.append(issue("warning", f"{gid}:{key}", code,
                                        f"Transcription of '{key}' does not state {hint}"))
            if not (note.get("locator") or "").strip():
                issues.append(issue("warning", f"{gid}:{key}", "note_without_locator",
                                    "State where in the cited work this comes from (section, page, table)"))
            entry = library_by_key.get(key) or {}
            abstract = str(entry.get("abstract") or "")
            conclusion = str(note.get("conclusion") or "")
            if abstract and conclusion:
                shared = _shingles(abstract) & _shingles(conclusion)
                if shared:
                    issues.append(issue("warning", f"{gid}:{key}", "note_copied_from_abstract",
                                        "The transcription repeats the source abstract word for word; "
                                        "paraphrase what the work concluded, in your own sentence",
                                        {"shared": sorted(shared)[0][:100]}))
    return issues


# -------------------------------------------------------------------- background
def check_background_depth(block: dict, cited_keys: set[str]) -> list[dict]:
    """立得住: a background needs a research line, not a single citation and a trend sentence."""
    issues: list[dict] = []
    text = str(block.get("text") or "")
    cites: set[str] = set()
    for claim in block.get("claims") or []:
        cites.update(str(k) for k in (claim.get("cites") or []) if k)
    # only bracketed markers count: a bare substring test would treat the key "a" as present
    # in almost any English sentence.
    for m in re.finditer(r"\[([^\]\n]{1,80})\]|\\(?:no)?cite[a-zA-Z]*\{([^}]*)\}", text):
        inner = (m.group(1) or m.group(2) or "").strip()
        for part in re.split(r"[,;]", inner):
            part = part.strip()
            if part in cited_keys:
                cites.add(part)
    if len(cites) < 2:
        issues.append(issue("warning", "background", "background_cites_too_few",
                            "A background that places the problem in a research line names at least "
                            "two prior works", {"cited": sorted(cites)}))
    if not CONSTRAINT.search(text):
        issues.append(issue("warning", "background", "background_without_constraint",
                            "No concrete constraint, number or setting is named; the paragraph reads "
                            "as general importance rather than a specific unsolved problem"))
    return issues


# --------------------------------------------------------------- argument flow
def check_argument_flow(doc: dict) -> list[dict]:
    """说得实 + 承接: gap derived from works cited earlier, and answered by a contribution."""
    issues: list[dict] = []
    blocks = doc.get("blocks") or {}
    earlier: set[str] = set()
    for name in ("background", "related_work"):
        block = blocks.get(name) or {}
        for claim in block.get("claims") or []:
            earlier.update(str(k) for k in (claim.get("cites") or []) if k)
        for group in block.get("groups") or []:
            earlier.update(str(k) for k in (group.get("works") or []) if k)

    gap = blocks.get("gap") or {}
    derived = [str(k) for k in (gap.get("derived_from") or []) if k]
    for key in derived:
        if earlier and key not in earlier:
            issues.append(issue("warning", key, "gap_work_not_cited_earlier",
                                "The gap is derived from a work that was never introduced in the "
                                "background or related work; a reader cannot follow the derivation"))

    gap_claims = [str(c.get("id")) for c in (gap.get("claims") or []) if c.get("id")]
    items = (blocks.get("contributions") or {}).get("items") or []
    addressed: set[str] = set()
    for c in items:
        for gid in c.get("addresses") or []:
            gid = str(gid)
            addressed.add(gid)
            if gap_claims and gid not in gap_claims:
                issues.append(issue("error", c.get("id") or "contribution", "addresses_unknown_gap_claim",
                                    f"Contribution answers gap claim '{gid}', which does not exist"))
    if gap_claims and items and not addressed:
        issues.append(issue("warning", "contributions", "contributions_do_not_address_gap",
                            "No contribution says which gap claim it answers; the section's four "
                            "blocks then read as four unrelated paragraphs"))
    if not gap_claims and items:
        issues.append(issue("warning", "gap", "gap_without_claim_id",
                            "Give the gap statement claim ids so contributions can point at them"))
    return issues


# --------------------------------------------------------------- artefact links
def check_artifacts(doc: dict, available: list[str]) -> list[dict]:
    """对得上: every contribution locator must resolve to a real artefact of this paper."""
    issues: list[dict] = []
    items = (doc.get("blocks") or {}).get("contributions", {}).get("items") or []
    if not available:
        for c in items:
            for s in c.get("support") or []:
                issues.append(issue("info", c.get("id") or "contribution", "support_locator_unverified",
                                    f"locator '{s.get('locator')}' cannot be checked: the case supplied "
                                    "no list of this paper's figures/tables/results"))
        return issues
    known = {_norm(a) for a in available}
    for c in items:
        for s in c.get("support") or []:
            loc = str(s.get("locator") or "")
            if _norm(loc) not in known:
                issues.append(issue("error", c.get("id") or "contribution",
                                    "support_locator_not_in_material",
                                    f"locator '{loc}' is not among the artefacts this paper has",
                                    {"available": available[:12]}))
    return issues


# ------------------------------------------------------------ coverage / recency
def check_recency(doc: dict, library: list[dict], window: int = 3) -> list[dict]:
    issues: list[dict] = []
    years = [int(str(e.get("year"))[:4]) for e in library
             if str(e.get("year") or "")[:4].isdigit()]
    if not years:
        return [issue("info", "coverage", "no_year_metadata",
                      "Library has no usable years, so recent-progress coverage cannot be checked")]
    newest = max(years)
    cited: set[str] = set()
    for block in (doc.get("blocks") or {}).values():
        for claim in block.get("claims") or []:
            cited.update(str(k) for k in (claim.get("cites") or []) if k)
        for group in block.get("groups") or []:
            cited.update(str(k) for k in (group.get("works") or []) if k)
    recent = [e for e in library
              if str(e.get("year") or "")[:4].isdigit()
              and int(str(e["year"])[:4]) >= newest - window]
    if recent and not (cited & {str(e.get("key")) for e in recent}):
        issues.append(issue("warning", "coverage", "no_recent_work_cited",
                            f"No work from the last {window} years of the supplied library is cited; "
                            "recent progress is part of the required coverage",
                            {"newest_year": newest}))
    for e in library:
        if e.get("must_cite") and str(e.get("key")) not in cited:
            issues.append(issue("error", str(e.get("key")), "required_work_not_cited",
                                "The case marks this work as one that must be covered"))
    return issues


# ------------------------------------------------------------- author judgement
def check_author_judgement(doc: dict) -> list[dict]:
    issues: list[dict] = []
    for name, block in (doc.get("blocks") or {}).items():
        for claim in block.get("claims") or []:
            if claim.get("evidence_type") != "author_judgment":
                continue
            text = str(claim.get("text") or "")
            if not MARKERS.search(text):
                issues.append(issue("warning", claim.get("id") or name, "author_judgment_not_marked",
                                    "This is the authors' own judgement, so the sentence must say so "
                                    "(we argue / in our view / 我们认为) instead of reading as a finding"))
    return issues


def check_contribution_scope(doc: dict) -> list[dict]:
    issues: list[dict] = []
    for c in (doc.get("blocks") or {}).get("contributions", {}).get("items") or []:
        text = str(c.get("text") or "")
        if UNIVERSAL.search(text) and not SCOPE.search(text) and not SCOPE.search(
                str(c.get("scope") or "")):
            issues.append(issue("warning", c.get("id") or "contribution", "contribution_scope_unbounded",
                                "Contribution claims a universal result without naming the setting it "
                                "was shown in; add the scope or soften the quantifier"))
    return issues


def check_all(doc: dict, library: list[dict], available_artifacts: list[str] | None = None) -> list[dict]:
    library_by_key = {str(e.get("key")): e for e in library if e.get("key")}
    blocks = doc.get("blocks") or {}
    issues: list[dict] = []
    if "related_work" in blocks:
        issues += check_work_notes(blocks["related_work"], library_by_key)
    if "background" in blocks:
        issues += check_background_depth(blocks["background"], set(library_by_key))
    issues += check_argument_flow(doc)
    issues += check_artifacts(doc, available_artifacts or doc.get("available_artifacts") or [])
    issues += check_recency(doc, library)
    issues += check_author_judgement(doc)
    issues += check_contribution_scope(doc)
    return issues


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    doc = {
        "blocks": {
            "background": {"text": "Method A is unstable when n < 30 [a]. Later work assumes large n [b].",
                           "claims": [{"id": "b1", "cites": ["a"], "evidence_type": "direct",
                                       "locator": "Sec. 2", "quote": "unstable for n < 30"}]},
            "related_work": {"text": "Two families, a and b.",
                             "groups": [{"name": "G1", "works": ["a", "b"],
                                         "dimension": "sample size", "tradeoff": "cheap but unstable",
                                         "notes": [{"key": "a", "conclusion": "unstable below 30",
                                                    "locator": "Sec. 2"}]}]},
            "gap": {"text": "No work evaluates the small-sample regime [a].",
                    "derived_from": ["a", "c"],
                    "claims": [{"id": "g1", "cites": ["a"], "evidence_type": "direct",
                                "locator": "Table 4", "quote": "all experiments use n > 100"}]},
            "contributions": {"items": [
                {"id": "C1", "text": "A benchmark for all small-sample settings.",
                 "support": [{"kind": "table", "locator": "Table 9"}]}]},
        }
    }
    library = [{"key": "a", "year": "2020", "abstract": "The method is unstable when n < 30 in tests."},
               {"key": "b", "year": "2025", "must_cite": True},
               {"key": "c", "year": "2021"}]
    for i in check_all(doc, library, ["Table 1", "Fig. 2"]):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
