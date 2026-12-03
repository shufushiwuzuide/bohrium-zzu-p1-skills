# Rubric mapping — meaning-preserving-academic-polish

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 逐句处理、限定强度守恒、修改说明齐全 | `check` 校验数字/单位/引用/图表引用守恒、否定与限定强度、术语表执行、逐句修改理由 | `scripts/polish.py: check` |
| 使用增益 25 | 术语一致与语气贴合 | 术语表偏差即报错；`sentence-pairs.md` 给出原文—改文对照 | `scripts/polish.py: finalize` |
| 创新增益 15 | 限定强度守恒检查、最小编辑 | 弱化词→绝对化词会被判为 `hedge_strengthened` 错误；未记录改动即报错 | `scripts/polish.py: HEDGE_STRONG/HEDGE_WEAK` |
| 可靠体验 10 | 长文、混排、术语表冲突 | 术语表自相矛盾时保留原文并上报；超预算保留已完成段并给下一段号 | `SKILL.md §Failure handling` |
| 生态贡献 10 | 术语表与规则可复用 | 编辑类型为固定枚举；术语表为独立 JSON | `scripts/polish.py: EDIT_TYPES` |

## Verification you can run

```bash
python scripts/polish.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
