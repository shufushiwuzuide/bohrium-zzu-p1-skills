# 正文与账本逐条对齐 / prose-to-ledger trace

11 claim(s). `in prose` says whether the ledger wording actually occurs in the paragraph; `marker` says whether the citation appears there too. A claim with `no` in either column is a draft and a record that disagree.

| block | claim | statement | cites | type | locator | in prose | marker |
| --- | --- | --- | --- | --- | --- | --- | --- |
| background | b1 | Kernel smoothing degrades below 30 cases [chen2019] | chen2019 | direct | Sec. 3 | yes | yes |
| background | b2 | Propagation needs quadratic memory [duan2019] | duan2019 | direct | Sec. 5, Table 2 | yes | yes |
| background | b3 | the earlier estimator had the same ceiling at 40 cases [chen2016] | chen2016 | direct | Sec. 2 | yes | yes |
| background | b4 | the sparse variant only halves that memory cost [duan2021] | duan2021 | direct | Sec. 4 | yes | yes |
| related_work | r1 | Two routes plus a survey [chen2016][chen2019][duan2019][duan2021][ferro2025] | chen2016, chen2019, duan2019, duan2021, ferro2025 | review | Sec. 2 of the survey | yes | yes |
| related_work | r2 | the smoothing route assumes a single domain [chen2016][chen2019] | chen2016, chen2019 | review | Sec. 2 | yes | yes |
| related_work | r3 | the propagation route pays for memory [duan2019][duan2021] | duan2019, duan2021 | review | Sec. 2 | yes | yes |
| related_work | r4 | the survey reports no benchmark below 30 cases [ferro2025] | ferro2025 | review | Table 1 | yes | yes |
| gap | g1 | no reported measurement below 30 cases [chen2016][chen2019][duan2019][duan2021] | chen2016, chen2019, duan2019, duan2021 | direct | Sec. 3 and Sec. 5 | yes | yes |
| gap | g2 | we argue it remains unresolved whether either route stays usable at that size | — | author_judgment | — | yes | — |
| gap | g3 | the survey finds no such benchmark [ferro2025] | ferro2025 | review | Table 1 of the survey | yes | yes |
