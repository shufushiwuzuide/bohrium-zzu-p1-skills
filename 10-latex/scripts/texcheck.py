#!/usr/bin/env python3
"""Math, float, template and deliverable checks for a LaTeX project.

`latex_audit.check` catches the structural faults that stop a build (braces, environments,
labels, citation keys). The 写作13 rubric asks for more than a build that runs:

    改得对 — 公式符号与编号、表格数值与列宽、交叉引用与参考文献、版式与模板必填项，
             是否既符合原文意图又符合模板要求
    交得可用 — 交付物是否为结构清楚、可继续编辑和可维护的源码，
               而不是把 PDF、截图或一段无法编译的片段当作结果

So this module checks the things that compile fine and still make the paper wrong:

  * display math that carries no `\\label` but is referenced, or `align` rows whose `\\\\`
    count does not match the line count (a classic silent misalignment);
  * units written in math italic instead of upright, and `\\text{}` used for variables;
  * a `tabular` whose `&` count does not match its column specification, which silently
    shifts every value one column to the right — a data error that no log reports;
  * `\\resizebox`/`\\scalebox`/`\\adjustbox` shrinking a table to fit, which hides overflow
    instead of fixing it (the rubric names this explicitly: 避免溢出裁切和靠缩放掩盖);
  * booktabs rules mixed with `\\hline` in one tabular;
  * template required fields (`\\title`, `\\author`, `\\maketitle`, abstract) missing;
  * the same package loaded twice with different options, and `hyperref` loaded before a
    package that must come first;
  * `\\input`/`\\include`/`\\includegraphics`/`\\bibliography` targets that do not exist on
    disk — a build failure reported before the build;
  * binary content smuggled into the deliverable (base64 images, a screenshot pasted as the
    result) instead of editable source.

Stdlib only, offline, read-only. Every issue carries the file it came from.
"""
from __future__ import annotations

import re
from pathlib import Path

COLSPEC = re.compile(r"\\begin\{(?P<env>tabular\*?|tabularx|longtable|array)\}")
SCALING = re.compile(r"\\(?:resizebox|scalebox|adjustbox|includegraphics\[[^\]]*width\s*=\s*[^\]]*"
                     r"\\(?:textwidth|linewidth)[^\]]*\])\*?\s*\{")
MATH_INLINE = re.compile(r"(?<!\\)\$(?![$])(.+?)(?<!\\)\$", re.S)
DISPLAY_ENVS = ("equation", "equation*", "align", "align*", "gather", "gather*",
                "multline", "multline*", "eqnarray", "eqnarray*")
REQUIRED_FIELDS = {"\\title": "title", "\\author": "author", "\\maketitle": "\\maketitle call"}
BINARY_SIGNS = ("data:image/", "base64,", "iVBORw0KGgo", "/9j/4AAQ", "\\includegraphics{screenshot")


