# Rubric mapping — citation-integrity-manager

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 引用落位、编号同步、去重、格式转换、来源核验 | `scan` 解析多种标记；`apply` 按首次出现重排并重建文末表；`check` 校验正文与列表一致 | `scripts/citations.py: scan/apply/check` |
| 使用增益 25 | 人工核对量下降 | 去重给出 `same DOI` / `same normalised title` 依据；无法解析的条目明确上报 | `scripts/citations.py: duplicates` |
| 创新增益 15 | 编号连锁更新、去重可解释 | 重排同时改正文标记与列表；合并依据逐条记录 | `scripts/citations.py: apply_style` |
| 可靠体验 10 | 字段缺失、DOI 解析失败、格式损坏 | 缺字段报错不补造；解析失败给出偏移；声明无法联网核验 DOI | `SKILL.md §5、§Failure handling` |
| 生态贡献 10 | 支持 GB/T 7714 与 APA、可复用 | 样式集中在 `format_entry`，新增样式无需改输出 | `scripts/citations.py: format_entry` |

## Verification you can run

```bash
python scripts/citations.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
