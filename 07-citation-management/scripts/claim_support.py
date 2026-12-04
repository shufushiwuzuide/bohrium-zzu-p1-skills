#!/usr/bin/env python3
"""Sentence-level citation placement and claim–reference matching.

The 写作04 rubric asks four things. `citations.py` already covers two of them mechanically
(numbering continuity, duplicate merging). The other two live at sentence level, which the
old checker could not see at all:

    挂得对 — 引用是否插到了真正需要来源支撑的那句话、那个位置，
             而不是整段末尾或图表注附近
    对得上 — 正文论断与所引文献的主题和结论是否真的匹配，能否逐句说清

So this module splits the manuscript into sentences *with offsets*, works out which sentence
each marker sits in, and then reports:

  * 段末堆引 — one marker serving several claim sentences at the end of a paragraph;
  * 无源论断 — a numeric/comparative/causal claim with no citation at all;
  * 引用无数值 — a citation on a sentence that makes no claim (possible misfire);
  * 论断与文献无共同主题词 — the cited entry shares no content word with the claim;
  * 条目可疑 — metadata that cannot be right (future year, reversed pages, DOI/publisher
    prefix clash), which is the offline signal available for a fabricated entry.

Chinese claims are compared by character bigrams, so 中文 titles work without a tokeniser.

Stdlib only, offline. Everything it emits is a *warning* with the sentence text and the
matched tokens: this module never rewrites the manuscript.
"""
from __future__ import annotations

import re
import unicodedata

# ------------------------------------------------------------------ sentence split
ABBREV = {"e.g", "i.e", "et al", "vs", "fig", "figs", "eq", "ref", "no", "vol", "pp",
          "dr", "prof", "approx", "cf", "al", "resp", "sec", "tab", "suppl"}
BOUNDARY = re.compile(r"(?<=[.!?。！？；;])\s+|(?<=[。！？])")


def sentences(text: str) -> list[dict]:
    """Split into sentences, keeping absolute offsets so a marker can be located."""
    spans, start = [], 0
    for m in re.finditer(r"[.!?。！？]+(?=\s|$)|[。！？]", text):
        end = m.end()
        nxt = text[end:end + 12]
        chunk = text[start:end]
        tail = re.search(r"([A-Za-z][A-Za-z.]*)$", chunk.strip())
        if tail and tail.group(1).lower().rstrip(".") in ABBREV:
            continue
        if nxt[:1].isdigit() and chunk.strip().endswith("."):
            continue  # 1.5, Fig. 3 style
        spans.append({"start": start, "end": end, "text": text[start:end].strip()})
        start = end
    if start < len(text) and text[start:].strip():
        spans.append({"start": start, "end": len(text), "text": text[start:].strip()})
    return [s for s in spans if s["text"]]


def paragraphs(text: str) -> list[dict]:
    """Paragraph id, span and the sentence list inside it."""
    out, pos = [], 0
    for i, block in enumerate(re.split(r"\n\s*\n", text)):
        lead = len(block) - len(block.lstrip())
        start = pos
        pos += len(block) + 2  # the blank line the split removed
        sents = sentences(block)
        for s in sents:  # make sentence offsets absolute
            s["start"] += start
            s["end"] += start
        out.append({"id": f"p{i + 1:03d}", "text": block.strip(), "sentences": sents})
    return out


# ---------------------------------------------------------------------- tokens
STOP = set("""a an the of in on at to for from by with and or but not no than that this these
those is are was were be been being as it its their there here we our they them he she his her
has have had do does did can could may might must should would will shall also more most less
least such same other into over under between among within without about after before during
using used use shows show showed report reports reported found find results result study studies
paper article data value values method methods approach approaches based however therefore thus
which who whom whose what when where why how all any both each few many some only own very
compared comparison compared versus vs table figure fig eq equation section ref reference
significant significantly increase increased decrease decreased higher lower effect effects
""".split())
CJK = re.compile(r"[\u3400-\u9fff]")