def _iter_files(root: list[Path]) -> list[Path]:
    return [p for p in root if p.exists()]


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def check_math(text: str, filename: str = "") -> list[dict]:
    """公式符号与编号: numbering, alignment, and upright units."""
    issues: list[dict] = []
    for env in DISPLAY_ENVS:
        pattern = re.compile(r"\\begin\{" + re.escape(env) + r"\}(.*?)\\end\{" + re.escape(env) + r"\}", re.S)
        for m in pattern.finditer(text):
            body, line = m.group(1), _line_of(text, m.start())
            numbered = not env.endswith("*")
            rows = [r for r in body.split("\\\\") if r.strip()]
            if numbered and len(rows) > 1 and body.count("&") == 0:
                issues.append(issue("warning", filename, "multi_row_without_alignment",
                                    f"{env} has {len(rows)} rows and no & alignment point; "
                                    "use align and align the relation", {"line": line}))
            if numbered and "\\nonumber" not in body and "\\notag" not in body \
                    and "\\label" not in body and len(rows) >= 1:
                issues.append(issue("info", filename, "numbered_equation_without_label",
                                    "A numbered equation with no \\label cannot be referenced; "
                                    "add one or suppress the number with \\nonumber",
                                    {"line": line}))
    for m in MATH_INLINE.finditer(text):
        body = m.group(1)
        line = _line_of(text, m.start())
        # \mathrm / \text are how units are kept upright; a bare "10 ms" inside math is italic
        for um in re.finditer(r"(?<![\w{])(\d+(?:\.\d+)?)\s*([a-zA-Z]{1,4})\b", body):
            unit = um.group(2)
            if unit.lower() in {"ms", "kg", "mm", "cm", "nm", "hz", "khz", "mhz", "ev", "kev",
                                "mev", "ml", "ul", "mol", "kpa", "mpa", "sec", "min", "deg"}:
                if not re.search(r"\\mathrm\{[^}]*" + unit + r"|\\text\{[^}]*" + unit, body):
                    issues.append(issue("warning", filename, "unit_in_math_italic",
                                        f"unit '{unit}' is written inside math without \\mathrm; "
                                        "units are upright, variables are italic", {"line": line}))
    for m in re.finditer(r"\\text\{([^}]*)\}", text):
        if re.match(r"^\s*[A-Za-z]\s*$", m.group(1) or ""):
            issues.append(issue("info", filename, "variable_in_text_mode",
                                "A single-letter variable inside \\text{} renders upright; "
                                "variables should stay italic", {"line": _line_of(text, m.start())}))
    if text.count("\\left") != text.count("\\right"):
        issues.append(issue("warning", filename, "left_right_unbalanced",
                            f"{text.count('\\left')} \\left versus {text.count('\\right')} \\right; "
                            "unmatched delimiters break the formula silently or loudly"))
    return issues


def _column_count(spec: str) -> int:
    spec = re.sub(r"@\{[^}]*\}|>\{[^}]*\}|<\{[^}]*\}|\*\{[^}]*\}\{[^}]*\}", "", spec)
    return len(re.findall(r"[lcrpmbXSIJ]", spec))


def _brace_groups(text: str) -> list[tuple[str, int]]:
    """Top-level {…} groups with their offsets, so a spec cannot be confused with a caption."""
    out, depth, start = [], 0, -1
    for i, ch in enumerate(text):
        if ch == "{" and (i == 0 or text[i - 1] != "\\"):
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == "}" and (i == 0 or text[i - 1] != "\\"):
            depth -= 1
            if depth == 0 and start >= 0:
                out.append((text[start:i], start))
                start = -1
        elif depth == 0 and out and ch not in " \t\r\n":
            break  # stop at the first token that is not a positional argument
    return out


def _find_spec(text: str, after: int, env: str) -> tuple[str, int] | None:
    """The column specification: first brace group, or the second for tabularx (width first)."""
    groups = _brace_groups(text[after:after + 400])
    if not groups:
        return None
    index = 1 if env == "tabularx" and len(groups) > 1 else 0
    spec, offset = groups[index]
    return spec, after + offset



