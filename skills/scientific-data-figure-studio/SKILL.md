---
name: scientific-data-figure-studio
description: >-
  依据真实源数据表、JATS XML 原表、统计结果或已有 SVG 图稿生成与保源编辑可投稿的科研数据图表（柱状/分组柱状/水平柱状/堆叠柱状/折线/散点/箱线/小提琴/热图/多面板组合图），强制保持可编辑矢量文字（svg.fonttype='none' 与 pdf.fonttype=42）、支持显著性括号连接线与柱顶数值标注、自动检测中文字体防乱码、应用 Okabe-Ito 配色并检测红绿色盲冲突、建立图元到源数据行列的双向溯源表（element-provenance.csv，同时覆盖 edited_svg 模式）、支持无损外科手术式 SVG 编辑（replace_text / set_attr / update_style / replace_color / set_text_italic / scale_rect_bar / add_text / remove_by_id）与图层保留率 Diff（svg_preservation_diff）、执行六类检查点审计（含 SVG 文本碰撞预警）、导出可实际复跑的 reproduce_figure.py（含 SHA-256 校验）及 300 DPI PNG/PDF 预览。不适用于选择统计检验方法或纯读图数字化。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core (layered SVG); optional Matplotlib/CairoSVG/rsvg-convert/Inkscape"
---

# 科研数据图表生成与保源编辑引擎（Scientific Data Figure Studio v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 规划/编辑 → `build`，改旧图加 `edit-svg`）**，控制在 **8–14 步**内完成交付；生成 PNG 预览后务必实际目视复查排版、遮挡与中文渲染。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/chart_engine.py` 采用 Python 3.9+ 标准库底座（首行 `sys.dont_write_bytecode = True`），内置**纯标准库分层可编辑 SVG 渲染器**、**XML 保源编辑器**（保留 `svg/xlink/dc/cc/rdf` 命名空间）与 **图层保留率 Diff**；检测到 Matplotlib 时自动输出 `svg.fonttype='none'` 可编辑 SVG + `pdf.fonttype=42` 矢量 PDF + `300 DPI` PNG（支持 `bar / grouped_bar / horizontal_bar / stacked_bar / line / scatter / boxplot / violin / heatmap`）。预设参数与六类检查口径见 [references/journal-and-audit-rules.md](./references/journal-and-audit-rules.md)。

---

## 第一步：一键数据画像、现有 SVG 体检与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/chart_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **多源数据画像**（`/app/work/data-profile.json`）：扫描 CSV/TSV/JSON 数据表**及 JATS XML `<table-wrap>` 原表**（列名、数值/分类推断、缺失数、均值/SD/极值、非正值对数安全预警、精确 SHA-256），绝不凭过期领域标签编造数值。
2. **模式识别与 SVG 体检**：若 `/input/` 已有 `.svg` 图稿，纯标准库 XML 解析图层 `<g id=...>`、可编辑 `<text>` 数量、图元计数、配色色盲预警、文本碰撞估算与 `viewBox`，识别为 `source_preserving_edit`；否则为 `create_from_source`。
3. **字体与渲染栈探测**：静默探测 `matplotlib` / `cairosvg` / `rsvg-convert` / `inkscape` 及系统可用中文字体（`Noto Sans CJK SC` / `WenQuanYi` / `SimHei` 等）。
4. **预填脚手架与诚实检查点**：写出 `/app/work/case-brief.md`、`/app/work/chart-spec.starter.json` 与不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：选型、数据绑定或保源编辑

### 路径 A：从源数据生成新图（`mode: "chart_spec"`）
- 基于 `/app/work/chart-spec.starter.json` 写出 `/app/work/chart-spec.json`，为每个 `series` **直接绑定 `source_file` + `x_col` + `y_col`（+ `err_col` / `filter`）**；若源数据来自论文正文表格，用 `values` + `source_refs` 逐字填入并注明 `paragraph_id`。
- 支持 `show_value_labels: true`（柱顶标值）与**出版级显著性括号**（`significance_annotations: [{"x1": 0, "x2": 1, "y": 15.2, "text": "**"}]`）。
- 若任务要求高度定制的复杂生物/机制组合图（如双轴、断裂轴、结构通路），可写独立 Python 脚本用 `matplotlib` 绘图（**必须设 `plt.rcParams["svg.fonttype"] = "none"` 与 `"pdf.fonttype": 42`**，输出至 `/app/output/<stem>.svg/.pdf/.png`），再以 `mode: "edited_svg"` 过 `build`（同时保留 `panels` 绑定以生成完整 `element-provenance.csv`）执行六类检查点审计与契约封装。