def tokens(text: str) -> set[str]:
    """Latin content words plus CJK character bigrams — enough for shared-topic detection."""
    text = unicodedata.normalize("NFKC", text or "")
    latin = {w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text.lower())
             if w not in STOP}
    cjk_runs = re.findall(r"[\u3400-\u9fff]{2,}", text)
    bigrams: set[str] = set()
    for run in cjk_runs:
        bigrams |= {run[i:i + 2] for i in range(len(run) - 1)}
    # single CJK characters are too common to be evidence
    return latin | bigrams


# ------------------------------------------------------------------ claim cues
CLAIM_CUES = {
    "numeric": re.compile(r"\d+(?:\.\d+)?\s*(?:%|‰|％|°c|°|mg|ml|kg|mm|cm|nm|µm|μm|hz|khz|mhz|ghz|"
                          r"ev|mev|kev|k|fold|times|x)(?![a-z])|"
                          r"\d+(?:\.\d+)?\s*(?:倍|次|例|份|个)", re.I),
    "comparative": re.compile(r"\b(?:outperform\w*|better than|superior to|higher than|"
                              r"lower than|greater than|exceed\w*|improve\w*|reduce\w*|"
                              r"increase\w*|decrease\w*|significant\w*)\b|"
                              r"(?:优于|高于|低于|显著|提升|降低|改善|增强|减弱)", re.I),
    "causal": re.compile(r"\b(?:because|causes?|caused|leads? to|led to|results? in|due to|"
                         r"driven by|attribut\w+ to|associated with|correlat\w+ with)\b|"
                         r"(?:导致|引起|使得|归因于|相关|取决于)", re.I),
    "absolute": re.compile(r"\b(?:proves?|demonstrates? that all|never|always|first ever|"
                           r"the only|guarantee\w*)\b|(?:证明|首次|唯一|必然)", re.I),
}


def claim_kinds(sentence: str) -> list[str]:
    return [k for k, rx in CLAIM_CUES.items() if rx.search(sentence)]


def looks_like_claim(sentence: str) -> bool:
    kinds = claim_kinds(sentence)
    return bool(kinds)


# ------------------------------------------------------- marker → sentence map
MARKER = re.compile(r"\[(\d+(?:\s*[,–—-]\s*\d+)*)\]|\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^}]*)\}"
                    r"|\(([A-Z][A-Za-z'’\-]+)(?:\s+et\s+al\.)?,?\s+(\d{4})[a-z]?\)")

REF_HEADING = re.compile(r"(?m)^\s*(?:#+\s*)?(?:references|bibliography|reference list|参考文献)\s*$", re.I)


def reference_section_offset(text: str) -> int:
    """Offset where the reference list starts; markers after it are list numbers, not citations."""
    m = REF_HEADING.search(text)
    return m.start() if m else len(text)


def occurrences_with_sentences(text: str, mapping: dict) -> list[dict]:
    """Attach each scan occurrence to the sentence that contains its offset.

    Occurrences inside the reference list are dropped: `[1]` at the start of a bibliography
    line is a list number, and treating it as an in-text marker produced phantom "citation on
    a non-claim sentence" and "no shared term" findings.
    """
    body_end = reference_section_offset(text)
    spans = [s for p in paragraphs(text) for s in p["sentences"]]
    out = []
    for occ in mapping.get("occurrences", []):
        off = occ.get("offset")
        if isinstance(off, int) and off >= body_end:
            continue
        host = None
        for s in spans:
            if s["start"] <= off < s["end"]:
                host = s
                break
        out.append({**occ, "sentence": host["text"] if host else "",
                    "sentence_start": host["start"] if host else off,
                    "sentence_end": host["end"] if host else off})
    return out


