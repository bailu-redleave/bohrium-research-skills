# SUBMISSION — `research-output-adapter` (`v1.0.0`)

## 好任务（Problem Worth Solving）

将学术论文或技术报告改写为科普文章、政策简报、新闻通稿或项目摘要时，通用 Agent 常在压缩篇幅时误删关键数值与研究局限、在面向公众时留下一堆未解释的专业缩写，或者为了“好读”把相关性/初步结果夸张成“彻底治愈/百分百有效/确凿因果”，且缺乏逐段删改记录供原作者复核。

## 好作品（Architecture & Usage）

`research-output-adapter` 提供零外部依赖 Python 3.9+ 科研成果多受众/多体裁保真转化引擎（`scripts/adapter_engine.py`）：

1. **`init`**：全量盘点 `/input/` 原稿与受众体裁要求，自动抽提缩写清单，输出 32 KB `corpus-digest.md`、`inputs-inventory.csv`、预填 `adaptation-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行确定性门禁——受众画像与篇幅上限校验、三档内容取舍台账（`must_keep` 必保项逐一核验落盘进 `adapted-output.md`）、缩写首次通俗展开与术语锁定校验、关键事实 5 级无损回贴与数值字面保真校验（`check_literal_numbers_preserved`）、子句级防科普夸张与因果升级门禁、逐段改动理由台账（`adaptation-change-log.csv`）及独立核验脚本 `verify_adaptation.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 `verify_adaptation.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：必保局限/数据被误删拦截、未展开专业缩写拦截、篇幅超限拦截、改写稿数值漂移拦截、伪造原文支撑句拦截、未否定科普夸张/因果升级拦截），本地演示均为合成夹具。
