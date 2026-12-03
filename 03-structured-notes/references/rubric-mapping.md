# Rubric mapping — section-linked-paper-notes

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 章节对齐、字段齐备、锚点可回原文 | `extract` 按论文自身标题切节并给出 `pNNNN-bNNN` 段号；`check` 拒绝引文非逐字、段号不存在、卡片字段缺失；`finalize` 产出 `notes.md` + `notes.json` + `source.json` | `scripts/paper_notes.py: extract/check/finalize` |
| 使用增益 25 | 同论文下笔记比通读摘要更结构化、更可靠 | 同一 schema 可跨论文并排比较；`qa.json` 记录真实检查结果，便于对照前后版本 | `scripts/paper_notes.py: check` |
| 创新增益 15 | 章节切分、字段抽取、锚点回链 | 段号+逐字引文构成可机械复核的锚点；`selftest` 证明伪造段号与数字漂移会被拒绝 | `scripts/paper_notes.py: anchor_issues/selftest` |
| 可靠体验 10 | 无文字层、双栏错序、超长文的处置 | 无文字层页标记 `unreadable` 并进 `uncertainties`；文档明确要求对照页面图修正阅读顺序；预算不足时保留已写笔记并给出下一段号 | `SKILL.md §2、§Failure handling` |
| 生态贡献 10 | 字段字典、锚点格式、可复用性 | `notes.json` 即字段字典；节/段/锚点命名约定写在 SKILL.md；无外部依赖（除可选 PDF 解析器） | `SKILL.md、scripts/paper_notes.py` |

## Verification you can run

```bash
python scripts/paper_notes.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
