---
name: figure-series-style-unifier
description: Unify scientific figure series with shared reusable icons/assets, typography, color palette, stroke weights and terminology (G01). Supports both direct SVG asset binding/harmonization (with CSS-scoped icon embedding and auto slot detection) and anchor-locked AI image-model series generation, plus quantitative cross-panel style/palette/background audits, contact-sheet review, and reusable config delivery.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ with Pillow (optional cairosvg / pymupdf / rsvg-convert)"
---

# 科研绘图｜G01 系列图素材复用与风格统一（v3.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点画像 (`init`) → 双轨路由统一与增补 → 联图量化复核与交付 (`build`)** 3 步闭环，详尽规则与生图风格锚定模板见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **科学内容与拓扑零篡改**：完整保留各图对象数量、阶段顺序、箭头起点与方向、数值、单位大小写（`mW`≠`MW`、`mg`≠`Mg`）、比较符、上下标与限定语；不臆造科学内容。
2. **指定素材与风格真复用**：同一对象跨图使用同一指定素材与同一套视觉规则（`style_tokens` + `color_remapping` + `term_replacements` + `assets_map`），新增或替换图稿严格沿用同一套配置与锚点图。
3. **如实交付**：实际文件名与顶层字段以 `/input/case.json` 的 `output_contract` 为准；交付真实成图、可复用样式/素材配置与 `result.json`，不虚报模型调用。

## 第 1 步：盘点素材、SVG/位图画像与色板偏差（`init`）

```bash
S=/skills/weekly-skill/scripts/series_style_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/series-spec.starter.json /app/work/series-spec.json
```

只首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md`（已自动汇集 `environment/resources.yaml`、每张 SVG 的色值/字体/线宽/偏差色板 `off_palette`/图标槽位与标签、每张位图的尺寸/宽高比/边缘底色/主色板、`style.json`、`assets_map.json` 与 `terms.csv`），明确本次是**统一已有系列图**、**增补新图**还是**替换单图**。

## 第 2 步：按输入材质双轨路由

### 轨道 A（SVG 矢量系列图 — 保持原生可编辑矢量结构）
当输入为 `.svg` 且任务未要求位图重绘时，在 `/app/work/series-spec.json`（模板见 [assets/series-spec-template.json](./assets/series-spec-template.json)）精确填写：
- `target_svgs`：列需统一的主图相对路径（排除纯图标素材）；`style_tokens` 必填 `font_family`（可选 `stroke_width`、`font_size_map` 字号梯级映射与 `border_radius` 圆角统一）；
- `color_remapping`：逐一映射 `corpus-digest.md` 标出的 `off_palette` 颜色（自动支持 `#rgb`/`#rrggbb`/`rgb()`/CSS 颜色名）；`term_replacements`：核对自动导入的权威词表，严禁改动原单位；
- `asset_bindings`：按主图路径绑定 `target_id`（支持 `rect`/`image`/`circle`/`ellipse` 及 `allow_group_replace: true` 自动测框的 `<g>` 图标槽位，自动隔离 ID 与图标内 `<style>` 类名）与指定 `asset` 路径；
- `protected_by_file`：逐图列出须保留的关键标签片段；若任务要求**增补/替换全新 SVG**，严格复用同一 `style_tokens`、`assets_map` 与 `viewBox` 写入 `/app/output/` 并登记到 `delivered_figures`（引擎同样纳入跨图字体/色板/术语一致性审计并自动补渲染 PNG 预览）。

### 轨道 B（平台生图模型系列图 — 位图输入或任务要求调用生图模型）
当输入为位图（`.png`/`.jpg`）或任务明确要求调用生图模型时，执行**锚点锁定生图流程**：
1. 查阅 `corpus-digest.md` 中的 `environment/resources.yaml` 与自动生成的 **`/app/work/series-prompt-pack.md`**（含锁定的精确色板 hex、底色 hex、尺寸宽高比、术语表与锚点提示词骨架），先锁定风格规范并生成/确认**首张锚点图（Panel 1）**；
2. 生成其余各图及**新增/替换图稿**时，每次均同时传入**同一份已确认锚点图 + 案例指定的全部对象素材图**，按 `references/domain-rules.md` 模板严格锁定色板 hex、字体风格、画法质感、对象精确数量、阶段顺序、箭头方向与文字标签；
3. 将全部成图存至 `/app/output/`，在 `series-spec.json` 设 `"target_svgs": []`、填写 `delivered_figures`、`style_tokens`、`assets_map` 与可选 `raster_checks`。

## 第 3 步：跨图量化审计、联图目视复核与交付（`build`）

```bash
python3 "$S" build --spec /app/work/series-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_series_style.py /app/output
```

检查 `validation.json` 与 `unified-style-config.json` 中的 `consistency_audit`（自动告警跨图字体不一致 `off_font_panels`、残留非规范色 `off_palette_colors_by_panel`、残留旧术语 `remaining_source_terms`、文本出界风险 `text_clip_warnings`、位图宽高比漂移 `aspect_ratio_spread` 与底色漂移 `max_bg_rgb_delta`），并打开带每图主色块与底色标签的 `/app/work/series_contact_sheet.png` 并排完成 **4 维终检**：① 指定对象、素材与数量 100% 准确；② 全系列画法、图标、色板、底色与字体统一；③ 原有科学内容、数值、单位与箭头方向零篡改；④ 交付图稿、可复用配置（`unified-style-config.json`、`assets-mapping.json`、`series-style-guide.md`）与 `result.json` 全部对齐契约。若有单图漂移仅定点返修该图（最多 2 轮）后重跑至 `BUILD PASS`（默认非阻断退出码 `0`），最终回复简明汇总各图改动、复用配置与交付路径。