### 路径 B：对已有 SVG 执行保源编辑（`mode: "edited_svg"`）
**严禁推倒重画覆盖未改动图层！** 编写紧凑操作清单 `/app/work/svg-edits.json`（见 [assets/svg-edit-template.json](./assets/svg-edit-template.json)，支持 `replace_text` / `set_attr` / `update_style` / **`replace_color`** / **`set_text_italic`**（物种/基因斜体）/ **`scale_rect_bar`**（按新源值等比改柱高并写 `data-source-value`）/ `add_text` / `remove_by_id`）：

```bash
python3 "$SKILL_ROOT/scripts/chart_engine.py" edit-svg \
  --svg /input/existing.svg \
  --ops /app/work/svg-edits.json \
  --out /app/work/edited.svg \
  --log-out /app/work/svg-changelog.json
```

在 `chart-spec.json` 中同时填写 `original_svg_path` 与 `svg_changelog_path`，`build` 会自动合并修改日志并计算 **图层保留率 Diff（`svg_preservation_diff`）** 证明未改动图层 100% 保留！

### 六条科学绘图保真红线

1. **科学实体零拼错 & 斜体规范**：将关键基因、蛋白、物种、化合物名填入 `scientific_entities`，审计自动核查是否逐字出现在 SVG `<text>` 或图注中（物种/基因名用斜体）。
2. **数值与源数据精确一致**：柱高、点位、误差线严格绑定真实行列（`max_abs_diff == 0`）；柱状图默认 **`y_zero_baseline: true`** 防截断基线夸大视觉差异；对数轴严禁含 `<= 0` 数据点。
3. **标注与语义完整**：写清轴标签与单位（**未标注单位 ≠ 无量纲**，设 `y_unit_status: "unlabeled_not_dimensionless"`）、图例与系列 1:1 对齐、误差线含义（`SD`/`SEM`/`CI95`/`IQR`/`not_reported`）、显著性标记与样本量 `n`。
4. **色盲友好与期刊样式**：优先 Okabe-Ito 调色板与期刊预设（`nature_single` / `nature_double` / `science` / `cell` / `ieee`），CP4 自动预警红绿并存配色；去除上/右多余框线，保留清晰留白与子图编号 `a, b, c`。
5. **文字必须保持可编辑**：严禁把文字转曲为 `<path>`！`svg.fonttype='none'` + `pdf.fonttype=42` 确保 SVG/PDF 可在 Illustrator/Inkscape/PPT 中直接改字；CP2 自动估算水平 `<text>` 碰撞预警；含中文标注核查可用 CJK 字体。
6. **撰写 `/app/work/answer.md`**：简明说明图型选择依据、源数据字段映射、期刊样式参数、六类检查点结果、图层保留/改动记录及数据/渲染局限。

---

## 第三步：一键渲染、双向溯源、六类审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/chart_engine.py" build \
  --spec /app/work/chart-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

自动输出至 `/app/output/`：
- 可编辑矢量源文件 `<stem>.svg`（含 `data-source-*` 或可编辑 `<text>`）与 `<stem>.pdf`；
- 高分辨率预览图 `<stem>.png`（`300 DPI`，**生成后务必实际检查文字重叠、截断与字体**）；
- 双向溯源表 `element-provenance.csv`（**`chart_spec` 与 `edited_svg` 双模式均支持**）、`change-log.json`（含 `svg_preservation_diff`）、`chart-spec.snapshot.json`、**可执行复现脚本 `reproduce_figure.py`（内置输出 SVG SHA-256 校验）**；
- 交付报告 `figure-delivery-report.md`、`validation.json` 与严格适配 `output_contract` 的 `result.json`（清除 `.checkpoint_sha`）。

默认非阻断收敛（`rc=0`，严格拦截加 `--strict`）。若 `validation.json` 或目视 PNG 发现遮挡/错字/单位/红绿配色预警，微调后重跑 `build` 一次；最终回复直陈图型方案、关键数值与源数据映射、六类审计与图层保留结论、预览核查结果及全部交付文件路径。

---

## 异常处理原则

- **缺列 / 空值 / 量级异常**：过滤空值前记录行数并在 `uncertainties.source_gap` 说明，绝不擅自插值填 `0` 或篡改原表。
- **缺少 Matplotlib / CairoSVG / rsvg-convert / Inkscape**：自动回退纯标准库分层可编辑 SVG 渲染器，并在 `uncertainties.runtime_blocked` 诚实记录栅格化受限原因，绝不伪造二进制预览。
- **缺少中文字体**：在 `validation.json` 发出明确 CJK 回退告警并提示人工复核。
