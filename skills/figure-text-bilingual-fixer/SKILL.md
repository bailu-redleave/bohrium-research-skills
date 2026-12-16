---
name: figure-text-bilingual-fixer
description: Correct scientific labels, symbols, formulas and Chinese/English/bilingual text on raster figures (G04). Combines AI image-model editing with localized feathered compositing and Pillow typesetting, plus coordinate grid/font discovery, zoomed visual audit sheets, glossary/font-rule verification, and contract-safe delivery.
license: MIT
metadata:
  version: "2.1.1"
  compatibility: "Python 3.9+ with Pillow (optional fontTools / tesseract)"
---

# 科研绘图｜G04 文字修正与中英双语排版（v2.1.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点定位 (`init`) → 选轨改图与零漂移回贴 → 目视复核与交付 (`build`)** 3 步闭环，详尽字段字典、生图提示词模板与特例规则见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **逐字逐符号零差错**：严格按 `/input/task.md`、`capability_scope.json`、`terms.json` 与 `font_rules.json` 执行。保留大小写（`mW`≠`MW`）、正负号、上下标、希腊字母与科学限定语，严禁自译未授权术语或删减限定词。
2. **严格遵守要求语言版本**：`requested_language_mode` 取 `zh` / `en` / `bilingual`。仅交付任务指定的语言版本，绝不因提问使用中文就擅改要求保留英文的图稿。
3. **非目标图形零破坏**：除授权文字区外，原有曲线、箭头、坐标、配色与拓扑关系原样保留。实际交付文件名与字段以 `/input/case.json` 的 `output_contract` 为准。

## 第 1 步：盘点输入、自动定位与字体发现（`init`）

```bash
S=/skills/weekly-skill/scripts
python3 -B "$S/label_fix_guard.py" init --case /input/case.json --input /input --work /app/work --output /app/output
```

首次将 `labels-spec.starter.json` 另存为 `labels-spec.json`，勿覆盖后续修订。阅读 `/app/work/corpus-digest.md`（已汇集 `environment/resources.yaml`、可用生图资源、容器自动发现的中英字体、`font_rules.json`、`terms.json` 与可选 OCR 框），打开 `/app/work/grid_overlay.png` 直读像素坐标 `[左, 上, 右, 下]` 并标记 `protected_boxes`（邻近箭头/图例/曲线）。

## 第 2 步　选择一种改图方式

按图稿背景和文字结构二选一，完整参数和示例见[改图路径与独立复核](references/domain-rules.md)。

### 轨道 A　复杂图稿

先按原图、词表和禁改区域制作编辑清单。用可用的图像编辑工具处理原图，将真实编辑结果放在 `/app/work/model_edited.png`。保留未编辑区域的原始像素。

```bash
python3 -B "$S/label_fix_guard.py" composite \
  --source /input/original.png --edited /app/work/model_edited.png \
  --spec /app/work/labels-spec.json --output /app/output/figure.png \
  --work /app/work --feather 3 --tone-match
```

按审核板检查框外变化和拼接边缘。只有未提供框时才使用自动定位。若需整图重排，按参考说明设置保护框并核对结果。

### 轨道 B　纯色底图或精确排版

按参考说明调用 `typeset.py` 代替上面的回贴命令。标明去字底图、字体规则、文字框、字号和旋转方向。逐框核对可见边界、基线和颜色对比度。

保留人工指定的换行。科学计数、数值与单位、p 值尽量保持整行。竖排轴标题要检查上下标、希腊字母和邻近刻度。

## 第 3 步　目视核实并交付

逐项比对原图和成图，再核对 `verified_in_figure`、`font_rules_followed` 和 `non_target_graphics_preserved`。仅给实际核实过的项目打勾。删除项保留空目标文本。双语缩写共用与纠错依据见参考说明。

```bash
python3 -B "$S/label_fix_guard.py" build --spec /app/work/labels-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
```

检查 `validation.json`、`labels_check.json`、`result.json` 和实际成图。放大 `audit_sheet.png`，逐框检查拼写、旋转边界、符号、单位和接缝。仅针对具体问题修正一轮。

主图与别名的摘要、保护区变化和未确认项按[独立复核说明](references/domain-rules.md)检查。最终答复列出修改内容、语言、文件位置、未满足项及实际测得的框外变化。
