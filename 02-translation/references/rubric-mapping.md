# Rubric mapping — evidence-bilingual-paper

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 全文双语对照、术语稳、关系准、可核验 | `prepare` 段号化；`validate` 校验数字/引用/公式号/术语/否定；`finalize` 产出 `bilingual.md` + `result.json` | `scripts/translation_qa.py` |
| 使用增益 25 | 术语一致率与长文完整率 | 术语表强制回扫；缺译即报错 | `scripts/translation_qa.py: validate_data` |
| 创新增益 15 | 术语锁定、跨段上下文、公式引用保护 | 数字与引用标记多重集比对；否定/模糊强度检测 | `scripts/translation_qa.py: fingerprint` |
| 可靠体验 10 | 扫描件、双栏、语言混杂 | 无文字层标记 `unreadable` 并给人工接管位置；PDF 解析三级降级 | `scripts/translation_qa.py: read_pdf_pages` |
| 生态贡献 10 | 说明、依赖、锚点约定 | 段号约定与状态枚举写入 SKILL.md；质量清单独立成文 | `SKILL.md、references/quality-checklist.md` |

## Verification you can run

```bash
python scripts/translation_qa.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
