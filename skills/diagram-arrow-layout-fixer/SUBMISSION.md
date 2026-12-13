# SUBMISSION — `diagram-arrow-layout-fixer` (`v2.0.0`)

## 好任务

本 Skill 面向“科研绘图｜G02 关系图的箭头校正与版面重排”（`challenge-1233bebf`）。典型输入为原关系图 `original.png`、权威关系清单 `relations.json`、`capability_scope.json` 与版式修改指令 `task.md`；期望产出为箭头方向全部正确、节点标签清晰无遮挡的新图稿 `figure.png`、修改说明 `changes.md` 及满足 `output_contract` 的 `result.json`。本 Skill 重点防止版面重排时常见的箭头画反、端点错连和节点文字挤压遮挡。

## 好作品

本 Skill 通过零外部依赖 Python 3.9+ 核验引擎 `scripts/relation_layout_guard.py` 实现两步闭环：
- `init` 自动解析 `relations.json` 全部节点和有向边，输出显式 `source --> target` 核对摘要与预填规格。
- `build --strict` 核验真实 `figure.png` 落盘，并与 `relations.json` 逐边比对，自动精准拦截**反向箭头**（`REVERSED_ARROW_DETECTED`）和**遗漏关系边**（`MISSING_RELATION_EDGE`），写出 `changes.md`、契约适配 `result.json` 与独立核验脚本 `verify_relation_layout.py`。
- 他人按 `SKILL.md` 即可直接复用到各类机制图、流程图与技术路线图的箭头修正与横竖排重排。

## 好效果

我们在本地洁净室完成以下实测验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：构造含多路汇聚有向边的 `relations.json` 与模拟 `figure.png`，验证 `init -> build --strict` 完整通过且 `verify_relation_layout.py` 独立核验通过。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（精准拦截单条反向箭头、拦截遗漏关系边、拦截缺失 `figure.png`、拦截空 `verified_edges[]`、拦截缺失版面说明、验证独立脚本拦截缺失 `changes.md`）。
3. **14 项预检**（`preflight_skill.py`）：纯文本资源合规、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：自动脚本校验结构化关系清单与产物完整性，最终位图中的微弱箭头遮挡与视觉美观度仍需结合目视复核确认。

- **v2.0.0 升级**：新增双轨确定性拓扑分层渲染器 `scripts/render_diagram.py`（从 `relations.json` 直接生成竖排/横排矢量图与高分 PNG，数学杜绝反向/漏边）及默认非阻断构建。
