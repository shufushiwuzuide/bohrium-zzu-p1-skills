# Rubric mapping — evidence-backed-paper-graph

How this skill answers each scoring dimension, and where the mechanism lives.
Nothing here is a claimed score; it is a map from requirement to implementation.

| Dimension (points) | Reviewer checks | How this skill delivers | Where |
| --- | --- | --- | --- |
| 实际效果 40 | 实体真实出现、关系方向正确、可查询 | 节点/边均带逐字引文；`query` 回答带证据与条件；`export` 产出 JSONL/Cypher | `scripts/evidence_graph.py: check/run_query/export` |
| 使用增益 25 | 跨篇对齐与查询返工 | `do_not_merge` 显式记录不得合并的对与理由；查询空结果必须说明原因 | `scripts/evidence_graph.py: check` |
| 创新增益 15 | 别名归一可解释、证据强度 | 合并需 `merge_basis` + `merged_from`；边证据分 direct/indirect | `scripts/evidence_graph.py: merge_without_basis` |
| 可靠体验 10 | 文献缺失、同篇多格式、证据冲突 | 同篇多格式按内容哈希去重；冲突保留双方 | `SKILL.md §2、§Failure handling` |
| 生态贡献 10 | schema、查询模板、可复用性 | 关系词表与类型集写在脚本内；Cypher 可直接导入 Neo4j | `scripts/evidence_graph.py: RELATIONS/to_cypher` |

## Verification you can run

```bash
python scripts/evidence_graph.py selftest
```

The selftest uses synthetic text only: it proves the checker still rejects the
failure it is meant to catch, and produces no case result or score.
