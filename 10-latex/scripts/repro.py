#!/usr/bin/env python3
"""Reproducible-build record for a LaTeX project.

The 写作13 rubric's fourth question is 复现得了:

    他人按记录中的模板版本、宏包与字体版本、编译命令与轮次，能否得到同一份产物。

`latex_audit.build` runs the passes and `log_diagnose` explains the errors; neither records
what a second person needs in order to get the same PDF. This module builds that record from
the `.log` the compiler wrote and audits it:

  * **engine and distribution** — which engine, which TeX distribution and year;
  * **package versions** — every `Package: name date v…` line in the log, so a version bump
    that changes output is visible rather than guessed;
  * **fonts** — the font files the document actually loaded (a missing font is the most
    common "works on my machine");
  * **passes and convergence** — how many passes were needed, whether the last one still asks
    for a rerun or leaves references undefined (an unconverged build is not a result);
  * **declared vs detected** — if the record says pdflatex but the log came from xelatex, that
    contradiction is an error, not a footnote.

It can also emit `reproduce.sh`, so the record is executable rather than prose.

Stdlib only, offline, read-only.
"""
from __future__ import annotations

import re

ENGINE_LINE = re.compile(r"(?P<engine>pdfTeX|XeTeX|LuaHBTeX|LuaTeX|pTeX|upTeX|Tectonic)[^\n]*?"
                         r"(?P<version>\d+\.\d+[^\s]*)", re.I)
DISTRO = [
    (re.compile(r"TeX Live (\d{4})", re.I), "TeX Live"),
    (re.compile(r"MiKTeX[^\n]*?(\d+\.\d+)", re.I), "MiKTeX"),
    (re.compile(r"tectonic[^\n]*?(\d+\.\d+)", re.I), "Tectonic"),
]
PACKAGE = re.compile(r"^Package:\s+(?P<name>[\w@.-]+)\s+(?P<date>\d{4}/\d{2}/\d{2})\s+"
                     r"(?P<version>v?[\w.\-+]+)", re.M)
CLASS = re.compile(r"^Document Class:\s+(?P<name>[\w@.-]+)\s+(?P<date>\d{4}/\d{2}/\d{2})\s+"
                   r"(?P<version>v?[\w.\-+]+)", re.M)
FONT = re.compile(r"^(?:File|Font)\s*:\s*(?P<name>[\w.\-]+\.(?:otf|ttf|pfb|tfm|fd|enc))\b", re.M)
RERUN = re.compile(r"Rerun to get|Label\(s\) may have changed|Please rerun", re.I)
UNDEF = re.compile(r"(?:Reference|Citation) [`'][^']+' on page \d+ undefined")
ERROR = re.compile(r"^!|LaTeX Error|Fatal error", re.M)


def parse_log(log: str) -> dict:
    """Everything a second machine needs, read from the compile log itself."""
    engine, version = "unknown", ""
    for m in ENGINE_LINE.finditer(log):
        engine, version = m.group("engine"), m.group("version")
        break
    distribution, distro_version = "unknown", ""
    for pattern, name in DISTRO:
        m = pattern.search(log)
        if m:
            distribution, distro_version = name, m.group(1)
            break
    packages = {}
    for m in PACKAGE.finditer(log):
        packages[m.group("name")] = f"{m.group('date')} {m.group('version')}"
    classes = {}
    for m in CLASS.finditer(log):
        classes[m.group("name")] = f"{m.group('date')} {m.group('version')}"
    fonts = sorted({m.group("name") for m in FONT.finditer(log)})
    return {
        "engine": engine,
        "engine_version": version,
        "distribution": distribution,
        "distribution_version": distro_version,
        "packages": packages,
        "classes": classes,
        "fonts": fonts,
        "asks_for_rerun": bool(RERUN.search(log)),
        "undefined_references": sorted(set(re.findall(r"[`']([^`']+)' on page \d+ undefined", log))),
        "has_error": bool(ERROR.search(log)),
    }