def check_tables(text: str, filename: str = "") -> list[dict]:
    """表格数值与列宽: column count, alignment of & to the spec, and no scale-to-fit."""
    issues: list[dict] = []
    for m in COLSPEC.finditer(text):
        env = m.group("env")
        found = _find_spec(text, m.end(), env)
        if not found:
            continue
        spec, spec_offset = found
        ncols = _column_count(spec)
        end_marker = "\\end{" + env + "}"
        end = text.find(end_marker, spec_offset)
        body = text[spec_offset + len(spec):end if end != -1 else len(text)]
        line = _line_of(text, m.start())
        if ncols == 0:
            issues.append(issue("warning", filename, "table_spec_unreadable",
                                f"column specification '{spec.strip()[:30]}' has no recognisable columns",
                                {"line": line}))
            continue
        for i, row in enumerate(r for r in re.split(r"\\\\", body) if r.strip()):
            stripped = re.sub(r"\\(?:hline|toprule|midrule|bottomrule|cmidrule\([^)]*\)\{[^}]*\}|\$?"
                              r"rowcolor\{[^}]*\})", "", row)
            stripped = stripped.strip().strip("}{")
            if not stripped.strip(" \t\r\n&"):
                continue  # a row that is only a rule, e.g. the trailing \bottomrule
            if "\\multicolumn" in row:
                continue  # a merged cell legitimately changes the count
            amps = stripped.count("&")
            if amps != ncols - 1:
                issues.append(issue("error", filename, "table_column_count_mismatch",
                                    f"row {i + 1} has {amps + 1} cells but the specification declares "
                                    f"{ncols} columns; every value after the error shifts one column",
                                    {"line": line, "spec": spec.strip()[:40]}))
    for m in SCALING.finditer(text):
        issues.append(issue("warning", filename, "table_scaled_to_fit",
                            "Width scaling used to fit a table or figure; the rubric asks to avoid "
                            "hiding overflow this way — restructure the columns, use tabularx/"
                            "longtable, or split the table", {"line": _line_of(text, m.start())}))
    for m in re.finditer(r"\\begin\{tabular\}(.*?)\\end\{tabular\}", text, re.S):
        body = m.group(1)
        if "\\hline" in body and ("\\toprule" in body or "\\midrule" in body):
            issues.append(issue("warning", filename, "booktabs_mixed_with_hline",
                                "booktabs rules and \\hline in the same tabular produce "
                                "inconsistent rule weight", {"line": _line_of(text, m.start())}))
    return issues


def check_template(text: str, filename: str = "", required: list[str] | None = None) -> list[dict]:
    """版式与模板必填项."""
    issues: list[dict] = []
    for command, label in REQUIRED_FIELDS.items():
        if command not in text:
            issues.append(issue("warning", filename, f"template_missing_{label.replace(chr(92), '')}",
                                f"Template requires {command}; fill it rather than deleting the macro "
                                "that demands it"))
    if "\\begin{abstract}" not in text and "\\abstract{" not in text:
        issues.append(issue("warning", filename, "template_missing_abstract",
                            "No abstract environment found; most journal and thesis templates require one"))
    for item in required or []:
        if item and item not in text:
            issues.append(issue("error", filename, "template_required_item_missing",
                                f"The case marks '{item}' as required by the template and it is absent"))

    seen: dict[str, list[str]] = {}
    for m in re.finditer(r"\\usepackage(?:\[([^\]]*)\])?\{([^}]*)\}", text):
        opts, names = m.group(1) or "", m.group(2)
        for name in names.split(","):
            name = name.strip()
            if name:
                seen.setdefault(name, []).append(opts)
    for name, opts in seen.items():
        if len(opts) > 1 and len(set(opts)) > 1:
            issues.append(issue("error", filename, "package_loaded_twice_with_different_options",
                                f"'{name}' is loaded more than once with options {opts}; "
                                "the last load wins silently"))
    order = [m.group(1).strip() for m in re.finditer(r"\\usepackage(?:\[[^\]]*\])?\{([^}]*)\}", text)]
    order = [part.strip() for group in order for part in group.split(",")]
    if "hyperref" in order:
        for later in ("cleveref", "algorithm", "algorithmic"):
            if later in order and order.index(later) < order.index("hyperref"):
                issues.append(issue("warning", filename, "package_order_risk",
                                    f"'{later}' is loaded before hyperref; load hyperref late "
                                    "(and cleveref after it) or the cross-reference format breaks"))
    return issues


