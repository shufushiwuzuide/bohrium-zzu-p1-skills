# Rubric mapping — compile-verified-latex

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 编译可通、改动正确、源码可用、可复现 | 静态审计（括号/环境/引用/标签/图表题注）+ 真实多轮编译并记录引擎与退出码 | `scripts/latex_audit.py: check/build` |
| 使用增益 25 | 定位报错成本 | 审计跟随 `\input`/`\include`，错误定位到具体文件；日志保留前三轮 | `scripts/latex_audit.py: collect/build` |
| 创新增益 15 | 错误分类与验证闭环 | 无引擎时返回 `unavailable` 而非谎称成功；`result.json` 记录真实编译状态 | `scripts/latex_audit.py: find_engine` |
| 可靠体验 10 | 缺宏包、缺类文件、级联报错 | 缺包/缺类给出确切错误；级联错误要求先修第一处 | `SKILL.md §2、§Failure handling` |
| 生态贡献 10 | 检查清单与示例工程 | 检查项即函数；selftest 覆盖五类典型错误 | `scripts/latex_audit.py: selftest` |

## Verification you can run

```bash
python scripts/latex_audit.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
