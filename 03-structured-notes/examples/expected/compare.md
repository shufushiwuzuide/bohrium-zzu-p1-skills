# Paper comparison

2 paper(s) on the same rows. Cells are copied from each paper's card, so a **not reported** cell is the paper's gap, not a missing entry.

## Cards side by side

| dimension | EXAMPLE-NOT-A-CASE | EXAMPLE-PAPER-B |
| --- | --- | --- |
| research question | **not reported** — the abstract states a measurement but no explicit question; searched abstract and results | **not reported** — the abstract reports a comparison but no question; searched abstract and method |
| data | Held-out split of 1,000 synthetic rows, seed 1234. | 40 manually annotated records. |
| methods | 12-layer encoder compared against a linear baseline. | Linear baseline only; no encoder ablation. |
| key findings | A 2.5% gain that was not statistically significant; accuracy 91.4%. | A 9% gain on 40 records, without a significance test. |
| limitations | Only one seeded split was evaluated, so the variance of the gain is unknown. | The sample is two orders of magnitude smaller than the related work it cites. |

## Conditions each result holds under

| paper | conditions |
| --- | --- |
| EXAMPLE-NOT-A-CASE | 1,000 rows; held-out split; same split; seed 1234 |
| EXAMPLE-PAPER-B | 40 records; manually annotated; no significance test |

## Numbers, with the setting they were measured in

| metric | paper | value | condition | note |
| --- | --- | --- | --- | --- |
| accuracy | EXAMPLE-NOT-A-CASE | 91.4% | same split | `n002` |
| gain | EXAMPLE-NOT-A-CASE | 2.5% | held-out split; 1,000 rows; seed 1234 | `n001` |
| gain | EXAMPLE-PAPER-B | 9% | 40 records; manually annotated; no significance test | `n001` |

Read a row only against another row with the same unit and a comparable condition; otherwise the two numbers are not the same quantity.

## Size of each notebook

| paper | notes |
| --- | --- |
| EXAMPLE-NOT-A-CASE | 2 |
| EXAMPLE-PAPER-B | 2 |
