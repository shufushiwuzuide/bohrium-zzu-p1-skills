#!/usr/bin/env python3
"""Bilingual alignment, terminology lock and relation preservation for 文献翻译.

`translation_qa.validate_data` proved that numbers, citation markers and formula labels
survive, and that a glossary term appears somewhere in the sentence. That is weaker than the
four things this challenge scores:

    术语稳 — 同一术语在标题、摘要、正文、图注和结论中是否始终使用同一译名，
             术语表能否被真正执行而不是写在提示里
    段落全 — 长文跨页、跨栏、跨章节时是否不漏段、不重复、不错位，段号能否一一对应
    关系准 — 指代对象、否定与限定条件、因果与让步关系、数字单位、公式与文献编号
    可核验 — 每段译文能否指回原文并说明译法依据，译不准的部分是否明确标注

So this module adds:

  * **段落全** — compare the source's block list with the translation's: missing blocks,
    duplicated blocks, blocks out of order, and headings that were never translated;
  * **术语稳** — a glossary term is matched with inflection tolerance (`model`/`models`,
    hyphen/case variants), and consistency is checked *per block kind* so a term locked in the
    body but drifting in a caption is caught; recurring domain terms that no glossary entry
    covers are reported, because an unenforced glossary is the failure the rubric names;
  * **关系准** — negation *count* parity (not just presence), source→target mapping for causal
    and concessive connectives, number+unit pairs with a unit translation table, range markers,
    comparison direction, and modality strength in both directions;
  * **可核验** — every translated block must say how it was produced and how confident it is;
    an untranslated segment must carry the fixed marker and a reason.

Stdlib only, offline. Pure text checks; never rewrites a translation.
"""
from __future__ import annotations

import re

# --------------------------------------------------------------- fixed conventions
UNTRANSLATED_MARK = "【未译】"
METHODS = {"glossary", "model", "hybrid", "human", "copied"}

NEG_SOURCE = re.compile(r"\b(?:not|no|none|never|neither|nor|without|cannot|can't|doesn't|"
                        r"isn't|aren't|wasn't|weren't|fail(?:s|ed)?\s+to|un(?:able|stable)|"
                        r"non-?zero|absent)\b", re.I)
NEG_TARGET = re.compile(r"不|无|未|没|非|无法|不能|没有|并非|从未|缺少|失败")

# connectives: source pattern -> the target markers that carry the same relation
CONNECTIVES = [
    ("causal", re.compile(r"\b(?:because|since|due to|as a result of|owing to|leads? to|"
                          r"results? in|causes?|therefore|thus|hence|consequently)\b", re.I),
     re.compile(r"因为|由于|因此|所以|导致|引起|从而|以致|结果")),
    ("concessive", re.compile(r"\b(?:although|though|even though|while|whereas|despite|"
                              r"in spite of|however|nevertheless|nonetheless)\b", re.I),
     re.compile(r"虽然|尽管|但|然而|不过|而|即使| notwithstanding")),
    ("conditional", re.compile(r"\b(?:if|unless|provided that|only when|in case)\b", re.I),
     re.compile(r"如果|若|除非|只有|倘若|一旦")),
    ("contrast", re.compile(r"\b(?:compared with|compared to|in contrast|unlike|rather than|"
                            r"instead of)\b", re.I),
     re.compile(r"相比|对比|与.{0,8}不同|而|而非|代替")),
]

# unit translations: the unit may legitimately change script, the quantity may not
UNITS = {
    "ms": ("毫秒", "ms"), "s": ("秒", "s"), "min": ("分钟", "min"), "h": ("小时", "h"),
    "kg": ("千克", "kg", "公斤"), "g": ("克", "g"), "mg": ("毫克", "mg"),
    "km": ("千米", "km", "公里"), "m": ("米", "m"), "cm": ("厘米", "cm"),
    "mm": ("毫米", "mm"), "nm": ("纳米", "nm"), "µm": ("微米", "µm", "um"),
    "ml": ("毫升", "ml", "mL"), "l": ("升", "l", "L"), "°c": ("摄氏度", "°c", "℃"),
    "%": ("%", "％", "百分之"), "ev": ("电子伏", "ev", "eV"), "k": ("开尔文", "k", "K"),
    "hz": ("赫兹", "hz", "Hz"), "khz": ("千赫", "khz", "kHz"),
    "mhz": ("兆赫", "mhz", "MHz"), "ghz": ("吉赫", "ghz", "GHz"),
    "pa": ("帕", "pa", "Pa"), "kpa": ("千帕", "kpa", "kPa"), "mpa": ("兆帕", "mpa", "MPa"),
}

