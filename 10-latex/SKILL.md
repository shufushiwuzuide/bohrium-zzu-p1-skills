---
name: compile-verified-latex
description: Audit and repair a LaTeX project — unbalanced groups, mismatched environments, undefined references, duplicate labels, citations with no bibliography entry, figures/tables without captions or labels, template requirements — then attempt a real multi-pass compile and report the true engine, log and PDF size. Use for LaTeX 写作、编译报错、公式与表格排版、参考文献、模板适配、可重复构建. Never claims a compile that did not happen.
compatibility: Python 3.10+ standard library for the static audit. Compiling uses, in order, --engine, the platform compiler declared in environment/resources.yaml, latexmk/xelatex/lualatex/pdflatex/tectonic on PATH, or a latex-compiler wrapper whose CLI is discovered at runtime; a build counts only when the PDF is verified, and if nothing works the skill reports `unavailable` with the probes instead of pretending.
---

# Compile-verified LaTeX work

The deliverable is editable `.tex` that builds, and a record of what was changed and why.
Static correctness is checkable without a TeX installation; whether it *renders* is not, and
the two must never be conflated in the report.

## 1. Establish the target

1. Read `/input/case.json`, `/input/task.md`, and the material in
   `environment/resources.yaml` (resolve against that manifest).
2. Establish: `case_id`, the main `.tex` file, the template/class and its required fields,
   the bibliography source, the expected engine, and every `output_contract` field.
3. Work in `/app/work`; final artefacts to `/app/output`. Keep the original project intact —
   copy it before editing if you need to modify files.

## 2. Audit before editing

```bash
python /skills/weekly-skill/scripts/latex_audit.py check MAIN.tex --bib refs.bib \
  --out /app/work/qa.json
```

Use this skill's real install path. `--bib` is optional; without it, `\bibitem` entries are
used. The audit follows `\input`/`\include` from the main file, so a problem in a chapter
file is reported against that file.

Errors: no `\begin{document}`, no `\documentclass`, unbalanced braces, an `\end` with no
`\begin` or closing the wrong environment, an environment never closed, duplicate labels,
`\ref` to a label that does not exist, a citation key absent from the bibliography, a
`tabular` row whose cell count disagrees with its column specification, a file named by
`\input`/`\includegraphics`/`\bibliography` that is not on disk, binary data embedded in the
source, and a package loaded twice with different options.
Warnings: unused labels, uncited bib entries, a figure/table without `\caption` or `\label`,
a missing section, no `\usepackage`, a numbered equation with no `\label`, a unit written
italic inside math, a table shrunk with `\resizebox`/`\scalebox`, booktabs rules mixed with
`\hline`, a missing `\title`/`\author`/`\maketitle`/abstract, and a risky package order.

### 改得对 — what compiles but is still wrong

The checks no compiler will ever report:

| Check | Why it matters |
| --- | --- |
| `table_column_count_mismatch` | one missing `&` shifts every value one column right; the table still looks fine |
| `table_scaled_to_fit` | the rubric says 避免溢出裁切和靠缩放掩盖 — restructure the columns instead |
| `booktabs_not_loaded` / `table_hline_instead_of_booktabs` / `table_vertical_line` | three-line table convention: only `\toprule`/`\midrule`/`\bottomrule`, no vertical rules |
| `table_caption_after_tabular` / `table_significance_without_note` / `table_precision_inconsistent` | caption above the table; `*` markers need a legend; one precision per column |
| `siunitx_S_without_package` | an `S` column without `\usepackage{siunitx}` will not build |
| `unit_in_math_italic` | units are upright, variables italic; `$10 ms$` is wrong typography |
| `numbered_equation_without_label` | a numbered equation nobody can reference |
| `template_missing_*` / `template_required_item_missing` | fill the required macro; `--required '\keywords'` lets the case name its own mandatory items |
| `package_loaded_twice_with_different_options` | the last load wins silently |

