# SUBMISSION — `lit-search-cua-agent` (`v1.0.0`)

## 好任务

本 Skill 面向 `computer-use-agent-2a5b69ac`（文献检索 Computer Use Agent），聚焦真实 Chromium/Playwright + Datasette 网页检索、精确筛选、三页不重不漏翻页、断点续传 SHA-256 全文下载与 CSV 导出、404/身份变更显式拒收。典型输入为组织方提供的科研 HTML 快照、本地 Datasette 检索页面、MV3 插件清单及固定案例说明；期望产出为带原文 DOM 指纹锚点的结构化提取/检索结果、经过 SHA-256 校验与断点幂等保护的下载文件清单、完整操作轨迹及 `result.json`。严禁绕过人机校验/付费墙，严禁将本地快照与实时外部站点混为一谈，严禁拿合成对照冒充真实评测。

## 好作品

核心引擎 `scripts/browser_cua_engine.py`（Python 3.9+ 标准库核心 + 静默可选 Playwright/Chromium 141 接入）配合 `scripts/core_guardrails.py` 提供：
1. `init`：盘点全部 HTML 快照、MV3 `manifest.json`、本地 HTTP/Datasette 端点与运行时 Playwright/Chromium 能力，写入 `browser-digest.md`、`dom-inventory.json` 与诚实 `partial` 检查点。
2. `extract-html`：确定性过滤 `<nav>`/`<footer>`/广告/相关文章噪声，原样保留章节标题、公式 `<sub>`/`<sup>`、引文 meta 与逐段 DOM 文本指纹。
3. `download-checkpoint`：原子 `.part` 写入与 `download_checkpoint.json` 提交式断点管理，二次重跑自动幂等跳过、显式记录本地 HTTP 404，并在内容哈希变更时触发 `changed_identity_refused` 拒收。
4. `build --strict`：执行 8 项硬门禁并生成 `result.json`、`browser-report.md`、`extracted-records.csv`、`operation-trace.json`、`validation.json` 与 `verify_browser_cua.py`。

## 好效果

在本地洁净室环境中实测验证（不编造任何平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：启动本地 HTTP 快照服务器，构造含导航噪声与 `MoS<sub>2</sub>`/`10<sup>3</sup>` 公式的论文 HTML、真实 MV3 `manifest.json`，完整验证正文去噪保公式、断点下载二次重跑幂等跳过、HTTP 404 显式记录、篡改文件哈希触发 `changed_identity_refused` 拒收及 `verify_browser_cua.py` 通过。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截混淆实时出版商、绕过挑战标记、合成对照标记、漏审 MV3 清单、非幂等下载、绕过验证码文本宣称；洁净对照通过）。
3. **14 项洁净室预检**（`preflight_skill.py`）：纯文本扩展名合规、零 `.pyc` 泄漏、`--help` 冒烟与全部测试通过。
4. **已知限制**：`download-checkpoint` 仅限本地组织方 HTTP 服务；动态 JS 渲染与真实页面截图需在 Harbor 容器中调用预装 Chromium 141 / Playwright 1.56.0 完成。