def check_missing_files(text: str, base: Path, filename: str = "") -> list[dict]:
    """交得可用: a referenced file that does not exist is a build failure you can see now."""
    issues: list[dict] = []
    patterns = [
        (re.compile(r"\\(?:input|include)\{([^}]+)\}"), ("", ".tex")),
        (re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}"), ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")),
        (re.compile(r"\\bibliography\{([^}]+)\}"), (".bib",)),
    ]
    for pattern, suffixes in patterns:
        for m in pattern.finditer(text):
            for target in m.group(1).split(","):
                target = target.strip()
                if not target or "\\" in target:
                    continue
                candidates = [base / (target + s) for s in suffixes] if suffixes else [base / target]
                if not any(c.exists() for c in candidates):
                    issues.append(issue("error", filename, "referenced_file_missing",
                                        f"'{target}' is referenced but not found next to {filename or 'the main file'}; "
                                        f"looked for {', '.join(str(c.name) for c in candidates[:3])}",
                                        {"line": _line_of(text, m.start())}))
    return issues


def check_deliverable(text: str, filename: str = "") -> list[dict]:
    """交得可用: the result must be editable source, not a screenshot or an embedded binary."""
    issues: list[dict] = []
    for sig in BINARY_SIGNS:
        if sig in text:
            issues.append(issue("error", filename, "binary_content_in_source",
                                f"Source contains embedded binary data ('{sig[:20]}'); the deliverable "
                                "must be editable text, not a pasted image"))
    if re.search(r"\\includegraphics\{[^}]*(?:screen|截图|screenshot|capture)", text, re.I):
        issues.append(issue("warning", filename, "screenshot_as_result",
                            "A screenshot is used where editable source is expected; keep the "
                            "source and, if a preview is required, render it from the PDF"))
    if len(text.strip()) < 80:
        issues.append(issue("error", filename, "source_too_small",
                            "The file is too small to be a complete compilable document"))
    return issues


def check_table_style(text: str, filename: str = "") -> list[dict]:
    """三线表规范（booktabs）: rules that compile fine but produce a non-compliant paper.

    These rules follow the three-line table convention documented by the open-source
    `latex-paper-en` skill (oceangis/skill_academic-writing-skills, references/TABLE_GUIDE.md
    and scripts/check_tables.py). The implementation here is independent stdlib code that
    reuses the *rules*, not the code; see references/ATTRIBUTION.md.
    """
    issues: list[dict] = []
    has_booktabs = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*booktabs", text))
    has_siunitx = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*siunitx", text))

    for m in re.finditer(r"\\begin\{(table\*?|longtable)\}(.*?)\\end\{\1\}", text, re.S):
        body = m.group(2)
        line = _line_of(text, m.start())

        # 1. booktabs commands without the package: a real compile failure
        uses_rules = re.search(r"\\(?:toprule|midrule|bottomrule)", body)
        if uses_rules and not has_booktabs:
            issues.append(issue("error", filename, "booktabs_not_loaded",
                                "\\toprule/\\midrule/\\bottomrule are used but \\usepackage{booktabs} "
                                "is missing from the preamble; the build stops with an undefined "
                                "control sequence", {"line": line}))

        # 2. \hline / \cline instead of the booktabs rules
        if re.search(r"\\hline", body) and not uses_rules:
            issues.append(issue("warning", filename, "table_hline_instead_of_booktabs",
                                "Table draws \\hline rules; the three-line convention wants "
                                "\\toprule / \\midrule / \\bottomrule", {"line": line}))
        if re.search(r"\\cline", body):
            issues.append(issue("info", filename, "table_cline_instead_of_cmidrule",
                                "\\cline under a sub-header is nicer as \\cmidrule from booktabs",
                                {"line": line}))

        # 3. vertical rules are not part of the three-line convention
        for env_m in re.finditer(r"\\begin\{(tabular\*?|tabularx|longtable|array)\}", body):
            found = _find_spec(body, env_m.end(), env_m.group(1))
            if found and "|" in found[0]:
                issues.append(issue("warning", filename, "table_vertical_line",
                                    f"column specification '{found[0].strip()}' contains a vertical "
                                    "rule; three-line tables have none", {"line": line}))
        if re.search(r"\\vline", body):
            issues.append(issue("warning", filename, "table_vertical_line",
                                "\\vline draws a vertical rule inside a three-line table",
                                {"line": line}))

        # 4. caption above the tabular, label right after the caption
        cap = re.search(r"\\caption", body)
        tab = re.search(r"\\begin\{tabular\*?\}", body)
        if not cap:
            issues.append(issue("warning", filename, "table_without_caption_in_float",
                                "Table float has no \\caption", {"line": line}))
        elif tab and cap.start() > tab.start():
            issues.append(issue("warning", filename, "table_caption_after_tabular",
                                "\\caption comes after the tabular; table captions belong above "
                                "the table", {"line": line}))

        # 5. significance markers need a legend
        if re.search(r"\d\.?\d*\s*\*{1,3}", body) and not re.search(
                r"\*\s*p\s*<|p\s*<\s*0?\.\d|Note[.\.]|注[：:]", body):
            issues.append(issue("info", filename, "table_significance_without_note",
                                "Significance markers (*/**/***) appear without a note defining them; "
                                "add 'Note. * p<0.05; ** p<0.01; *** p<0.001.'", {"line": line}))

        # 6. S columns come from siunitx
        for env_m in re.finditer(r"\\begin\{(tabular\*?|tabularx|longtable)\}", body):
            found = _find_spec(body, env_m.end(), env_m.group(1))
            if found and re.search(r"S(?![A-Za-z])", found[0]) and not has_siunitx:
                issues.append(issue("error", filename, "siunitx_S_without_package",
                                    f"column specification '{found[0].strip()}' uses an S column "
                                    "but \\usepackage{siunitx} is missing from the preamble",
                                    {"line": line}))

    issues.extend(_check_precision(text, filename))
    return issues