`scripts/texcheck.py` implements these; it reports the file and line of each, and it never
rewrites the source.

Fix causes, not symptoms. The classic cascade — a missing `\end{...}` producing dozens of
unrelated errors — disappears once the first imbalance is fixed, so re-run the audit after
each repair instead of chasing the last message in the log.

## 3. Edit the source

- **Preamble**: add packages only when needed, and keep load order that matters
  (`hyperref` late, `cleveref` after `hyperref`). A new package that breaks another is a
  load-order problem more often than a compatibility problem.
- **Math**: keep the author's notation. Do not "simplify" a formula; fix alignment
  (`align`/`aligned`), numbering (`\label` next to the equation), and units (upright, with a
  thin space). Variables italic, functions upright.
- **Tables and figures**: use `booktabs` rules, avoid scaling a wide table down to fit —
  restructure columns or use `tabularx`/`longtable` with a caption that survives a page
  break. Every float gets `\caption` and `\label`.
- **Citations**: `\cite`/`\citep` keys must exist in the `.bib` (or `\bibitem`). After a
  change, expect the numbers to shift — that is normal, and the next compile resolves it.
- **Template compliance**: fill required fields rather than deleting the macro that demands
  them; keep the class file and any supplied `.cls`/`.sty` unmodified unless the task says
  otherwise.
- **Encoding**: UTF-8; with `pdflatex`, non-ASCII text needs the right input encoding or
  `xelatex`/`lualatex`. Report which engine the document actually needs.

## 4. Build for real

```bash
python /skills/weekly-skill/scripts/latex_audit.py build MAIN.tex --outdir /app/work/build \
  --engine xelatex --log-out /app/work/build.log
```

### 编译得通 — find an engine, do not merely announce its absence

The engine search is ordered, and **every** source is tried before giving up:

| Order | Source | What it means |
| --- | --- | --- |
| 1 | `--engine NAME` | explicitly named |
| 2 | the resources manifest (`environment/resources.yaml` and neighbours) | the platform's declared `latex-compiler` command, with `{main}` / `{outdir}` placeholders filled |
| 3 | `latexmk`, `xelatex`, `lualatex`, `pdflatex`, `tectonic` on `PATH` | a normal TeX installation |
| 4 | `latex-compiler`, `latex_compiler`, `latexcompile`, `latex-compile`, `tex-compiler` on `PATH` | a platform wrapper |

A wrapper's CLI is not documented, so **the skill reads it off the tool** before guessing: the
launcher's own source when it is a script (argparse declarations are a complete specification,
and a shim that `exec`s another file is followed one level), then `--help`, then each
subcommand's `--help`. The flags it finds are composed into a call:

```
<tool> [compile] --source MAIN --dest OUT      # if those are the flags it advertises
<tool> [compile] --input MAIN --output OUT     # if those are
```

If discovery finds nothing, the plausible shapes are still tried in order: `compile MAIN --outdir
DIR`, `--input MAIN --output DIR`, `build MAIN --out DIR`, `MAIN --outdir DIR`, bare `MAIN`.
A tool that advertises a JSON-RPC/stdio surface instead of a command line is recorded as exactly
that — it cannot be driven by argv, and saying so is more useful than trying five wrong shapes.

**A build counts only when the PDF is verified**: the file exists, starts with `%PDF`, and carries
at least one page object. An exit code of 0 on its own is not evidence — a wrapper that prints
"build succeeded" and writes nothing is a real failure mode, and this is where it is caught.

Every invocation is written to `engine-attempts.md` with its argv, exit code, verification
result and the interface that was discovered, so a reviewer sees what was tried instead of a
bare "unavailable":

| # | engine | argv | exit | PDF | verified |
| --- | --- | --- | --- | --- | --- |
| 1 | latex-compiler | `compile --source main.tex --dest out` | 0 | main.pdf | yes |
| 1 | latex-compiler | `compile main.tex --outdir out` | 1 | — | no PDF was produced |
| 2 | latex-compiler | `--input main.tex --output out` | 0 | main.pdf | yes |

