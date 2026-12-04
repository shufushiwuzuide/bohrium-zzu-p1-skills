#!/usr/bin/env python3
"""Renumber, deduplicate, reformat and cross-check citations in a manuscript.

Stdlib only. No network: nothing here can verify that a DOI resolves, so unresolved
metadata is reported rather than guessed.

Commands
  parse   refs.bib|refs.json --out work/library.json
  scan    manuscript.md --library work/library.json --out work/citations.json
  apply   manuscript.md --map work/citations.json --library work/library.json
          --style gbt7714|apa|numeric --outdir /app/output
  check   manuscript.md --map work/citations.json --library work/library.json
          --out work/qa.json
  selftest
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

SCHEMA = "citation-map/v1"

NUM_MARK = re.compile(r"\[(\d+(?:\s*[,–—-]\s*\d+)*)\]")
CITE_CMD = re.compile(r"\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^}]*)\}")
AUTHOR_YEAR = re.compile(r"\(([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?,?\s+(\d{4})[a-z]?\)")
STORIES = {"gbt7714", "apa", "numeric"}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip()


def key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKD", text or "").lower())


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# ------------------------------------------------------------------- library
BIB_FIELD = re.compile(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|\d+)")


def split_bib_entries(text: str) -> list[tuple[str, str, str]]:
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        start = m.end()
        depth, i = 1, start
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        entries.append((m.group(1).lower(), m.group(2).strip(), text[start:i - 1]))
    return entries


def parse_bib(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    out = []
    for kind, citekey, body in split_bib_entries(text):
        fields = {}
        for fm in BIB_FIELD.finditer(body):
            name = fm.group(1).lower()
            value = fm.group(2).strip()
            if value.startswith("{") and value.endswith("}"):
                value = value[1:-1]
            elif value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            fields[name] = norm(value.replace("{", "").replace("}", ""))
        out.append({
            "key": citekey, "type": kind,
            "title": fields.get("title", ""),
            "authors": [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()],
            "year": fields.get("year", ""), "journal": fields.get("journal") or fields.get("booktitle", ""),
            "volume": fields.get("volume", ""), "issue": fields.get("number", ""),
            "pages": fields.get("pages", ""), "doi": fields.get("doi", ""),
            "publisher": fields.get("publisher", ""), "url": fields.get("url", ""),
            "language": fields.get("language", ""),
        })
    return out


def cmd_parse(args) -> int:
    path = Path(args.refs)
    warnings: list[str] = []
    fmt = path.suffix.lower().lstrip(".")
    if path.suffix.lower() == ".bib":
        entries = parse_bib(path)
    elif path.suffix.lower() in (".ris", ".enw", ".endnote", ".nbib", ".medline", ".txt", ".utf8"):
        # RIS / EndNote / PubMed NBIB / CNKI tagged export — parsed by refparse.py
        try:
            from refparse import parse_any
        except ImportError:
            from .refparse import parse_any
        parsed = parse_any(path)
        entries, warnings, fmt = parsed["entries"], parsed["warnings"], parsed["format"]
    else:
        data = read_json(path)
        entries = data.get("references", data) if isinstance(data, dict) else data
    for i, e in enumerate(entries, start=1):
        e.setdefault("key", f"ref{i}")
    write_json(args.out, {"entries": entries, "source": path.name,
                          "format": fmt, "parse_warnings": warnings})
    print(json.dumps({"out": args.out, "entries": len(entries), "format": fmt,
                      "parse_warnings": len(warnings)}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------- scan
def expand(marker: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", marker.strip("[]")):
        if re.match(r"^\d+\s*[–—-]\s*\d+$", part):
            a, b = re.split(r"\s*[–—-]\s*", part)
            nums.extend(range(int(a), int(b) + 1))
        elif part.strip().isdigit():
            nums.append(int(part))
    return nums


def scan(manuscript: str, library: list[dict]) -> dict:
    by_number = {i: e for i, e in enumerate(library, start=1)}
    by_key = {e.get("key"): e for e in library}
    occurrences, unresolved = [], []

    for m in NUM_MARK.finditer(manuscript):
        for n in expand(m.group(0)):
            entry = by_number.get(n)
            if entry is None:
                unresolved.append({"marker": m.group(0), "reason": f"no reference #{n} in the library"})
            occurrences.append({"kind": "numeric", "marker": m.group(0), "number": n,
                                "key": entry.get("key") if entry else None, "offset": m.start()})

    for m in CITE_CMD.finditer(manuscript):
        for citekey in [k.strip() for k in m.group(1).split(",") if k.strip()]:
            entry = by_key.get(citekey)
            if entry is None:
                unresolved.append({"marker": m.group(0), "reason": f"cite key '{citekey}' not in the library"})
            occurrences.append({"kind": "latex", "marker": m.group(0), "key": citekey, "offset": m.start()})

    for m in AUTHOR_YEAR.finditer(manuscript):
        surname, year = m.group(1), m.group(2)
        match = next((e for e in library
                      if year == str(e.get("year")) and e.get("authors")
                      and surname.lower() in e["authors"][0].lower()), None)
        if match is None:
            unresolved.append({"marker": m.group(0), "reason": "no library entry matches author+year"})
        occurrences.append({"kind": "author-year", "marker": m.group(0),
                            "key": match.get("key") if match else None, "offset": m.start()})

    order: list[str] = []
    for occ in sorted(occurrences, key=lambda o: o["offset"]):
        k = occ.get("key")
        if k and k not in order:
            order.append(k)
    renumbered = {k: i for i, k in enumerate(order, start=1)}

    return {
        "schema": SCHEMA,
        "occurrences": occurrences,
        "unresolved": unresolved,
        "order": order,
        "renumbered": renumbered,
        "uncited": [e.get("key") for e in library if e.get("key") not in order],
    }


def cmd_scan(args) -> int:
    library = read_json(args.library)["entries"]
    manuscript = Path(args.manuscript).read_text(encoding="utf-8-sig")
    result = scan(manuscript, library)
    result["manuscript"] = args.manuscript
    result["library"] = args.library
    write_json(args.out, result)
    print(json.dumps({"out": args.out, "occurrences": len(result["occurrences"]),
                      "renumbered": len(result["renumbered"]),
                      "uncited": len(result["uncited"]),
                      "unresolved": len(result["unresolved"])}, ensure_ascii=False))
    return 0 if not result["unresolved"] else 1


# ------------------------------------------------------------------- dedupe
def duplicates(library: list[dict]) -> list[dict]:
    """Explainable duplicate decisions, including preprint/published version pairs."""
    try:
        from dedupe import same_work_evidence
    except ImportError:
        from .dedupe import same_work_evidence

    groups: list[dict] = []
    handled: set[tuple[str, str]] = set()
    for i, left in enumerate(library):
        for right in library[i + 1:]:
            pair = (str(left.get("key")), str(right.get("key")))
            if pair in handled:
                continue
            handled.add(pair)
            verdict = same_work_evidence(left, right)
            if verdict["verdict"] == "same":
                groups.append({"basis": "; ".join(verdict["basis"]) or "no shared field",
                               "kept": left.get("key"), "dropped": right.get("key"),
                               "reason": verdict["reason"], "verdict": "same"})
            elif verdict["verdict"] == "review":
                groups.append({"basis": "; ".join(verdict["basis"]),
                               "kept": left.get("key"), "dropped": right.get("key"),
                               "reason": verdict["reason"], "verdict": "review"})
    return groups


# ------------------------------------------------------------------ checking
def check(manuscript: str, mapping: dict, library: list[dict]) -> list[dict]:
    issues: list[dict] = []
    by_key = {e.get("key"): e for e in library}

    for occ in mapping.get("occurrences", []):
        if not occ.get("key"):
            issues.append(issue("error", occ.get("marker"), "unresolved_citation",
                                "In-text marker matches no library entry"))
    for key in mapping.get("uncited", []):
        issues.append(issue("warning", key, "uncited_entry",
                            "Library entry is never cited in the text"))

    for e in library:
        k = e.get("key")
        for field in ("title", "authors", "year"):
            value = e.get(field)
            if not value or (isinstance(value, list) and not value):
                issues.append(issue("error", k, f"missing_{field}", f"Reference lacks {field}"))
        if not (e.get("doi") or e.get("url")):
            issues.append(issue("warning", k, "no_identifier",
                                "No DOI/URL: the entry cannot be verified by a reader"))
        if e.get("year") and not re.match(r"^\d{4}$", str(e["year"])):
            issues.append(issue("error", k, "invalid_year", f"year '{e['year']}' is not a 4-digit year"))
        if e.get("doi") and not re.match(r"^10\.\d{4,9}/\S+$", str(e["doi"]).strip()):
            issues.append(issue("warning", k, "doi_malformed", "DOI does not look like 10.x/..."))

    for dup in duplicates(library):
        severity = "warning" if dup.get("verdict") == "same" else "info"
        issues.append(issue(severity, dup.get("dropped"), "duplicate_reference",
                            f"Merged into {dup['kept']} by {dup['basis']}: {dup.get('reason','')}",
                            {"kept": dup["kept"], "basis": dup["basis"], "verdict": dup.get("verdict")}))

    numbers = sorted({o["number"] for o in mapping.get("occurrences", []) if o.get("number")})
    if numbers:
        expected = list(range(1, len(numbers) + 1))
        if numbers != expected:
            issues.append(issue("error", "numbering", "numbering_not_continuous",
                                "In-text numbers are not 1..N without gaps", {"found": numbers[:20]}))

    # every in-text number must have a printed reference-list anchor in the manuscript
    list_section = re.search(r"(?:^|\n)\s*(?:#+\s*)?(references|bibliography|参考文献)\s*\n(.*)$",
                             manuscript, re.I | re.S)
    if not list_section:
        issues.append(issue("warning", "references", "no_reference_section",
                            "Manuscript has no reference list section to compare against"))
    else:
        listed = [int(m.group(1)) for m in re.finditer(r"(?m)^\s*\[?(\d+)[\].]\s+\S", list_section.group(2))]
        if listed and listed != list(range(1, len(listed) + 1)):
            issues.append(issue("error", "references", "list_numbering_broken",
                                "Reference list numbering has gaps or is out of order",
                                {"found": listed[:20]}))
        missing = sorted(set(numbers) - set(listed)) if listed else []
        if missing:
            issues.append(issue("error", "references", "marker_without_list_entry",
                                "In-text markers have no reference-list entry", missing))
        extra = sorted(set(listed) - set(numbers)) if numbers else []
        if extra:
            issues.append(issue("warning", "references", "list_entry_never_cited",
                                "Reference-list entries are never cited", extra))

    # 挂得对 / 对得上: sentence-level placement, claim–reference match, entry plausibility
    try:
        from claim_support import check_all as claim_check
    except ImportError:
        from .claim_support import check_all as claim_check
    existing = {(i.get("owner"), i.get("code")) for i in issues}
    for extra_issue in claim_check(manuscript, mapping, library):
        if (extra_issue.get("owner"), extra_issue.get("code")) not in existing:
            issues.append(extra_issue)
    return issues


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def counts(issues):
    by = {}
    for i in issues:
        by[i["code"]] = by.get(i["code"], 0) + 1
    return {"errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues), "by_code": by}


# ------------------------------------------------------------------ formatting
def fmt_authors_gbt(authors: list[str], limit: int = 3) -> str:
    cleaned = [a.replace(" and ", ", ") for a in authors]
    if len(cleaned) > limit:
        return ", ".join(cleaned[:limit]) + ", 等"
    return ", ".join(cleaned)


def fmt_apa_authors(authors: list[str]) -> str:
    parts = []
    for a in authors:
        bits = a.split()
        if len(bits) >= 2:
            parts.append(f"{bits[-1]}, {' '.join(b[0] + '.' for b in bits[:-1])}")
        else:
            parts.append(a)
    if len(parts) > 20:
        return ", ".join(parts[:19]) + ", ... " + parts[-1]
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + ", & " + parts[-1]
    return "".join(parts)


def format_entry(entry: dict, style: str) -> str:
    try:
        from dedupe import gbt_type_marker, punctuate_mixed, space_latin_cjk
    except ImportError:  # when imported as a package
        from .dedupe import gbt_type_marker, punctuate_mixed, space_latin_cjk

    title = entry.get("title") or "—"
    year = entry.get("year") or "n.d."
    authors = entry.get("authors") or []
    journal = entry.get("journal") or ""
    marker = gbt_type_marker(entry)
    if style == "apa":
        bits = [f"{fmt_apa_authors(authors)} ({year}).", f"{title}."]
        if journal:
            vol = entry.get("volume") or ""
            issue = f"({entry['issue']})" if entry.get("issue") else ""
            pages = entry.get("pages") or ""
            tail = f"*{journal}*"
            if vol:
                tail += f", *{vol}*{issue}"
            if pages:
                tail += f", {pages}"
            bits.append(tail + ".")
        if entry.get("doi"):
            bits.append(f"https://doi.org/{entry['doi']}")
        return space_latin_cjk(punctuate_mixed(" ".join(bits)))
    # gbt7714 / numeric
    bits = [f"{fmt_authors_gbt(authors)}. {title}[{marker}]."]
    if journal:
        tail = journal
        if entry.get("year"):
            tail += f", {entry['year']}"
        if entry.get("volume"):
            tail += f", {entry['volume']}"
        if entry.get("issue"):
            tail += f"({entry['issue']})"
        if entry.get("pages"):
            tail += f": {entry['pages']}"
        bits.append(tail + ".")
    if entry.get("doi"):
        bits.append(f"DOI: {entry['doi']}.")
    elif entry.get("url"):
        bits.append(f"{entry['url']}.")
    return space_latin_cjk(punctuate_mixed(" ".join(bits)))


def apply_style(manuscript: str, mapping: dict, library: list[dict], style: str) -> tuple[str, str]:
    by_key = {e.get("key"): e for e in library}
    renumber = mapping.get("renumbered", {})
    text = manuscript

    def replace_numeric(m):
        nums = expand(m.group(0))
        kept = []
        for n in nums:
            occ = next((o for o in mapping.get("occurrences", [])
                        if o.get("number") == n and o.get("key")), None)
            if occ:
                kept.append(renumber.get(occ["key"], n))
            else:
                kept.append(n)
        kept = sorted(dict.fromkeys(kept))
        return "[" + ",".join(str(x) for x in kept) + "]"

    text = NUM_MARK.sub(replace_numeric, text)

    def replace_cite(m):
        keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
        nums = [renumber.get(k) for k in keys if renumber.get(k)]
        if not nums:
            return m.group(0)
        return "[" + ",".join(str(n) for n in nums) + "]"

    text = CITE_CMD.sub(replace_cite, text)

    body = re.split(r"\n\s*(?:#+\s*)?(?:references|bibliography|参考文献)\s*\n", text,
                    maxsplit=1, flags=re.I)[0].rstrip()
    ordered = sorted(renumber.items(), key=lambda kv: kv[1])
    lines = []
    for k, n in ordered:
        entry = by_key.get(k) or {}
        lines.append(f"[{n}] {format_entry(entry, style)}")
    bibliography = "\n".join(lines)
    rebuilt = body + "\n\n## References\n\n" + bibliography + "\n"
    return rebuilt, bibliography


def cmd_apply(args) -> int:
    manuscript = Path(args.manuscript).read_text(encoding="utf-8-sig")
    mapping = read_json(args.map)
    library = read_json(args.library)["entries"]
    style = args.style if args.style in STORIES else "numeric"
    rebuilt, bibliography = apply_style(manuscript, mapping, library, style)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "manuscript.md").write_text(rebuilt, encoding="utf-8")
    (out / "references.md").write_text(bibliography + "\n", encoding="utf-8")
    write_json(out / "citation-map.json", mapping)
    write_json(out / "library.json", {"entries": library})
    issues = check(rebuilt, mapping, library)
    stats = counts(issues)
    write_json(out / "qa.json", {"issues": issues, **stats})
    print(json.dumps({"outdir": str(out), "style": style, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_check(args) -> int:
    manuscript = Path(args.manuscript).read_text(encoding="utf-8-sig")
    mapping = read_json(args.map)
    library = read_json(args.library)["entries"]
    issues = check(manuscript, mapping, library)
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_convert(args) -> int:
    """Re-export the normalised library so a reviewer can diff it against the source export."""
    try:
        from refparse import to_bibtex, to_ris
    except ImportError:
        from .refparse import to_bibtex, to_ris
    library = read_json(args.library)["entries"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.to == "ris":
        out.write_text(to_ris(library), encoding="utf-8")
    elif args.to == "bibtex":
        out.write_text(to_bibtex(library), encoding="utf-8")
    else:
        write_json(out, {"entries": library})
    print(json.dumps({"out": str(out), "to": args.to, "entries": len(library)}, ensure_ascii=False))
    return 0


def cmd_selftest(_args) -> int:
    man = ("# Title\n\nPrior work shows an effect [1], later confirmed [2].\n\n"
           "## References\n\n[1] A. Author. Old title[J]. J, 2020.\n[2] B. Author. Other title[J]. K, 2021.\n")
    lib = [
        {"key": "a", "title": "Old title", "authors": ["A. Author"], "year": "2020", "doi": "10.1000/a"},
        {"key": "b", "title": "Other title", "authors": ["B. Author"], "year": "2021", "doi": "10.1000/b"},
    ]
    mapping = scan(man, lib)
    codes = {i["code"] for i in check(man, mapping, lib)}
    assert not ({"numbering_not_continuous", "marker_without_list_entry"} & codes), codes

    broken = man.replace("[2] B. Author", "[3] B. Author")
    codes2 = {i["code"] for i in check(broken, mapping, lib)}
    assert "marker_without_list_entry" in codes2 or "list_numbering_broken" in codes2, codes2

    unknown = man.replace("[2]", "[7]")
    mapping2 = scan(unknown, lib)
    assert mapping2["unresolved"], mapping2
    assert "unresolved_citation" in {i["code"] for i in check(unknown, mapping2, lib)}

    dupe_lib = lib + [{"key": "c", "title": "Old title", "authors": ["A. Author"], "year": "2020",
                       "doi": "10.1000/a"}]
    assert duplicates(dupe_lib), "DOI duplicate not detected"

    out, _ = apply_style(man, mapping, lib, "apa")
    assert "(2020)" in out and "https://doi.org/10.1000/a" in out, out

    # --- sentence-level placement and claim–reference matching (claim_support.py)
    try:
        from claim_support import check_all as claim_check
        from refparse import parse_cnki, parse_enw, parse_nbib, parse_ris
        from dedupe import same_work_evidence
    except ImportError:
        from .claim_support import check_all as claim_check
        from .refparse import parse_cnki, parse_enw, parse_nbib, parse_ris
        from .dedupe import same_work_evidence

    two_claims = ("# T\n\nThe catalyst lowers the barrier by 0.3 eV. It also raises selectivity "
                  "to 98% [1].\n")
    m = {"occurrences": [{"marker": "[1]", "number": 1, "key": "a",
                          "offset": two_claims.index("[1]")}]}
    codes3 = {i["code"] for i in claim_check(two_claims, m, lib)}
    assert "citation_lumped_at_paragraph_end" in codes3, codes3
    assert "claim_without_citation" in codes3, codes3

    mismatched = ("# T\n\nThe catalyst lowers the barrier by 0.3 eV [1].\n")
    m2 = {"occurrences": [{"marker": "[1]", "number": 1, "key": "a",
                           "offset": mismatched.index("[1]")}]}
    mismatch_lib = [{"key": "a", "title": "Medieval poetry and its metre", "year": "2020"}]
    codes4 = {i["code"] for i in claim_check(mismatched, m2, mismatch_lib)}
    assert "claim_citation_no_shared_term" in codes4, codes4

    future = claim_check(mismatched, m2, [{"key": "z", "title": "A plausible title here",
                                           "authors": ["A. B."], "year": "2099"}])
    assert "year_in_future" in {i["code"] for i in future}

    # --- four export formats parse to the same work (refparse.py)
    ris = ("TY  - JOUR\nAU  - Zhang, San\nTI  - A study of X\nJO  - Journal of Tests\nPY  - 2020\n"
           "VL  - 3\nSP  - 11\nEP  - 19\nDO  - 10.1000/z\nER  - \n")
    enw = "%0 Journal Article\n%A Zhang, San\n%T A study of X\n%J Journal of Tests\n%D 2020\n%R 10.1000/z\n"
    nbib = ("PMID- 9\nTI  - A study of X.\nAU  - Zhang S\nPT  - Journal Article\nDP  - 2020\n"
            "JT  - Journal of Tests\nVI  - 3\nPG  - 11-19\nLID - 10.1000/z [doi]\n")
    cnki = ("题名- X 研究\n作者- 张三\n来源- Journal of Tests\n年- 2020\n卷- 3\n"
            "页码- 11-19\nDOI- 10.1000/z\n")
    parsed = [parse_ris(ris)["entries"][0], parse_enw(enw)["entries"][0],
              parse_nbib(nbib)["entries"][0], parse_cnki(cnki)["entries"][0]]
    for e in parsed:
        assert e["doi"] == "10.1000/z", e
        assert e["title"] and e["year"] == "2020", e
    assert parsed[2]["pages"] == "11-19", parsed[2]
    assert same_work_evidence(parsed[0], parsed[1])["verdict"] == "same"
    assert same_work_evidence(parsed[0], parsed[3])["verdict"] == "same"  # identical DOI wins
    cnki_nodoi = cnki.replace("DOI- 10.1000/z\n", "")
    cn = parse_cnki(cnki_nodoi)["entries"][0]
    verdict = same_work_evidence(parsed[0], cn)
    assert verdict["verdict"] == "review", verdict
    assert "identical volume and page range" in verdict["basis"], verdict

    print("selftest: PASS (numbering, unresolved marker, DOI duplicate, APA, placement, "
          "claim mismatch, future year, RIS/EndNote/NBIB/CNKI, cross-language review)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("parse"); a.add_argument("refs"); a.add_argument("--out", required=True)
    a.set_defaults(func=cmd_parse)
    cv = sub.add_parser("convert"); cv.add_argument("library"); cv.add_argument("--to", required=True,
                        choices=["ris", "bibtex", "json"]); cv.add_argument("--out", required=True)
    cv.set_defaults(func=cmd_convert)
    s = sub.add_parser("scan"); s.add_argument("manuscript"); s.add_argument("--library", required=True)
    s.add_argument("--out", required=True); s.set_defaults(func=cmd_scan)
    x = sub.add_parser("apply"); x.add_argument("manuscript"); x.add_argument("--map", required=True)
    x.add_argument("--library", required=True); x.add_argument("--style", default="numeric")
    x.add_argument("--outdir", required=True); x.set_defaults(func=cmd_apply)
    c = sub.add_parser("check"); c.add_argument("manuscript"); c.add_argument("--map", required=True)
    c.add_argument("--library", required=True); c.add_argument("--out", required=True)
    c.set_defaults(func=cmd_check)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"citations: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())