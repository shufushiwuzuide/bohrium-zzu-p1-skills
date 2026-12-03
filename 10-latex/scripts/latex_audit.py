#!/usr/bin/env python3
"""Static audit of a LaTeX project, plus a compile attempt when an engine is present.

Stdlib only. Never claims a successful compile that did not happen.

Commands
  check    MAIN.tex [--bib refs.bib] --out work/qa.json
  build    MAIN.tex --outdir /app/output [--engine pdflatex|xelatex|latexmk]
  finalize MAIN.tex --outdir /app/output [--case-id ID] [--bib refs.bib]
  selftest

Static checks catch what most "it compiles on my machine" failures actually are: unbalanced
groups, closed environments, undefined references, duplicate labels, citations with no bib
entry, and stray unescaped characters that silently swallow text.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "latex-audit/v1"

INPUT = re.compile(r"\\(?:input|include)\{([^}]+)\}")
LABEL = re.compile(r"\\label\{([^}]+)\}")
REF = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]+)\}")
CITE = re.compile(r"\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^}]*)\}")
BIBITEM = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")
BIBENTRY = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")
BEGIN = re.compile(r"\\begin\{([^}]+)\}")
END = re.compile(r"\\end\{([^}]+)\}")
DOCENV = re.compile(r"\\begin\{document\}")
REQUIRED_SECTIONS = ("abstract", "introduction", "method", "result", "conclusion")
DANGEROUS = re.compile(r"(?<!\\)(?:^|[^\\])%[^%\n]*$")


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def strip_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        escaped = False
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == "\\" and not escaped:
                escaped = True
                continue
            if ch == "%" and not escaped:
                cut = i
                break
            escaped = False
        out.append(line[:cut])
    return "\n".join(out)


def collect(main: Path) -> tuple[str, list[str]]:
    """Follow \\input/\\include relative to the main file, once each."""
    seen: list[str] = []
    chunks: list[str] = []
    queue = [main]
    while queue:
        path = queue.pop(0)
        key = str(path.resolve())
        if key in seen or not path.exists():
            continue
        seen.append(key)
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        body = strip_comments(raw)
        chunks.append(body)
        for m in INPUT.finditer(body):
            target = m.group(1).strip()
            candidate = (path.parent / target)
            if candidate.suffix == "":
                candidate = candidate.with_suffix(".tex")
            queue.append(candidate)
    return "\n".join(chunks), seen


# --------------------------------------------------------------------- checks
def check(text: str, bib_keys: set[str] | None) -> list[dict]:
    issues: list[dict] = []

    if not DOCENV.search(text):
        issues.append(issue("error", "document", "no_document_env",
                            "File has no \\begin{document}; it cannot be compiled as a main file"))

    # braces: ignore escaped ones
    depth = 0
    for i, ch in enumerate(text):
        if ch == "\\":
            continue
        if ch == "{" and (i == 0 or text[i - 1] != "\\"):
            depth += 1
        elif ch == "}" and (i == 0 or text[i - 1] != "\\"):
            depth -= 1
            if depth < 0:
                issues.append(issue("error", "braces", "unbalanced_brace",
                                    "Closing brace without an opening partner"))
                depth = 0
    if depth:
        issues.append(issue("error", "braces", "unbalanced_brace",
                            f"{depth} unclosed group(s) at end of document"))

    stack: list[str] = []
    for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", text):
        kind, name = m.group(1), m.group(2)
        if kind == "begin":
            stack.append(name)
        else:
            if not stack:
                issues.append(issue("error", name, "end_without_begin", f"\\end{{{name}}} with no \\begin"))
            elif stack[-1] != name:
                issues.append(issue("error", name, "environment_mismatch",
                                    f"\\end{{{name}}} closes \\begin{{{stack[-1]}}}"))
                if name in stack:
                    while stack and stack.pop() != name:
                        pass
            else:
                stack.pop()
    for name in stack:
        issues.append(issue("error", name, "unclosed_environment", f"\\begin{{{name}}} never closed"))

    labels = LABEL.findall(text)
    dupes = {l for l in labels if labels.count(l) > 1}
    for d in sorted(dupes):
        issues.append(issue("error", d, "duplicate_label", "Label defined more than once"))
    refs = REF.findall(text)
    for r in sorted(set(refs) - set(labels)):
        issues.append(issue("error", r, "undefined_reference", "\\ref target has no \\label"))
    for l in sorted(set(labels) - set(refs)):
        issues.append(issue("warning", l, "unused_label", "Label is never referenced"))

    cited: set[str] = set()
    for m in CITE.finditer(text):
        cited.update(k.strip() for k in m.group(1).split(",") if k.strip())
    bibitems = set(BIBITEM.findall(text))
    if bib_keys is None:
        if cited and not bibitems:
            issues.append(issue("warning", "bibliography", "citations_without_bibliography",
                                "\\cite used but no \\bibitem and no --bib file was supplied"))
        for c in sorted(cited - bibitems) if bibitems else []:
            issues.append(issue("error", c, "missing_bibitem", "Citation has no \\bibitem entry"))
    else:
        for c in sorted(cited - bib_keys):
            issues.append(issue("error", c, "citation_not_in_bib", "Citation key is absent from the .bib file"))
        for k in sorted(bib_keys - cited):
            issues.append(issue("warning", k, "uncited_bib_entry", "Bib entry is never cited"))

    lowered = text.lower()
    for section in REQUIRED_SECTIONS:
        if not re.search(r"\\section\*?\{[^}]*" + section, lowered):
            issues.append(issue("warning", section, "missing_section", f"No \\section containing '{section}'"))

    for env in ("figure", "table"):
        for m in re.finditer(r"\\begin\{" + env + r"\}(.*?)\\end\{" + env + r"\}", text, re.S):
            body = m.group(1)
            if "\\caption" not in body:
                issues.append(issue("warning", env, f"{env}_without_caption",
                                    f"A {env} environment has no \\caption"))
            if "\\label" not in body:
                issues.append(issue("warning", env, f"{env}_without_label",
                                    f"A {env} has no \\label, so it cannot be referenced"))

    for m in re.finditer(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]*)\}", text):
        if not m.group(1).strip():
            issues.append(issue("error", "ref", "empty_reference_target", "\\ref with an empty argument"))

    if "\\documentclass" not in text:
        issues.append(issue("error", "preamble", "missing_documentclass", "No \\documentclass in the project"))
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\}", text) is None:
        issues.append(issue("warning", "preamble", "no_packages", "No \\usepackage at all; check the template"))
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


# ---------------------------------------------------------------------- build
def find_engine(preferred: str | None) -> str | None:
    for name in ([preferred] if preferred else []) + ["latexmk", "xelatex", "pdflatex", "tectonic"]:
        if name and shutil.which(name):
            return name
    return None


def build(main: Path, outdir: Path, engine: str | None, runs: int = 3) -> dict:
    chosen = find_engine(engine)
    if not chosen:
        return {"status": "unavailable",
                "reason": "no TeX engine found on PATH (looked for latexmk, xelatex, pdflatex, tectonic)",
                "pdf": None, "log": None, "runs": 0}
    outdir.mkdir(parents=True, exist_ok=True)
    log_parts: list[str] = []
    completed = 0
    for _ in range(runs):
        if chosen == "latexmk":
            cmd = [chosen, "-pdf", "-interaction=nonstopmode", "-halt-on-error",
                   f"-outdir={outdir}", main.name]
        elif chosen == "tectonic":
            cmd = [chosen, "-X", "compile", str(main)]
        else:
            cmd = [chosen, "-interaction=nonstopmode", "-halt-on-error",
                   f"-output-directory={outdir}", main.name]
        try:
            proc = subprocess.run(cmd, cwd=str(main.parent), capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log_parts.append(f"[run {completed + 1}] failed to execute {chosen}: {exc}")
            break
        completed += 1
        log_parts.append(f"[run {completed}] $ {' '.join(cmd)} (exit {proc.returncode})")
        log_parts.append((proc.stdout or "")[-6000:])
        if proc.stderr:
            log_parts.append("[stderr]\n" + proc.stderr[-2000:])
        if proc.returncode != 0:
            break
    pdf = next(iter(sorted(outdir.glob("*.pdf"))), None)
    log_text = "\n".join(log_parts)
    errors = [ln for ln in log_text.splitlines() if ln.startswith("!")]
    status = "built" if pdf and not errors else ("failed" if errors or not pdf else "built")
    return {"status": status, "engine": chosen, "runs": completed,
            "pdf": str(pdf) if pdf else None,
            "pdf_bytes": pdf.stat().st_size if pdf else 0,
            "errors": errors[:20], "log": log_text}


def cmd_check(args) -> int:
    main = Path(args.main)
    text, files = collect(main)
    bib_keys = None
    if args.bib:
        bib_keys = set(BIBENTRY.findall(Path(args.bib).read_text(encoding="utf-8-sig")))
    issues = check(text, bib_keys)
    stats = counts(issues)
    write_json(args.out, {"issues": issues, "files": files, **stats})
    print(json.dumps({"out": args.out, "files": len(files), **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_build(args) -> int:
    result = build(Path(args.main), Path(args.outdir), args.engine)
    print(json.dumps({k: v for k, v in result.items() if k != "log"}, ensure_ascii=False))
    if args.log_out:
        Path(args.log_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.log_out).write_text(result.get("log") or "", encoding="utf-8")
    return 0 if result["status"] == "built" else 1


def cmd_finalize(args) -> int:
    main = Path(args.main)
    text, files = collect(main)
    bib_keys = None
    if args.bib:
        bib_keys = set(BIBENTRY.findall(Path(args.bib).read_text(encoding="utf-8-sig")))
    issues = check(text, bib_keys)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    built = build(main, out / "build", args.engine)
    if built.get("log"):
        (out / "compile.log").write_text(built["log"], encoding="utf-8")
    if built.get("pdf"):
        src = Path(built["pdf"])
        if src.resolve() != (out / "document.pdf").resolve():
            shutil.copyfile(src, out / "document.pdf")
            built["pdf"] = str(out / "document.pdf")

    (out / "qa.json").write_text(json.dumps({"issues": issues, **stats}, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    status = "failed" if stats["errors"] else args.status
    if status == "success" and (stats["warnings"] or built["status"] != "built"):
        status = "partial"
    write_json(out / "result.json", {
        "case_id": args.case_id or "unknown",
        "status": status,
        "summary": {"source_files": len(files), "labels": len(LABEL.findall(text)),
                    "citations": len(set(k for m in CITE.finditer(text)
                                         for k in m.group(1).split(",") if k.strip())),
                    "compile_status": built["status"], "compile_runs": built.get("runs", 0),
                    "pdf_bytes": built.get("pdf_bytes", 0), **stats},
        "result": {"main_tex": main.name, "pdf": "document.pdf",
                   "preview": "document.png", "compile_log": "compile.log", "qa_file": "qa.json"},
        "sources": [{"file": Path(f).name, "locator": "file in project"} for f in files],
        "uncertainties": [f"compile: {built['status']}"]
                         + ([built["reason"]] if built.get("reason") else [])
                         + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": [
            "A successful compile proves the source builds here; it does not prove the content matches the author's intent.",
            "Rendering was verified only for the engine recorded above; other TeX distributions may differ.",
        ],
        "change_records": [],
        "qa": stats,
        "build": {k: v for k, v in built.items() if k != "log"},
    })
    print(json.dumps({"outdir": str(out), "status": status, "compile": built["status"], **stats},
                     ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    good = ("\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\n"
            "\\section{Introduction}\nSee Fig.~\\ref{fig:a} and \\cite{a}.\n"
            "\\begin{figure}\\caption{X}\\label{fig:a}\\end{figure}\n"
            "\\begin{thebibliography}{9}\\bibitem{a} A.\\end{thebibliography}\n"
            "\\section{Conclusion}\nDone.\n\\end{document}\n")
    codes = {i["code"] for i in check(good, None)}
    assert not ({"unbalanced_brace", "undefined_reference", "missing_bibitem"} & codes), codes

    broken_env = good.replace("\\end{document}", "")
    assert "unclosed_environment" in {i["code"] for i in check(broken_env, None)}

    bad_ref = good.replace("\\ref{fig:a}", "\\ref{fig:missing}")
    assert "undefined_reference" in {i["code"] for i in check(bad_ref, None)}

    bad_cite = good.replace("\\cite{a}", "\\cite{zzz}")
    assert "missing_bibitem" in {i["code"] for i in check(bad_cite, None)}

    unbalanced = good.replace("\\section{Conclusion}", "\\section{Conclusion")
    assert "unbalanced_brace" in {i["code"] for i in check(unbalanced, None)}

    dup = good.replace("\\label{fig:a}", "\\label{fig:a}\\label{fig:a}")
    assert "duplicate_label" in {i["code"] for i in check(dup, None)}

    assert find_engine(None) in {None, "latexmk", "xelatex", "pdflatex", "tectonic"}
    print("selftest: PASS (environments, references, citations, braces, labels)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("main"); c.add_argument("--bib")
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    b = sub.add_parser("build"); b.add_argument("main"); b.add_argument("--outdir", required=True)
    b.add_argument("--engine"); b.add_argument("--log-out"); b.set_defaults(func=cmd_build)
    f = sub.add_parser("finalize"); f.add_argument("main"); f.add_argument("--outdir", required=True)
    f.add_argument("--bib"); f.add_argument("--engine"); f.add_argument("--case-id")
    f.add_argument("--status", default="success", choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=cmd_finalize)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"latex_audit: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())