def _check_precision(text: str, filename: str) -> list[dict]:
    """同一列小数位数不一致是常见的审稿意见；判据来自三线表指南的精度表。"""
    issues: list[dict] = []
    for m in re.finditer(r"\\midrule(.*?)\\bottomrule", text, re.S):
        rows = [r for r in m.group(1).split("\\\\") if "&" in r]
        if len(rows) < 2:
            continue
        cells = []
        for row in rows:
            cleaned = re.sub(r"\\textbf\{([^}]*)\}", r"\1", row)
            cleaned = re.sub(r"\\$[^$]*\\$|\$[^$]*\$", "", cleaned)
            cells.append([c.strip() for c in cleaned.split("&")])
        width = min(len(r) for r in cells)
        for col in range(width):
            decimals = set()
            for row in cells:
                value = re.sub(r"[^0-9.]", "", row[col])
                if re.fullmatch(r"\d+\.\d+", value):
                    decimals.add(len(value.split(".")[1]))
            if len(decimals) > 1:
                issues.append(issue("warning", filename, "table_precision_inconsistent",
                                    f"column {col + 1} mixes {sorted(decimals)} decimal places; "
                                    "keep one precision per column",
                                    {"line": _line_of(text, m.start())}))
    return issues


def check_all(text: str, base: Path, filename: str = "", required: list[str] | None = None) -> list[dict]:
    return (check_math(text, filename)
            + check_tables(text, filename)
            + check_table_style(text, filename)
            + check_template(text, filename, required)
            + check_missing_files(text, base, filename)
            + check_deliverable(text, filename))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    demo = r"""
\documentclass{article}
\usepackage{hyperref}
\usepackage{cleveref}
\begin{document}
\begin{equation}
E = mc^2
\end{equation}
The symbol $10 ms$ appears here, and $x$ in \text{x}.
\begin{tabular}{lcc}
\hline
a & b \\
1 & 2 & 3 \\
\end{tabular}
\resizebox{\linewidth}{!}{\begin{tabular}{ll} a & b \\ \end{tabular}}
\input{missing-chapter}
\end{document}
"""
    for i in check_all(demo, Path("."), "demo.tex", ["\\keywords"]):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
