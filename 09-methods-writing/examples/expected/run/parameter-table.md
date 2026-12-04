| Parameter | Value | Unit | Source | Scope |
| --- | --- | --- | --- | --- |
| epochs | 40 | epochs | config.yaml:2 epochs | run 1 (total budget) |
| batch_size | 32 | samples | config.yaml:3 batch_size | all runs |
| learning_rate | 0.0003 | - | config.yaml:4 learning_rate | all runs |
| weight_decay | 0.01 | - | config.yaml:5 weight_decay | all runs |
| seed | 1234 | - | config.yaml:6 seed | all runs |

| Baseline | Version | Metric | Dispersion / test | Equal budget | What was equalised |
| --- | --- | --- | --- | --- | --- |
| logistic regression | scikit-learn 1.4.0, default settings | macro F1 | single run, no dispersion reported |  | not tuned; reported as a lower bound rather than a tuned competitor |
