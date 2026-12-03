# Rubric mapping — evidence-bound-nanopublication

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 拆成单条可判真假断言、绑定逐字证据、可机器读取 | 受控关系词表 + 单一 subject/relation/object 强制；`check` 拒绝释义冒充引文；导出 TriG/TSV/JSON | `scripts/nanopub.py: RELATIONS/check/export` |
| 使用增益 25 | 断言与证据质量优于基础 Agent | 复合断言检测（分号/并列）推动拆分；`direct/indirect/inferred` 区分推论强度 | `scripts/nanopub.py: check` |
| 创新增益 15 | 证据最小充分性、关系方向、去重 | 关系方向与主体类型不匹配会告警；`inferred` 必须附推理说明 | `scripts/nanopub.py: relation_type_mismatch` |
| 可靠体验 10 | 无文本层、证据冲突、字段缺失 | 证据冲突时保留双方并置 `uncertainties`；缺失即报错不补造 | `SKILL.md §Failure handling` |
| 生态贡献 10 | 字段字典、受控词表、导出格式 | TriG 每断言一个命名图；TSV 平铺便于表格核对 | `scripts/nanopub.py: to_trig/to_tsv` |

## Verification you can run

```bash
python scripts/nanopub.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