# comparison direction must survive translation
DIRECTION = [
    (re.compile(r"\b(?:higher|greater|larger|increas\w+|more|above|exceed\w*)\b", re.I),
     re.compile(r"高|大|增|多|超过|以上|提升|上升")),
    (re.compile(r"\b(?:lower|smaller|fewer|decreas\w+|less|below|reduc\w*)\b", re.I),
     re.compile(r"低|小|减|少|低于|以下|降低|下降")),
]

STRONG = re.compile(r"\b(?:must|always|never|proves?|proven|guarantee\w*|definitely|certainly|"
                    r"demonstrates? that)\b|必须|总是|证明|必然|一定|确定", re.I)
WEAK = re.compile(r"\b(?:may|might|could|suggest\w*|likely|probably|appears? to|seems? to|"
                  r"approximately|about)\b|可能|或许|大概|约|似乎|提示|表明", re.I)

DOMAIN_TERM = re.compile(r"\b[A-Za-z][A-Za-z\-]{3,}(?:\s+[A-Za-z][A-Za-z\-]{3,})?\b")
STOP = set("""the this that these those with from into than then they their there where which
while when what will would were was are also been being have has had such some more most less
least both each other others using used uses use study paper result results method methods data
value values figure table section equation shown reported proposed based however therefore thus
model models approach approaches performance accuracy between among within during under over
after before same different new recent large small high low first second third also only very
""".split())


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _term_pattern(term: str) -> re.Pattern:
    """Match a glossary term with inflection tolerance, without matching inside a longer word."""
    words = [re.escape(w) for w in re.split(r"\s+", _norm(term))]
    body = r"[\s\-]+".join(words)
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?:s|es|ed|ing)?(?![A-Za-z0-9])", re.I)


# ------------------------------------------------------------------ 段落全 completeness
def check_completeness(source_blocks: list[dict], data: dict) -> list[dict]:
    issues: list[dict] = []
    src_ids = [str(b.get("id")) for b in source_blocks]
    tgt_blocks = data.get("blocks") or []
    tgt_ids = [str(b.get("id")) for b in tgt_blocks]

    if not src_ids:
        return issues

    missing = [i for i in src_ids if i not in set(tgt_ids)]
    for i in missing[:40]:
        issues.append(issue("error", i, "block_missing_from_translation",
                            "Source block has no entry in the translation; 段落全 requires one "
                            "output block per source block, including across page and column breaks"))
    extra = [i for i in tgt_ids if i not in set(src_ids)]
    for i in extra[:20]:
        issues.append(issue("error", i, "block_not_in_source",
                            "Translation block id does not exist in the source; the numbering must "
                            "match one-to-one so a reader can locate it"))
    dupes = {i for i in tgt_ids if tgt_ids.count(i) > 1}
    for i in sorted(dupes):
        issues.append(issue("error", i, "duplicate_block_again",
                            "The same source block was translated more than once (重复翻译)"))

    common_src = [i for i in src_ids if i in set(tgt_ids)]
    common_tgt = [i for i in tgt_ids if i in set(src_ids)]
    if common_src != common_tgt:
        first = next((a for a, b in zip(common_src, common_tgt) if a != b), None)
        issues.append(issue("warning", first or "order", "block_order_differs",
                            "Translation blocks are not in source order; a reordered section is the "
                            "错位 the rubric names",
                            {"source_order_head": common_src[:8], "target_order_head": common_tgt[:8]}))

    headings = [b.get("id") for b in source_blocks if (b.get("kind") or "").lower() == "heading"]
    blank_headings = [str(b.get("id")) for b in tgt_blocks
                      if str(b.get("id")) in headings and not _norm(b.get("target"))]
    for i in blank_headings:
        issues.append(issue("error", i, "heading_not_translated",
                            "A section heading has no target text; headings carry the structure the "
                            "reader navigates by"))
    return issues


