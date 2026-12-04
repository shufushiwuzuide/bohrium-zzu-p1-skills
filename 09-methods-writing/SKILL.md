---
name: reproducible-methods-writer
description: Turn scattered configs, logs, code and notes into a Methods/Experiments section where every parameter traces to a real source, the setup, data splits, baselines and reproduction steps are complete, and missing details become explicit questions for the authors instead of invented numbers. Use for 方法与实验章节、方法部分写作、实验设置、参数表、数据集划分、可复现性、复现清单. Not for describing experiments you have no material for.
compatibility: Python 3.10+ standard library; reads config/log/code text locally, no network.
---

# Reproducible methods and experiments

A methods section is a claim about what was done. The failure mode that matters is not
awkward prose — it is a number that nobody can find in the config, a split that cannot be
rebuilt, or a baseline that quietly ran under a different budget. This workflow makes each
of those visible.

## 1. Gather the ground truth

1. Read `/input/case.json`, `/input/task.md`, and material in
   `environment/resources.yaml` (paths relative to the manifest).
2. Fix the contract: `case_id`, which materials are authoritative (config vs log vs code —
   say which wins on conflict), target venue style, required elements, and every
   `output_contract` field.
3. Work in `/app/work`; final artefacts to `/app/output`.

```bash
python /skills/weekly-skill/scripts/methods_audit.py ingest config.yaml train.log src/train.py \
  --out /app/work/facts.json
```

Use this skill's real install path. `ingest` accepts files or directories and records
`file:line` for every `key: value` / `key = value` pair plus bare flags. It does not
interpret the code: if a value is computed at runtime, the log is your evidence, and if
neither states it, it is a gap.

Material that is *not* evidence: a remembered default, a value from a similarly named
paper, a typical setting for the architecture. Those become author questions.

## 2. Write the ledger

`/app/work/methods.json`:

```json
{
  "case_id": "from case.json",
  "title": "Methods and experiments",
  "setup": "Hardware, framework versions, environment, seeds — prose for the paper.",
  "data": "Dataset name, version, size, splits, preprocessing, and what each subset is for.",
  "steps": ["1. Load split X.", "2. Train for 40 epochs with seed 1234.", "3. Evaluate once on the held-out split."],  "parameters": [
    {"name": "epochs", "value": "40", "unit": "epochs", "source": "config.yaml epochs", "scope": "all runs"}
  ],
  "baselines": [
    {"name": "linear baseline", "version": "commit abc123", "budget_equal": true,
     "notes": "same split and same evaluation script"}
  ],
  "reproducibility": {"command": "python train.py --config config.yaml", "code_version": "abc123",
                      "data_access": "internal fixture / DOI", "seeds": "1234", "hardware": "1 × GPU"},
  "limitations": "Concrete failure modes: what this setup cannot show.",
  "gaps": [{"item": "dataset version not stated", "impact": "split cannot be rebuilt", "owner": "author"}],
  "uncertainties": [], "change_records": []
}
```

Discipline:

- **One step per action, with input, operation and output.** Three operations in one
  sentence cannot be followed, let alone reproduced. The checker expects each step as a
  record: `{id, action, input, output, judgement?}` — a plain sentence is reported as
  `step_is_plain_sentence`.
- **Setup is per phase.** `setup.train`, `setup.validation`, `setup.test` are separate
  objects, each with its own settings and seed, plus a `repeats` count. A single prose blob
  mixes the three conditions, which is exactly the failure the rubric names (“避免条件串台”).
- **Datasets are records, not sentences.** `data` is a list of
  `{name, version, size, split_method, splits:[{name, fraction, purpose}]}`. Missing
  `version` or `splits` is an error; fractions that do not sum to 1 and splits without a
  purpose are warnings.
- **Every parameter names its source.** `config.yaml epochs` is a source; “typical value” is
  not. If the paper text and the config disagree, report both and say which is used —
  `resolved_conflicts` exists for exactly that:
  ```json
  "resolved_conflicts": [{"parameter": "epochs", "used_source": "config.yaml:2 = 40",
                           "reason": "resume.yaml:2 = 30 is the remaining budget of a resumed run"}]
  ```
  Without that entry the same key with two values in two files is an **error**
  (`parameter_source_conflict`), with both `file:line` locators. The old check accepted either
  value because both existed somewhere in the material; that is not what “写得准” means.
- **The reproduction command must agree with the table.** Flags in `reproducibility.command`
  are compared with `parameters`; `--epochs 30` next to `epochs = 40` is
  `command_parameter_mismatch`, because a reader following one of them cannot reproduce the run.
