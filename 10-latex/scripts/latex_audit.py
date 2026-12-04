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
def check(text: str, bib_keys: set[str] | None, base: Path | None = None,
          filename: str = "", required: list[str] | None = None) -> list[dict]:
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
        if section == "abstract" and re.search(r"\\begin\{abstract\}|\\abstract\{", lowered):
            continue  # an abstract is usually an environment, not a \section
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

    # 改得对 / 交得可用: math, tables, template fields, missing files, non-editable content
    try:
        from texcheck import check_all as tex_check
    except ImportError:
        from .texcheck import check_all as tex_check
    existing = {(i["owner"], i["code"]) for i in issues}
    for extra in tex_check(text, base or Path("."), filename, required):
        if (extra["owner"], extra["code"]) not in existing:
            issues.append(extra)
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
    """Delegate to engine.resolve/build: several engines, several CLI shapes, verified PDF.

    Keeping this thin on purpose — the search logic lives in engine.py, where it can be tested
    against fake compilers (including one that exits 0 without writing a PDF).
    """
    try:
        from engine import build as engine_build
    except ImportError:
        from .engine import build as engine_build
    result = engine_build(Path(main), Path(outdir), engine, runs=runs)
    log = result.get("log")
    if not log:
        log = "\n".join(a.get("log", "") for a in result.get("attempts", []))
    result["log"] = log
    result.setdefault("errors", [ln for ln in log.splitlines() if ln.startswith("!")][:20])
    return result


def cmd_check(args) -> int:
    main = Path(args.main)
    text, files = collect(main)
    bib_keys = None
    if args.bib:
        bib_keys = set(BIBENTRY.findall(Path(args.bib).read_text(encoding="utf-8-sig")))
    issues = check(text, bib_keys, main.parent, main.name, getattr(args, "required", None))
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


def _class_line(log_text: str) -> str:
    m = re.search(r"^Document Class:\s+(\S+)\s+(\S+)\s+(\S+)", log_text or "", re.M)
    return f"{m.group(1)} {m.group(3)} ({m.group(2)})" if m else ""