# ------------------------------------------------------------------ 术语稳 terminology
def check_terminology(source_blocks: list[dict], data: dict, glossary: list[dict]) -> list[dict]:
    issues: list[dict] = []
    tgt_by_id = {str(b.get("id")): b for b in data.get("blocks") or []}
    kinds = {str(b.get("id")): (b.get("kind") or "body").lower() for b in source_blocks}

    # 1. glossary enforcement, per block, with inflection tolerance
    for g in glossary or []:
        source = str(g.get("source") or "").strip()
        approved = str(g.get("approved_target") or "").strip()
        if not source or not approved:
            continue
        pattern = _term_pattern(source)
        seen_in: dict[str, set[str]] = {}
        for block in source_blocks:
            bid = str(block.get("id"))
            if not pattern.search(str(block.get("text") or "")):
                continue
            target = str((tgt_by_id.get(bid) or {}).get("target") or "")
            if approved in target or not target.strip():
                seen_in.setdefault("ok", set()).add(kinds.get(bid, "body"))
                continue
            issues.append(issue("error", bid, "glossary_term_not_used",
                                f"Source term '{source}' appears here but the approved rendering "
                                f"'{approved}' does not occur in the target",
                                {"approved": approved, "kind": kinds.get(bid, "body")}))
            seen_in.setdefault("bad", set()).add(kinds.get(bid, "body"))
        # 2. cross-section consistency: if it is locked in the body it must be locked everywhere
        if seen_in.get("bad") and seen_in.get("ok"):
            issues.append(issue("warning", source, "term_locked_only_in_some_sections",
                                f"'{source}' uses the approved rendering in {sorted(seen_in['ok'])} "
                                f"but not in {sorted(seen_in['bad'])}; 术语稳 requires one rendering "
                                "in title, abstract, body, captions and conclusion"))

    # 3. recurring domain terms that no glossary entry covers
    covered = {str(g.get("source") or "").strip().lower() for g in glossary or []}
    counts: dict[str, int] = {}
    for block in source_blocks:
        terms = {m.group(0).lower() for m in DOMAIN_TERM.finditer(str(block.get("text") or ""))}
        for term in terms:
            if term in STOP or len(term) < 5:
                continue
            if any(term == c or term.startswith(c + " ") for c in covered):
                continue
            counts[term] = counts.get(term, 0) + 1
    for term, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if n >= 3:
            issues.append(issue("warning", term, "recurring_term_not_in_glossary",
                                f"'{term}' recurs in {n} blocks but has no glossary entry; a term "
                                "left out of the glossary cannot be enforced across sections"))
    return issues


# ---------------------------------------------------------------------- 关系准 relations
def check_relations(source_blocks: list[dict], data: dict) -> list[dict]:
    issues: list[dict] = []
    tgt_by_id = {str(b.get("id")): b for b in data.get("blocks") or []}

    for block in source_blocks:
        bid = str(block.get("id"))
        entry = tgt_by_id.get(bid)
        if not entry:
            continue
        src = str(block.get("text") or "")
        tgt = str(entry.get("target") or "")
        if not tgt.strip() or UNTRANSLATED_MARK in tgt:
            continue

        # negation: count parity, not mere presence (double negation must not become single)
        s_neg = len(NEG_SOURCE.findall(src))
        t_neg = len(NEG_TARGET.findall(tgt))
        if s_neg and not t_neg:
            issues.append(issue("error", bid, "negation_lost",
                                f"{s_neg} negation marker(s) in the source, none in the target",
                                {"source_negations": s_neg}))
        elif s_neg >= 2 and t_neg == 1:
            issues.append(issue("warning", bid, "negation_scope_reduced",
                                f"{s_neg} negations in the source but only {t_neg} in the target; "
                                "check the scope (否定范围)"))
        elif t_neg > s_neg + 1:
            issues.append(issue("warning", bid, "negation_added",
                                f"{t_neg} negations in the target but only {s_neg} in the source"))

        # causal / concessive / conditional / contrast relations
        for name, src_pat, tgt_pat in CONNECTIVES:
            if src_pat.search(src) and not tgt_pat.search(tgt):
                issues.append(issue("warning", bid, f"{name}_relation_flat",
                                    f"The source states a {name} relation that has no counterpart in "
                                    "the target; the clause then reads as a plain statement"))

        # number + unit pairs
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(%|ms|s|min|h|kg|mg|g|km|cm|mm|nm|µm|ml|l|°c|ev|"
                             r"hz|khz|mhz|ghz|kpa|mpa|pa|k)\b", src, re.I):
            number, unit = m.group(1), m.group(2).lower()
            if number not in tgt:
                continue  # already reported by the numeric-token check
            forms = UNITS.get(unit, (unit,))
            if not any(f.lower() in tgt.lower() for f in forms):
                issues.append(issue("warning", bid, "unit_dropped_in_target",
                                    f"'{number} {m.group(2)}' lost its unit; the number alone no "
                                    "longer means anything", {"expected_forms": list(forms)}))

        # ranges keep a range marker
        if re.search(r"\d+\s*[–—-]\s*\d+|\d+\s*(?:to|~)\s*\d+", src) and \
                not re.search(r"[–—\-~至到]", tgt):
            issues.append(issue("warning", bid, "range_marker_lost",
                                "The source states a range but the target has no range marker"))

        # comparison direction
        for src_pat, tgt_pat in DIRECTION:
            if src_pat.search(src) and not tgt_pat.search(tgt):
                issues.append(issue("warning", bid, "comparison_direction_lost",
                                    "A comparison in the source has no direction word in the target"))
                break

        # modality strength in both directions
        if STRONG.search(src) and WEAK.search(tgt):
            issues.append(issue("error", bid, "claim_strength_weakened",
                                "A strong claim in the source ('must/proves/always') became a hedged "
                                "one in the target"))
        if WEAK.search(src) and STRONG.search(tgt):
            issues.append(issue("error", bid, "claim_strength_strengthened",
                                "A hedged claim in the source ('may/suggests') became a strong claim "
                                "in the target"))
    return issues


