---
name: figure-series-style-unifier
description: "Scientific figure series asset reuse and visual-style unification engine (G01, challenge-c6011c12). Profiles SVG/PNG figure series, style.json, assets_map.json, shared icon assets, and terms.csv; harmonizes fonts, color palettes, stroke weights, and terminology across all figures (both via deterministic XML SVG unification and reusable style-token conditioning for image-generation models); preserves scientific content; emits reusable unified-style-config.json, assets-mapping.json, and contract-adapted result.json."
---

# 科研绘图｜G01 系列图的素材与风格统一 (`figure-series-style-unifier` v1.0.1)

对多张科研系列插图执行跨图视觉风格（字体、配色、线宽、画法）与共享对象素材的统一处理——同时支持 **SVG 系列图确定性样式与术语统一** 和 **生图模型工作流的样式 Token 锁死与产物核验**，交付风格一致的系列图稿、可复用的 `unified-style-config.json` 与 `assets-mapping.json` 及合规 `result.json`。

## 快速两步工作流

### 第一步：盘点系列图稿、样式表、共享素材与术语表 (`init`)

```bash
python3 /skills/weekly-skill/scripts/series_style_engine.py init   --case /input/case.json   --input /input   --work /app/work   --output /app/output
```

阅读 `/app/work/corpus-digest.md`，提取全部系列图稿（`.svg`/`.png`）、`style.json`、`assets_map.json`、共享对象素材及 `terms.csv`，核对 `/input/case.json` 的 `output_contract`。

### 第二步：执行统一处理、验证科学内容保真并导出复用配置 (`build`)

- **若输入为 SVG 系列图**：在 `/app/work/series-spec.json` 中填写 `style_tokens`、`color_remapping`、`term_replacements`、`assets_map`、`target_svgs[]` 与 `preserved_scientific_items[]`。
- **若输入需调用沙箱生图模型**：严格使用同一组 `style_tokens`（配色色值、字体、线宽、背景、素材绑定）作为每张图的固定条件生成全套图稿至 `/app/output/`，并将其文件名填入 `delivered_figures[]` 进行统一验证与配置留档。

运行校验与打包：

```bash
python3 /skills/weekly-skill/scripts/series_style_engine.py build   --spec /app/work/series-spec.json   --case /input/case.json   --input /input   --work /app/work   --output /app/output   --strict
```

## 四条不可违背的 G01 红线

1. **全系列视觉统一**：所有图稿共用同一套字体、配色与线宽规范。
2. **素材与术语严格对齐**：准确复用 `assets_map.json` 对象与 `terms.csv` 规范术语。
3. **原有科学内容零篡改**：保护全部科学实体、数值与关系不被删改。
4. **可复用配置落盘**：同步交付 `unified-style-config.json`、`assets-mapping.json`、`result.json` 与 `verify_series_style.py`。
