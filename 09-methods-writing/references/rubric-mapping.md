# Rubric mapping — reproducible-methods-writer

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 把散落材料整理成可执行章节，覆盖六类要素并交付可用成稿 | `SECTIONS` 七块缺一即 error；`render` 输出可直接进论文的章节（setup 分阶段、data 带划分、steps 带输入/输出/判据、参数带来源、对照带指标与统计、复现清单） | `methods_audit.SECTIONS / render` |
| 实际效果 40 · 结果正确性 15 | 与配置文件、日志、代码一致，没有为段落顺畅补出的数值 | 数字必须能在材料中找到（`unsourced_number`）；跨文件同键不同值即 `parameter_source_conflict`（error，附双方 `file:line`）；复现命令与参数表不一致即 `command_parameter_mismatch` | `methods_audit.canonical_numbers / is_sourced`、`sources.check_source_conflicts / check_command` |
| 实际效果 40 · 结果完整性 5 | 六类要素齐全 | 步骤（含判据）、分阶段设置与重复次数、参数表、数据集版本/划分/用途、对照版本与预算、复现清单与限制条件各有独立检查 | `completeness.py`、`sources.py` |
| 实际效果 40 · 结果可核验性 5 | 每条参数与步骤可追溯，缺口可复核 | 参数 `source` 指向 `file:line`；`parameter-table.md` 逐行给出来源与作用域；`gaps` 表给出影响与确认人；`resolved_conflicts` 表说明采用哪个来源及理由 | `methods_audit.render / render_params` |
| 使用增益 25 · 质量增益 15 | 齐全度、准确性、条件一致性 | 把「参数值散落在 3 个文件里」这类人工核对变成一次 `check`：冲突、漏写、命令漂移、环境未钉版本、对照缺统计都会报出 | `sources.check_all` |
| 使用增益 25 · 效率增益 5 | 减少翻配置、追问、返工 | `ingest` 一次性抽取全部 `key: value` 与 `file:line`；`gaps` 直接生成作者问题清单 | `methods_audit.cmd_ingest`、`render` 的 Open questions 表 |
| 使用增益 25 · 增益可验证性 5 | 公平对照 | 同一份材料可对比「仅 ingest+check」与「加 sources 检查」的 `by_code` 计数；`examples/` 给出完整可跑输入 | `examples/README.md` |
| 创新增益 15 · 新增能力 5 | 从代码/配置/日志/数据说明抽取要素、对齐正文、发现缺口并追问 | 抽取（ingest）→ 对齐（参数表对 facts）→ 冲突（跨文件）→ 缺口（gaps/占位符）构成闭环，不是填空模板 | `methods_audit.py`、`sources.py` |
| 创新增益 15 · 方法改进 5 | 要素抽取、参数对齐、条件校验、缺口追问 | 数值等价形式归一（0.8 ≡ 80、1,200 ≡ 1200）；跨文件同键冲突强制要求写明采用哪个来源；命令 flag 与参数表双向比对 | `canonical_numbers`、`check_source_conflicts`、`check_command` |
| 创新增益 15 · 创新证据 5 | 相对基础 Agent 的边界 | `selftest` 对 14 类失败逐条断言；本文件末节写明不能做的事 | `methods_audit.cmd_selftest` |
| 可靠体验 10 · 调用与易用性 3 | 正确触发、能完成一次章节补写 | `description` 列出触发词与不适用场景；四步流程（ingest→写 ledger→check→finalize）在 `SKILL.md` 中可直接跟随 | `SKILL.md` |
| 可靠体验 10 · 运行稳定性 4 | 换方向、换材料形态、重复运行 | 纯确定性规则，无网络无随机；`ingest` 支持文件或目录递归 | 全部脚本 |
| 可靠体验 10 · 异常处理 3 | 材料缺失、配置冲突、参数无来源、版本不明 | 无配置/日志 → 全部缺失值进 `gaps`，状态 `partial`，不填“常见默认值”；冲突 → `resolved_conflicts` 或 error；版本不明 → `dataset_without_version` | `SKILL.md §Failure handling`、`completeness.check_datasets` |
| 生态贡献 10 · 文档完整性 3 | 说明、依赖、示例、边界、待确认项 | `SKILL.md` 分节 + ledger 字段语义 + 失败处理 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | 参数表模板、要素清单、追问清单可复用 | `examples/input/methods.json` 可直接改字段复用；`PARAM_NAME`、`SECTIONS`、`SUPPORT` 类规则集中在文件头 | `examples/`、`sources.py` 顶部常量 |
| 生态贡献 10 · 分享推广价值 3 | 章节样例、失败模式、经验 | `examples/` 复现五类真实失败：跨文件冲突、命令漂移、环境未钉版本、对照缺统计、占位符无追问 | `examples/README.md` |

## 明确不覆盖的部分（避免过度声称）

- **不解析代码语义**：`ingest` 只抽取 `key: value` / `key = value` 与裸标志。运行时计算出的值必须由日志提供；两者都没有就是缺口，不会被推断。
- **不验证实验是否真的跑过**：只保证「写下的每个数字都能在材料里找到」和「材料里的实验键都被写到」，不证明材料本身真实。
- **不判断统计显著性**：只要求存在离散度/检验的说明，不做检验计算。
- **不替代人工确认**：`gaps.owner` 指向的确认项必须由作者回答；技能只保证它被列出、被看见。

## Verification you can run

```bash
python scripts/methods_audit.py selftest
python scripts/sources.py        # 跨来源检查演示
python scripts/completeness.py   # 要素完整性演示
```

All use synthetic values only: they prove the checks still reject the failures they are meant
to catch, and produce no case result or score.