def resolve_keys(mapping: dict, library: list[dict]) -> list[dict]:
    """Turn numeric markers into library keys so matching can use the entry."""
    by_number = {i: e for i, e in enumerate(library, start=1)}
    out = []
    for occ in mapping.get("occurrences", []):
        key = occ.get("key")
        if not key and occ.get("number"):
            key = (by_number.get(occ["number"]) or {}).get("key")
        out.append({**occ, "key": key})
    return out


# ------------------------------------------------------------------- checks
def check_placement(text: str, mapping: dict, library: list[dict]) -> list[dict]:
    """挂得对 — is the marker on the sentence that needs it?"""
    issues: list[dict] = []
    keyed = resolve_keys(mapping, library)
    occ_list = occurrences_with_sentences(text, {"occurrences": keyed})
    cited_starts = {o["sentence_start"] for o in occ_list}

    for para in paragraphs(text):
        sents = para["sentences"]
        if not sents:
            continue
        if sents[0]["start"] >= reference_section_offset(text):
            continue  # never audit the bibliography itself as prose
        claims = [s for s in sents if looks_like_claim(s["text"])]
        # 段末堆引: the only marker sits in the last sentence but earlier sentences claim too
        cited_in_para = [s for s in sents if s["start"] in cited_starts]
        if cited_in_para and claims:
            last = sents[-1]
            uncited_claims = [s for s in claims
                              if s["start"] not in cited_starts and s is not last]
            if len(cited_in_para) == 1 and cited_in_para[0] is last and len(uncited_claims) >= 1:
                issues.append(issue(
                    "warning", f"{para['id']}:{_label(last, sents)}", "citation_lumped_at_paragraph_end",
                    "The only marker sits on the paragraph's last sentence while earlier sentences "
                    "make claims too; each claim needs its own source, or the marker must move to the "
                    "sentence it supports",
                    {"claim_sentences_without_citation": [s["text"][:70] for s in uncited_claims]}))
        # 无源论断
        for s in sents:
            if s["start"] in cited_starts or not looks_like_claim(s["text"]):
                continue
            kinds = claim_kinds(s["text"])
            severity = "warning" if kinds else "info"
            issues.append(issue(severity, f"{para['id']}:{_label(s, sents)}", "claim_without_citation",
                                f"Claim sentence ({', '.join(kinds)}) has no citation on it",
                                {"sentence": s["text"][:140]}))

    # 引用无数值: a marker on a sentence with no claim cue at all
    for o in occ_list:
        if o["sentence"] and not looks_like_claim(o["sentence"]):
            issues.append(issue("info", f"{o.get('number') or o.get('key')}", "citation_on_non_claim_sentence",
                                "Marker is attached to a sentence with no numeric, comparative or causal "
                                "claim; confirm the source belongs here and not on the next sentence",
                                {"marker": o.get("marker"), "sentence": o["sentence"][:140]}))
    return issues


def _label(sentence: dict, sents: list[dict]) -> str:
    return f"s{sents.index(sentence) + 1:02d}"


def check_claim_match(text: str, mapping: dict, library: list[dict], min_overlap: int = 1) -> list[dict]:
    """对得上 — does the cited entry share any topic with the claim it supports?"""
    issues: list[dict] = []
    by_key = {e.get("key"): e for e in library}
    keyed = resolve_keys(mapping, library)
    occ_list = occurrences_with_sentences(text, {"occurrences": keyed})

    seen: set[tuple[str, str]] = set()
    for o in occ_list:
        key = o.get("key")
        entry = by_key.get(key)
        claim = o.get("sentence") or ""
        if not entry or not claim:
            continue
        # Two library records of one work must not be reported twice for the same claim
        try:
            from dedupe import canonical_title
        except ImportError:
            from .dedupe import canonical_title
        signature = (canonical_title(str(entry.get("title") or "")) or key, claim[:80])
        if signature in seen:
            continue
        seen.add(signature)
        entry_text = " ".join(str(entry.get(f) or "") for f in
                              ("title", "journal", "keywords", "abstract"))
        ct, et = tokens(claim), tokens(entry_text)
        shared = ct & et
        if len(shared) < min_overlap:
            issues.append(issue("warning", key, "claim_citation_no_shared_term",
                                "Cited entry and the claim it supports share no content word; "
                                "either the marker is on the wrong sentence or the entry is wrong",
                                {"claim": claim[:140],
                                 "entry_title": str(entry.get("title"))[:140]}))
        elif len(ct) >= 6 and len(shared) / len(ct) < 0.12:
            issues.append(issue("info", key, "claim_citation_weak_overlap",
                                "Only a small part of the claim's vocabulary appears in the entry; "
                                "check that the sentence's specific assertion is in the cited work",
                                {"shared": sorted(shared)[:8], "claim": claim[:120]}))
    return issues


