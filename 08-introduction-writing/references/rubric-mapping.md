# Rubric mapping — evidence-anchored-introduction

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 四段齐全、引用落位、空白可推导、贡献对得上 | `check` 要求每个论断有 `cites`+`locator`+`quote`；空白必须 `derived_from`；贡献必须 `support` | `scripts/intro_check.py: check` |
| 使用增益 25 | 分组比较而非罗列 | `groups` 强制比较维度与取舍；`evidence-map.md` 逐条对照 | `scripts/intro_check.py: render_evidence` |
| 创新增益 15 | 引用与论断绑定、贡献与图表对齐 | 贡献—证据表由 ledger 生成，不能手写绕过 | `scripts/intro_check.py: render` |
| 可靠体验 10 | 材料不足、引用查不到 | 缺引用写占位并上报；不编造条目 | `SKILL.md §Failure handling` |
| 生态贡献 10 | 模板与核对清单可复用 | ledger 即模板；检查清单写在 SKILL.md | `SKILL.md、scripts/intro_check.py` |

## Verification you can run

```bash
python scripts/intro_check.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
