#!/usr/bin/env python3
"""Grammar-rule and register checks for the 学术语言润色 rubric.

The rubric names four properties; `polish.check` already covers the third one (preserved
numbers, citations, negation, hedging, glossary) and logs edits. This module adds what it
could not see:

    改得对 — 语法/句法/搭配/标点/用词的真错误被改掉，而不是换一种说法掩盖
    说得像 — 目标文体与语域贴合；术语统一；像同行写的学术文本

So the checks here are *rule-based*: they flag a hard error that is still present in the
edited sentence (so the agent knows what to fix), and a register problem that makes the text
sound non-academic. They never "improve" anything, they only report.

Stdlib only, offline.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- hard grammar rules
GRAMMAR_RULES = [
    ("subject_verb_agreement",
     re.compile(r"\b(?:the|these|those|many|several)\s+\w+(?:s|es)\s+(?:is|was|has)\b", re.I),
     "plural subject with a singular verb"),
    ("a_an_mismatch",
     re.compile(r"\b(?:a\s+[aeiou]\w+|an\s+[bcdfgjklmnpqrstvwxyz]\w+)", re.I),
     "article does not agree with the following sound"),
    ("double_comparative",
     re.compile(r"\b(?:more|most)\s+\w+(?:er|est)\b", re.I),
     "double comparative/superlative (more better, most highest)"),
    ("dangling_modifier",
     re.compile(r"^(?:Using|Based on|According to|Considering|Given)\b[^,]{0,60},\s*(?:the|we|it|this|these)\b"),
     "opening participle whose subject is not the subject of the main clause"),
    ("missing_comma_conjunction",
     re.compile(r"\b\w+\s+\w+\s+(?:and|but)\s+(?:the|a|an|this|these)\s+\w+\s+\w+\s+\w+\b"),
     "long clause joined by a conjunction without punctuation (possible run-on)"),
    ("spaced_punctuation",
     re.compile(r"\s+[,.;:!?](?!\d)"),
     "space before a punctuation mark"),
    ("double_space_period",
     re.compile(r"\.\s{2,}\S"),
     "double space after a full stop"),
    ("hyphen_space",
     re.compile(r"\b\w+\s-\s\w+\b"),
     "spaces around a hyphen that should be closed up"),
    ("tense_shift",
     re.compile(r"\b(?:we|we're|is|are)\s+\w+ed\b.{0,80}\b(?:will|would)\s+\w+", re.I),
     "present/past and future in one clause (check the tense of each verb)"),
    ("unbalanced_brackets",
     re.compile(r"\([^()]*$"),
     "unclosed parenthesis"),
]

# ---------------------------------------------------------------- register signals
REGISTER_RULES = [
    ("colloquial", re.compile(r"\b(?:a lot of|lots of|pretty|really|very very|huge|get|got|"
                              r"kind of|sort of|basically|actually|of course|obviously)\b", re.I),
     "colloquial word; use the neutral academic equivalent"),
    ("promotional", re.compile(r"\b(?:groundbreaking|revolutionary|unprecedented|cutting[- ]edge|"
                               r"world[- ]class|superior|perfect|amazing|excellent results)\b", re.I),
     "promotional adjective; report the measured result instead"),
    ("absolute", re.compile(r"\b(?:always|never|all|every|none|impossible|proves?|guarantees?)\b", re.I),
     "absolute claim; a hedged or scoped statement is usually what the data supports"),
    ("first_person_overuse", re.compile(r"\bwe\b.{0,40}\bwe\b.{0,40}\bwe\b", re.I),
     "first person repeated three times in one sentence"),
    ("nominalisation", re.compile(r"\b(?:the|a)\s+\w+(?:tion|ment|ance|ence|ity|ness)\s+of\s+the\s+\w+(?:tion|ment|ance|ence|ity|ness)\b", re.I),
     "stacked nominalisations; a verb form is usually plainer"),
    ("connector_overuse", re.compile(r"\b(?:moreover|furthermore|in addition|additionally)\b.{0,80}\b"
                                     r"(?:moreover|furthermore|in addition|additionally)\b", re.I),
     "connective repeated within one sentence"),
    ("cn_english", re.compile(r"\b(?:carry out|make a research|open the machine|"
                              r"according to the figure|in the meantime of|"
                              r"pay attention to the fact that|it is worth noting that)\b", re.I),
     "literal translation pattern; check whether an English-native construction exists"),
]


def check_grammar(segments: list[dict]) -> list[dict]:
    """改得对: a hard error still present in the edited text is reported on the target."""
    issues: list[dict] = []
    for seg in segments:
        sid = seg.get("id")
        target = str(seg.get("target") or "")
        if not target.strip():
            continue
        for code, pattern, hint in GRAMMAR_RULES:
            m = pattern.search(target)
            if not m:
                continue
            if code == "a_an_mismatch" and _article_is_fine(m.group(0)):
                continue
            issues.append(issue("warning", sid, code,
                                f"Possible grammar fault: {hint}",
                                {"matched": m.group(0)[:60]}))
    return issues


# Words whose first letter disagrees with their first sound. Without this list the a/an rule
# would flag "a user" and miss "an hour", i.e. be wrong in both directions.
VOWEL_SOUND_EXCEPTIONS = re.compile(
    r"^(?:a\s+(?:user|use|using|one|once|uniform|universal|university|unique|unit|union|"
    r"european|ubiquitous|utility|usual)|an\s+(?:hour|honest|honou?r|heir|mba|mri|led|lcd|"
    r"rgb|svg|api|fft|sdk|ssl|http|xml|nvidia))", re.I)


def _article_is_fine(match: str) -> bool:
    return bool(VOWEL_SOUND_EXCEPTIONS.match(match.strip()))


def check_register(segments: list[dict], genre: str | None = None) -> list[dict]:
    """说得像: register signals, with the target genre taken into account."""
    issues: list[dict] = []
    strict = (genre or "").lower() in {"journal", "abstract", "grant", "thesis", "response", ""}
    for seg in segments:
        sid = seg.get("id")
        target = str(seg.get("target") or "")
        if not target.strip():
            continue
        for code, pattern, hint in REGISTER_RULES:
            m = pattern.search(target)
            if not m:
                continue
            severity = "warning" if strict or code != "first_person_overuse" else "info"
            issues.append(issue(severity, sid, f"register_{code}", hint,
                                {"matched": m.group(0)[:60]}))
    return issues


def check_first_use(segments: list[dict], glossary: list[dict]) -> list[dict]:
    """缩写首次出现必须给全称，之后只用缩写。"""
    issues: list[dict] = []
    seen: dict[str, str] = {}
    for seg in segments:
        sid = seg.get("id")
        target = str(seg.get("target") or "")
        for term in glossary or []:
            abbr = str(term.get("abbreviation") or "").strip()
            full = str(term.get("approved_target") or "").strip()
            if not abbr:
                continue
            if re.search(rf"\b{re.escape(abbr)}\b", target):
                if abbr not in seen:
                    seen[abbr] = sid or ""
                    if full and full not in target and not re.search(
                            r"\(\s*" + re.escape(abbr) + r"\s*\)", target):
                        issues.append(issue("warning", sid, "abbreviation_without_full_form",
                                            f"First use of '{abbr}' should give the full form "
                                            f"'{full}' in the same sentence"))
            elif full and re.search(re.escape(full), target) and abbr in seen:
                issues.append(issue("warning", sid, "full_form_repeated_after_abbreviation",
                                    f"'{full}' is spelled out again after '{abbr}' was introduced"))
    return issues


def check_drift(segments: list[dict], glossary: list[dict]) -> list[dict]:
    """术语与全篇一致性：同一概念在全文只能用同一译名/写法。"""
    issues: list[dict] = []
    for term in glossary or []:
        source = str(term.get("source") or "").strip()
        approved = str(term.get("approved_target") or "").strip()
        alternatives = term.get("do_not_use") or []
        if not approved:
            continue
        for alt in alternatives:
            alt = str(alt).strip()
            if not alt:
                continue
            for seg in segments:
                target = str(seg.get("target") or "")
                if alt in target and approved not in target:
                    issues.append(issue("error", seg.get("id"), "terminology_variant_used",
                                        f"'{alt}' is a rejected variant; use '{approved}'",
                                        {"approved": approved, "used": alt}))
    return issues


def check_all(segments: list[dict], glossary: list[dict], genre: str | None = None) -> list[dict]:
    return (check_grammar(segments)
            + check_register(segments, genre)
            + check_first_use(segments, glossary)
            + check_drift(segments, glossary))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    segments = [
        {"id": "s001", "target": "Thes result is a lot of better , and we used a encoder ."},
        {"id": "s002", "target": "We used the 12-layer encoder (ENC-12). Then we used ENC-12 again."},
        {"id": "s003", "target": "This is a groundbreaking result that proves the method."},
    ]
    glossary = [{"source": "encoder", "approved_target": "encoder", "abbreviation": "ENC-12",
                 "do_not_use": ["coder"]}]
    for i in check_all(segments, glossary, "journal"):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
