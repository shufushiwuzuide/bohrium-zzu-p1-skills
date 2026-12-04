#!/usr/bin/env python3
"""引用库的读取与规范化: JSON / BibTeX / 目录 / PDF 摘要.

The skill's frontmatter says the citation library may arrive as JSON **or BibTeX**, and that the
prior-work material may include full texts. Only JSON was implemented, which made the claim false.
This module makes it true, and it records what it could not read instead of quietly producing a
short library.

Four inputs, one output shape `{key, authors, year, title, venue, abstract, text, source}`:

    .json      a list, or {"entries": [...]}          — the ledger format already used
    .bib       BibTeX: @type{key, field = {...}, ...}
    directory  every .bib/.json/.txt inside it
    .txt       one abstract or excerpt per file; the first line names the work
    .pdf       text layer via PyMuPDF, else `pdftotext`; if neither exists the file is reported
               as unread rather than summarised from its filename

A reference whose title is missing but whose key is readable is still usable for existence checks;
one with no key at all is not, and is reported as an error by `trace.check_library`.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

BIB_ENTRY = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.I)
FIELD = re.compile(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", re.S)
MONTH_YEAR = re.compile(r"(19|20)\d{2}")
VENUE_FIELDS = ("journal", "booktitle", "publisher", "school", "institution", "howpublished",
                "eprint", "archiveprefix")


def _clean(value: str) -> str:
    text = str(value or "").strip().rstrip(",").strip()
    if len(text) >= 2 and text[0] in "{\"" and text[-1] in "}\"":
        text = text[1:-1]
    text = re.sub(r"[{}]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_bib(text: str) -> list[dict]:
    """A BibTeX reader for the subset that matters: key, author, year, title, venue."""
    out: list[dict] = []
    for match in BIB_ENTRY.finditer(text):
        kind, key = match.group(1).lower(), match.group(2)
        start = match.end()
        depth, end = 1, start
        while end < len(text) and depth:
            if text[end] == "{":
                depth += 1
            elif text[end] == "}":
                depth -= 1
            end += 1
        body = text[start:end - 1]
        fields = {m.group(1).lower(): _clean(m.group(2)) for m in FIELD.finditer(body)}
        year = fields.get("year", "")
        if not year:
            for field in ("date", "issued"):
                found = MONTH_YEAR.search(fields.get(field, ""))
                if found:
                    year = found.group(0)
                    break
        venue = next((fields[f] for f in VENUE_FIELDS if fields.get(f)), "")
        out.append({
            "key": key,
            "kind": kind,
            "authors": fields.get("author") or fields.get("editor", ""),
            "year": year,
            "title": fields.get("title", ""),
            "venue": venue,
            "abstract": fields.get("abstract", ""),
            "doi": fields.get("doi", ""),
            "source": f"bibtex:@{kind}{{{key}}}",
        })
    return out


def _json_entries(data) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("entries") or data.get("library") or []
    out = []
    for entry in data or []:
        item = dict(entry)
        item.setdefault("key", str(entry.get("id") or entry.get("citekey") or ""))
        item.setdefault("source", "json")
        out.append(item)
    return out


def read_text_file(path: Path, limit: int = 8000) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return path.read_text(encoding=encoding)[:limit]
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def pdf_text(path: Path) -> tuple[str, str]:
    """Return (text, method). Empty text with a reason is a valid answer."""
    try:
        import fitz  # PyMuPDF
        with fitz.open(str(path)) as doc:
            return "\n".join(page.get_text() for page in doc)[:20000], "pymupdf"
    except Exception:
        pass
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                                  capture_output=True, text=True, timeout=120)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout[:20000], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "", "unreadable"


def _from_text(path: Path) -> dict:
    text = read_text_file(path)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0] if lines else path.stem
    body = "\n".join(lines[1:])[:4000] if len(lines) > 1 else text[:4000]
    return {"key": path.stem, "title": title, "abstract": body,
            "authors": "", "year": "", "venue": "", "source": f"text:{path.name}"}


def _identity(entry: dict) -> tuple[str, str]:
    return (_norm(entry.get("title")), _norm(str(entry.get("year"))))


def _norm(value) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _merge(entries: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Merge the same work arriving from two files; report a real conflict.

    A case often supplies `refs.bib` *and* a `library.json` export of the same works. Treating
    that as duplicate keys would fail a perfectly good case, so the same key with the same title
    and year is merged (the richer entry wins), while the same key with *different* metadata is a
    conflict a human has to resolve.
    """
    by_key: dict[str, dict] = {}
    merged: list[dict] = []
    conflicts: list[dict] = []
    for entry in entries:
        key = str(entry.get("key") or "")
        if not key:
            by_key[f"__anon_{len(by_key)}"] = entry
            continue
        if key not in by_key:
            by_key[key] = entry
            continue
        kept = by_key[key]
        if _identity(kept) == _identity(entry) or not _identity(kept)[0] or not _identity(entry)[0]:
            richer = max((kept, entry),
                         key=lambda e: sum(1 for v in e.values() if str(v or "").strip()))
            by_key[key] = richer
            merged.append({"key": key,
                           "sources": [kept.get("source", ""), entry.get("source", "")]})
        else:
            conflicts.append({"file": key,
                              "reason": "the same key carries different metadata: "
                                        f"'{kept.get('title', '')}' ({kept.get('year', '')}) vs "
                                        f"'{entry.get('title', '')}' ({entry.get('year', '')})"})
    return list(by_key.values()), merged, conflicts


