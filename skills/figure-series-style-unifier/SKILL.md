---
name: figure-series-style-unifier
description: Unify scientific figure series with shared reusable icons/assets, typography, color palette, stroke weights and terminology (G01). Supports both direct SVG asset binding/harmonization and AI image-model series generation with cross-panel contact-sheet review, scientific number/unit/symbol preservation, and reusable style/asset config delivery.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ with Pillow (optional cairosvg / pymupdf / rsvg-convert)"
---

# 科研绘图｜G01 系列图素材复用与风格统一（v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点建账 (`init`) → 选轨统一与复用 → 联图视觉复核与交付 (`build`)** 3 步闭环，详尽字段规范与生图风格锁定提示词模板见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **科学内容与拓扑零篡改**：完整保留各图对象数量、阶段顺序、箭头起点与方向、数值、单位大小写（`mW`≠`MW`、`mg`≠`Mg`）、比较符、上下标与限制条件；不臆造科学内容。
2. **素材与风格真复用**：同一对象跨图使用同一指定素材与同一套视觉规则（`style_tokens` + `color_remapping` + `term_replacements` + `assets_map`），新增或替换图稿严格沿用同一配置。
3. **如实交付**：实际文件名与顶层字段以 `/input/case.json` 的 `output_contract` 为准；交付真实成图、可复用配置文件与 `result.json`，不虚报模型调用。

## 第 1 步：盘点系列图、SVG 画像与环境资源（`init`）

```bash
S=/skills/weekly-skill/scripts/series_style_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/series-spec.starter.json /app/work/series-spec.json
```

只首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md`（已自动汇总 `environment/resources.yaml`、每张 SVG 的色值/字体/图标槽位 ID/标签清单、`style.json`、`assets_map.json` 与自动提取的 `terms.csv` 映射），核实任务是统一已有图、增补新图还是替换单图。

## 第 2 步：双轨执行系列图统一

### 轨道 A（SVG 可编辑系列图 — 优先保持原生矢量结构）
基于 `/app/work/series-spec.json`（模板见 [assets/series-spec-template.json](./assets/series-spec-template.json)）精确填写：
- `target_svgs`：仅列需处理的主图相对路径（排除纯图标素材）；`style_tokens` 必填 `font_family`（`stroke_width` 仅在明确要求统一且不抹掉线宽语义时填写）；
- `color_remapping`：支持 `#rgb` / `#rrggbb` / `rgb()` 自动归一映射；`term_replacements`：核对自动导入的权威词表，保留原单位；
- `asset_bindings`：按主图路径绑定 `target_id`（`rect`/`image` 槽位，或设 `allow_group_replace: true` + `slot_box` 的 `<g>` 占位组）与 `asset` 路径，脚本自动隔离 ID、保留原变换并记录 SHA-256；
- `protected_by_file`：逐图列出必须保留的关键标签片段（同一 `<text>` 节点内，支持 `<tspan>`）；不需额外 PNG 时设 `"png_previews": false`。

### 轨道 B（平台生图模型系列图 — 位图插图或任务明确要求调用生图模型）
1. 读取 `corpus-digest.md` 中的 `environment/resources.yaml` 与可用生图工具，按 `references/domain-rules.md` 锁定主风格模板，先生成并目视确认首张基准图，再携带**同一份参考图 + 同一套指定素材 + 固定色板/字体/对象数/箭头方向约束**逐张生成其余或增补图稿；
2. 将最终系列图放入 `/app/output/`，在 `series-spec.json` 清空 `target_svgs: []`、填写 `delivered_figures`、`style_tokens`、`assets_map` 及可选 `raster_checks`（关键对象区域最小墨迹与直箭头方向检查）。

## 第 3 步：构建验证、联图复核与非阻断交付（`build`）

```bash
python3 "$S" build --spec /app/work/series-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_series_style.py /app/output
```

打开 `/app/work/series_contact_sheet.png`（多图并排联审拼版图）及各成图逐张复核：同类对象造型/图标/色板/字体/线宽是否完全统一、箭头方向与数值单位是否零漂移、增补/替换图是否延续规则；查看 `validation.json` 修正问题后重跑至 `BUILD PASS`。默认非阻断收敛（退出码 `0`），最终回复简明汇总各图改动、复用配置与 `/app/output/` 交付清单。
