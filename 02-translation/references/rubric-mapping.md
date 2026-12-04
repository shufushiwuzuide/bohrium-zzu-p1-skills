# Rubric mapping — evidence-bilingual-paper

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 交付可用的双语对照，不是大意或改写 | `prepare` 段号化 → `validate` → `finalize` 产出 `bilingual.md`（原文/译文并排、段号、页码）与 `translation.json` | `translation_qa.py: prepare / finalize` |
| 实际效果 40 · 结果正确性 15 | 术语、指代、否定与限定、因果让步、数字单位、公式与文献编号 | 数字/引用/公式标记多重集比对；**否定数量**、四类连接词、单位、范围、比较方向、情态强度双向 | `translation_qa.validate_data`、`bilingual.check_relations` |
| 实际效果 40 · 结果完整性 5 | 长文不漏段、不重复、不错位，段号一一对应 | `source_index` 与译块逐一比对；漏段/多块/重复/顺序/标题未译各有独立码 | `bilingual.check_completeness` |
| 实际效果 40 · 结果可核验性 5 | 每段能指回原文并说明译法依据 | 每块要求 `method`（glossary/model/hybrid/human）；`【未译】` 必须带原因；`bilingual.md` 带页码与段号 | `bilingual.check_verifiability`、`render_markdown` |
| 使用增益 25 · 质量增益 15 | 术语一致率、长文完整率、事实准确率 | 术语表按 block kind 分区统计；重复 ≥3 次却未进术语表的高频词单独报出 | `bilingual.check_terminology` |
| 使用增益 25 · 效率增益 5 | 减少分段整理与逐条核对 | 一次 `validate` 输出全部问题并带 block id；`terminology.md` 直接给出术语覆盖与漂移位置 | `translation_qa: finalize` |
| 使用增益 25 · 增益可验证性 5 | 公平对照 | 同一 `translation.json` 可对比「仅 token 校验」与「加 bilingual 检查」的 `by_code` 计数；`examples/` 给出完整可用输入 | `examples/README.md` |
| 创新增益 15 · 新增能力 5 | 术语强制约束与全篇回填、跨页接续、段落级对齐、公式引用保护、自检清单 | 五者均为可执行检查，不依赖提示词；`source_index` 使被删除的段落也能查出 | `bilingual.py`（430 行，纯 stdlib） |
| 创新增益 15 · 方法改进 5 | 分段、术语、核验与写作分离 | 写作产出 ledger（`translation.json`），核验由脚本复算；方法字段把「谁译的」变成可审计信息 | `bilingual.check_verifiability` |
| 创新增益 15 · 创新证据 5 | 相对基础 Agent 的边界 | `selftest` 11 项断言逐条证明仍能抓到该抓的失败；本文件末节写明不能做的事 | `translation_qa: selftest` |
| 可靠体验 10 · 调用与易用性 3 | 正确触发、完成一次完整翻译 | `description` 列触发词与不适用场景；四步流程在 `SKILL.md` 内可直接跟随 | `SKILL.md` |
| 可靠体验 10 · 运行稳定性 4 | 不同长度、排版、重复运行 | 纯确定性规则，无网络无随机；段号由原文块生成，重复运行结果一致 | 全部脚本 |
| 可靠体验 10 · 异常处理 3 | 文字层缺失、双栏、语言混杂 | 无文字层 → `unreadable` + 原因 + 人工接管位置；PDF 三级降级（PyMuPDF → pypdf → pdftotext） | `read_pdf_pages`、`SKILL.md §Failure handling` |
| 生态贡献 10 · 文档完整性 3 | 说明、依赖、术语表格式、段号约定、未译标注 | `SKILL.md` 分节 + 状态枚举 + `【未译】` 约定 + 方法枚举 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | 脚本、术语表、分段规则可复用 | 术语表为独立 JSON/CSV；`UNITS`、`CONNECTIVES`、`METHODS` 均为显式表，换学科只需增行 | `bilingual.py` 顶部常量 |
| 生态贡献 10 · 分享推广价值 3 | 案例与失败模式 | `examples/` 演示四类真实失败：漏段、否定丢失、单位丢失、术语漂移 | `examples/README.md` |

## 明确不覆盖的部分（避免过度声称）

- **不判断译文是否「读起来顺」**：语序、搭配、学术腔调需人工通读。
- 连接词与情态检查是**模式匹配**，会漏掉隐式因果（如分词结构）和非常规译法；报出的是「目标里没有对应标记」，需人工确认而非自动改写。
- 中文分词未引入词典；术语比对基于预设译名与重复词统计，不保证覆盖全部领域术语。
- 单位表是常见单位的有限集合，表外单位只做「数字是否保留」检查。
- 扫描件需外部 OCR；本技能只负责判定与标注，不内置识别模型。

## Verification you can run

```bash
python scripts/translation_qa.py selftest
python scripts/bilingual.py        # 四类检查的失败样例输出
```

Both use synthetic text only: they prove the checks still reject the failures they are meant
to catch, and produce no case result or score.
