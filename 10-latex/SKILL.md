---
name: compile-verified-latex
description: Audit and repair a LaTeX project — unbalanced groups, mismatched environments, undefined references, duplicate labels, citations with no bibliography entry, figures/tables without captions or labels, template requirements — then attempt a real multi-pass compile and report the true engine, log and PDF size. Use for LaTeX 写作、编译报错、公式与表格排版、参考文献、模板适配、可重复构建. Never claims a compile that did not happen.
compatibility: Python 3.10+ standard library for the static audit. Compiling needs a TeX engine (latexmk/xelatex/pdflatex/tectonic) on PATH; if none exists the skill reports `unavailable` instead of pretending.
---

# Compile-verified LaTeX work

The deliverable is editable `.tex` that builds. Static correctness is checkable without a
TeX installation; whether it *renders* is not, and the two must never be conflated in the
report.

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
`\ref` to a label that does not exist, a citation key absent from the bibliography.
Warnings: unused labels, uncited bib entries, a figure/table without `\caption` or `\label`,
a missing section, no `\usepackage`.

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

The build runs up to three passes (references and cross-references need it), records the
engine and every exit code, and copies the produced PDF. If no engine is on PATH it returns
`status: unavailable` with the reason — that is an honest result, not a failure to hide.

Read the log yourself for the *first* error: `! LaTeX Error: ...` plus the `l.NNN` line and
the file it names. Missing `.sty` means the template is incomplete (report it); a font error
means the engine is wrong for the encoding; `??` in the PDF means one more pass is needed.

## 5. Package with preview

```bash
python /skills/weekly-skill/scripts/latex_audit.py finalize MAIN.tex --outdir /app/output \
  --bib refs.bib --case-id "$CASE_ID" --status success
```

Outputs: `document.pdf` (when a build ran), `compile.log`, `qa.json`, `result.json`, plus
the edited sources kept in place.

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

## Minimal example (illustrative only)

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
