# 离线同输入对照评测说明（Ablation & Gain Evidence）

本目录提供可离线独立复跑的同输入对照评测脚本 [`run_ablation.py`](run_ablation.py)，用于在合成多篇科研语料上验证 `literature-evidence-graph` v3.0.0 相对无 Skill / 朴素基线的具体增益与能力边界（所有输入均为临时构造的合成样例，不涉及任何正式测试案例）。

## 运行方式

```bash
python3 -B benchmarks/run_ablation.py
```

## 5 组同输入对照维度与实测对比

| 对照场景 | 朴素/基础基线 | v3.0.0 统一引擎实测表现 | 对应价值 |
|---|---|---|---|
| **1. N 篇 Manifest + 摘要/表格 + 参考文献 DOI 隔离** | 忽略自定义 manifest 路径；若遍历参考文献会导致被引 DOI 污染目标论文索引 | 3/3 篇完整索引（含摘要与表格），参考文献泄露 = `0`，自动预抽取量化种子 | 抽得准、不串源、省摘录轮次 |
| **2. 7 对复杂科学实体对齐与同名碰撞预警** | 仅精确字符串匹配召回 **1/7（14%）**，0 同名风险预警 | 8 信号召回 **7/7（100%）**（含 `CO_{2}`↔`CO₂`、`H_{2}`↔`H₂`、`ResNet-50`↔`ResNet50`、单复数、`析氧反应（OER）`↔`OER`、研究者首字母、`SC` 同名异义），自动标出高风险项且 0 自动误合并 | 对得齐、护同名、防误并 |
| **3. 常识脑补、引述误标与跨篇相反谓词审计** | 仅子串匹配检出 **0/3** 语义风险 | **3/3 精准拦截**：`entity_not_grounded_in_quote`、`possible_cited_report_as_direct`、`opposing_relation_alerts` | 连得对、守归因、显冲突 |
| **4. 缺失材料 + 损坏 PDF 异常韧性** | 崩溃或静默丢弃异常导致伪装成功 | 保留有效来源并显式记录 `missing_materials=1`、`parse_failures=1`，强制诚实 `partial` 状态 | 可靠体验与异常处理 |
| **5. 2 命令全流程 + 严格自定义契约组装** | 12 步分散脚本 / 20+ 次命令调用与手工拼接 `result.json` | 仅 **2 条命令（`init` → `build`）** 完成水合、合并、审计、查询重放、导出与 `additionalProperties=false` 对象型 `artifacts` 组装，终验 `valid=true` | 效率增益 + 契约零出错 |