def load(path: str | Path, pdf: bool = True) -> dict:
    """Read whatever the case supplied; return entries plus what could not be read."""
    root = Path(path)
    if root.is_dir():
        collected: list[dict] = []
        unreadable: list[dict] = []
        for file in sorted(root.iterdir()):
            if file.is_dir() or file.name.startswith("."):
                continue
            loaded = load(file, pdf=pdf)
            collected.extend(loaded["entries"])
            unreadable.extend(loaded["unreadable"])
            unreadable.extend(loaded.get("conflicts") or [])
        entries, merged, conflicts = _merge(collected)
        return {"entries": entries, "unreadable": unreadable, "merged": merged,
                "conflicts": conflicts, "source": str(root)}

    entries: list[dict] = []
    unreadable: list[dict] = []
    suffix = root.suffix.lower()
    if suffix == ".json":
        try:
            entries = _json_entries(json.loads(read_text_file(root, limit=4_000_000)))
        except (ValueError, TypeError) as exc:
            unreadable.append({"file": root.name, "reason": f"invalid JSON: {exc}"})
    elif suffix in {".bib", ".bibtex"}:
        entries = parse_bib(read_text_file(root, limit=4_000_000))
        if not entries:
            unreadable.append({"file": root.name, "reason": "no @type{key, ...} entry found"})
    elif suffix in {".txt", ".md"}:
        entries = [_from_text(root)]
    elif suffix == ".pdf" and pdf:
        text, method = pdf_text(root)
        if text:
            entry = _from_text(root)
            entry.update({"abstract": text[:4000], "source": f"pdf:{method}", "full_text": text[:20000]})
            entries = [entry]
        else:
            unreadable.append({"file": root.name,
                               "reason": "no text layer extracted (PyMuPDF and pdftotext both "
                                         "unavailable or the file is scanned); the work is listed "
                                         "but its content was not read"})
            entries = [{"key": root.stem, "title": root.stem, "authors": "", "year": "", "venue": "",
                        "abstract": "", "source": "pdf:unread"}]
    else:
        unreadable.append({"file": root.name, "reason": f"unsupported extension '{suffix}'"})
    return {"entries": entries, "unreadable": unreadable, "merged": [], "conflicts": [],
            "source": str(root)}


def summarise(result: dict) -> dict:
    entries = result.get("entries") or []
    return {
        "entries": len(entries),
        "with_abstract": sum(1 for e in entries if str(e.get("abstract") or "").strip()),
        "with_year": sum(1 for e in entries if str(e.get("year") or "").strip()),
        "with_authors": sum(1 for e in entries if str(e.get("authors") or "").strip()),
        "unreadable": len(result.get("unreadable") or []),
        "merged_from_two_sources": len(result.get("merged") or []),
        "metadata_conflicts": len(result.get("conflicts") or []),
        "source": result.get("source", ""),
    }


if __name__ == "__main__":
    demo = """@article{chen2019,
  author = {Chen, Wei and Li, Na},
  title = {Kernel smoothing below thirty cases},
  journal = {Journal of Synthetic Methods},
  year = {2019},
  abstract = {We show smoothing degrades quickly below that threshold.}
}
@inproceedings{duan2019, author={Duan, Yu}, title={Graph propagation at scale},
  booktitle={Proc. Graph Systems}, year={2019}}
@misc{anon, title={No key fields}}
"""
    parsed = parse_bib(demo)
    for entry in parsed:
        print(json.dumps({k: entry[k] for k in ("key", "authors", "year", "title", "venue")},
                         ensure_ascii=False))
    print("entries parsed:", len(parsed))