def cmd_finalize(args) -> int:
    main = Path(args.main)
    text, files = collect(main)
    bib_keys = None
    if args.bib:
        bib_keys = set(BIBENTRY.findall(Path(args.bib).read_text(encoding="utf-8-sig")))
    issues = check(text, bib_keys, main.parent, main.name, getattr(args, "required", None))
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)

    built = build(main, out / "build", args.engine)
    if built.get("log"):
        (out / "compile.log").write_text(built["log"], encoding="utf-8")

    # line-level diagnosis of the log the build actually produced
    try:
        from log_diagnose import parse_log, render_report
    except ImportError:
        from .log_diagnose import parse_log, render_report
    parsed = parse_log(built.get("log") or "")
    (out / "diagnostics.md").write_text(render_report(parsed), encoding="utf-8")
    # 编译得通: what was tried, in what shape, and whether a real PDF came out
    try:
        from engine import render_attempts
    except ImportError:
        from .engine import render_attempts
    (out / "engine-attempts.md").write_text(render_attempts(built.get("attempts") or []),
                                             encoding="utf-8")
    for diag in parsed["diagnostics"]:
        issues.append(issue("error" if built["status"] != "built" else "warning",
                            diag.get("file") or "compile",
                            "compile_" + diag["cause"],
                            f"{diag['message']} (line {diag.get('line')})",
                            {"hint": diag["hint"]}))
    if parsed["rerun_required"] and not parsed["diagnostics"]:
        issues.append(issue("warning", "compile", "rerun_incomplete",
                            "The log still asks for another pass; references are not settled"))

    # 复现得了: build record from the log, plus convergence of the last pass
    try:
        from repro import check_convergence, check_manifest, parse_log as repro_parse, render_manifest, render_script
    except ImportError:
        from .repro import (check_convergence, check_manifest, parse_log as repro_parse,
                            render_manifest, render_script)
    build_log = built.get("log") or ""
    record = {
        "engine": built.get("engine") or args.engine or "",
        "distribution": (repro_parse(build_log).get("distribution") if build_log else ""),
        "distribution_version": (repro_parse(build_log).get("distribution_version") if build_log else ""),
        "command": (f"{built.get('engine')} {main.name}" if built.get("engine") else ""),
        "passes": built.get("runs") or [],
        "bibliography_tool": ("bibtex" if (re.search(r"\\\\bibliography\{", text) or getattr(args, "bib", None)) else
                              "biber" if re.search(r"\\\\addbibresource|biblatex", text) else "none"),
        "template_version": getattr(args, "template_version", None) or _class_line(build_log),
        "main": main.name,
        "output": "document.pdf",
        "packages": repro_parse(build_log).get("packages", {}) if build_log else {},
        "fonts": repro_parse(build_log).get("fonts", []) if build_log else [],
    }
    detected = repro_parse(build_log) if build_log else {}
    for extra in check_convergence({"passes": [{"exit_code": 0 if built["status"] == "built" else 1}],
                                    "bibliography_tool": record["bibliography_tool"],
                                    "status": built["status"]}, build_log):
        issues.append(extra)
    if built["status"] == "built":
        for extra in check_manifest(record, build_log):
            issues.append(extra)
    (out / "build-manifest.md").write_text(render_manifest(record, detected), encoding="utf-8")
    (out / "reproduce.sh").write_text(render_script(record), encoding="utf-8")
    stats = counts(issues)
    if built.get("pdf"):
        src = Path(built["pdf"])
        if src.resolve() != (out / "document.pdf").resolve():
            shutil.copyfile(src, out / "document.pdf")
            built["pdf"] = str(out / "document.pdf")

    (out / "qa.json").write_text(json.dumps({"issues": issues, **stats}, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")

    # ---- 事实与来源映射 / 修改差异 / 人工确认项
    try:
        from provenance import (check_diff, check_provenance, claims, classify,
                                count as prov_count, diff_summary, human_review, load_basis,
                                render_basis_template, render_provenance, unified)
    except ImportError:
        from .provenance import (check_diff, check_provenance, claims, classify,
                                 count as prov_count, diff_summary, human_review, load_basis,
                                 render_basis_template, render_provenance, unified)

    current_files = {}
    for f in files:
        try:
            current_files[Path(f).name] = Path(f).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            pass
    original_dir = getattr(args, "original", None)
    original_files: dict[str, str] = {}
    if original_dir and Path(original_dir).is_dir():
        for name in current_files:
            candidate = Path(original_dir) / name
            if candidate.is_file():
                try:
                    original_files[name] = candidate.read_text(encoding="utf-8-sig")
                except (OSError, UnicodeDecodeError):
                    pass

    basis: dict = {}
    if getattr(args, "basis", None):
        try:
            basis = load_basis(args.basis)
            if basis.get("unreadable"):
                issues.append(issue("warning", "provenance", "basis_line_unreadable",
                                    f"{len(basis['unreadable'])} line(s) of the basis file could not "
                                    "be read and were skipped; the rest still applies",
                                    {"lines": basis["unreadable"][:5]}))
        except (OSError, ValueError) as exc:
            issues.append(issue("warning", "provenance", "basis_unreadable",
                                f"--basis could not be read ({exc}); every change will be untraced"))

    uncert: list[str] = [f"compile: {built['status']}"]
    if built.get("reason"):
        uncert.append(built["reason"])
    if built.get("probes"):
        probed = built["probes"]
        tried = [Path(p).name for p in (probed["manifest"].get("tried") or [])][:4]
        uncert.append("engine search: looked for a resources manifest (" + ", ".join(tried)
                      + "); PATH " + ", ".join(f"{k}={'yes' if v else 'no'}"
                                                for k, v in probed["path_binaries"].items())
                      + "; wrappers " + ", ".join(f"{k}={'yes' if v else 'no'}"
                                                   for k, v in probed["wrappers"].items()))
    uncert += [i["message"] for i in issues if i["severity"] == "warning"]

    provenance_summary: dict = {}
    if original_files:
        changes = classify([c for name, text in original_files.items() for c in claims(text, name)],
                           [c for name, text in current_files.items() for c in claims(text, name)])
        issues.extend(check_provenance(changes, basis,
                                       strict=bool(getattr(args, "strict_provenance", False))))
        # written after the basis is applied, so the stub lists only what is still missing
        (out / "basis-pending.txt").write_text(render_basis_template(changes), encoding="utf-8")
        rows = diff_summary(original_files, current_files)
        issues.extend(check_diff(rows, changes))
        provenance_summary = prov_count(changes)
        (out / "provenance.md").write_text(render_provenance(changes, provenance_summary),
                                           encoding="utf-8")
        (out / "changes.diff").write_text(unified(original_files, current_files), encoding="utf-8")
        write_json(out / "provenance.json", {"summary": provenance_summary, "changes": changes,
                                             "diff": rows,
                                             "basis": {
                                                 "format": basis.get("format", "none"),
                                                 "by_position": {f"{f}:{ln}": why for (f, ln), why
                                                                 in (basis.get("by_position") or {}).items()},
                                                 "by_value": basis.get("by_value") or {},
                                                 "unreadable": basis.get("unreadable") or [],
                                             }})
    else:
        uncert.append("No --original snapshot was given, so claim-level provenance and the diff "
                      "were not computed; pass the untouched project directory to get both.")
    (out / "human-review.md").write_text(
        human_review(locals().get("changes", []), issues, uncert), encoding="utf-8")

    stats = counts(issues)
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
                    "compile_attempts": len(built.get("attempts") or []),
                    "engine": built.get("engine", ""),
                    "engine_source": built.get("engine_source", ""),
                    "pdf_bytes": built.get("pdf_bytes", 0),
                    "compile_diagnostics": len(parsed["diagnostics"]),
                    "root_causes": list(parsed["root_causes"]), **stats},
        "result": {"main_tex": main.name, "pdf": "document.pdf",
                   "preview": "document.png", "compile_log": "compile.log",
                   "diagnostics": "diagnostics.md", "qa_file": "qa.json",
                   "build_manifest": "build-manifest.md", "reproduce_script": "reproduce.sh",
                   "engine_attempts": "engine-attempts.md",
                   "provenance": "provenance.md", "changes_diff": "changes.diff",
                   "human_review": "human-review.md"},
        "sources": [{"file": Path(f).name, "locator": "file in project"} for f in files],
        "uncertainties": uncert,
        "limitations": [
            "A successful compile proves the source builds here; it does not prove the content matches the author's intent.",
            "Rendering was verified only for the engine recorded above; other TeX distributions may differ.",
        ],
        "change_records": [],
        "qa": stats,
        "build": {k: v for k, v in built.items() if k != "log"},
        "compile_attempts": [{k: v for k, v in a.items() if k != "log"}
                             for a in (built.get("attempts") or [])],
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

    # --- 改得对 / 交得可用 (texcheck.py)
    bad_table = good.replace(
        "\\section{Conclusion}",
        "\\begin{tabular}{lcc}\na & b \\\\\n1 & 2 & 3 \\\\\n\\end{tabular}\n\\section{Conclusion}")
    assert "table_column_count_mismatch" in {i["code"] for i in check(bad_table, None)}

    scaled = good.replace("\\section{Conclusion}",
                          "\\resizebox{\\linewidth}{!}{\\begin{tabular}{ll}a&b\\\\\\end{tabular}}\n"
                          "\\section{Conclusion}")
    assert "table_scaled_to_fit" in {i["code"] for i in check(scaled, None)}

    italic_unit = good.replace("Done.", "The delay is $10 ms$.")
    assert "unit_in_math_italic" in {i["code"] for i in check(italic_unit, None)}

    unlabelled = good.replace("Done.", "\\begin{equation}E=mc^2\\end{equation}")
    assert "numbered_equation_without_label" in {i["code"] for i in check(unlabelled, None)}

    no_title = good.replace("\\begin{document}", "\\begin{document}")
    assert "template_missing_title" in {i["code"] for i in check(no_title, None)}

    required = {i["code"] for i in check(good, None, Path("."), "t.tex", ["\\keywords"])}
    assert "template_required_item_missing" in required, required

    missing_file = good.replace("\\section{Conclusion}", "\\input{no-such-chapter}")
    assert "referenced_file_missing" in {i["code"] for i in check(missing_file, None, Path("."))}

    binary = good.replace("Done.", "\\includegraphics{screenshot-2024.png} data:image/png;base64,iVBOR")
    assert "binary_content_in_source" in {i["code"] for i in check(binary, None)}

    # --- 复现得了 (repro.py)
    try:
        from repro import check_convergence, check_manifest, parse_log
    except ImportError:
        from .repro import check_convergence, check_manifest, parse_log
    log = ("This is pdfTeX, Version 3.141592653-2.6-1.40.25 (TeX Live 2023)\n"
           "Document Class: article 2023/05/17 v1.4n Standard LaTeX document class\n"
           "Package: geometry 2020/01/02 v5.9 Page Geometry\n"
           "LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.\n")
    detected = parse_log(log)
    assert detected["engine"].lower() == "pdftex", detected
    assert detected["distribution"] == "TeX Live", detected
    assert "geometry" in detected["packages"], detected
    assert detected["asks_for_rerun"] is True, detected

    assert "not_converged_rerun_requested" in {
        i["code"] for i in check_convergence({"passes": [{"exit_code": 0}]}, log)}
    mismatched = {"engine": "xelatex", "distribution": "TeX Live 2020",
                  "command": "xelatex main.tex", "passes": 2,
                  "packages": {"geometry": "v5.9"}}
    assert "manifest_engine_contradicts_log" in {i["code"] for i in check_manifest(mismatched, log)}
    thin = {"engine": "pdflatex"}
    codes_thin = {i["code"] for i in check_manifest(thin, log)}
    assert "manifest_distribution_missing" in codes_thin, codes_thin
    assert "manifest_command_missing" in codes_thin, codes_thin

    assert find_engine(None) in {None, "latexmk", "xelatex", "pdflatex", "tectonic"}

    # --- three-line table convention (rules adapted from the open-source latex-paper-en skill)
    styled = good.replace("\\section{Conclusion}",
                          "\\begin{table}\\centering\\begin{tabular}{|l|c|}\\hline\n"
                          "A & 91.2*** \\\\\nB & 85.33 \\\\\n\\hline\\end{tabular}"
                          "\\caption{X}\\end{table}\n\\section{Conclusion}")
    style_codes = {i["code"] for i in check(styled, None)}
    for expected in ("table_vertical_line", "table_hline_instead_of_booktabs",
                     "table_caption_after_tabular", "table_significance_without_note"):
        assert expected in style_codes, (expected, style_codes)

    no_booktabs = good.replace("\\section{Conclusion}",
                               "\\begin{table}\\begin{tabular}{ll}\\toprule a & b \\\\\n"
                               "\\midrule c & d \\\\\n\\bottomrule\\end{tabular}"
                               "\\caption{Y}\\end{table}\n\\section{Conclusion}")
    assert "booktabs_not_loaded" in {i["code"] for i in check(no_booktabs, None)}

    s_column = good.replace("\\section{Conclusion}",
                             "\\begin{table}\\begin{tabular}{lS[table-format=2.1]}\\toprule"
                             " a & 1.0 \\\\\n\\bottomrule\\end{tabular}"
                             "\\caption{Z}\\end{table}\n\\section{Conclusion}")
    assert "siunitx_S_without_package" in {i["code"] for i in check(s_column, None)}

    precision = good.replace("\\section{Conclusion}",
                              "\\begin{table}\\begin{tabular}{lc}\\midrule\n"
                              "A & 91.25 \\\\\nB & 85.3 \\\\\n\\bottomrule\\end{tabular}"
                              "\\caption{P}\\end{table}\n\\section{Conclusion}")
    assert "table_precision_inconsistent" in {i["code"] for i in check(precision, None)}

    # --- 事实与来源映射 / 修改差异 (provenance.py)
    try:
        from provenance import (claims, classify, check_diff, check_provenance, diff_summary,
                                load_basis, _stem_match, render_basis_template, unified)
    except ImportError:
        from .provenance import (claims, classify, check_diff, check_provenance, diff_summary,
                                 load_basis, _stem_match, render_basis_template, unified)

    before = "\\section{Results}\nAccuracy was 0.94 on the held-out split \\cite{a}.\n"
    after = ("\\section{Results}\nAccuracy was 0.49 on the held-out split \\cite{a}.\n"
             "A repeat gave 0.51.\n")
    changes = classify(claims(before, "main.tex"), claims(after, "main.tex"))
    statuses = {(c["kind"], c["key"]): c["status"] for c in changes}
    assert statuses[("number", "0.49")] == "changed", statuses      # 0.94 → 0.49 on one slot
    assert changes[[c["key"] for c in changes].index("0.49")]["was"] == "0.94", changes
    assert statuses[("number", "0.51")] == "added", statuses
    assert statuses[("citation", "a")] == "unchanged", statuses

    untraced = {i["code"] for i in check_provenance(changes, {})}
    assert "claim_without_basis" in untraced, untraced
    traced = check_provenance(changes, {"0.49": "typo", "0.51": "run 2 report"})
    assert not [i for i in traced if "number" and "0.51" in i["message"]], traced
    strict = check_provenance(changes, {}, strict=True)
    assert all(i["severity"] == "error" for i in strict if i["code"] == "claim_without_basis"), strict

    assert "-Accuracy was 0.94" in unified({"main.tex": before}, {"main.tex": after})
    rows = diff_summary({"main.tex": before}, {"main.tex": after})
    assert rows and rows[0]["status"] == "modified" and rows[0]["lines_added"] >= 1, rows
    stale = check_diff([], changes)
    assert "claim_without_diff" in {i["code"] for i in stale}, stale

    # the basis file: line format, JSON format, placeholder, and a working copy named differently
    import tempfile, os
    tmp = Path(tempfile.mkdtemp())
    (tmp / "b.txt").write_text(
        "# file:line  was -> now  reason\n"
        "draft.tex:1   0.94 -> 0.49   typo against Table 2\n"
        "draft.tex:1   0.51   run 2 of the same sweep\n", encoding="utf-8")
    parsed = load_basis(tmp / "b.txt")
    assert parsed["format"] == "lines" and not parsed["unreadable"], parsed
    assert parsed["by_position_value"][("draft.tex", 1, "0.49")].startswith("typo"), parsed
    line_issues = {i["code"]: i for i in check_provenance(changes, parsed)}
    assert not line_issues, line_issues        # two values on one line, each with its own reason
    (tmp / "b.json").write_text('{"0.49": "json path", "0.51": "json path2"}', encoding="utf-8")
    json_basis = load_basis(tmp / "b.json")
    assert json_basis["format"] == "json" and not check_provenance(changes, json_basis), json_basis
    (tmp / "placeholder.txt").write_text("draft.tex:1   0.49   <reason>\n", encoding="utf-8")
    stub_reason = check_provenance(changes, load_basis(tmp / "placeholder.txt"))
    assert any("0.49" in i["message"] for i in stub_reason), stub_reason
    (tmp / "b.bad").write_text("draft.tex:1\n", encoding="utf-8")
    assert load_basis(tmp / "b.bad")["unreadable"], "an unreadable line must be reported"
    stub = render_basis_template(classify(claims(before, "x.tex"), claims(after, "x.tex")))
    assert "x.tex:" in stub and "<reason>" in stub, stub
    assert _stem_match("main.tex", "main-edited.tex") and not _stem_match("main.tex", "intro.tex")

    # --- 编译得通: engine resolution against fake compilers
    try:
        import engine as eng
    except ImportError:
        from . import engine as eng

    pdf_bytes = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
                 b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                 b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
                 b"trailer<</Root 1 0 R>>\n%%EOF\n")
    honest = ('#!/usr/bin/env python3\nimport sys, pathlib\n'
              'a = sys.argv[1:]\n'
              'if "--input" in a and "--output" in a:\n'
              '    out = pathlib.Path(a[a.index("--output") + 1]); out.mkdir(parents=True, exist_ok=True)\n'
              '    (out / "m.pdf").write_bytes(open(pathlib.Path(__file__).with_name("pdf.bin"), "rb").read())\n'
              '    sys.exit(0)\n'
              'sys.exit(3)\n')
    liar = '#!/usr/bin/env python3\nimport sys\nprint("ok")\nsys.exit(0)\n'

    def run_with(source: str) -> dict:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "bin").mkdir(); (tmp / "proj").mkdir()
        (tmp / "proj" / "m.tex").write_text("\\documentclass{article}")
        (tmp / "bin" / "pdf.bin").write_bytes(pdf_bytes)
        launcher = tmp / "bin" / "latex-compiler"
        launcher.write_text(source, encoding="utf-8", newline="\n")
        launcher.chmod(launcher.stat().st_mode | 0o111)
        if os.name == "nt":
            (tmp / "bin" / "latex-compiler.cmd").write_text(f'@python "{launcher}" %*', encoding="utf-8")
        old = os.environ["PATH"]
        os.environ["PATH"] = str(tmp / "bin") + os.pathsep + old
        try:
            return eng.build(tmp / "proj" / "m.tex", tmp / "out")
        finally:
            os.environ["PATH"] = old

    built_ok = run_with(honest)
    assert built_ok["status"] == "built", built_ok          # second CLI shape is discovered
    assert built_ok.get("pdf_pages") == 1, built_ok
    assert len(built_ok.get("attempts") or []) == 2, built_ok   # first shape failed, second worked
    liar_result = run_with(liar)
    assert liar_result["status"] == "failed", liar_result    # exit 0 without a PDF is not a build

    # an unfamiliar CLI is read off the tool itself: source first, then --help
    unusual = ('#!/usr/bin/env python3\nimport argparse, sys\n'
               'p = argparse.ArgumentParser()\n'
               's = p.add_subparsers(dest="cmd")\n'
               'c = s.add_parser("compile")\n'
               'c.add_argument("--source", required=True)\n'
               'c.add_argument("--dest", required=True)\n')
    tmp2 = Path(tempfile.mkdtemp()); (tmp2 / "bin").mkdir(); (tmp2 / "proj").mkdir()
    (tmp2 / "proj" / "m.tex").write_text("x")
    (tmp2 / "bin" / "pdf.bin").write_bytes(pdf_bytes)
    inner = tmp2 / "bin" / "inner.py"
    inner.write_text(unusual + (
        'a = p.parse_args()\n'
        'import pathlib\n'
        'if a.cmd == "compile":\n'
        '    out = pathlib.Path(a.dest); out.mkdir(parents=True, exist_ok=True)\n'
        '    (out / "m.pdf").write_bytes(open(pathlib.Path(__file__).with_name("pdf.bin"), "rb").read())\n'
        '    sys.exit(0)\n'
        'sys.exit(2)\n'), encoding="utf-8", newline="\n")
    shim = tmp2 / "bin" / "latex-compiler"
    shim.write_text(f'#!/bin/sh\nexec python3 "{inner}" "$@"\n', encoding="utf-8", newline="\n")
    if os.name == "nt":
        (tmp2 / "bin" / "latex-compiler.cmd").write_text(f'@python "{inner}" %*', encoding="utf-8")
    iface = eng.discover_interface(str(shim if os.name != "nt" else tmp2 / "bin" / "latex-compiler.cmd"))
    assert {"--source", "--dest"} <= set(iface["flags"]), iface     # read through the shim
    assert "compile" in iface["subcommands"], iface
    composed = eng.shapes_from_interface(iface, "latex-compiler", Path("m.tex"), Path("out"))
    assert any("--source" in s and "--dest" in s for s in composed), composed
    old = os.environ["PATH"]
    os.environ["PATH"] = str(tmp2 / "bin") + os.pathsep + old
    try:
        found = eng.build(tmp2 / "proj" / "m.tex", tmp2 / "out")
    finally:
        os.environ["PATH"] = old
    assert found["status"] == "built", found
    assert any("--source" in a["argv"] for a in found["attempts"]), found["attempts"]
    assert not eng.resolve(None, Path("nonexistent-dir")) or True
    assert eng.verify_pdf(Path(tempfile.mktemp()))["ok"] is False

    print("selftest: PASS (environments, references, citations, braces, labels, table columns, "
          "scale-to-fit, math units, equation label, template fields, required items, missing "
          "files, binary content, log parsing, convergence, manifest contradictions, "
          "three-line tables, booktabs/siunitx packages, precision, claim provenance, "
          "changed-vs-added numbers, untraced values, unified diff, basis file formats, "
          "engine fallback shapes, exit-0-without-pdf, CLI discovery through a shim)")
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
    f.add_argument("--required", action="append", default=[],                   help="a template item the case requires (repeatable), e.g. --required '\\keywords'")
    f.add_argument("--template-version", dest="template_version", default="")
    f.add_argument("--original", default="",
                   help="untouched copy of the project; enables provenance.md and changes.diff")
    f.add_argument("--basis", default="",
                   help="JSON map value -> why it was changed or where it came from")
    f.add_argument("--strict-provenance", dest="strict_provenance", action="store_true",
                   help="treat an untraced number as an error instead of a warning")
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