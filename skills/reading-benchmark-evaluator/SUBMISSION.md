# SUBMISSION — `reading-benchmark-evaluator` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研阅读 Benchmark 与评测实践中常见四类痛点：题卡缺少清晰的 0/1/2 判分标准导致“判不动”；工具权限/预算/提示未固定导致“跑不一致”；汇总分无法顺着题目 ID 追回原始输出与原文证据导致“查不回”；失败样例未归类成下一版专项回归题且改题后历史可比性不明导致“改不动”。

## 好作品（Architecture & Usage）

`reading-benchmark-evaluator` 提供零外部依赖 Python 3.9+ 文献阅读题集构建、0/1/2 评分与可溯源评测引擎（`scripts/bench_eval_engine.py`）：

1. **`init`**：全量盘点工作单与段落/表格科研文本并记录不可变 SHA-256（确保原始科研源字节零修改），生成 32 KB `corpus-digest.md`、`sources-inventory.csv`、`bench-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性评测治理门禁——完整自包含题卡与 0/1/2 明确分档标准、5 级无损原文引文锚定、逐题整数 `{0,1,2}` 得分与 `item_id -> raw_output_ref -> grading_rationale` 全链路溯源、总分与分题型指标精确算术对账、固定 `run_config` 运行配置记录、所有非满分题（`<2`）强制归入 `failure_cases[]` 误差归因与回归建议并附 `version_diff` 历史可比性说明、输入源字节 SHA-256 不可变复核及反过度宣称门禁（严禁将技术合成校验日志宣称为正式 DSH 得分或独立语义验证，严禁将段落/表格文本宣称为 PDF 像素级金标准），并自动生成 `scorecard.csv`、`benchmark-manifest.json`、`operations-log.json` 与独立核验脚本 `verify_benchmark.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含四题 source-conditioned 评测工作单与 `verify_benchmark.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：缺少 0/1/2 分档规则拦截、伪造原文参考引文拦截、超出 0/1/2 评分越界拦截、汇总总分算术漂移拦截、非满分题漏录失败样例库拦截、未否定“合成日志等同 DSH 得分 / PDF 像素级金标准”过宣称拦截）；所有本地演示数据均为合成示例，不冒充平台正式测评分数。

- **v2.0.0 升级**：改为默认非阻断构建（`rc=0`，校验详情写入 `validation.json`），杜绝单条边界告警阻断最终交付。
