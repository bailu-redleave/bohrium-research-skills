# SUBMISSION — `zotero-library-ai-agent` (`v1.0.1`)

## 好任务

本 Skill 面向 `zotero-ai-a207356c`（Zotero AI 插件），聚焦基于真实预初始化 `zotero.sqlite` 与 Zotero 10.0.7 SDK 的本地科研文献库操作：DOI/冻结元数据/RIS/本地出版商文件入库补全、零重复标签与笔记挂载、库内可溯源问答，以及 `C03 readonly` 只读策略严禁写入保护与纯图像扫描专利越界对照拒答。严禁宣称云端/共享账号写权限或仅凭插件激活即宣称语义 AI 成功。

## 好作品

零依赖 Python 3.9+ 标准库引擎 `scripts/zotero_sdk_engine.py`（含原生 `sqlite3`、RIS 解析与静默 PyMuPDF 文本层探测）配合 `scripts/core_guardrails.py`：
1. `init`：写前备份 `zotero.sqlite`、检测只读策略与文件写权限、解析 RIS 题录、自动识别无文本层的纯图像扫描专利 PDF，写入 `zotero-digest.md` 与诚实 `partial` 检查点。
2. `build --strict`：执行 9 项硬门禁（只读策略下强制 `post_sha256 == pre_sha256`、纯图像专利强制标注 `out_of_scope_controls`、零重复条目、库内问答逐条绑定 `item_key`+原文短引、禁用云端/激活宣称）并输出 `result.json`、`zotero-report.md`、`library-items.csv`、`operation-trace.json`、`validation.json` 与 `verify_zotero_agent.py`。

## 好效果

1. 端到端单测（`tests/test_workflow.py`）：构造预初始化 `zotero.sqlite`、RIS 文献记录、纯图像扫描专利 PDF 与 `C03-readonly` 只读案例，验证自动识别只读与纯图像越界对照、库哈希零改动并通过独立复核脚本。
2. 6 探针护栏消融（`benchmarks/run_ablation.py`）：`6/6` 拦截只读篡改库、漏报纯图像专利越界对照、虚假云端权限宣称、仅凭激活宣称语义成功、重复条目入库与无依据问答；洁净对照通过。
3. 14 项预检全部通过，零 `.pyc` 泄漏。