def check_manifest(manifest: dict, log_text: str = "") -> list[dict]:
    """复现得了: the record must pin engine, distribution, packages, command and passes."""
    issues: list[dict] = []
    detected = parse_log(log_text) if log_text else {}

    for field, code, hint in (
        ("engine", "manifest_engine_missing", "name the engine (pdflatex / xelatex / lualatex / tectonic)"),
        ("distribution", "manifest_distribution_missing", "name the TeX distribution and year"),
        ("command", "manifest_command_missing", "record the exact command that was run"),
        ("passes", "manifest_passes_missing", "record how many passes were needed and in which order"),
    ):
        value = manifest.get(field)
        if value in (None, "", [], {}):
            issues.append(issue("error", "manifest", code, f"The build record must {hint}"))

    if str(manifest.get("engine") or "").strip().lower() in {"latex", "tex", "default", "any"}:
        issues.append(issue("warning", "manifest", "manifest_engine_unpinned",
                            f"'{manifest.get('engine')}' does not identify an engine; "
                            "the same source can fail under one and pass under another"))

    declared_engine = str(manifest.get("engine") or "").lower()
    detected_engine = str(detected.get("engine") or "").lower()
    if declared_engine and detected_engine and detected_engine != "unknown":
        mapping = {"pdftex": "pdflatex", "xetex": "xelatex", "luahbtex": "lualatex", "luatex": "lualatex"}
        want = mapping.get(detected_engine, detected_engine)
        if want not in declared_engine and declared_engine not in detected_engine:
            issues.append(issue("error", "manifest", "manifest_engine_contradicts_log",
                                f"the record says '{manifest.get('engine')}' but the log was produced by "
                                f"'{detected.get('engine')} {detected.get('engine_version')}'"))

    packages = manifest.get("packages") or {}
    if not packages:
        issues.append(issue("warning", "manifest", "manifest_packages_missing",
                            "No package versions recorded; a package update can change the output "
                            "without any change to the source"))
    elif detected.get("packages"):
        for name, version in list(packages.items())[:200]:
            found = detected["packages"].get(name)
            if found and str(version).strip() and str(version).strip() not in found:
                issues.append(issue("error", name, "package_version_contradicts_log",
                                    f"record says '{version}', the log loaded '{found}'"))
        missing = sorted(set(detected["packages"]) - set(packages))
        if len(missing) > 12:
            issues.append(issue("info", "manifest", "many_packages_unrecorded",
                                f"{len(missing)} packages loaded by the document are not in the record; "
                                "record at least the ones that affect layout",
                                {"examples": missing[:8]}))
    if not manifest.get("fonts"):
        issues.append(issue("info", "manifest", "manifest_fonts_missing",
                            "No fonts recorded; with XeLaTeX/LuaLaTeX a font substitution changes the PDF"))
    if not str(manifest.get("template_version") or manifest.get("class") or "").strip():
        issues.append(issue("warning", "manifest", "manifest_template_version_missing",
                            "Record the class/template and its version: a template update is the most "
                            "common reason a build stops reproducing"))
    return issues


def check_convergence(build_record: dict, log_text: str = "") -> list[dict]:
    """编译得通: an unconverged or failing build is not a finished result."""
    issues: list[dict] = []
    if str(build_record.get("status") or "") == "unavailable":
        return issues  # no engine on this machine: nothing to judge, reported by the build itself
    passes = build_record.get("passes") or []
    if not passes:
        if build_record.get("status") not in {"unavailable", None, ""}:
            issues.append(issue("warning", "build", "no_pass_recorded",
                                "The build record has no pass information; convergence cannot be judged"))
        return issues

    last = passes[-1]
    if last.get("exit_code") not in (0, None):
        issues.append(issue("error", "build", "last_pass_failed",
                            f"The last pass exited with {last.get('exit_code')}",
                            {"log": last.get("log_tail", "")[:400]}))
    log = log_text or str(last.get("log") or "")
    detected = parse_log(log) if log else {}
    if detected.get("asks_for_rerun"):
        issues.append(issue("error", "build", "not_converged_rerun_requested",
                            "The final pass still asks for a rerun; cross-references or the "
                            "bibliography have not settled, so the PDF is not final"))
    if detected.get("undefined_references"):
        issues.append(issue("error", "build", "unresolved_references_after_build",
                            "References remain undefined after the last pass",
                            {"references": detected["undefined_references"][:10]}))
    if len(passes) >= 3 and detected.get("asks_for_rerun"):
        issues.append(issue("warning", "build", "pass_ceiling_reached",
                            "Three passes were used and the log still asks for another; "
                            "report the pass ceiling instead of looping"))
    bibliography = str(build_record.get("bibliography_tool") or "")
    if bibliography and bibliography.lower() not in {"bibtex", "biber", "none"}:
        issues.append(issue("warning", "build", "unknown_bibliography_tool",
                            f"'{bibliography}' is not bibtex/biber/none"))
    return issues


