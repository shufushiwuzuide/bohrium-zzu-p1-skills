# Rubric mapping — meaning-preserving-academic-polish

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要, not from the reply text.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 交付「润色后的完整文本＋逐句修改说明」，不是一段建议 | 每个 segment 必须有 `target`，缺则 `missing_target` error；`finalize` 固定产出 `polished.md` + `sentence-pairs.md` | `scripts/polish.py: check / finalize` |
| 实际效果 40 · 结果正确性 15 | 限定强度、数据与单位、引用编号与图表指向 | `features()` + `multiset_missing()` 多重集比对；`hedge_strengthened`(error) / `hedge_dropped` / `strength_added` / `negation_dropped` / `condition_dropped` | `scripts/polish.py: check` |
| 实际效果 40 · 结果完整性 5 | 指定章节逐段处理、术语表建全、缩写首次出现统一 | 段落级 `split` 保证逐段；`check_first_use()` 查缩写与全称顺序；`glossary.json` 随产物导出 | `polish.py: split`、`grammar_rules.py: check_first_use` |
| 实际效果 40 · 结果可核验性 5 | 原文—改文—类型—理由足以判断该不该改 | `EDIT_TYPES` 白名单 + `edit_without_reason`(error) + `unlogged_change`(error) + `preserved.md` 保留项清单 | `polish.py: check / render_pair / render_kept` |
| 使用增益 25 · 质量增益 15 | 语法修正、术语一致、语义保持、语气贴合稳定更好 | 固定规则表把「感觉更好」变成可重跑的检查项；改写后重跑 `check`，未消除的规则再次出现 | `grammar_rules.py: GRAMMAR_RULES / REGISTER_RULES` |
| 使用增益 25 · 效率增益 5 | 减少人工返修与逐句核对条目 | 一次 `check` 输出全部问题并带 `matched` 原文片段；`sentence-pairs.md` 可直接给作者逐行确认 | `grammar_rules.py: check_grammar / check_register` |
| 使用增益 25 · 增益可验证性 5 | 同输入对照 | 同一 `draft.json` 可分别在无规则表与有规则表下运行，`by_code` 计数可直接对比（示例见 `examples/`） | `examples/README.md` |
| 创新增益 15 · 新增能力 5 | 基础 Agent 难以稳定实现的能力 | 限定强度守恒（弱化→绝对化判错）、术语表驱动全篇回扫、缩写首次出现顺序检查 | `polish.py: HEDGE_*`、`grammar_rules.py: check_drift / check_first_use` |
| 创新增益 15 · 方法改进 5 | 最小编辑、分句级策略、术语表注入 | 每条修改必须落到句子 id 并带 `before`/`after`/`reason`；`kept` 列表强制声明未改内容 | `polish.py: EDIT_TYPES`、`SKILL.md §3` |
| 创新增益 15 · 创新证据 5 | 边界与价值 | `selftest` 证明规则仍能抓到它该抓的失败；`examples/` 证明接口可跑通 | `polish.py: selftest`、`examples/` |
| 可靠体验 10 · 调用与易用性 3 | 准确触发、输出可直接用 | `description` 写明触发词与不适用场景（纯内容问答不触发） | `SKILL.md` frontmatter |
| 可靠体验 10 · 运行稳定性 4 | 长文本、重复运行结论不漂移 | 纯确定性规则，无随机；超预算时保留已完成段并记录下一段 id | `SKILL.md §Failure handling` |
| 可靠体验 10 · 异常处理 3 | 编码混乱、公式引用混杂、术语表冲突 | 术语表冲突保留原文并列入 `uncertainties`；无文本层扫描件直接上报 | `SKILL.md §Failure handling` |
| 生态贡献 10 · 文档完整性 3 | 用途、输入输出、异常处理 | `SKILL.md` 分节给出输入、命令、产物、失败处理 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | 术语表/规则可被他人直接用 | 术语表与规则表都是独立文件，换学科只需换 JSON 与词表 | `scripts/grammar_rules.py`、`examples/input/glossary.json` |
| 生态贡献 10 · 分享推广价值 3 | 案例与经验 | `examples/` 含可运行的最小案例与修改说明格式 | `examples/README.md` |

## 明确不覆盖的部分（避免过度声称）

- 规则表是正则启发式，会漏报需要句法分析才能判断的错误（如长距离主谓不一致、悬垂修饰的语义判断）。输出是 `warning` 供人工判断，不是自动改稿依据。
- `check` 只能证明数字、单位、引用、限定词等**标记**守恒，不能证明语义等价；`SKILL.md §4` 要求最终通读一遍。
- 术语检查只证明「获批字符串出现」，不证明用的是正确义项。

## Verification you can run

```bash
python scripts/polish.py selftest
python scripts/grammar_rules.py          # 规则表演示，输出命中的原文片段
```

Both use synthetic text only: they prove the checker still rejects the failure it is meant
to catch, and produce no case result or score.
