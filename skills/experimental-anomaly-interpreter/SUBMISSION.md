# SUBMISSION — `experimental-anomaly-interpreter` (`v1.0.0`)

## 好任务（Problem Worth Solving）

实验结果判读与异常排查常面临多 Sheet Excel 工作簿、批量原始曲线（如百余条力学曲线）、MATLAB 脚本与论文正文混杂的异构输入。基础 Agent 常把趋势写成简单复述、把正常波动误判为异常、缺少批次/通道/Sheet 精准定位、只给单一猜测而无排除过程，或给出“检查数据质量”等不可执行复核建议。

## 好作品（Architecture & Usage）

`experimental-anomaly-interpreter` 提供零外部依赖 Python 3.9+ 五段式实验结果解释与多 Sheet 工作簿剖析引擎（`scripts/anomaly_engine.py`）：

1. **`init`**：内置纯标准库 OOXML `.xlsx` 多工作表解析器（解析 `xl/workbook.xml`、`sharedStrings.xml` 与全部工作表）、CSV/TSV 批量目录统计、MATLAB `.m` 脚本与 PDF 文本读取，自动计算各数值列中位数/IQR 异常候选到 `statistical-profile.json`，生成 32 KB `corpus-digest.md`、`anomaly-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——强制覆盖五段式结构（趋势、异常点、排序原因、可执行复核步骤、后续实验建议）、异常点强制绑定具体文件/Sheet/样本/批次/通道与量化判定阈值、候选原因强制严格 `1..k` 排序并同时写明支持证据、排除/削弱证据及相关性≠因果性说明、拦截“检查数据质量”类空泛复核话术、显式保留原始单位/方法/阈值歧义（`source_ambiguities[]`）、5 级无损原文引文锚定及反过度宣称门禁（严禁编造湿实验数据、重复数或未证实因果），并自动产出 `anomaly-ledger.csv`、`ranked-causes-and-checks.json`、`statistical-profile.json`、`operations-log.json` 与独立核验脚本 `verify_anomaly_audit.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含纯标准库临时生成的多 Sheet `.xlsx` 工作簿解析测试与 `verify_anomaly_audit.py` 独立校验）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：缺五段结构拦截、异常点缺少定位/阈值拦截、候选原因排序不连续或缺少相关性/因果说明拦截、空泛“check data quality”复核步骤拦截、伪造原文引文拦截、未否定编造湿实验重复/因果过宣称拦截）；所有本地示例均明确标注为合成演示数据，不冒充平台测评分数。
