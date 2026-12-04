#!/usr/bin/env python3
"""Parse and write bibliography formats without third-party libraries.

The rubric's 格式转换与字段补齐 direction names the formats a real manuscript arrives in:
「BibTeX、RIS、EndNote、CNKI 导出与目标规范（例如 GB/T 7714—2015、指定 APA 版本）」.
`citations.py parse` only understood BibTeX and its own JSON, so a case whose library is a
RIS or ENW export would have been unreadable.

This module normalises all of them to one entry shape and writes two back out:

    key, type, title, authors[], year, journal, volume, issue, pages, doi, url,
    publisher, abstract, keywords[], language, source_format, raw_locator

Rules that keep it honest:
  * a missing field stays empty — never inferred from a sibling field or a similar title;
  * `source_format` and `raw_locator` (line number of the record) are kept so every entry can
    be traced back to the exact record in the file the case supplied;
  * pages/issue ranges are split (`SP`/`EP`, `PG 1-9`) but never renumbered;
  * an unrecognised line is collected in `warnings`, not silently dropped.

Stdlib only, offline.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TYPE_FROM_RIS = {
    "JOUR": "article", "JFULL": "article", "EJOUR": "article", "MGZN": "article",
    "NEWS": "newspaper", "BOOK": "book", "CHAP": "inbook", "EDBOOK": "book",
    "CONF": "inproceedings", "CPAPER": "inproceedings", "THES": "phdthesis",
    "RPRT": "techreport", "STAND": "standard", "PAT": "patent", "ELEC": "online",
    "DATA": "dataset", "COMP": "software", "GEN": "misc", "UNPB": "unpublished",
}
TYPE_FROM_ENW = {
    "journal article": "article", "book": "book", "book section": "inbook",
    "conference paper": "inproceedings", "conference proceedings": "proceedings",
    "thesis": "thesis", "report": "techreport", "standard": "standard",
    "patent": "patent", "web page": "online", "dataset": "dataset",
    "generic": "misc", "magazine article": "article", "newspaper article": "newspaper",
}


def _blank(**kw) -> dict:
    entry = {"key": "", "type": "misc", "title": "", "authors": [], "year": "", "journal": "",
             "volume": "", "issue": "", "pages": "", "doi": "", "url": "", "publisher": "",
             "abstract": "", "keywords": [], "language": "", "source_format": "",
             "raw_locator": ""}
    entry.update(kw)
    for field in ("authors", "keywords"):
        if isinstance(entry.get(field), str):
            entry[field] = [x.strip() for x in re.split(r"[;；]| and ", entry[field]) if x.strip()]
    return entry


def _finish(entries: list[dict], fmt: str, warnings: list[str]) -> dict:
    for i, e in enumerate(entries, start=1):
        e["source_format"] = fmt
        if not e.get("key"):
            e["key"] = _make_key(e, i)
    seen: dict[str, int] = {}
    for e in entries:
        k = e["key"]
        if k in seen:
            seen[k] += 1
            e["key"] = f"{k}-{seen[k]}"
            warnings.append(f"duplicate cite key '{k}' renamed to '{e['key']}'")
        else:
            seen[k] = 1
    return {"entries": entries, "warnings": warnings, "format": fmt}


def _make_key(entry: dict, index: int) -> str:
    first = (entry.get("authors") or ["anon"])[0]
    if "," in first:
        surname = first.split(",")[0]
    else:
        parts = first.split()
        # "Zhang S" / "Zhang S J" — drop trailing initials, keep the family name
        while len(parts) > 1 and len(parts[-1].rstrip(".")) <= 2:
            parts.pop()
        surname = parts[-1] if parts else first
    surname = re.sub(r"[^A-Za-z\u3400-\u9fff]", "", surname) or "anon"
    year = str(entry.get("year") or "")[:4] or "nd"
    word = ""
    for w in re.findall(r"[A-Za-z]{3,}", str(entry.get("title") or "")):
        if w.lower() not in {"the", "and", "for", "with", "from"}:
            word = w.lower()
            break
    return f"{surname.lower()}{year}{word or index}"


def _expand_truncated_pages(pages: str) -> str:
    """PubMed prints PG 11-9 for 11-19. Expand only when the rule is unambiguous."""
    m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", pages.strip())
    if not m:
        return pages
    start, end = m.group(1), m.group(2)
    if int(end) < int(start) and len(end) < len(start):
        return f"{start}-{start[:len(start) - len(end)] + end}"
    return pages


# ------------------------------------------------------------------------ RIS
RIS_TAGS = {
    "TY": "type", "TI": "title", "T1": "title", "CT": "title", "BT": "title",
    "AU": "authors", "A1": "authors", "A2": "authors", "ED": "authors",
    "PY": "year", "Y1": "year", "DA": "year",
    "JO": "journal", "JF": "journal", "T2": "journal", "JA": "journal", "J1": "journal",
    "VL": "volume", "IS": "issue", "SP": "sp", "EP": "ep", "PG": "pages",
    "DO": "doi", "UR": "url", "PB": "publisher", "LA": "language",
    "AB": "abstract", "N2": "abstract", "KW": "keywords",
}


def parse_ris(text: str) -> dict:
    entries, warnings, cur = [], [], None
    sp = ep = ""
    for lineno, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^([A-Z][A-Z0-9])\s{1,2}-\s?(.*)$", line)
        if not m:
            if line.strip():
                warnings.append(f"line {lineno}: unparsed RIS line {line[:60]!r}")
            continue
        tag, value = m.group(1), m.group(2).strip()
        if tag == "TY":
            if cur:
                entries.append(cur)
            cur = _blank(type=TYPE_FROM_RIS.get(value.upper(), "misc"), raw_locator=f"line {lineno}")
            sp = ep = ""
        elif tag == "ER":
            if cur is not None:
                if sp and not cur["pages"]:
                    cur["pages"] = f"{sp}-{ep}" if ep else sp
                entries.append(cur)
                cur = None
        elif cur is None:
            warnings.append(f"line {lineno}: field {tag} outside a TY/ER block")
        else:
            field = RIS_TAGS.get(tag)
            if field is None:
                warnings.append(f"line {lineno}: unsupported RIS tag {tag}")
                continue
            if field == "sp":
                sp = value
            elif field == "ep":
                ep = value
            elif field in ("authors", "keywords"):
                cur[field].append(value)
            elif field == "year":
                cur["year"] = value[:4] if re.match(r"^\d{4}", value) else value
            elif not cur.get(field):
                cur[field] = value
    if cur:
        entries.append(cur)
        warnings.append("file ended without an ER line; last record kept")
    return _finish(entries, "ris", warnings)


# ------------------------------------------------------------------- EndNote
ENW_TAGS = {
    "0": "type", "A": "authors", "T": "title", "D": "year", "J": "journal", "B": "journal",
    "V": "volume", "N": "issue", "P": "pages", "R": "doi", "U": "url", "I": "publisher",
    "G": "language", "X": "abstract", "K": "keywords", "8": "year", "@": "isbn",
    "C": "publisher", "Q": "title",
}


def parse_enw(text: str) -> dict:
    entries, warnings, cur = [], [], None
    for lineno, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^%(\S)\s?(.*)$", line)
        if not m:
            if line.strip():
                warnings.append(f"line {lineno}: unparsed EndNote line {line[:60]!r}")
            continue
        tag, value = m.group(1), m.group(2).strip()
        field = ENW_TAGS.get(tag)
        if field is None:
            warnings.append(f"line {lineno}: unsupported EndNote tag %{tag}")
            continue
        if field == "type":
            cur = _blank(type=TYPE_FROM_ENW.get(value.lower(), "misc"), raw_locator=f"line {lineno}")
            entries.append(cur)
            continue
        if cur is None:
            cur = _blank(raw_locator=f"line {lineno}")
            entries.append(cur)
        if field in ("authors", "keywords"):
            cur[field].append(value)
        elif field == "year":
            cur["year"] = value[:4] if re.match(r"^\d{4}", value) else value
        elif not cur.get(field):
            cur[field] = value
    return _finish(entries, "endnote", warnings)


# ---------------------------------------------------------------------- NBIB
NBIB_TAGS = {
    "PMID": "pmid", "TI": "title", "AU": "authors", "FAU": "fauthors", "DP": "year",
    "JT": "journal", "TA": "journal", "VI": "volume", "IP": "issue", "PG": "pages",
    "LID": "doi", "AID": "aid", "AB": "abstract", "LA": "language", "PT": "type",
    "OT": "keywords", "SO": "source",
}


def parse_nbib(text: str) -> dict:
    entries, warnings, cur = [], [], None
    for lineno, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^([A-Z]{2,4})\s*-\s?(.*)$", line)
        if m and m.group(1) in NBIB_TAGS:
            tag, value = m.group(1), m.group(2).strip()
            field = NBIB_TAGS[tag]
            if field == "pmid":
                cur = _blank(raw_locator=f"PMID {value}")
                entries.append(cur)
                continue
            if cur is None:
                cur = _blank(raw_locator=f"line {lineno}")
                entries.append(cur)
            if field == "fauthors":
                continue
            if field == "authors":
                cur["authors"].append(value)
            elif field == "year":
                cur["year"] = value[:4] if re.match(r"^\d{4}", value) else value
            elif field == "doi":
                if "[doi]" in value and not cur.get("doi"):
                    cur["doi"] = value.replace("[doi]", "").strip()
            elif field == "aid":
                if "[doi]" in value and not cur.get("doi"):
                    cur["doi"] = value.replace("[doi]", "").strip()
            elif field == "pages":
                cur["pages"] = _expand_truncated_pages(value.replace(" ", ""))
            elif field == "type":
                cur["type"] = "article" if "journal article" in value.lower() else (cur["type"] or "misc")
            elif field in ("keywords",):
                cur[field].append(value)
            elif not cur.get(field):
                cur[field] = value
            continue
        if re.match(r"^[A-Z]{2,4}\s*-", line):
            warnings.append(f"line {lineno}: unsupported NBIB tag {line.split('-')[0].strip()}")
        elif line.strip():
            if cur is not None and cur.get("abstract"):
                cur["abstract"] += " " + line.strip()
            elif line.strip():
                warnings.append(f"line {lineno}: unparsed continuation line")
    return _finish(entries, "nbib", warnings)


# ---------------------------------------------------------------------- CNKI
CNKI_TAGS = {
    "题名": "title", "篇名": "title", "title": "title",
    "作者": "authors", "author": "authors", "authors": "authors",
    "来源": "journal", "刊名": "journal", "journal": "journal", "source": "journal",
    "年": "year", "年份": "year", "year": "year", "出版年": "year",
    "卷": "volume", "volume": "volume",
    "期": "issue", "issue": "issue",
    "页码": "pages", "页数": "pages", "pages": "pages",
    "DOI": "doi", "doi": "doi",
    "关键词": "keywords", "keywords": "keywords",
    "摘要": "abstract", "abstract": "abstract",
    "文献类型": "type", "type": "type",
    "网址": "url", "url": "url", "链接": "url",
}
CNKI_SEP = re.compile(r"^\s*([^\-:：]{1,8})\s*[-:：]\s*(.*)$")


def parse_cnki(text: str) -> dict:
    """CNKI/RefWorks tagged export: one record per blank line, `标签- 值` per line."""
    blocks = re.split(r"\n\s*\n", text)
    entries, warnings = [], []
    for bi, block in enumerate(blocks, start=1):
        if not block.strip():
            continue
        cur = _blank(raw_locator=f"record {bi}")
        hit = False
        for lineno, line in enumerate(block.splitlines(), start=1):
            m = CNKI_SEP.match(line)
            if not m:
                if line.strip():
                    warnings.append(f"record {bi} line {lineno}: unparsed {line[:40]!r}")
                continue
            label, value = m.group(1).strip(), m.group(2).strip()
            field = CNKI_TAGS.get(label) or CNKI_TAGS.get(label.lower())
            if not field:
                warnings.append(f"record {bi} line {lineno}: unknown CNKI field '{label}'")
                continue
            hit = True
            if field in ("authors", "keywords"):
                cur[field].extend([x.strip() for x in re.split(r"[;；,，]", value) if x.strip()])
            elif field == "year":
                cur["year"] = value[:4] if re.match(r"^\d{4}", value) else value
            elif not cur.get(field):
                cur[field] = value
        if hit:
            entries.append(cur)
        else:
            warnings.append(f"record {bi}: no recognised field; skipped")
    return _finish(entries, "cnki", warnings)


# ------------------------------------------------------------------ detection
def detect_format(text: str, suffix: str = "") -> str:
    low = suffix.lower()
    if low == ".bib":
        return "bibtex"
    if low in (".ris",):
        return "ris"
    if low in (".enw", ".endnote"):
        return "endnote"
    if low in (".nbib", ".medline"):
        return "nbib"
    if re.search(r"(?m)^TY\s{1,2}-", text):
        return "ris"
    if re.search(r"(?m)^%0\s", text):
        return "endnote"
    if re.search(r"(?m)^PMID-\s*\d", text):
        return "nbib"
    if re.search(r"(?m)^(?:题名|篇名|作者|来源|刊名)\s*[-:：]", text):
        return "cnki"
    if re.search(r"(?m)^@\w+\s*\{", text):
        return "bibtex"
    if text.lstrip().startswith("{") or text.lstrip().startswith("["):
        return "json"
    return "unknown"


def parse_any(path: str | Path) -> dict:
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    fmt = detect_format(text, path.suffix)
    if fmt == "ris":
        return parse_ris(text)
    if fmt == "endnote":
        return parse_enw(text)
    if fmt == "nbib":
        return parse_nbib(text)
    if fmt == "cnki":
        return parse_cnki(text)
    if fmt == "json":
        data = json.loads(text)
        entries = data.get("entries") or data.get("references") or (data if isinstance(data, list) else [])
        return _finish([_blank(**{k: v for k, v in e.items() if k in _blank()}) for e in entries],
                       "json", [])
    if fmt == "bibtex":
        return {"entries": [], "warnings": ["BibTeX is handled by citations.py parse"], "format": "bibtex"}
    return {"entries": [], "warnings": [f"unrecognised format for {path.name}"], "format": "unknown"}


# --------------------------------------------------------------------- writers
def to_ris(entries: list[dict]) -> str:
    inv = {v: k for k, v in TYPE_FROM_RIS.items()}
    out = []
    for e in entries:
        out.append(f"TY  - {inv.get((e.get('type') or '').lower(), 'GEN')}")
        for a in e.get("authors") or []:
            out.append(f"AU  - {a}")
        if e.get("title"):
            out.append(f"TI  - {e['title']}")
        if e.get("journal"):
            out.append(f"JO  - {e['journal']}")
        if e.get("year"):
            out.append(f"PY  - {e['year']}")
        for tag, field in (("VL", "volume"), ("IS", "issue")):
            if e.get(field):
                out.append(f"{tag}  - {e[field]}")
        pages = str(e.get("pages") or "")
        m = re.match(r"^(\d+)\s*[–—-]\s*(\d+)$", pages)
        if m:
            out += [f"SP  - {m.group(1)}", f"EP  - {m.group(2)}"]
        elif pages:
            out.append(f"SP  - {pages}")
        if e.get("doi"):
            out.append(f"DO  - {e['doi']}")
        if e.get("url"):
            out.append(f"UR  - {e['url']}")
        if e.get("publisher"):
            out.append(f"PB  - {e['publisher']}")
        if e.get("language"):
            out.append(f"LA  - {e['language']}")
        for k in e.get("keywords") or []:
            out.append(f"KW  - {k}")
        out += ["ER  - ", ""]
    return "\n".join(out)


BIB_TYPE = {"article": "article", "book": "book", "inbook": "incollection", "proceedings": "proceedings",
            "inproceedings": "inproceedings", "thesis": "phdthesis", "phdthesis": "phdthesis",
            "techreport": "techreport", "standard": "standard", "patent": "patent",
            "online": "online", "dataset": "dataset", "software": "software",
            "newspaper": "newspaper", "misc": "misc"}


def to_bibtex(entries: list[dict]) -> str:
    out = []
    for e in entries:
        kind = BIB_TYPE.get((e.get("type") or "misc").lower(), "misc")
        fields = []
        if e.get("authors"):
            fields.append(("author", " and ".join(e["authors"])))
        if e.get("title"):
            fields.append(("title", "{" + str(e["title"]) + "}"))
        if e.get("year"):
            fields.append(("year", str(e["year"])))
        journal_field = "booktitle" if kind in ("inproceedings", "incollection") else "journal"
        if e.get("journal"):
            fields.append((journal_field, str(e["journal"])))
        for f in ("volume", "issue", "pages", "doi", "url", "publisher", "language"):
            if e.get(f):
                fields.append(("number" if f == "issue" else f, str(e[f])))
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
        out.append(f"@{kind}{{{e.get('key') or 'ref'},\n{body}\n}}\n")
    return "\n".join(out)


if __name__ == "__main__":
    ris = ("TY  - JOUR\nAU  - Zhang, San\nTI  - A study of X\nJO  - Journal of Tests\n"
           "PY  - 2020\nVL  - 3\nIS  - 2\nSP  - 11\nEP  - 19\nDO  - 10.1000/a\nER  - \n")
    enw = "%0 Journal Article\n%A Zhang, San\n%T A study of X\n%J Journal of Tests\n%D 2020\n%R 10.1000/a\n"
    nbib = "PMID- 123\nTI  - A study of X.\nAU  - Zhang S\nDP  - 2020 Jan\nJT  - Journal of Tests\nPG  - 11-9\n"
    cnki = "题名- X 研究\n作者- 张三;李四\n来源- 测试学报\n年- 2020\n卷- 3\n期- 2\n页码- 11-19\nDOI- 10.1000/a\n"
    for name, text, fn in (("ris", ris, parse_ris), ("endnote", enw, parse_enw),
                           ("nbib", nbib, parse_nbib), ("cnki", cnki, parse_cnki)):
        result = fn(text)
        e = result["entries"][0]
        print(f"{name:8} key={e['key']:14} type={e['type']:12} year={e['year']} "
              f"pages={e['pages']:8} doi={e['doi']:10} warn={len(result['warnings'])}")
