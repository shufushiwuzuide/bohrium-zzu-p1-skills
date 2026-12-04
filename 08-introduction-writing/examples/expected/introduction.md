# Stabilising graph propagation for small cohorts

## 1. Background

Kernel smoothing is accurate for cohorts above 30 cases but degrades quickly below that [chen2019], and the earlier estimator had the same ceiling at 40 cases [chen2016]. Graph propagation stays accurate only when memory scales quadratically with the graph [duan2019], and the sparse variant only halves that cost [duan2021]. Both routes therefore fail in the regime field studies actually reach: cohorts below 30 cases, where it remains unresolved whether either route is usable.

## 2. Related work

Prior work splits into two routes. The smoothing route [chen2016][chen2019] is accurate on small cohorts but assumes a single domain; the propagation route [duan2019][duan2021] scales to large graphs but pays for memory. Recent survey work [ferro2025] catalogues both and reports no benchmark below 30 cases.

### Comparison groups

| Group | Works | Comparison dimension | Trade-off observed |
| --- | --- | --- | --- |
| Route 1: kernel smoothing | chen2016, chen2019 | cohort size, where each method stops working | accurate on small cohorts, single domain only |
| Route 2: graph propagation | duan2019, duan2021 | graph size and the memory it costs | scales to large graphs, quadratic or half-quadratic memory |

### What each work concluded, and where it stops

| work | conclusion | applies under | limitation | locator |
| --- | --- | --- | --- | --- |
| chen2016 | stable above 40 cases | dense features, one domain | never run below 40 cases | Sec. 2 |
| chen2019 | accurate above 30 cases | dense features, one domain | no evaluation below 30 cases; single domain | Sec. 3 |
| duan2019 | accurate on large graphs | graphs above 10k nodes | quadratic memory; no small-cohort setting | Sec. 5, Table 2 |
| duan2021 | halves the memory cost | graphs above 10k nodes | still assumes a large graph | Sec. 4 |

## 3. Research gap

Neither route reports a measurement below 30 cases [chen2016][chen2019][duan2019][duan2021], and the survey finds no such benchmark [ferro2025], so we argue it remains unresolved whether either route stays usable at that size.

## 4. Contributions

We report a measurement of both routes at 10 to 30 cases, and show where each stops being usable.

### Contribution-to-evidence map

| # | Contribution | Answers gap claim | Supported by |
| --- | --- | --- | --- |
| C1 | A measurement of both routes at 10-30 cases, in our evaluated setting. | g1 | table: Table 1 |
| C2 | A memory-versus-accuracy comparison of the two routes. | g1 | figure: Fig. 1 |
| C3 | A stopping rule for cohort size, derived from the measurements. | g2 | section: Sec. 4 |
