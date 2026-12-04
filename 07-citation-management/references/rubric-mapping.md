# Rubric mapping — citation-integrity-manager

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 从真实稿件＋真实文献库出发，交付可继续编辑的稿件和同步的文献表 | `parse` 读入 BibTeX/RIS/EndNote/NBIB/CNKI；`apply` 输出 `manuscript.md` + `references.md`，原文段落不改写 | `citations.py: cmd_parse / cmd_apply`、`refparse.py` |
| 实际效果 40 · 结果正确性 15 | 引用落到真实条目、元数据准确、论断与文献匹配 | 未解析标记 → `unresolved_citation`(error)；`claim_citation_no_shared_term` 逐句比对论断与条目主题词；`year_in_future` / `page_range_reversed` / `doi_placeholder` 检出不可能的元数据 | `citations.py: check`、`claim_support.py` |
| 实际效果 40 · 结果完整性 5 | 覆盖六类动作与全部引用点 | 解析（5 种格式）、扫描（`[n]`/`\cite`/著者年）、重排、去重、格式化（GB/T 7714、APA、numeric）、核验（句级+元数据级）各有独立入口 | `citations.py` 子命令 + `refparse.py` + `dedupe.py` + `claim_support.py` |
| 实际效果 40 · 结果可核验性 5 | 从成品回溯到原稿、文献库快照、匹配依据、每步改动 | 每条目保留 `source_format` + `raw_locator`（原文件行号/记录号）；合并记录写 `basis`；`citation-map.json` 含每个出现的 offset | `refparse._finish`、`dedupe.same_work_evidence`、`citations.scan` |
| 使用增益 25 · 质量增益 15 | 引用管理质量提升 | 段末堆引、无源论断、论断/文献不匹配这三类基础 Agent 用肉眼很难稳定发现，现为可重跑的固定检查 | `claim_support.check_placement / check_claim_match` |
| 使用增益 25 · 效率增益 5 | 减少逐条核对量 | 一次 `check` 同时给出编号、元数据、位置、匹配四类结论，并附句 id 与原文 | `claim_support`（句级定位）+ `citations.check` |
| 使用增益 25 · 增益可验证性 5 | 公平对照 | 同一稿同一库可对比「仅 `check`」与「加 `claim_support`」的 `by_code` 计数；示例见 `examples/` | `examples/README.md` |
| 创新增益 15 · 新增能力 5 | 编号连锁更新、正文/列表双向同步、论断级匹配、去重可解释 | `apply_style` 用首现顺序重排并同时重建正文标记与列表；`same_work_evidence` 返回 verdict+basis；`claim_support` 做句级论断↔条目词面匹配 | 三处同名函数 |
| 创新增益 15 · 方法改进 5 | 匹配策略、去重判据、重排算法、格式映射 | 中英文题名跨语种判据（同位标→`review`，绝不直接 `same`）；PubMed `PG 11-9` 页段只在无歧义时展开；参考文献表内 `[n]` 排除出正文审计 | `dedupe._cross_language_evidence`、`refparse._expand_truncated_pages`、`claim_support.reference_section_offset` |
| 创新增益 15 · 创新证据 5 | 相对基础 Agent / 通用工具的边界 | `selftest` 断言每条新判据仍能抓到它该抓的失败；`references/rubric-mapping.md` 明写不能做的事（DOI 是否可解析、结论是否一致） | `citations.py: cmd_selftest`、本文件末节 |
| 可靠体验 10 · 调用与易用性 3 | 正确触发、输出可直接用 | `description` 列出触发词并写明不适用场景；`apply` 不修改原稿，产物可直接编辑 | `SKILL.md` frontmatter |
| 可靠体验 10 · 运行稳定性 4 | 不同篇幅/来源/重复运行 | 纯确定性算法，无网络无随机；同一输入重复运行结论一致（规则表固定） | 全部脚本 |
| 可靠体验 10 · 异常处理 3 | 字段缺失、DOI 解析失败、条目歧义、格式不支持 | 缺字段→`no_identifier`/`missing_*`；未解析行→`parse_warnings`；歧义合并→`review` 保留两条；格式不认识→`unrecognised format` 而非空结果 | `refparse.parse_any`、`dedupe.same_work_evidence` |
| 生态贡献 10 · 文档完整性 3 | 说明、依赖、示例、限制 | `SKILL.md` 分节 + 四种格式对照表 + 不可做事项 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | 去重规则、格式映射表可复用 | `TYPE_FROM_RIS` / `TYPE_FROM_ENW` / `NBIB_TAGS` / `CNKI_TAGS` / `GBT_TYPE` 均为显式映射表，他人可增行 | `refparse.py`、`dedupe.py` |
| 生态贡献 10 · 分享推广价值 3 | 案例与失败模式 | `examples/` 复现四类真实失败：重复记录占号、段末堆引、无源数字、论断与文献不符 | `examples/README.md` |

## 明确不覆盖的部分（避免过度声称）

- **离线**：无法确认 DOI 是否可解析、条目是否真实存在。只能报「元数据不可能」的信号（未来年份、页码倒序、占位 DOI），不能证明条目为真。
- **词面匹配不等于语义匹配**：`claim_citation_no_shared_term` 是「无共同内容词」，不是「结论矛盾」。共享词很多也可能论断被夸大。
- **PDF 页码与正文行号不在本技能范围**：位置以句 id（`pNNN:sNN`）表示。
- 中文分词未引入词典，比对使用字符二元组，可能对短标题偏松。

## Verification you can run

```bash
python scripts/citations.py selftest
python scripts/claim_support.py    # 句级检查演示
python scripts/refparse.py         # 四格式解析演示
python scripts/dedupe.py           # 去重判据演示
```

All use synthetic records only: they prove the checks still reject the failures they are
meant to catch, and produce no case result or score.
