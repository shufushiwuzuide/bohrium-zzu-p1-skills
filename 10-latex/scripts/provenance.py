#!/usr/bin/env python3
"""事实与来源映射, 修改差异 and 人工确认项 for the LaTeX writing task.

The case's output contract asks for three things this bundle did not yet produce:

    目标产物        the editable .tex  — covered by latex_audit.py
    事实与来源映射   every number, citation, label and table value traced to its source or to the
                    edit that introduced it — this module
    版本与边界       the diff against the original, plus the items a human still has to confirm

Why this is not paperwork
-------------------------
A LaTeX repair is judged on "改得对": does the edited source still say what the paper said. A
compiler cannot answer that — `0.94` and `0.49` both build. The only way to show it is to put the
original and the result side by side at the level of individual numbers, citations and labels,
and to say for each one whether it was carried over unchanged or changed on purpose, with the
reason.

So `classify` splits every claim into:

    unchanged  the value occurs in the original          → nothing to justify
    changed    the same slot holds a different value     → needs a basis
    added      the value occurs only in the result       → needs a basis, or it is fabrication
    removed    in the original, gone from the result     → needs a basis too, deletion is an edit

A number with no basis is not reported as "fine". It is reported as `claim_without_basis`, and in
`--strict` mode it is an error, because an invented decimal in a results table is exactly the kind
of silent damage that "改得对" is meant to catch.

Stdlib only, offline.
"""
from __future__ import annotations

import difflib
import json
import re
from collections import defaultdict
from pathlib import Path

# A number, but not a line number, a package version or a label fragment.
NUMBER = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(%|\\%|pt|mm|cm|em|ex|ms|s\b|Hz|kHz|MHz|GHz|"
                    r"K\b|°C|mol|kg|g\b|mg|mL|L\b|ns|ps|fs|eV|keV|MeV|GeV|nm|µm|um|km|m\b)?")
CITE = re.compile(r"\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
REF = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]*)\}")
LABEL = re.compile(r"\\label\{([^}]*)\}")
TABLECELL = re.compile(r"(?<!\\)&\s*([^&\\\n]{1,40}?)\s*(?=(?:&|\\\\))")
COMMENT = re.compile(r"(?<!\\)%.*")


def strip_comments(text: str) -> str:
    return "\n".join(COMMENT.sub("", line) for line in str(text or "").splitlines())


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def claims(text: str, name: str = "") -> list[dict]:
    """Every checkable value in one source file, with its file and line."""
    clean = strip_comments(text)
    out: list[dict] = []
    lines = clean.splitlines()
    for m in NUMBER.finditer(clean):
        value, unit = m.group(1), (m.group(2) or "").strip()
        if len(value) >= 6 and value.isdigit():
            continue                      # a long bare integer is a line/ID, not a result
        line_no = line_of(clean, m.start())
        ctx = lines[line_no - 1] if line_no - 1 < len(lines) else ""
        if re.search(r"\\(documentclass|date|usepackage|setlength|vspace|hspace)", ctx):
            continue                      # template glue, not a claim about the work
        out.append({"kind": "number", "key": f"{value}{unit}", "value": value, "unit": unit,
                    "file": name, "line": line_no, "text": clean})
    for kind, regex in (("citation", CITE), ("reference", REF), ("label", LABEL)):
        for m in regex.finditer(clean):
            for key in (k.strip() for k in m.group(1).split(",")):
                if key:
                    out.append({"kind": kind, "key": key, "value": key, "unit": "",
                                "file": name, "line": line_of(clean, m.start()), "text": clean})
    for m in TABLECELL.finditer(clean):
        cell = m.group(1).strip()
        if cell and re.search(r"\d", cell):
            line = line_of(clean, m.start())
            # the same figures are already recorded as numbers on that line; a cell row would
            # duplicate every value in a numeric table
            if any(c["kind"] == "number" and c["line"] == line and c["value"] in cell
                   for c in out):
                continue
            out.append({"kind": "table cell", "key": cell, "value": cell, "unit": "",
                        "file": name, "line": line, "text": clean})
    return out


def _index(claims_list: list[dict]) -> dict[tuple[str, str], list[dict]]:
    index: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for c in claims_list:
        index[(c["kind"], c["key"])].append(c)
    return index