- **Pin the environment.** `reproducibility.environment` must name interpreter/framework
  versions (`python 3.11, torch 2.3.1, cuda 12.1`); naming only the stack is
  `environment_without_version`, and omitting it is an error.
- **A comparison needs a metric and a dispersion.** Each baseline states `metric` and
  `statistics` (mean ± sd over n runs, CI, or an explicit “single run, no dispersion”).
  A superiority claim with no repeat count is `superiority_claim_without_repeats`.
- **Units always.** Dimensionless quantities (learning rate, ratios) may say `-`.
- **Baselines are described to be compared**: version, same data split, same evaluation
  script, equal tuning budget. `budget_equal: true` without a note is weaker than saying
  what was equalised.
- **Reproducibility is a checklist, not a sentence**: command, code version, data access,
  seeds, hardware. Anything unknown is a `gaps` entry.
- **Limitations name a failure scenario** — “single seeded split, one domain, no ablation of
  component B”. Generic phrasing (“future work”, “some limitations”) is reported as
  `limitations_boilerplate`.
- **Every gap is a question with an impact and an owner**, so the author can answer it and
  a reviewer can see what breaks without it. Anything left open in the prose as
  `[待确认：…]` must also appear in `gaps`, or it is `placeholder_without_gap_entry`.
- **写得全连材料比，而不是连记忆比。** Every experimental key the material states but the
  section never mentions is reported as `material_value_not_written`, with its `file:line`,
  so completeness is measured against the config.
- **Never write a number you did not find.** If the section needs a value the material does
  not contain, leave the placeholder and add a gap: an author can answer a question; nobody
  can un-invent a number.

## 3. Check

```bash
python /skills/weekly-skill/scripts/methods_audit.py check \
  /app/work/methods.json --facts /app/work/facts.json --out /app/work/qa.json
```

Errors: a missing or empty section, a step containing a number absent from the material, a
parameter with no value or no source, a parameter value not found in the ingested facts, a
missing reproducibility field (command/code version/data access/environment), two material
files disagreeing about one parameter without a `resolved_conflicts` entry, and a reproduction
command whose flag disagrees with the parameter table.
Warnings: an unsourced setup value, a baseline whose equal budget is unstated, a baseline
without version/metric/statistics, a numeric parameter without a unit, a gap with no owner,
an unpinned environment, an open placeholder with no gap entry, and a material value the
section never wrote.

`python .../methods_audit.py selftest` proves the checker still catches an invented epoch
count, a drifted parameter, an incomplete reproducibility block, an unstated baseline budget,
a source conflict, a command/table mismatch, an unpinned environment, a missing metric or
dispersion, and an open placeholder.

## Minimal example (full, runnable)

`examples/` contains a config, a resume override that conflicts with it, a dataset card, a
complete ledger and the produced files. See `examples/README.md`; its output is marked as an
example and is not a result for any official case.

## 4. Package

```bash
python /skills/weekly-skill/scripts/methods_audit.py finalize \
  /app/work/methods.json --facts /app/work/facts.json \
  --case-id "$CASE_ID" --outdir /app/output --status success
```

- `methods.md` — the section plus a reproducibility checklist and an author-question table.
- `parameter-table.md` — parameter | value | unit | source | scope.
- `methods.json`, `facts.json`, `qa.json`, `result.json` — ledger, ingested evidence,
  findings, honest status.

`finalize` forces `failed` on errors, `partial` on warnings.

## Failure handling

- **No config or log supplied**: write the section from what is stated, mark every needed
  but absent value as a gap, status `partial`. Do not fill in “common” defaults.
- **Config, log and paper disagree**: keep all three with locators, state which the section
  follows, and list the conflict in `uncertainties`.
- **Material is code only**: read the code for defaults, quote `file:line`, but remember a
  default may be overridden at runtime — say so.
- **Task asks to describe experiments that were never run**: refuse that part; a methods
  section is not a plan.
- **Budget exhausted**: keep the parameter table and the gaps list, and record the next
  section to write in `change_records`.

## Minimal example (illustrative only)

Input: “根据 config 和 train.log 补写方法与实验章节，参数要能追溯。”

`ingest config.yaml train.log` → fill `methods.json` → `check` (0 errors) → `finalize`.
Parameter table fragment:

```markdown
| Parameter | Value | Unit | Source | Scope |
| --- | --- | --- | --- | --- |
| epochs | 40 | epochs | config.yaml epochs | all runs |
```

Illustrative only; not a formal case result. No experiment log, config or answer key ships
with this skill.

## Rubric mapping

`references/rubric-mapping.md` maps each scoring dimension of this challenge to the code path that implements it, so a reviewer can check a requirement without reading the whole script.
