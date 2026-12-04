Minimal call example — Methods/Experiments from config, log and a dataset card

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Every value here is SYNTHETIC. Nothing comes from an official case, and no score is implied.

## Input

| file | role | what it contains |
| --- | --- | --- |
| `input/config.yaml` | authoritative run config | `epochs: 40`, `batch_size: 32`, `learning_rate: 0.0003`, `weight_decay: 0.01`, `seed: 1234` |
| `input/resume.yaml` | override used for a resumed run | `epochs: 30` — a **conflict** with the config, not a duplicate |
| `input/dataset-card.md` | dataset facts | `version: v1.2`, `samples: 1200`, split fractions, `early_stop_patience: 5` |
| `input/methods.json` | the ledger (the answer) | steps, per-phase setup, data record, parameter table with `file:line` sources, baselines, reproducibility checklist, limitations, gaps, `resolved_conflicts` |

## Commands

    python scripts/methods_audit.py ingest examples/input --out /app/work/facts.json
    python scripts/methods_audit.py check  examples/input/methods.json \
        --facts /app/work/facts.json --out /app/work/qa.json
    python scripts/methods_audit.py finalize examples/input/methods.json \
        --facts /app/work/facts.json --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output

Real output on this input:

    ingest   → {"facts": 20, "keys": 17}
    finalize → {"status": "success", "errors": 0, "warnings": 0}

## 示意输出（示例，非正式案例结果）

`expected/run/methods.md`, excerpted — note that every value came from the material, and the
`epochs` conflict is resolved in the open rather than silently:

    ## Parameters

    - `epochs` = 40 epochs (source: config.yaml:2 epochs; scope: run 1 (total budget))
    - `batch_size` = 32 samples (source: config.yaml:3 batch_size; scope: all runs)

    ## Reproducibility checklist

    - **command**: python train.py --config config.yaml --epochs 40 --batch_size 32
    - **environment**: python 3.11, torch 2.3.1, numpy 1.26.4, cuda 12.1
    - **seeds**: 1234 for split, initialisation and dropout

    ## Conflicting sources and how they were resolved

    | Parameter | Which source the section follows | Why |
    | epochs | config.yaml:2 = 40 | resume.yaml:2 = 30 is the remaining budget of a resumed run, not a different total; the section reports the total 40 and says the run was resumed once |

    ## Open questions for the authors

    | Missing detail | Why it matters | Who must confirm |
    | [待确认：dev split size after filtering] | the reported 1,200 samples may not be the post-filter count | author |

What the example demonstrates:
* `resume.yaml epochs: 30` would have passed the old check (both numbers exist in the
  material) but is now an error until it is resolved;
* the reproduction command agrees with the parameter table — passing `--epochs 30` here would
  raise `command_parameter_mismatch`;
* the baseline reports `budget_equal: false` with a reason, so the comparison is stated as a
  lower bound instead of implied parity;
* an open `[待确认]` placeholder has a matching gap entry, so the author sees it.

**This is an EXAMPLE.** The platform supplies the real cases; nothing here is a result for them.
