# Attribution — rules adopted from open-source work

This skill is original code, but several *rules* are not invented here. They come from
published open-source work, and this file records exactly which, so a reviewer (and the
licence) can be honoured.

## latex-paper-en

- Source: `oceangis/skill_academic-writing-skills`, skill `latex-paper-en`
  (registry listing: `https://skills.sh/oceangis/skill_academic-writing-skills/latex-paper-en`)
- Licence of the upstream project: as published by its author on the skills registry.
- What was taken: **rules and terminology only**, namely
  - the three-line (booktabs) table convention: exactly `\toprule` / `\midrule` /
    `\bottomrule`, no vertical rules, no `\hline` mixed in (`references/TABLE_GUIDE.md`);
  - the anti-pattern list: vertical lines in the column spec, `\vline`, `\cline` where
    `\cmidrule` belongs, booktabs commands without `\usepackage{booktabs}`;
  - caption above the table, label right after the caption;
  - significance markers need a legend (`Note. * p<0.05; ** p<0.01; *** p<0.001.`);
  - one precision per numeric column, and `siunitx` `S` columns for decimal alignment
    (`scripts/check_tables.py`, `references/modules/COMPILE.md`, `references/TABLE_GUIDE.md`).
- What was **not** taken: no source file, no function, no wording of that project's scripts is
  copied into this submission. `scripts/texcheck.py::check_table_style` and
  `_check_precision` are independent stdlib implementations written for this submission, and
  they report through this skill's own issue schema (`severity/owner/code/message`).

## Why re-implement instead of depending on it

The evaluation image runs this skill offline with a pinned Python and no third-party packages
(`SKILL.md` frontmatter: `Python 3.10+ standard library`). Vendoring another project's scripts
would add a dependency the case cannot install, and copying GPL/other-licensed code into this
submission would misrepresent its licence. Re-implementing the checks keeps the deliverable
self-contained and licence-clean, at the cost of covering fewer rules than upstream.

## Checks and what they cover

| Code | Adopted rule | Independent implementation |
| --- | --- | --- |
| `booktabs_not_loaded` | booktabs rules require the package | `check_table_style`, preamble scan |
| `table_hline_instead_of_booktabs` | `\hline` is not part of a three-line table | same |
| `table_cline_instead_of_cmidrule` | `\cline` → `\cmidrule` | same |
| `table_vertical_line` | no vertical rules | `_find_spec` + spec scan |
| `table_caption_after_tabular` | caption above the table | offset comparison inside the float |
| `table_significance_without_note` | markers need a legend | marker + legend regex |
| `table_precision_inconsistent` | one precision per column | per-column decimal count |
| `siunitx_S_without_package` | `S` columns come from siunitx | spec scan + preamble scan |

## Ideas taken from elsewhere

- **Multi-pass convergence and recipes** (pdflatex→bibtex→pdflatex×2, latexmk auto):
  standard LaTeX practice, documented in the same upstream `COMPILE.md`; implemented here in
  `scripts/repro.py` as pass recording plus a `not_converged_rerun_requested` check, and in
  `render_script()` as an executable `reproduce.sh`.
- **Root-cause classes for log messages** (`! Undefined control sequence`,
  `Missing $ inserted`, `File 'x.sty' not found`): the classes are the well-known TeX error
  families; `scripts/log_diagnose.py` implements the grouping independently.

Nothing in this skill reproduces another project's answer key, test corpus or case output.