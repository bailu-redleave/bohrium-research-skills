# SUBMISSION — `patent-tech-retriever` (`v1.0.0`)

## 好任务（Problem Worth Solving）

专利与技术文献查新中，基础 Agent 常把公开号与授权号混为一谈、把有限快照中观察到的关联当成穷尽同族或等同权利要求范围、将旧网页或离线快照误判为“当前官方有效法律状态”、忽略 WO 合并 OCR 边界并静默补造干净权利要求，或越界给出侵权/FTO 法律结论。

## 好作品（Architecture & Usage）

`patent-tech-retriever` 提供零外部依赖 Python 3.9+ 专利与技术文献检索核验引擎（`scripts/patent_engine.py`，含可选静默 PyMuPDF 解析 USPTO 影印 PDF）：

1. **`init`**：全量盘点 `/input/` 专利记录、USPTO 影印件、WO OCR 文件与科学对照论文，自动提取规范化专利号（`US/WO/EP/CN/JP/KR` + 文献类型代码 `A1/B1/B2`）、IPC/CPC 分类号及 WO OCR 边界提示，输出 32 KB `corpus-digest.md`、`corpus-inventory.csv`、`patent-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——号码检索与主题/IPC-CPC 检索分离、100% 语料归档与绿/黄/红三级数据源授权标注、公开号/申请号/授权号/优先权号严禁混用、强制标注同族非穷尽且权利要求范围不等同（`exhaustive_family_claimed=false`, `equal_claim_scope_assumed=false`）、逐条标注来源定位权利要求版本与 WO 合并 OCR 边界（`ocr_boundary_note`）、离线法律状态认识论门禁（`unknown_offline` / `historical_snapshot_only` + 来源与快照日期）、5 级无损原文引文锚定、不可读文件隔离及反过度宣称门禁（禁止未否定宣称官方实时有效法律状态、穷尽同族、FTO/侵权法律结论或绕过付费墙），并自动生成 `patent-ledger.csv`、`family-and-claims.json`、`operations-log.json` 与独立核验脚本 `verify_patent_audit.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含 `verify_patent_audit.py` 独立核验）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：公开号混入授权号拦截、宣称穷尽同族/等同保护范围拦截、WO OCR 权利要求缺少边界说明拦截、离线语料伪称官方实时有效法律状态拦截、伪造原文引文拦截、未否定 FTO/实时官方状态过宣称拦截），所有本地演示数据均明确标注为合成示例，不冒充平台测评分数。