def check_entry_plausibility(library: list[dict], current_year: int = 2026) -> list[dict]:
    """条目可疑 — the only offline signal for a fabricated or mis-typed entry."""
    issues: list[dict] = []
    for e in library:
        k = e.get("key")
        year = str(e.get("year") or "")
        if year.isdigit() and int(year) > current_year:
            issues.append(issue("error", k, "year_in_future",
                                f"year {year} is later than the current year — a fabricated or "
                                "mistyped entry", {"year": year}))
        pages = str(e.get("pages") or "")
        m = re.match(r"^(\d+)\s*[–—-]\s*(\d+)$", pages.strip())
        if m and int(m.group(1)) > int(m.group(2)):
            issues.append(issue("error", k, "page_range_reversed",
                                f"page range '{pages}' runs backwards"))
        vol, issue_no = str(e.get("volume") or ""), str(e.get("issue") or "")
        if vol and not re.match(r"^[A-Za-z]?\d+$", vol):
            issues.append(issue("warning", k, "volume_not_numeric",
                                f"volume '{vol}' is not a plain volume number"))
        doi = str(e.get("doi") or "").strip()
        if doi and " " in doi:
            issues.append(issue("error", k, "doi_contains_space", "DOI contains whitespace"))
        if doi.lower().startswith("10.5555") or "example" in doi.lower() or "placeholder" in doi.lower():
            issues.append(issue("warning", k, "doi_placeholder",
                                "DOI belongs to a placeholder prefix; it cannot be a real paper"))
        title = str(e.get("title") or "")
        if title and len(title) < 12:
            issues.append(issue("warning", k, "title_too_short",
                                f"title '{title}' is too short to identify a work"))
        if title and re.search(r"\bet al\b|\.\.\.|TODO|lorem ipsum|xxx+", title, re.I):
            issues.append(issue("error", k, "title_placeholder",
                                "title contains a placeholder string"))
        authors = e.get("authors") or []
        for a in authors:
            if re.search(r"\bet al\b|and others|^unknown", str(a), re.I):
                issues.append(issue("warning", k, "author_placeholder",
                                    f"author '{a}' is not a person"))
    return issues


def check_all(text: str, mapping: dict, library: list[dict]) -> list[dict]:
    return (check_placement(text, mapping, library)
            + check_claim_match(text, mapping, library)
            + check_entry_plausibility(library))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    man = (
        "Prior work reported a 12% gain [1].\n\n"
        "The catalyst lowers the activation energy by 0.3 eV. It also improves selectivity "
        "to 98% under 300 °C, which no earlier study achieved [2].\n\n"
        "This review is organised as follows.\n"
    )
    library = [
        {"key": "a", "title": "A 12% gain in yield for the same reaction", "year": "2020"},
        {"key": "b", "title": "Unrelated work on medieval poetry", "year": "2021"},
    ]
    mapping = {"occurrences": [
        {"kind": "numeric", "marker": "[1]", "number": 1, "key": "a", "offset": man.index("[1]")},
        {"kind": "numeric", "marker": "[2]", "number": 2, "key": "b", "offset": man.index("[2]")},
    ]}
    for i in check_all(man, mapping, library):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
