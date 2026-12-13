---
name: diagram-arrow-layout-fixer
description: Dual-track scientific relation diagram arrow-direction correction and layout restructuring engine (G02). Combines deterministic topological layered SVG+PNG rendering (`render_diagram.py`, mathematically zero reversed/dropped arrows in vertical TB or horizontal LR layouts) with image-model guided editing, relations.json anti-reversal verification, and non-blocking delivery.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ with Pillow (optional cairosvg / rsvg-convert)"
---

# 科研绘图｜G02 关系图的箭头校正与版面重排（v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点关系清单 (`init`) → 双轨重绘/校正（优先确定性拓扑矢量渲染保证零反向箭头） → 目视核验与非阻断交付 (`build`)** 3 步闭环。

## 四条硬红线
1. **零反向、零错连、零漏边**：每一条箭头必须 100% 严格遵循 `/input/relations.json` 的 `source --> target`（尤其是汇聚/分叉/反馈边）。
2. **版面重排清晰无遮挡**：严格落实目标方向（竖排 `vertical` / 横排 `horizontal`），节点、标签与连线无重叠。
3. **科学内容零篡改**：不删减节点或关系标签，不捏造未给定关系。
4. **实际交付完整**：按 `/input/case.json` 的 `output_contract` 交付真实 `/app/output/figure.png`、`changes.md`、`result.json` 及 `verify_relation_layout.py`。

## 第 1 步：解析权威节点与有向边清单（`init`）

```bash
S=/skills/weekly-skill/scripts
python3 "$S/relation_layout_guard.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/layout-spec.starter.json /app/work/layout-spec.json
```

阅读 `/app/work/corpus-digest.md` 及 `environment/resources.yaml`，逐条核对 `relations.json` 的每条 `source --> target` 箭头与目标版式方向。

## 第 2 步：双轨校正箭头与重排版面

### 轨道 A（优先：流程图/机制框图/框架图 — 数学保证零反向零漏边！）
直接用确定性拓扑分层渲染器由 `relations.json` 生成纯净矢量 `figure.svg` 并高分栅格化为 `/app/output/figure.png`：
```bash
python3 "$S/render_diagram.py" --relations /input/relations.json \
  --out-svg /app/output/figure.svg --out-png /app/output/figure.png --orientation vertical
```
（目标为横排时改 `--orientation horizontal`；需要更丰富样式时可基于此 SVG 进一步精修配色与中文标签再栅格化。）

### 轨道 B（需保留复杂手绘插画/图标时 — 生图模型辅助重绘）
将 `relations.json` 全部 `source --> target` 逐条写入生图约束与目标版式（竖排/横排），生成图后**逐条目视核对每一根箭头的箭头尖端方向**，发现任一反向立即返修或回退轨道 A 确定性绘制。

## 第 3 步：防反向校验与非阻断交付（`build`）

完善 `/app/work/layout-spec.json`（核对 `target_orientation`、`verified_nodes`、`verified_edges`、`arrow_corrections`、`layout_changes_summary`），运行默认非阻断校验（`rc=0`，问题写入 `validation.json` 供定点修正后重跑至 `BUILD PASS`）：
```bash
python3 "$S/relation_layout_guard.py" build --spec /app/work/layout-spec.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_relation_layout.py /app/output
```
