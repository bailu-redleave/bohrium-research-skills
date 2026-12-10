# SUBMISSION — `academic-bilingual-translator` (`v1.0.0`)

## 好任务（Problem Worth Solving）

学术论文翻译与双语写作中，通用 Agent 极易出现五类隐蔽失真：同一学科术语在摘要、正文和图注中译法漂移；数字有效位数被四舍五入（`1.50`→`1.5`）、比较符被篡改（`p < 0.05`→`p = 0.05`）或复合单位分母错写（`mg/kg`→`mg/L`）；`PM2.5`/`CO2` 等科学索引词与图表编号（`Fig. 2a`→`图 2b`）悄然偏移；以及将原文谨慎限定语（`may`/`suggests`/`初步表明`）拔高为绝对实证（`确凿证明`）。

## 好作品（Architecture & Usage）

`academic-bilingual-translator` 提供零外部依赖 Python 3.9+ 学术翻译与双语保真审计引擎（`scripts/translation_engine.py`）：

1. **`init`**：将 `/input/` 学术原稿按标题、正文、图注与参考文献无损切分为编号句段（`source-units.json`），输出 32 KB `corpus-digest.md`、100% 预填 `translation-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性双语保真门禁——100% 句段一一对齐并同步落盘可编辑纯译稿（`translated-manuscript.md`）与双语对照稿（`bilingual-aligned.md`）、全篇术语锁定与禁止变体拦截（`terminology-table.csv`）、有效数字与区间连字符中性化核验、屏蔽 HTML/引用块后的比较符多重集合核验、`sci_tokens`（`CO2`↔`CO₂` 归一化）与复合单位分母核验、跨语种规范交叉引用 ID（允许 `Fig. 2a`↔`图 2a`，拦截 `2a`→`2b`）与编号引文核验、跨语种论断限定强度防拔高门禁、原文 5 级无损回贴以及独立核验脚本 `verify_translation.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含中英双语合成原稿与 `verify_translation.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：禁止术语变体泄露拦截、有效数字四舍五入 `1.50->1.5` 拦截、比较符与复合单位分母篡改 `mg/kg->mg/L` 拦截、`sci_token` 偏移 `PM2.5->PM10` 拦截、图表编号错位 `Fig. 2a->图 2b` 拦截、模糊限定语拔高为确凿证明拦截），本地演示均明确标为合成夹具。