def _slot(text: str, claim: dict) -> str:
    """A stable 'where' for a claim so a changed value can be paired with its original.

    Numbers are paired by their position inside the sentence, not by value — otherwise every
    changed decimal reads as one removal plus one addition, and the reviewer cannot see that
    `0.94` became `0.49` in the same table cell.
    """
    clean = strip_comments(text)
    pos = sum(len(l) + 1 for l in clean.splitlines()[: claim["line"] - 1])
    line = clean.splitlines()[claim["line"] - 1] if claim["line"] - 1 < len(clean.splitlines()) else ""
    words = [w for w in re.split(r"[\s{}~$]+", line) if not re.fullmatch(r"-?\d+(?:\.\d+)?", w)]
    return f"{claim['file']}:{claim['line']}:" + " ".join(words[:6])


def classify(original: list[dict], current: list[dict]) -> list[dict]:
    """unchanged / changed / added / removed, at the level of individual values."""
    before = _index(original)
    after = _index(current)
    out: list[dict] = []
    for key, items in after.items():
        if key in before:
            for c in items:
                out.append({**c, "status": "unchanged"})
        else:
            for c in items:
                out.append({**c, "status": "added"})
    for key, items in before.items():
        if key not in after:
            for c in items:
                out.append({**c, "status": "removed"})

    # pair added/removed numbers that sit in the same slot, so a correction reads as one edit
    slot_before: dict[str, list[dict]] = defaultdict(list)
    for c in out:
        if c["status"] == "removed":
            slot_before[_slot(c.get("text") or "", c)].append(c)
    for c in out:
        if c["status"] != "added":
            continue
        slot = _slot(c.get("text") or "", c)
        if slot_before.get(slot):
            old = slot_before[slot].pop(0)
            c["status"] = "changed"
            c["was"] = old["key"]
            old["status"] = "paired"
    return [c for c in out if c["status"] != "paired"]