def render_manifest(manifest: dict, detected: dict) -> str:
    lines = ["# Reproducible build record", ""]
    fields = [("Engine", f"{manifest.get('engine') or detected.get('engine') or '—'} "
                         f"{detected.get('engine_version') or ''}".strip()),
              ("Distribution", f"{manifest.get('distribution') or detected.get('distribution') or '—'} "
                               f"{detected.get('distribution_version') or ''}".strip()),
              ("Template / class", manifest.get("template_version") or manifest.get("class") or "—"),
              ("Command", manifest.get("command") or "—"),
              ("Passes", ", ".join(str(p) for p in (manifest.get("passes") or [])) or "—"),
              ("Bibliography tool", manifest.get("bibliography_tool") or "—"),
              ("Output", manifest.get("output") or "—")]
    lines += ["| Item | Value |", "| --- | --- |"]
    lines += [f"| {k} | {str(v).replace('|', '/')} |" for k, v in fields]
    packages = manifest.get("packages") or detected.get("packages") or {}
    if packages:
        lines += ["", "## Package versions", "", "| Package | Version |", "| --- | --- |"]
        for name, version in sorted(packages.items()):
            lines.append(f"| `{name}` | {version} |")
    classes = detected.get("classes") or {}
    if classes:
        lines += ["", "## Class files", "", "| Class | Version |", "| --- | --- |"]
        for name, version in sorted(classes.items()):
            lines.append(f"| `{name}` | {version} |")
    fonts = manifest.get("fonts") or detected.get("fonts") or []
    if fonts:
        lines += ["", "## Fonts", ""] + [f"- `{f}`" for f in sorted(set(map(str, fonts)))]
    return "\n".join(lines).rstrip() + "\n"


def render_script(manifest: dict) -> str:
    """The record as something a second person can run, not read."""
    engine = str(manifest.get("engine") or "pdflatex")
    main = str(manifest.get("main") or "main.tex")
    passes = manifest.get("passes") or [engine, engine]
    if isinstance(passes, int):
        passes = [engine] * max(1, passes)
    elif isinstance(passes, str):
        passes = [engine] * max(1, sum(c.isdigit() for c in passes) or 2)
    tool = str(manifest.get("bibliography_tool") or "").lower()
    lines = ["#!/bin/sh", "# Reproduce the build exactly as recorded.", "set -e",
             'cd "$(dirname "$0")"']
    if tool == "biber":
        lines.append(f"{engine} {main}")
        stem = main.rsplit(".", 1)[0]
        lines.append(f"biber {stem}")
        lines.append(f"{engine} {main}")
    elif tool == "bibtex":
        stem = main.rsplit(".", 1)[0]
        lines += [f"{engine} {main}", f"bibtex {stem}"]
    for _ in passes:
        lines.append(f"{engine} {main}")
    lines.append(f"echo 'built {main.rsplit('.', 1)[0]}.pdf'")
    return "\n".join(lines) + "\n"


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    log = r"""
This is pdfTeX, Version 3.141592653-2.6-1.40.25 (TeX Live 2023) (preloaded format=pdflatex)
Document Class: article 2023/05/17 v1.4n Standard LaTeX document class
Package: geometry 2020/01/02 v5.9 Page Geometry
Package: hyperref 2023-04-06 v7.00x Hypertext links for LaTeX
Package: booktabs 2020/01/12 v1.61803398 Publication quality tables
File: lmroman10-regular.otf Graphic file (type opentype)
LaTeX Warning: There were undefined references.
LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.
"""
    detected = parse_log(log)
    manifest = {"engine": "xelatex", "distribution": "TeX Live 2022", "command": "xelatex main.tex",
                "passes": 2, "packages": {"geometry": "v5.9"}}
    for i in check_manifest(manifest, log) + check_convergence({"passes": [{"exit_code": 0}]}, log):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
    print(render_script(manifest))
