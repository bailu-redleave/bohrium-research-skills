---
name: figure-series-style-unifier
description: Unify scientific figure series with shared reusable icons/assets, typography, color palette, stroke weights, corner radii, and canonical terminology (G01). Supports both direct SVG asset binding/harmonization (with CSS-scoped SVG/PNG/JPEG embedding and automatic slot/drift profiling) and anchor-locked AI image-model series generation, plus cross-panel audits, swatch contact-sheet review, and reusable config delivery.
license: MIT
metadata:
  version: "2.3.0"
  compatibility: "Python 3.9+ and Pillow. Prefer resvg-py, rsvg-convert or CairoSVG for SVG previews. Bitmap generation uses the host image tool."
---

# 科研绘图｜G01 系列图素材复用与风格统一（v2.3.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点画像 (`init`) → 按材质双轨统一与素材绑定 → 非阻断量化审计与复核交付 (`build` + `verify`)** 三步闭环，详尽规则与生图锁模板见 [references/domain-rules.md](references/domain-rules.md)。

先确认原图承担的科学含义：逐图锁定对象数量、阶段顺序、箭头起止点与方向、数值、单位大小写（`mW`≠`MW`、`mg`≠`Mg`）、比较符、上下标与限定语，绝不臆造科学内容。只替换单图时，其余图用于参照核对，不重复重绘。

## 1. 盘点素材、风格偏差与可用槽位（`init`）

从 `/input/case.json` 和 `/input/task.md` 读出交付清单、尺寸、语言与素材，保持 `/input` 只读，临时文件写 `/app/work`。

```bash
S=/skills/weekly-skill/scripts/series_style_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/series-spec.starter.json /app/work/series-spec.json
```

仅首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md`（自动汇总 `environment/resources.yaml`、`style.json`、`assets_map.json` 解析路径 `assets_resolved`、`terms.csv` 词表、每张 SVG 的色板/`off_palette`/字体/`font_sizes`/线宽/`border_radii`/可用图标槽位 `slots` 与每张位图的尺寸/宽高比/底色）与自动生成的 `/app/work/series-prompt-pack.md`，按推荐主轨路由：

## 2. 按输入材质双轨路由

### 轨道 A：可编辑 SVG 矢量系列图（输入含 `.svg` 且未要求位图重绘时优先）

在 `/app/work/series-spec.json`（字段样例见 [assets/series-spec-template.json](assets/series-spec-template.json)）中精准填写：
- `target_svgs`：列出需统一的主图相对路径（自动排除纯图标素材）；`style_tokens` 保留从 `style.json` 导入的 `font_family`、色板、`stroke_width`（兼容 `geometry.stroke_width_px`）、`border_radius`（兼容 `geometry.rect_border_radius_px`），有跨图字号差异时补 `font_size_map`（如 `{"11":"12"}`）；仅在明确要求统一全部无圆角根层矩形时设 `"apply_rect_radius": true`。
- `color_remapping`：将 `corpus-digest.md` 标出的每项 `off_palette` 颜色逐一映射到目标色板（自动支持 `#rgb`/`#rrggbb`/`rgb()`/CSS 颜色名，保留透明、无填充与零宽线条）。
- `term_replacements`：核对自动导入的 `terms.csv`（`canonical_term` / `deprecated_variants`），数量后的 `J`/`mW`/`MW` 与变量分开判定，严禁篡改物理单位。
- `asset_bindings`：按主图路径绑定 `target_id` 与指定素材（支持 `rect`/`image`/`circle`/`ellipse` 及无文字的 `<g>` 槽位加 `"allow_group_replace": true`，可绑定 SVG/静态 PNG/JPEG，自动隔离 ID 与 `<style>` 类名并支持相对主图同目录路径），例：
```json
{"asset_bindings":{"inputs/series/series_a.svg":[{"target_id":"slotA","asset":"inputs/series/sample_tube.svg"}]},"protected_by_file":{"inputs/series/series_a.svg":["5 mW","37 °C"]}}
```
- `protected_by_file`：逐图列出须完整保留的关键数值/单位/标签片段；边缘文字有出界风险时可设 `"fit_text_edges": true` 并复查 `edge_label_review`。
- **明确线性新面板（`panel_plan`）**：仅当输入明确给出全部有序 `nodes`（1–8 个含 `id`/`label`/`asset`）与相邻 `edges` 时，才将 `panel_plan` 指向该输入 JSON，并查 `/app/work/panel-readback.json` 复核。

### 轨道 B：位图输入或工单明确要求调用生图模型

查看 `corpus-digest.md` 中的 `environment/resources.yaml` 与 `/app/work/series-prompt-pack.md`，调用宿主图像生成/编辑工具，一次处理一张目标图：
1. 在规格中设 `"target_svgs": []`、`reference_raster` 与 `image_requests`（含最终文件名、`reference`、`assets`、`brief` 与 `preserve`）；生成新图/替换图时每次均传入**同一份锚点图 + 指定素材图**，严格锁定色板 hex、底色、字体风格、对象数量与箭头方向。
2. 将真实成图写入 `/app/output/` 并登记到 `delivered_figures`；先运行第 3 节 `build`（默认非阻断），查 `/app/work/image-requests.json` 与 `/app/work/series_contact_sheet.png`，目视确认后将成图 SHA-256 与观察结论回填至 `review.sha256` / `review.observations` 再重跑 `build`。
3. 如需像素级复核，可加 `raster_checks`（`size`/`regions`/`arrows`）；无可用生图模型时如实保留 `partial` 与待补图清单，绝不拿原图或 SVG 预览充作新图。

## 3. 非阻断量化审计、目视终检与交付（`build` + `verify`）

```bash
python3 -B "$S" build --spec /app/work/series-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_series_style.py /app/output --input-dir /input
```

默认 `build` 始终落盘全部成图、可复用配置（`unified-style-config.json`、`assets-mapping.json`、`series-style-guide.md`）、`panel-audit.csv`、`label-changes.csv`、`series-manifest.json`、`validation.json` 与 `result.json`（退出码 `0`，批处理需阻断时才另加 `--strict`）。同一输出目录重跑 `init` 会归档旧清单，重跑 `build` 后即可通过验收。

检查 `validation.json`、`/app/work/delivery-gaps.json`、`unified-style-config.json` 的 `consistency_audit`（`off_font_panels`、`off_palette_colors_by_panel`、`remaining_source_terms`、`text_clip_warnings`、`raster_series_consistency`、`reference_check`）并打开带色块与底色标签的 `/app/work/series_contact_sheet.png` 完成四维终检：
1. 指定对象、素材路径与数量 100% 准确，`assets-mapping.json` 摘要齐全；
2. 全系列画法、图标、色板、底色、字体与字号一致；
3. 科学内容、数值、单位大小写、上下标与箭头方向零篡改；
4. 所有契约要求的图稿与配置文件均已落盘并通过 `verify_series_style.py`。若单图存在偏差，仅定点返修该图后重跑（最多 2 轮），最终回复简明列出各图改动、复用配置与交付路径。