def load_basis(path: str | Path) -> dict:
    """Read a basis file in either format.

    JSON (a flat map `value -> reason`) is still accepted, but the line format is cheaper for an
    agent to write under a token budget and survives a bad line:

        # file:line   was -> now   reason
        main.tex:36   0.91 -> 0.94  Table 2 lists 0.94; 0.93 was a transcription error
        main.tex:42   0.88          Run C, second sweep of the same instrument
        0.75          rounding in the abstract, matches Table 3

    A line that cannot be read is reported and skipped; the rest of the file still applies.
    """
    text = Path(path).read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            raw = __import__("json").loads(text)
        except ValueError as exc:
            raise ValueError(f"basis file starts like JSON but does not parse: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError("basis JSON must be an object of value -> reason")
        return {"by_position": {}, "by_position_value": {},
                "by_value": {str(k): str(v) for k, v in raw.items()},
                "unreadable": [], "format": "json"}

    by_position: dict[tuple[str, int], str] = {}
    by_position_value: dict[tuple[str, int, str], str] = {}
    by_value: dict[str, str] = {}
    unreadable: list[dict] = []
    pos_re = re.compile(r"^(?P<file>[^\s:]+):(?P<line>\d+)\s+(?:(?P<was>[^\s]+)\s*->\s*)?"
                        r"(?P<now>[^\s]+)\s+(?P<reason>.+)$")
    val_re = re.compile(r"^(?P<now>[^\s]+)\s+(?P<reason>.+)$")
    for number, line in enumerate(text.splitlines(), 1):
        body = line.split("#", 1)[0].strip()
        if not body:
            continue
        m = pos_re.match(body)
        if m:
            reason = m.group("reason").strip()
            by_position[(m.group("file"), int(m.group("line")))] = reason
            # one line may carry two changed values (a row with two numbers); keep the value too
            by_position_value[(m.group("file"), int(m.group("line")), m.group("now"))] = reason
            continue
        m = val_re.match(body)
        if m:
            by_value[m.group("now")] = m.group("reason").strip()
            continue
        unreadable.append({"line": number, "text": line[:120]})
    return {"by_position": by_position, "by_position_value": by_position_value,
            "by_value": by_value, "unreadable": unreadable, "format": "lines"}


PLACEHOLDER = {"", "<reason>", "todo", "TODO", "tbd", "-"}


def _stem_match(a: str, b: str) -> bool:
    """main.tex vs main-edited.tex: the same file under the working copy's name."""
    sa = Path(str(a or "")).stem.lower()
    sb = Path(str(b or "")).stem.lower()
    if not sa or not sb:
        return False
    return sa == sb or sa.startswith(sb) or sb.startswith(sa)


def _basis_reason(basis, claim) -> str:
    if not basis:
        return ""
    if "by_position" in basis:
        position = basis["by_position"]
        exact = (basis.get("by_position_value") or {}).get(
            (claim.get("file"), claim.get("line"), claim.get("key")))
        reason = exact or position.get((claim.get("file"), claim.get("line")), "")
        if not reason:
            # the working copy may be named differently from the original snapshot
            for (name, line), why in position.items():
                if line == claim.get("line") and _stem_match(name, claim.get("file")):
                    reason = why
                    break
        if not reason:
            for (name, line, value), why in (basis.get("by_position_value") or {}).items():
                if (line == claim.get("line") and value == claim.get("key")
                        and _stem_match(name, claim.get("file"))):
                    reason = why
                    break
        if not reason:
            reason = basis["by_value"].get(claim.get("key") or "", "")
        if not reason:
            # last resort: the value itself, when the basis names it only once
            same = [why for (_, _, value), why in (basis.get("by_position_value") or {}).items()
                    if value == claim.get("key")]
            if len(same) == 1:
                reason = same[0]
    else:
        reason = basis.get(claim.get("key") or "") or \
            basis.get(f"{claim['kind']}:{claim.get('key')}", "")
    return "" if str(reason).strip() in PLACEHOLDER else str(reason).strip()


def check_provenance(changes: list[dict], basis: dict | None, strict: bool = False) -> list[dict]:
    """A value that appears only in the result must say where it came from."""
    issues: list[dict] = []
    for c in changes:
        if c["status"] == "unchanged":
            continue
        key = c.get("key") or ""
        reason = _basis_reason(basis, c)
        if reason:
            c["basis"] = reason
            continue
        severity = "error" if (strict and c["kind"] == "number") else "warning"
        if c["kind"] == "number":
            issues.append(issue(severity, f"{c['file']}:{c['line']}", "claim_without_basis",
                                f"Number '{key}' is {c['status']} but no basis is recorded; a "
                                "correction must say what it was corrected to, an addition must "
                                "say where the value comes from",
                                {"was": c.get("was"), "status": c["status"]}))
        elif c["kind"] in {"citation", "reference"}:
            issues.append(issue("error", f"{c['file']}:{c['line']}", f"{c['kind']}_without_basis",
                                f"{c['kind']} key '{key}' is {c['status']} and does not resolve "
                                "against the original project or the bibliography"))
    return issues


def render_basis_template(changes: list[dict]) -> str:
    """A pre-filled stub the agent can annotate, in the format load_basis reads.

    Writing the stub is the cheap step; filling it is the part that needs judgement. Ordering it
    by file and line means the agent walks the source once instead of hunting for values.
    """
    pending = [c for c in changes if c["status"] != "unchanged" and not c.get("basis")]
    lines = ["# Basis for every change. Replace the text after the value with the reason.",
             "# format: file:line   [was ->] now   reason",
             "# a line that keeps its placeholder is treated as having no basis", ""]
    for c in sorted(pending, key=lambda x: (x["file"], x["line"])):
        src = str(c.get("text") or "").splitlines()
        line_text = src[c["line"] - 1].strip() if 0 <= c["line"] - 1 < len(src) else ""
        if line_text:
            lines.append(f"# {c['file']}:{c['line']}  {line_text[:110]}")
        arrow = f"{c['was']} -> " if c.get("was") else ""
        lines.append(f"{c['file']}:{c['line']}   {arrow}{c['key']}   <reason>")
        lines.append("")
    return "\n".join(lines) + "\n"


def human_review(changes: list[dict], issues: list[dict], uncertainties: list[str]) -> str:
    """The items a machine must not decide alone."""
    lines = ["# Items for a human to confirm", ""]
    pending = [c for c in changes if c["status"] != "unchanged" and not c.get("basis")]
    lines += [f"{len(pending)} change(s) carry no recorded basis, so the wording must be checked "
              "by the author before the file is used:", ""]
    if pending:
        lines += ["| file:line | kind | value | status | was |", "| --- | --- | --- | --- | --- |"]
        for c in pending[:40]:
            lines.append(f"| `{c['file']}:{c['line']}` | {c['kind']} | `{c['key']}` | "
                         f"{c['status']} | {c.get('was') or '—'} |")
    else:
        lines.append("_None — every change carries a basis._")
    if uncertainties:
        lines += ["", "## Recorded uncertainties", ""]
        lines += [f"- {u}" for u in uncertainties]
    open_issues = [i for i in issues if i["severity"] in {"error", "warning"}]
    if open_issues:
        lines += ["", "## Open findings that need a decision", "",
                  "| severity | where | code | message |", "| --- | --- | --- | --- |"]
        for i in open_issues[:40]:
            lines.append(f"| {i['severity']} | `{i.get('owner')}` | `{i['code']}` | "
                         f"{i['message']} |")
    return "\n".join(lines) + "\n"


def render_provenance(changes: list[dict], summary: dict) -> str:
    order = {"changed": 0, "added": 1, "removed": 2, "unchanged": 3}
    rows = sorted(changes, key=lambda c: (order.get(c["status"], 9), c["file"], c["line"]))
    lines = ["# 事实与来源映射 / claim provenance", "",
             f"{summary['total']} checkable value(s): {summary['unchanged']} unchanged, "
             f"{summary['changed']} changed, {summary['added']} added, {summary['removed']} removed.",
             "",
             "A `changed` row names the value it replaced; an `added` row must carry a basis in the "
             "`basis` column, otherwise the edit introduced a fact the source did not have.", "",
             "| file:line | kind | value | status | was | basis |",
             "| --- | --- | --- | --- | --- | --- |"]
    for c in rows[:400]:
        lines.append(f"| `{c['file']}:{c['line']}` | {c['kind']} | `{c['key']}` | {c['status']} | "
                     f"{c.get('was') or '—'} | {c.get('basis') or '—'} |")
    if len(rows) > 400:
        lines += ["", f"… {len(rows) - 400} more rows are in `provenance.json`."]
    return "\n".join(lines) + "\n"


def unified(original_files: dict[str, str], current_files: dict[str, str]) -> str:
    """A real unified diff, one hunk set per file, with new files and deletions marked."""
    out: list[str] = []
    for name in sorted(set(original_files) | set(current_files)):
        old = original_files.get(name)
        new = current_files.get(name)
        if old == new:
            continue
        old_lines = (old or "").splitlines(keepends=True)
        new_lines = (new or "").splitlines(keepends=True)
        src = f"a/{name}" if old is not None else "/dev/null"
        dst = f"b/{name}" if new is not None else "/dev/null"
        out.extend(difflib.unified_diff(old_lines, new_lines, fromfile=src, tofile=dst, n=3))
    return "".join(out) if out else ""


def diff_summary(original_files: dict[str, str], current_files: dict[str, str]) -> list[dict]:
    rows: list[dict] = []
    for name in sorted(set(original_files) | set(current_files)):
        old = original_files.get(name)
        new = current_files.get(name)
        if old == new:
            continue
        added = removed = 0
        for line in difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(), n=0):
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1
        rows.append({"file": name, "status": ("added" if old is None else
                                             "removed" if new is None else "modified"),
                     "lines_added": added, "lines_removed": removed})
    return rows


