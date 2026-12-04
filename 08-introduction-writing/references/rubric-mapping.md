# Rubric mapping — evidence-anchored-introduction

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 四部分齐全并彼此承接，引用落在具体论断上 | `REQUIRED_BLOCKS` 四块缺一即 error；`gap.derived_from` 与前面的引用链比对；贡献必须 `addresses` 某个空白论断 | `intro_check.check`、`argument.check_argument_flow` |
| 实际效果 40 · 结果正确性 15 | 转述与原文一致、元数据真实、空白由缺口推出、贡献与实际结果相符 | 每篇工作必须有 `notes`（结论/条件/局限/定位）；与条目 `abstract` 8-gram 重合 → `note_copied_from_abstract`；贡献定位必须在 `available_artifacts` 里 | `argument.check_work_notes / check_artifacts` |
| 实际效果 40 · 结果完整性 5 | 五个要素齐全、主要路线与关键工作都覆盖 | `coverage.check_groups`（维度/取舍/重复归属）+ `argument.check_recency`（近年窗口、`must_cite`） | `coverage.py`、`argument.check_recency` |
| 实际效果 40 · 结果可核验性 5 | 每条引用回得去、分组依据与空白推导可复核 | `evidence-map.md`（claim\|cite\|type\|locator\|quote）+ `trace.md`（正文与账本逐条对照：是否真写进段落、引用标记是否也在正文）+ `introduction.md` 的分组表、逐篇转述表、贡献—空白—证据三联表 | `intro_check.render / render_evidence`、`trace.render_trace` |
| 实际效果 40 · 事实与来源映射 | 数字/术语/引用/图表逐条可回源，不新增材料外事实 | `trace.check_prose_ledger`：正文里出现但账本无记录的数字 → `number_not_ledgered`；正文引用标记无对应论断 → `marker_without_claim`；账本论断已被改出段落 → `claim_not_rendered`；正文点名但 `available_artifacts` 中不存在的图表 → `prose_artifact_not_available` | `trace.py` |
| 实际效果 40 · 引用元数据 | 作者、年份、来源可逐条核对 | `trace.check_library`：缺作者/缺年份/年份非四位/键重复（error）/风格混用 | `trace.check_library` |
| 版本与边界 | 修改差异、人工确认项、材料缺口 | `human-review.md`：作者判断（author_judgment）逐条列出、未解决占位符、未结发现、三项属编辑裁量的事项；`result.json` 的 `evidence_index` 把四个评分问题映射到具体文件 | `trace.human_review / evidence_index` |
| 使用增益 25 · 质量增益 15 | 论断准确、分组合理、空白成立、引用覆盖 | 三类基础 Agent 容易滑过的错误变成固定检查：趋势句开头、空白跳步、转述变成抄摘要 | `argument.py`、`coverage.py` |
| 使用增益 25 · 效率增益 5 | 减少逐条核对 | 一次 `check` 同时输出结构、转述、承接、定位、覆盖、语域结论并带 owner id | `intro_check.check` 汇总 |
| 使用增益 25 · 增益可验证性 5 | 公平对照 | 同一 ledger 可对比「仅结构检查」与「加 argument/coverage」的 `by_code` 计数；`examples/` 给出完整对照输入 | `examples/README.md` |
| 创新增益 15 · 新增能力 5 | 引用与论断绑定、按路线分组比较、空白推导、贡献与图表对齐 | ledger 是唯一事实源，四类绑定都由代码审计，不能靠文字自述绕过 | `intro_check.render`（表格由 ledger 生成） |
| 创新增益 15 · 方法改进 5 | 筛选、分组归纳、引用核验、写作与核对分离 | 写作与核对分离：写作产出 ledger，核对由脚本复算；`notes` 结构强制「结论/条件/局限」三件套 | `argument.check_work_notes` |
| 创新增益 15 · 创新证据 5 | 相对基础 Agent / 综述草稿工具的边界 | `selftest` 对 24 类失败逐条断言，包括正文与账本的双向对齐；本文件末节写明不能做的事 | `intro_check.cmd_selftest` |
| 可靠体验 10 · 调用与易用性 3 | 「写引言/整理相关工作/补引用/核对贡献」时正确触发 | `description` 列出中英文触发词与不适用场景 | `SKILL.md` frontmatter |
| 可靠体验 10 · 运行稳定性 4 | 不同学科/篇幅/格式/重复运行 | 纯确定性规则，无网络无随机；ledger 可增量修改后重跑 | 全部脚本 |
| 可靠体验 10 · 异常处理 3 | 材料不足、文献库为空、查不到原文、格式未知 | 无 library → 只校验结构并说明核验范围受限；缺工作 → `[待补：key]` + `uncertainties`；无 `available_artifacts` → `support_locator_unverified`（info）而非假通过 | `SKILL.md §Failure handling`、`argument.check_artifacts` |
| 生态贡献 10 · 文档完整性 3 | 说明、依赖、配置、示例、限制 | `SKILL.md` 分节 + ledger 结构与字段语义表 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | ledger 模板、分组模板、核对清单可复用 | `examples/input/intro.json` 可直接改字段复用；`coverage.SUPPORT_KINDS`、`argument.SCOPE` 等规则集中可扩 | `examples/`、`argument.py` |
| 生态贡献 10 · 分享推广价值 3 | 写作案例与失败分析 | `examples/` 演示五类真实失败：单篇成组、抄摘要、空白跳步、贡献不答空白、虚构图表 | `examples/README.md` |

## 明确不覆盖的部分（避免过度声称）

- **无法判断他人工作转述是否与原文一致**：只能比对条目 `abstract` 的 8-gram（抄写检测），
  不能证明「结论正确」。因此 `notes.locator` 必须由 Agent 填真实出处，技能只校验它非空。
- **只能发现账本和正文不一致，不能判断哪边对**：`claim_not_rendered` 只说“两者不一样”，
  改账本还是改段落由作者决定，`human-review.md` 把这类项摆出来等作者确认。
- **`claim_citation` 类词面匹配不在本技能范围**（那属于引用管理题）。
- 中文分词未引入词典；跨语言（中文转述英文文献）不计重合。
- 段落可读性、期刊风格、篇幅控制无法机械判定，需人工通读。

## Verification you can run

```bash
python scripts/intro_check.py selftest
python scripts/argument.py      # 论证检查演示
python scripts/coverage.py      # 分组/覆盖演示
python scripts/trace.py         # 正文—账本对齐与元数据演示
```

All use synthetic text only: they prove the checks still reject the failures they are meant
to catch, and produce no case result or score.