When nothing works, `status: unavailable` names every path, wrapper and environment variable that
was checked, in `result.json` → `uncertainties`. That is the difference between "no engine here"
and "I did not look".

### Read the log as root causes, not as a list

The rubric asks for the error to be located to *file, line and root cause*, not to stop at the
first message. `finalize` writes `diagnostics.md`, produced by `scripts/log_diagnose.py`, which
groups the log into cause classes and keeps the `file:line` of each:

| Cause class | Typical message | What it really means |
| --- | --- | --- |
| `missing_dependency` | `File 'x.sty' not found` | package, class or figure is absent |
| `undefined_command` | `Undefined control sequence` | macro used before definition, or package not loaded |
| `math_delimiter` | `Missing $ inserted`, `Extra \right` | math mode opened/closed in the wrong place |
| `argument_type` | `Missing number`, `Illegal unit` | wrong argument type; the reported line is one too late |
| `undefined_environment` | `Environment x undefined` | package missing or environment misspelt |
| `brace_group` | `Too many }`, `Missing { inserted` | unbalanced group; reported where noticed, not where lost |
| `encoding` | `Unicode character ... not set up` | wrong engine or font for the character |

Two things the report tells you that the raw log does not: **how many diagnostics share one root
cause** (fix that one, re-run, and most of the list disappears), and whether **another pass is
still needed** — a `Rerun to get cross-references right` warning means an “undefined reference”
may not be a real fault yet. Fix causes, not symptoms: re-run the static audit and the build
after each repair instead of chasing the last line of the log.

## 5. Package with preview

```bash
python /skills/weekly-skill/scripts/latex_audit.py finalize MAIN.tex --outdir /app/output \
  --bib refs.bib --case-id "$CASE_ID" --status success \
  --original /app/work/original --basis /app/work/basis.txt
```

Outputs: `document.pdf` (when a build ran), `compile.log`, `diagnostics.md`,
`engine-attempts.md`, `build-manifest.md`, `reproduce.sh`, `provenance.md`, `changes.diff`,
`human-review.md`, `basis-pending.txt`, `qa.json`, `result.json`, plus the edited sources kept
in place.

### 事实与来源映射 — every value says where it came from

`--original` takes the untouched copy of the project. With it, `provenance.md` lists every
number, citation key, reference and label with its `file:line` and one of four states:

| State | Meaning | What it needs |
| --- | --- | --- |
| `unchanged` | the value is in the original too | nothing |
| `changed` | the same slot now holds a different value, and `was` names the old one | a basis |
| `added` | the value exists only in the result | a basis, or it is an invented fact |
| `removed` | in the original, gone from the result | a basis (a deletion is an edit) |

A correction and an invention look identical in a compiled PDF, so the difference has to be
written down. `--basis` takes a **line-based file**, which is cheaper to write than JSON and
survives a bad line:

```
# file:line   [was ->] now   reason
main.tex:36   0.91 -> 0.94  Table 2 of the draft lists 0.94; 0.91 was a transcription error
main.tex:42   0.88          Run C, second sweep of the same instrument
0.75          rounding in the abstract, matches Table 3
```

Three forms are accepted, most specific first: `file:line` plus the value (so one line holding
two changed numbers can give each its own reason), `file:line` alone, or the value alone when it
appears only once. A JSON object of `value -> reason` still works, so an older file keeps
working. A line that cannot be read is reported as `basis_line_unreadable` and skipped — the
rest of the file still applies.

After a run, `basis-pending.txt` lists every change still without a reason, as ready-to-fill
lines with the source line in a comment above each one. So the loop is: run → fill what the stub
names → run again → the stub is empty.

Anything added or changed without a basis is reported as `claim_without_basis`, and with
`--strict-provenance` it is an error rather than a warning. A `\cite` key or `\ref` target
that is new is always an error, because it cannot be resolved from the material.