def check_diff(rows: list[dict], changes: list[dict]) -> list[dict]:
    """A file that changed on disk must show up as changed claims, and vice versa."""
    issues: list[dict] = []
    touched = {r["file"] for r in rows}
    claimed = {(c["file"], c["status"]) for c in changes if c["status"] != "unchanged"}
    for r in rows:
        if not any(f == r["file"] for f, _ in claimed):
            issues.append(issue("info", r["file"], "diff_without_claim_change",
                                "The file differs from the original but no number, citation, label "
                                "or table value changed — likely wording only; say so in "
                                "change_records"))
    for c in changes:
        if c["status"] != "unchanged" and c["file"] not in touched:
            issues.append(issue("error", f"{c['file']}:{c['line']}", "claim_without_diff",
                                f"'{c['key']}' is recorded as {c['status']} but the file does not "
                                "differ from the original snapshot; the provenance record is stale"))
    return issues


def count(changes: list[dict]) -> dict:
    summary = {"total": len(changes)}
    for status in ("unchanged", "changed", "added", "removed"):
        summary[status] = sum(1 for c in changes if c["status"] == status)
    return summary


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    before = "\\section{Results}\nAccuracy was 0.94 on the held-out split \\cite{a}.\n"
    after = ("\\section{Results}\nAccuracy was 0.49 on the held-out split \\cite{a,b}.\n"
             "We thank the reviewers.\n")
    orig = claims(before, "main.tex")
    cur = claims(after, "main.tex")
    changes = classify(orig, cur)
    print(render_provenance(changes, count(changes)))
    for i in check_provenance(changes, {"0.49": "typo in the original table, corrected to the "
                                                 "value in Table 2 of the manuscript"}):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
    print(unified({"main.tex": before}, {"main.tex": after}))
    print(diff_summary({"main.tex": before}, {"main.tex": after}))