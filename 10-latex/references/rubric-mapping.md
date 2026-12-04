# Rubric mapping — compile-verified-latex

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.
Quoted requirement wording is from this challenge's 评分维度概要.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 · 任务完成度 15 | 交付能在指定模板下编译通过的 `.tex` | `check` 静态审计 → `build` 真实编译多轮 → `finalize` 打包。**编译得通不是「有没有引擎」而是「有没有找到引擎并跑出真 PDF」**：`engine.py` 按 `--engine` → 平台 `resources.yaml` 声明的编译器 → TeX 二进制 → 平台包装器四层依次尝试，包装器先**从启动器源码 / `--help` / 子命令 `--help` 读出声明的参数**再组装调用，读不到才回退到 5 种常见形状；**只有`%PDF` 头 + 至少一个 page 对象才算 built**（exit 0 但无 PDF 判为 failed）；每次调用写入 `engine-attempts.md`；彻底失败时 `unavailable` 带完整探测清单 | `engine.build / verify_pdf / render_attempts`、`latex_audit.cmd_finalize` |
| 实际效果 40 · 结果正确性 15 | 公式、表格、引用与版式与原文意图及模板一致 | 公式编号/对齐/单位正斜体；表格列数与 `&` 一致、禁止缩放到适配；文献键必须在库；模板必填项 + `--required` 逐项核对 | `texcheck.check_math / check_tables / check_template` |
| 实际效果 40 · 结果完整性 5 | 改动点、模板必填项与配套文件逐项覆盖 | `\input`/`\includegraphics`/`\bibliography` 目标存在性、重复宏包、宏包加载顺序、必需模板字段与案例自报的必填项 | `texcheck.check_missing_files / check_template` |
| 实际效果 40 · 结果可核验性 5 | 源码改动、编译过程、产物可独立复核 | `diagnostics.md`（file:line + 根因分类）、`compile.log`、`build-manifest.md`、`reproduce.sh`、`changes.diff`（真实 unified diff）、`provenance.md`（逐个数值的 file:line 与来源）、`qa.json` 全部随包输出 | `log_diagnose.py`、`repro.py`、`provenance.py`、`finalize` |
| 实际效果 40 · 结果正确性 15（补充） | 数值是否被改错、是否凭空多出事实 | `--original` 快照 + `provenance.py`：每个数字/引用/标签分为 unchanged / changed / added / removed，changed 行给出被替换的旧值，added 或 changed 无依据报 `claim_without_basis`（`--strict-provenance` 时为 error）；新增 `\cite`/`\ref` 键直接 error。依据文件用行式格式（`file:line  [was ->] now  reason`），比 JSON 更省 token、单行写错不会丢整份依据；未填项由 `basis-pending.txt` 列出，形成「跑→填→再跑」闭环 | `provenance.load_basis / classify / check_provenance / render_basis_template` |
| 使用增益 25 · 质量增益 15 | 编译成功率与修复正确率 | 日志按根因归类（同类 N 条 → 先修那一个），并识别「还需再编一轮」以免把未收敛的 `??` 当错误 | `log_diagnose.parse_log`、`repro.check_convergence` |
| 使用增益 25 · 效率增益 5 | 减少定位报错、查文档、反复编译成本 | 一次 `check` 报出全部静态问题（含 no-log 类问题），`build` 自动多轮，`finalize` 一次产出全部记录 | `latex_audit.py` |
| 使用增益 25 · 增益可验证性 5 | 公平对照 | 同一工程可对比「仅静态审计」与「加 texcheck/repro」的 `by_code` 计数；`selftest` 逐条断言 | `cmd_selftest`、`examples/` |
| 创新增益 15 · 新增能力 5 | 基础 Agent / 现有方案不具备的能力 | 无编译期可发现的数据错位（表格列数）、缩放掩盖、单位斜体；构建记录与日志交叉校验（声明引擎 vs 实际引擎）；**逐个数值的来源映射**：把「修正」与「凭空新增」分开，而编译产物里两者长得一模一样；**运行时读工具的 CLI**：从启动器源码/help 发现参数名（如 `--source/--dest`）再组装调用，不依赖写死的命令格式 | `texcheck.py`、`repro.check_manifest`、`provenance.py`、`engine.discover_interface` |
| 创新增益 15 · 方法改进 5 | 错误分类、修复策略、编译验证闭环 | 根因分类表 + 多轮收敛判定 + `reproduce.sh` 可执行记录；静态审计与真实编译分离，两者结论不混淆 | `log_diagnose.py`、`repro.render_script` |
| 创新增益 15 · 创新证据 5 | 相对基础 Agent 的边界与价值 | `selftest` 16 条断言覆盖新判据；本文件末节写明不能证明的事 | `latex_audit.cmd_selftest` |
| 可靠体验 10 · 调用与易用性 3 | 正确触发、完成一次编译-修复流程 | `description` 列出触发词；四步流程（审计→修→编译→打包）在 `SKILL.md` 内可直接跟随 | `SKILL.md` |
| 可靠体验 10 · 运行稳定性 4 | 不同模板/发行版/重复运行 | 纯确定性静态检查；编译结论只声明「在本机该引擎下」，不作跨发行版承诺 | 全部脚本 |
| 可靠体验 10 · 异常处理 3 | 缺宏包、缺字体、级联报错、类文件缺失 | 无引擎 → 四层解析全失败后 `unavailable` + 探测清单；缺文件 → 精确文件名；级联 → 根因归组；三轮不收敛 → `pass_ceiling_reached`；包装器形状不匹配 → 自动换下一个形状并记入 attempts | `engine.build`、`repro.check_convergence`、`SKILL.md §Failure handling` |
| 生态贡献 10 · 文档完整性 3 | 说明、依赖、示例、边界、维护 | `SKILL.md` 分节 + 根因分类表 + 复现字段表 | `SKILL.md` |
| 生态贡献 10 · 资源可复用性 4 | 脚本、示例工程、检查清单可复用 | `examples/input` 为可编译的最小工程；`reproduce.sh` 由记录生成，他人可直接运行 | `examples/`、`repro.render_script` |
| 生态贡献 10 · 分享推广价值 3 | 案例、查错方法、经验 | `examples/README.md` 与两个脚本自带的 demo 输出，展示 6 类典型失败；`human-review.md` 给出「哪些必须人确认」的清单位式 | `examples/README.md`、`texcheck.py`/`repro.py`/`provenance.py` 的 `__main__` |