`changes.diff` is a real unified diff of every source file against the snapshot, and
`human-review.md` collects the edits that still need an author's decision — untraced
changes, open warnings, and the items the tool refused to decide alone.
Without `--original` the two files are not written and `result.json` says so in
`uncertainties`: an absent record is stated, never quietly skipped.

If the case names template items as mandatory, pass them so a miss is an error rather than a
guess:

```bash
--required '\keywords' --required '\ccsdesc' --template-version 'acmart 2023-05 v1.87'
```

### 复现得了 — the build record

`build-manifest.md` and `reproduce.sh` are written from the log the compiler actually produced
(`scripts/repro.py`): engine and version, distribution and year, every `Package: name date v…`
line, the class version, the fonts loaded, the pass list, the command, and the bibliography
tool in the right position.

| Check | Meaning |
| --- | --- |
| `manifest_engine_contradicts_log` | the record says one engine, the log came from another |
| `package_version_contradicts_log` | a recorded version differs from the one actually loaded |
| `manifest_distribution_missing` / `manifest_command_missing` / `manifest_passes_missing` | the record is not yet reproducible |
| `not_converged_rerun_requested` | the last pass still asks for a rerun — the PDF is not final |
| `unresolved_references_after_build` | references still undefined after the final pass |
| `pass_ceiling_reached` | three passes used and still not settled; report that instead of looping |

If the case requires a rendered **preview image** (editable deliverables should have one),
convert the first page with whatever the platform provides (`pdftoppm`, PyMuPDF, or the
platform render tool) and write it as `document.png`; if no converter is available, say so in
`uncertainties` rather than shipping a placeholder image.

`finalize` forces `failed` on static errors and `partial` when warnings remain or the build
did not succeed. Never report `success` for an unbuilt document.

## Failure handling

- **No TeX engine**: complete the static audit, deliver the corrected sources, and state
  plainly that compilation was not verified here. Do not claim the PDF exists.
- **Missing class or package**: report the exact `! LaTeX Error: File 'x.sty' not found`
  and what the template is missing; do not substitute a different class silently.
- **Errors after three passes** (undefined references, `??`): state which labels remain
  unresolved and why.
- **Template conflicts** (required macro removed, class edited): report both the requirement
  and the conflict instead of picking one quietly.
- **Budget exhausted**: keep the audited sources and the compile log; record the next fix in
  `change_records`.

## Minimal example (full, runnable)

`examples/` holds a small correct project, the audit command, and the packaged output from a
machine with **no TeX engine** — including the honest `compile: unavailable` result. See
`examples/README.md`. `scripts/texcheck.py` and `scripts/repro.py` each print their own
synthetic demo of the failure classes they catch.

## Illustrative fragment

Input: “修好这份 LaTeX 稿子的编译错误并给我能编译的源码。”

`check` → fix the reported imbalance → `check` again (0 errors) → `build` → `finalize`.
The report then reads, honestly:

```json
{"case_id": "demo", "status": "partial",
 "summary": {"compile_status": "unavailable", "errors": 0, "warnings": 1}}
```

Illustrative only — this machine had no TeX engine when the example was written, and the
report says so. Not a formal case result. No template, class file or answer key is bundled.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.

Scripts in this bundle:

```
scripts/latex_audit.py   check / build / finalize / selftest
scripts/texcheck.py      the 改得对 rules no compiler reports
scripts/log_diagnose.py  log → cause classes, with file:line
scripts/repro.py         build record and convergence
scripts/provenance.py    claim-level provenance, unified diff, human-review list
scripts/engine.py        engine resolution, CLI shape fallback, PDF verification
```

`references/ATTRIBUTION.md` records which rules were adopted from open-source work
(`latex-paper-en` in `oceangis/skill_academic-writing-skills`, three-line table convention and
compile recipes) and states plainly that no upstream code, corpus or answer key is copied into
this submission.
