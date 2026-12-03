# Rubric mapping — reproducible-methods-writer

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 步骤可执行、参数可溯源、六要素齐全 | `ingest` 建立 file:line 事实库；`check` 拒绝材料中不存在的数字 | `scripts/methods_audit.py: ingest/check` |
| 使用增益 25 | 减少翻配置与返工 | `parameter-table.md` 直接给出参数/取值/单位/来源/适用范围 | `scripts/methods_audit.py: render_params` |
| 创新增益 15 | 要素抽取—对齐—缺口追问 | 缺口进入作者提问表，含影响与责任人 | `scripts/methods_audit.py: render` |
| 可靠体验 10 | 配置冲突、版本不明 | 冲突三方并存并注明采信方；未知即记缺口 | `SKILL.md §Failure handling` |
| 生态贡献 10 | 要素清单与参数模板可复用 | 模板即 `methods.json` 结构；可复现清单固定五个字段 | `SKILL.md、scripts/methods_audit.py` |

## Verification you can run

```bash
python scripts/methods_audit.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
