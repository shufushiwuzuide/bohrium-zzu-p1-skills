# Methods and experiments

## Experimental setup

- **train**: device = cuda:0; optimizer = adamw; batch_size = 32; seed = 1234
- **validation**: split = dev; seed = 1234; frequency = every epoch
- **test**: split = held-out; seed = 1234; frequency = once, after training
- **repeats**: 1

## Data

- **SyntheticSet** (version v1.2), size 1,200 samples; split by seeded shuffle, seed 1234.
  - train: 0.8 — fit
  - dev: 0.1 — model selection
  - test: 0.1 — final report

## Procedure

1. Load the seeded 80/10/10 split from SyntheticSet v1.2
   - input: dataset directory; output: in-memory tensors; check: sample count matches 1,200
2. Train the model for 40 epochs with batch size 32
   - input: train split; output: checkpoint; check: stop when dev F1 has not improved for 5 epochs
3. Evaluate the checkpoint once on the test split
   - input: checkpoint; output: test_f1.json

## Parameters

- `epochs` = 40 epochs (source: config.yaml:2 epochs; scope: run 1 (total budget))
- `batch_size` = 32 samples (source: config.yaml:3 batch_size; scope: all runs)
- `learning_rate` = 0.0003 - (source: config.yaml:4 learning_rate; scope: all runs)
- `weight_decay` = 0.01 - (source: config.yaml:5 weight_decay; scope: all runs)
- `seed` = 1234 - (source: config.yaml:6 seed; scope: all runs)

Full table with every source locator: `parameter-table.md`.

## Baselines and controls

- **logistic regression** (version scikit-learn 1.4.0, default settings); metric macro F1; dispersion single run, no dispersion reported; equal budget: False — not tuned; reported as a lower bound rather than a tuned competitor

## Limitations of this setting

Only one seeded 80/10/10 split on a single dataset, so split variance is not measured; the baseline was not tuned, so the margin is a lower bound; no ablation of the encoder block.

## Reproducibility checklist

- **command**: python train.py --config config.yaml --epochs 40 --batch_size 32
- **code version**: commit 7f3a1c9
- **environment**: python 3.11, torch 2.3.1, numpy 1.26.4, cuda 12.1
- **data access**: internal fixture; SyntheticSet v1.2 checksum in the dataset card
- **seeds**: 1234 for split, initialisation and dropout
- **hardware**: 1 x A100 40GB

## Conflicting sources and how they were resolved

| Parameter | Which source the section follows | Why |
| --- | --- | --- |
| epochs | config.yaml:2 = 40 | resume.yaml:2 = 30 is the remaining budget of a resumed run, not a different total; the section reports the total 40 and says the run was resumed once |

## Open questions for the authors

| Missing detail | Why it matters | Who must confirm |
| --- | --- | --- |
| whether the resumed run changed the learning-rate schedule | the total epoch count is reported but the schedule across the resume is unknown | experiment owner |
| [待确认：dev split size after filtering] | the reported 1,200 samples may not be the post-filter count | author |