## 题面四个关注点的落点

| 关注点 | 题面原话 | 实现 |
| --- | --- | --- |
| 编译得通 | 「报错能否定位到具体文件、行号与根因」 | `log_diagnose.py` 把日志归成 7 类根因，带 `file:line`，并给同类计数与是否需要再跑一轮 |
| 改得对 | 「公式符号与编号、表格数值与列宽、交叉引用与参考文献……既符合原文意图又符合模板要求」 | `texcheck.py` 管形式（列数、三线表、单位、编号）；`provenance.py` 管意图（数值改动有没有依据） |
| 交得可用 | 「结构清楚、可继续编辑和可维护的源码，而不是 PDF、截图或无法编译的片段」 | 交付 `.tex` 本身 + `changes.diff`；PDF 只是附加证据，不作为主体 |
| 复现得了 | 「模板版本、宏包与字体版本、编译命令与轮次」 | `build-manifest.md` / `reproduce.sh` 由真实日志生成，并与日志交叉校验 |

## 明确不覆盖的部分（避免过度声称）

- **没有引擎就不声称编译**：四层解析（`--engine` / 平台清单 / TeX 二进制 / 平台包装器）全部失败后才给 `unavailable`；此状态下 PDF、首页预览、渲染一致性一律不出具。`engine-attempts.md` 与 `uncertainties` 同步记录探测过程，避免把「没找到」写成「不存在」。
- **只声明本机结论**：一次成功编译证明「在本机这个引擎/发行版下可编译」，不证明其他发行版、
  其他字体环境下结果相同。跨环境一致性只能靠 `build-manifest.md` 的版本记录去核对。
- **不判断排版审美与期刊规范细节**：栏宽、行距、图表位置的「好看」无法机械判定。
- **不修内容**：公式符号、表格数值以作者原文为准；技能只报错位与不一致，不改数值。`provenance.py` 不修改也已说明：它把每个改动摊开给作者确认，而不是替作者决定改得对不对。
- **日志解读依赖正则**：非常规引擎或自定义类文件的私有报错可能落到 `other` 类，需要人工读日志。

## Verification you can run

```bash
python scripts/latex_audit.py selftest
python scripts/texcheck.py     # 公式/表格/模板检查演示
python scripts/repro.py        # 日志解析、收敛与清单校验演示
python scripts/log_diagnose.py # 根因分类演示
python scripts/provenance.py   # 数值来源映射与 diff 演示
```

All use synthetic sources and logs only: they prove the checks still reject the failures they
are meant to catch, and produce no case result or score.
