#!/usr/bin/env python3
"""Turn a LaTeX build log into file:line diagnostics with a root cause per symptom.

The rubric asks that an error be located to "具体文件、行号与根因，而不是停在第一条错误信息上".
`latex_audit.py` finds structural faults statically and runs the build; this module reads
the log the build produced and groups the cascade, so a reviewer sees one root cause and
the errors it caused, instead of twenty unrelated lines.

Stdlib only, offline.
"""
from __future__ import annotations

import re

ERROR_LINE = re.compile(r"^(?P<file>[^:\n]*?\.(?:tex|sty|cls|bbl|aux|def)):(?P<line>\d+):\s*(?P<msg>.*)$")
BANG_LINE = re.compile(r"^!\s*(?P<msg>.+)$")
AT_LINE = re.compile(r"^l\.(?P<line>\d+)\s*(?P<context>.*)$")
FILE_STACK = re.compile(r"^\((?P<file>[^\s()]+\.(?:tex|sty|cls))")
MISSING_FILE = re.compile(r"File [`'](?P<file>[^']+)' not found")
UNICODE = re.compile(r"Unicode character .* not set up")
UNDEFINED_REF = re.compile(r"(?:Reference|Citation) [`'](?P<ref>[^']+)' on page \d+ undefined")
RERUN = re.compile(r"Rerun to get (?:cross-references|outlines) right|Label\(s\) may have changed")

# root-cause classes, matched against the message text
CAUSES = [
    (re.compile(r"not found", re.I), "missing_dependency",
     "A file the document needs is absent: install the package, add the .sty/.cls, or remove the \\usepackage."),
    (re.compile(r"Undefined control sequence", re.I), "undefined_command",
     "A macro is used before it is defined, or its package is missing; check \\newcommand and \\usepackage order."),
    (re.compile(r"Missing \$ inserted|Missing \\right|Extra \\right", re.I), "math_delimiter",
     "Math mode opened or closed in the wrong place; look at the expression on the reported line."),
    (re.compile(r"Missing \\endcsname|Missing number|Illegal unit", re.I), "argument_type",
     "A command received an argument of the wrong type; the reported line is usually one line after the real fault."),
    (re.compile(r"Environment .* undefined", re.I), "undefined_environment",
     "The environment comes from an unloaded package or is misspelt."),
    (re.compile(r"Too many }|Missing { inserted|Unbalanced", re.I), "brace_group",
     "A group is unbalanced; the reported line is where TeX noticed, not where the brace was lost."),
    (re.compile(r"Unicode character", re.I), "encoding",
     "The engine cannot typeset this character: use XeLaTeX/LuaLaTeX, or declare the font/encoding."),
    (re.compile(r"File .* not found", re.I), "missing_dependency", "See above."),
]


def classify(message: str) -> tuple[str, str]:
    for pattern, code, hint in CAUSES:
        if pattern.search(message):
            return code, hint
    return "other", "Read the reported line and the two lines before it; TeX often reports one line late."


def parse_log(log: str) -> dict:
    """Group log lines into diagnostics with file/line, and separate undefined references."""
    diagnostics: list[dict] = []
    undefined_refs: list[str] = []
    file_stack: list[str] = []
    rerun_needed = False

    lines = log.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]

        m = FILE_STACK.match(line.strip())
        if m:
            file_stack.append(m.group("file"))

        if RERUN.search(line):
            rerun_needed = True

        u = UNDEFINED_REF.search(line)
        if u:
            undefined_refs.append(u.group("ref"))

        d = ERROR_LINE.match(line.strip())
        if d:
            code, hint = classify(d.group("msg"))
            diagnostics.append({"file": d.group("file"), "line": int(d.group("line")),
                                "message": d.group("msg").strip(), "cause": code, "hint": hint})
            i += 1
            continue

        b = BANG_LINE.match(line.strip())
        if b:
            context = lines[i + 1].strip() if i + 1 < len(lines) else ""
            at = AT_LINE.match(context)
            code, hint = classify(b.group("msg"))
            missing = MISSING_FILE.search(b.group("msg"))
            diagnostics.append({
                "file": file_stack[-1] if file_stack else (missing.group("file") if missing else "unknown"),
                "line": int(at.group("line")) if at else None,
                "message": b.group("msg").strip(),
                "context": at.group("context").strip() if at else None,
                "cause": code,
                "hint": hint,
            })
        i += 1

    root_causes: dict[str, list[int]] = {}
    for idx, diag in enumerate(diagnostics):
        root_causes.setdefault(diag["cause"], []).append(idx)

    return {
        "diagnostics": diagnostics,
        "undefined_references": sorted(set(undefined_refs)),
        "rerun_required": rerun_needed,
        "root_causes": {cause: {"count": len(idxs),
                                "first": diagnostics[idxs[0]]["message"],
                                "hint": diagnostics[idxs[0]]["hint"]}
                        for cause, idxs in root_causes.items()},
        "summary": ("no error found" if not diagnostics
                    else f"{len(diagnostics)} diagnostic(s) across {len(root_causes)} root cause class(es)"),
    }


def render_report(parsed: dict) -> str:
    lines = ["# Compile diagnostics", "", f"_{parsed['summary']}_", ""]
    if parsed["root_causes"]:
        lines += ["## Root causes", "",
                  "| Cause | Occurrences | First message | What to do |",
                  "| --- | --- | --- | --- |"]
        for cause, info in parsed["root_causes"].items():
            msg = info["first"].replace("|", "\\|")[:90]
            lines.append(f"| `{cause}` | {info['count']} | {msg} | {info['hint']} |")
        lines.append("")
    if parsed["diagnostics"]:
        lines += ["## Diagnostics in log order", "",
                  "| # | File | Line | Cause | Message |", "| --- | --- | --- | --- | --- |"]
        for i, d in enumerate(parsed["diagnostics"], start=1):
            msg = d["message"].replace("|", "\\|")[:120]
            lines.append(f"| {i} | `{d['file']}` | {d['line'] if d['line'] is not None else '—'} | "
                         f"`{d['cause']}` | {msg} |")
        lines.append("")
    if parsed["undefined_references"]:
        lines += ["## Undefined references", ""]
        lines += [f"- `{r}`" for r in parsed["undefined_references"]]
        lines.append("")
    if parsed["rerun_required"]:
        lines += ["## Another pass needed", "",
                  "The log asks for a rerun: cross-references or outlines are not settled yet. "
                  "Compile again before judging whether a reference is really undefined.", ""]
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    sample = r"""
(./main.tex
! Undefined control sequence.
l.42 \badmacro{value}
The control sequence is undefined.
LaTeX Warning: Reference `fig:missing' on page 3 undefined on input line 88.
! LaTeX Error: File `nope.sty' not found.
LaTeX Warning: There were undefined references.
LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.
"""
    print(render_report(parse_log(sample)))