# ------------------------------------------------------------------ 可核验 verifiability
def check_verifiability(data: dict, source_blocks: list[dict]) -> list[dict]:
    issues: list[dict] = []
    src_by_id = {str(b.get("id")): b for b in source_blocks}
    for entry in data.get("blocks") or []:
        bid = str(entry.get("id"))
        target = str(entry.get("target") or "")
        source = str(entry.get("source") or (src_by_id.get(bid) or {}).get("text") or "")

        if UNTRANSLATED_MARK in target:
            if not _norm(entry.get("notes") or entry.get("reason")):
                issues.append(issue("warning", bid, "untranslated_without_reason",
                                    f"A segment marked {UNTRANSLATED_MARK} must say why it was left "
                                    "untranslated, so the author can pick it up"))
            continue
        if not target.strip():
            continue

        # every translated block says how it was produced, so a reviewer can judge the basis
        method = str(entry.get("method") or entry.get("basis") or "").strip().lower()
        if not method:
            issues.append(issue("warning", bid, "method_unstated",
                                "Say how this segment was produced (glossary / model / hybrid / "
                                "human); 可核验 asks for the 译法依据"))
        elif method not in METHODS:
            issues.append(issue("info", bid, "method_unrecognised",
                                f"'{method}' is not one of {sorted(METHODS)}",
                                {"allowed": sorted(METHODS)}))

        # a source/target pair must be present for the alignment to be checkable
        if not source.strip():
            issues.append(issue("warning", bid, "source_text_missing",
                                "Block has a target but no source, so the translation cannot be checked"))
    return issues


def check_all(source_blocks: list[dict], data: dict, glossary: list[dict]) -> list[dict]:
    return (check_completeness(source_blocks, data)
            + check_terminology(source_blocks, data, glossary)
            + check_relations(source_blocks, data)
            + check_verifiability(data, source_blocks))


def issue(severity, block_id, code, message, details=None):
    x = {"severity": severity, "block_id": block_id, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    src = [
        {"id": "b1", "kind": "heading", "text": "Results"},
        {"id": "b2", "kind": "body",
         "text": "The catalyst is not stable above 300 °C because the surface oxidises, "
                 "although the bulk phase remains intact. Delay is 12 ms [3]."},
        {"id": "b3", "kind": "caption", "text": "Figure 1. Model accuracy for the small cohort."},
    ]
    data = {"blocks": [
        {"id": "b1", "target": "结果", "method": "glossary"},
        {"id": "b2", "target": "催化剂在 300 °C 以上稳定，表面氧化，块体相保持完整。延迟为 12 [3]。",
         "method": "model"},
        {"id": "b3", "target": "图 1. 模型准确率。", "method": "model"},
    ]}
    glossary = [{"source": "catalyst", "approved_target": "催化剂"},
                {"source": "model", "approved_target": "模型"},
                {"source": "cohort", "approved_target": "队列"}]
    for i in check_all(src, data, glossary):
        print(f"[{i['severity']}] {i['block_id']}: {i['code']} — {i['message']}")
