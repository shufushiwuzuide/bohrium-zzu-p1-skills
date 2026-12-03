# Rubric mapping — layout-aware-document-parsing

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 版面还原、页码可回、图表公式定位 | 块级 id `pNNNN-bNNN` + bbox + section；题注/公式号独立保留；Markdown 由 JSON 重新生成 | `scripts/doc_parse.py: extract/render_markdown` |
| 使用增益 25 | 解析返工与人工重排 | `blocks.md` 一览全部块；阅读顺序可按块修正后重渲染 | `scripts/doc_parse.py: render_tables` |
| 创新增益 15 | 双栏阅读顺序与结构还原 | 按 x 聚类判双栏并先左后右；标题自动开新节 | `scripts/doc_parse.py: order_blocks/classify` |
| 可靠体验 10 | 扫描件、旋转、无文字层 | 无文字层页标 `unreadable` 并进 warnings；三档 PDF 解析降级 | `scripts/doc_parse.py: read_pdf_pages` |
| 生态贡献 10 | 字段字典、可复用 | `document.json` 即字段字典；页码+块号约定写在 SKILL.md | `SKILL.md` |

## Verification you can run

```bash
python scripts/doc_parse.py selftest
```

Synthetic text only: it proves the checker still rejects duplicate ids, an invented
block kind and a body-less parse. No case result or score is produced.
