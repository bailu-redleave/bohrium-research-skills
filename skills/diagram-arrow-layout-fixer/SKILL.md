---
name: diagram-arrow-layout-fixer
description: "Scientific relation diagram arrow-direction correction and layout-restructuring engine (G02, challenge-1233bebf). Parses /input/relations.json to build an authoritative node/directed-edge checklist, blocks reversed or dropped arrows, guides clean horizontal-to-vertical (or target-orientation) diagram regeneration with zero label overlap, and delivers figure.png, changes.md, and contract-adapted result.json."
---

# 科研绘图｜G02 关系图的箭头校正与版面重排 (`diagram-arrow-layout-fixer` v1.0.0)

围绕科研流程图、机制图与框架图，先从 `/input/relations.json` 提取 100% 权威节点与有向边清单，再指导生图/绘图工具完成箭头方向校正与清晰无遮挡版面重排（如横排转竖排），确保每一条箭头端点与方向与科学关系严格一致并交付 `figure.png`、`changes.md` 与合规 `result.json`。

## 快速两步工作流

### 第一步：解析权威节点与有向箭头清单 (`init`)

```bash
python3 /skills/weekly-skill/scripts/relation_layout_guard.py init   --case /input/case.json   --input /input   --work /app/work   --output /app/output
```

阅读 `/app/work/corpus-digest.md`，逐条核对 `relations.json` 中的节点、`source --> target` 箭头方向（尤其是多路汇聚/分支箭头！）及 `task.md` 的目标版式要求（竖排/横排/分层）。

### 第二步：按清单生成校正后图稿并执行箭头方向防反向核验 (`build`)

1. 将权威有向边清单和目标版式（如从上至下竖排分层、留足文字与连线间距、避免跨线交错遮挡）作为硬约束，调用沙箱生图模型或矢量绘图工具生成清晰可读的 `/app/output/figure.png`。
2. 目视逐条复核 `/app/output/figure.png` 中每条箭头的起终点与箭头指向是否 100% 符合 `relations.json`，并填写 `/app/work/layout-spec.json`。
3. 运行确定性防反向与完整性校验：

```bash
python3 /skills/weekly-skill/scripts/relation_layout_guard.py build   --spec /app/work/layout-spec.json   --case /input/case.json   --input /input   --work /app/work   --output /app/output   --strict
```

## 四条不可违背的 G02 红线

1. **零反向、零错连、零漏边**：每条有向边严格对照 `relations.json`，脚本自动拦截反向箭头与遗漏边。
2. **版面重排清晰无遮挡**：满足目标版面方向，节点、文字标签与连线间距充足。
3. **科学内容完整保真**：不删减任何节点或关系标签，不捏造未给关系。
4. **交付三件套**：`/app/output/figure.png`、`changes.md`、`result.json` 及 `verify_relation_layout.py`。
