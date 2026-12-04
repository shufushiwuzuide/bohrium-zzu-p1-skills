#!/usr/bin/env python3
"""正文与账本的逐条对齐, 引用元数据核对 and 人工确认项.

The case asks for two things this bundle did not yet produce:

    事实与来源映射   every number, term, citation and claim traced to its source — `evidence-map.md`
                     covers claims that reached the ledger; nothing checked the prose itself
    版本与边界       what still needs a human, stated as a list

Why checking the prose matters
------------------------------
The ledger can be perfect while the paragraph beside it says something else. Two ways that
happens, both common and both invisible to a citation checker:

  * a number typed into the prose that no ledger claim accounts for — 3.2% appears in the text
    and nowhere in the evidence map, so nobody can tell where it came from;
  * a citation marker in the prose whose claim was never written down, or a claim that was
    written down and then edited out of the paragraph, leaving the ledger describing a draft
    that no longer exists.

`check_prose_ledger` compares the two in both directions and names the line. `check_library`
does the metadata half of the rubric — 作者、年份、来源 must be present and plausible, because a
reference with a missing year cannot be verified by anyone.

Stdlib only, offline.
"""
from __future__ import annotations

import re
from collections import defaultdict

# numeric `[1]`, key-based `[chen2019]` and LaTeX `\cite{key}` are all citation markers
MARKER = re.compile(r"\[([A-Za-z0-9][\w.:\-]*(?:\s*[,;–-]\s*[A-Za-z0-9][\w.:\-]*)*)\]"
                    r"|\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
NUMBER = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(%|\\%|ms|s\b|kg|mg|mL|L\b|mm|cm|km|nm|µm|um|"
                    r"Hz|kHz|MHz|GHz|eV|keV|MeV|GeV|K\b|°C|mol|samples?|rows?|subjects?|cases?)")
PLACEHOLDER = re.compile(r"\[待补[^\]]*\]|\[TODO[^\]]*\]|\bTBD\b")
AUTHOR_JUDGEMENT = re.compile(r"\b(we argue|we believe|in our view|we suspect|我们认为|我们推测)\b", re.I)
ARTIFACT = re.compile(r"\b(Table|Tab\.|Figure|Fig\.|Section|Sec\.|Algorithm|Eq\.)\s*~?\s*([A-Z]?\d+[A-Za-z]?)")


def blocks(doc: dict) -> dict:
    return doc.get("blocks") or {}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _markers(text: str) -> set[str]:
    keys: set[str] = set()
    for m in MARKER.finditer(text or ""):
        for group in (1, 2):
            if not m.group(group):
                continue
            for part in re.split(r"[,;\s]+", m.group(group)):
                part = part.strip().strip("[]")
                if not part:
                    continue
                if re.fullmatch(r"(table|tab|fig|figure|section|sec|eq|equation|algorithm)\s*\d*",
                                part, re.I):
                    continue          # an artefact reference, not a citation
                keys.add(part)
    return keys


CONTENT_STOP = {"the", "and", "for", "with", "that", "this", "from", "under", "their", "than",
                 "when", "below", "above", "both", "only", "into", "does", "not", "are", "was",
                 "its", "our", "can", "may", "has", "have", "been", "which", "while", "such"}


def _present(claim_text: str, prose: str) -> bool:
    """Is this claim carried by the paragraph?

    Rewording is normal — an exact substring test would flag every legitimate draft — so a claim
    counts as present when most of its content words occur in the prose. A claim whose nouns and
    numbers are gone really was edited out.
    """
    words = [w for w in re.findall(r"[A-Za-z\u4e00-\u9fff][\w\u4e00-\u9fff-]{2,}", claim_text.lower())
             if w not in CONTENT_STOP]
    if not words:
        return True
    return sum(1 for w in words if w in prose) / len(words) >= 0.5


def _numbers(text: str) -> list[tuple[str, int]]:
    """Numbers with a unit, plus their offset, so a position can be named."""
    return [(m.group(0).strip(), m.start()) for m in NUMBER.finditer(text or "")]


def check_prose_ledger(doc: dict) -> list[dict]:
    """The paragraph and the ledger must describe the same sentences."""
    issues: list[dict] = []
    for name, block in blocks(doc).items():
        prose = str(block.get("text") or "")
        claims = block.get("claims") or []
        if not prose:
            continue

        # 1. a number in the prose that no ledger entry accounts for; for a block whose ledger is
        #    a list of items or group notes, those count as the record too
        ledger_parts = [_norm(c.get("text", "")) + " " + _norm(c.get("quote", "")) for c in claims]
        for item in block.get("items") or []:
            ledger_parts.append(_norm(item.get("text", "")))
        for group in block.get("groups") or []:
            for note in group.get("notes") or []:
                ledger_parts += [_norm(note.get(k, "")) for k in
                                 ("conclusion", "condition", "limitation")]
        ledger_text = " ".join(ledger_parts)
        for value, _ in _numbers(prose):
            if _norm(value) not in ledger_text:
                issues.append(issue("warning", name, "number_not_ledgered",
                                    f"'{value}' appears in the prose but in no claim of this block, "
                                    "so its source cannot be traced",
                                    {"number": value}))

        # 2. a marker in the prose with no claim behind it
        prose_markers = _markers(prose)
        claim_markers = {k for c in claims for k in (c.get("cites") or [])}
        for key in sorted(prose_markers - claim_markers):
            issues.append(issue("warning", name, "marker_without_claim",
                                f"citation '{key}' is used in the prose but no claim in this block "
                                "carries it; either add the claim or drop the marker",
                                {"key": key}))

        # 3. a claim that was edited out of the prose, or never written
        for claim in claims:
            text = _norm(claim.get("text") or "")
            if not text:
                continue
            if not _present(text, _norm(prose)):
                issues.append(issue("warning", name, "claim_not_rendered",
                                    f"claim '{claim.get('id')}' is in the ledger but most of its "
                                    "content does not appear in the prose; the ledger describes a "
                                    "sentence the paragraph no longer contains",
                                    {"claim": claim.get("id")}))

        # 4. a claim citing something the prose never marks
        for claim in claims:
            for key in (claim.get("cites") or []):
                if key and key not in prose_markers and claim.get("evidence_type") != "author_judgment":
                    issues.append(issue("info", name, "claim_cite_not_in_prose",
                                        f"claim '{claim.get('id')}' cites '{key}' but the prose has no "
                                        "marker for it; the reader cannot find the source",
                                        {"claim": claim.get("id"), "key": key}))

        # 5. placeholders are honest, but they must be reported, not left to look finished
        for m in PLACEHOLDER.finditer(prose):
            issues.append(issue("warning", name, "unresolved_placeholder",
                                f"the prose still contains '{m.group(0)}'; the section is not "
                                "finished and must say so in result.json",
                                {"placeholder": m.group(0)}))

        if AUTHOR_JUDGEMENT.search(prose) and not any(
                c.get("evidence_type") == "author_judgment" for c in claims):
            issues.append(issue("warning", name, "judgement_phrase_without_claim",
                                "the prose marks a judgement ('we argue' / '我们认为') but no claim "
                                "is recorded as author_judgment"))
    return issues


def _style(text: str) -> str:
    """Which citation convention a block uses: latex \\cite, numeric [1], or key [chen2019]."""
    if re.search(r"\\cite", text or ""):
        return "latex"
    if re.search(r"\[\d+\]", text or ""):
        return "numeric"
    if re.search(r"\[[A-Za-z][\w.:-]*\]", text or ""):
        return "keyed"
    return "none"


def check_library(library: list[dict], doc: dict) -> list[dict]:
    """引用元数据: authors, year and venue must exist and be plausible."""
    issues: list[dict] = []
    seen: dict[str, int] = defaultdict(int)
    for entry in library:
        key = str(entry.get("key") or entry.get("id") or "")
        seen[key] += 1
        if not key:
            issues.append(issue("error", "library", "library_entry_without_key",
                                "a library entry has no key, so nothing can cite it"))
            continue
        authors = entry.get("authors") or entry.get("author")
        if not authors:
            issues.append(issue("warning", key, "metadata_missing_authors",
                                f"'{key}' has no authors; a reader cannot verify the citation"))
        year = entry.get("year")
        if year in (None, ""):
            issues.append(issue("warning", key, "metadata_missing_year",
                                f"'{key}' has no year; recency and priority claims cannot be checked"))
        else:
            text = str(year)
            if not re.fullmatch(r"(19|20)\d{2}", text):
                issues.append(issue("warning", key, "metadata_year_not_a_year",
                                    f"'{key}' has year '{text}', which is not a four-digit year"))
            elif int(text) > 2100:
                issues.append(issue("warning", key, "metadata_year_in_future",
                                    f"'{key}' has year {text}; check the entry"))
        if not (entry.get("venue") or entry.get("journal") or entry.get("booktitle")
                or entry.get("publisher") or entry.get("arxiv")):
            issues.append(issue("info", key, "metadata_missing_venue",
                                f"'{key}' has no venue; fine for preprints, worth confirming"))
    for key, count in seen.items():
        if count > 1:
            issues.append(issue("error", key, "duplicate_library_key",
                                f"'{key}' appears {count} times in the library; the bibliography will "
                                "not resolve deterministically"))
    styles = {_style(str(b.get("text") or "")) for b in blocks(doc).values()} - {"none"}
    if len(styles) > 1:
        issues.append(issue("warning", "document", "citation_style_mixed",
                            f"the prose mixes citation styles {sorted(styles)}; pick the style the "
                            "target template uses"))
    return issues


def check_artifact_mentions(doc: dict) -> list[dict]:
    """对得上: an artefact named in the prose should be one the paper actually has."""
    issues: list[dict] = []
    available = [str(a).lower() for a in (doc.get("available_artifacts") or [])]
    if not available:
        return issues
    for name, block in blocks(doc).items():
        for m in ARTIFACT.finditer(str(block.get("text") or "")):
            label = f"{m.group(1).lower().rstrip('.')} {m.group(2)}".replace("figure", "fig")
            hit = any(label.split()[0] in a and m.group(2) in a for a in available)
            if not hit:
                issues.append(issue("warning", name, "prose_artifact_not_available",
                                    f"the prose names '{m.group(0)}' but it is not in "
                                    "available_artifacts; a reference to a table that does not exist "
                                    "is the fastest way to lose a reader's trust",
                                    {"artifact": m.group(0)}))
    return issues


def trace_rows(doc: dict) -> list[dict]:
    rows: list[dict] = []
    for name, block in blocks(doc).items():
        prose = _norm(block.get("text") or "")
        prose_markers = _markers(str(block.get("text") or ""))
        for claim in block.get("claims") or []:
            head = _norm(claim.get("text") or "")
            rows.append({
                "block": name,
                "claim": claim.get("id") or "",
                "statement": str(claim.get("text") or "")[:120],
                "cites": ", ".join(claim.get("cites") or []) or "—",
                "evidence_type": claim.get("evidence_type") or "",
                "locator": claim.get("locator") or "—",
                "in_prose": ("yes" if _present(head, prose) else
                             "judgement" if claim.get("evidence_type") == "author_judgment" else "no"),
                "marker_in_prose": ("—" if not claim.get("cites") else
                                    "yes" if set(claim.get("cites") or []) <= prose_markers else "no"),
            })
    return rows


def render_trace(doc: dict) -> str:
    rows = trace_rows(doc)
    lines = ["# 正文与账本逐条对齐 / prose-to-ledger trace", "",
             f"{len(rows)} claim(s). `in prose` says whether the ledger wording actually occurs in "
             "the paragraph; `marker` says whether the citation appears there too. A claim with "
             "`no` in either column is a draft and a record that disagree.", "",
             "| block | claim | statement | cites | type | locator | in prose | marker |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        statement = row["statement"].replace("|", "\\|")
        lines.append(f"| {row['block']} | {row['claim']} | {statement} | {row['cites']} | "
                     f"{row['evidence_type']} | {row['locator']} | {row['in_prose']} | "
                     f"{row['marker_in_prose']} |")
    return "\n".join(lines) + "\n"


def human_review(doc: dict, issues: list[dict]) -> str:
    doubts = [c for b in blocks(doc).values() for c in (b.get("claims") or [])
              if c.get("evidence_type") == "author_judgment"]
    placeholders = [m.group(0) for b in blocks(doc).values()
                    for m in PLACEHOLDER.finditer(str(b.get("text") or ""))]
    lines = ["# Items for a human to confirm", ""]
    lines += ["## Assertions the tool cannot verify", "",
              f"{len(doubts)} claim(s) are marked `author_judgment`; they are the author's reading of "
              "the literature, not a quoted fact:", ""]
    if doubts:
        lines += ["| claim | statement |", "| --- | --- |"]
        for claim in doubts:
            lines.append(f"| {claim.get('id')} | {str(claim.get('text') or '')[:140]} |")
    else:
        lines.append("_None._")
    if placeholders:
        lines += ["", "## Unresolved placeholders", ""]
        lines += [f"- `{p}`" for p in placeholders]
    pending = [i for i in issues if i["severity"] in {"error", "warning"}]
    if pending:
        lines += ["", "## Open findings", "", "| severity | where | code | message |",
                  "| --- | --- | --- | --- |"]
        for i in pending[:40]:
            lines.append(f"| {i['severity']} | `{i.get('owner')}` | `{i['code']}` | {i['message']} |")
    lines += ["", "## What still needs a decision", "",
              "- the grouping of related work (which works share a family) — an editorial choice;",
              "- the wording of the research gap — checked for derivation, not for taste;",
              "- whether each contribution is worth claiming — checked for evidence, not for merit."]
    return "\n".join(lines) + "\n"


def evidence_index(doc: dict) -> dict:
    rows = trace_rows(doc)
    return {
        "立得住 / background": {
            "blocks": len(blocks(doc)),
            "background_claims": len((blocks(doc).get("background") or {}).get("claims") or []),
            "where": "introduction.md §Background; trace.md › claims of block background"},
        "分得清 / grouping": {
            "groups": len((blocks(doc).get("related_work") or {}).get("groups") or []),
            "notes_per_work": sum(len(g.get("notes") or [])
                                  for g in (blocks(doc).get("related_work") or {}).get("groups") or []),
            "where": "introduction.md related-work comparison table"},
        "说得实 / gap and assertions": {
            "gap_derived_from": len((blocks(doc).get("gap") or {}).get("derived_from") or []),
            "author_judgments": sum(1 for r in rows if r["evidence_type"] == "author_judgment"),
            "where": "introduction.md §Gap; human-review.md"},
        "对得上 / contributions and citations": {
            "contributions": len((blocks(doc).get("contributions") or {}).get("items") or []),
            "claims_in_prose": sum(1 for r in rows if r["in_prose"] == "yes"),
            "claims_traced": len(rows),
            "where": "introduction.md contribution table; trace.md"},
    }


def check_all(doc: dict, library: list[dict]) -> list[dict]:
    return check_prose_ledger(doc) + check_library(library, doc) + check_artifact_mentions(doc)


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    doc = {
        "blocks": {
            "background": {
                "text": "Kernel methods become unstable below 30 cases [1], where 3.2% of runs diverge.",
                "claims": [{"id": "b1", "text": "Kernel methods become unstable below 30 cases",
                            "cites": ["1"], "evidence_type": "direct",
                            "locator": "Sec. 2", "quote": "unstable for n < 30"}]},
            "gap": {"text": "We argue the small-sample regime matters most.",
                    "claims": [{"id": "g1", "text": "the small-sample regime matters most",
                                "cites": [], "evidence_type": "author_judgment"}],
                    "derived_from": ["1"]},
        },
        "available_artifacts": ["Table 1"],
    }
    library = [{"key": "1", "authors": "A. Author", "year": "2020", "venue": "J. X"},
               {"key": "2", "title": "no metadata"}]
    for i in check_all(doc, library):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
    print()
    print(render_trace(doc))