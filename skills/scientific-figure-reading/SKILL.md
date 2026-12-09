---
name: scientific-figure-reading
description: >-
  解析科研论文中的真实图片与配套原表（曲线图、散点图、光谱图、柱状/箱线统计图、热图、显微比例尺图像、实物照片/剖视示意图及多子图组合），完成 organizer_supplied_scope SHA-256 核验、像素网格/四象限放大辅助阅图、线性/对数/双 Y 轴与比例尺 OLS 标定及误差传播、字面原表无损保真、5 级原文短引锚定、三类边界显式分列与 output_contract 严格交付。不适用于从零绘制新图、普通全文翻译、文献检索或纯文本润色。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional Pillow/NumPy/PyMuPDF/Tesseract with safe fallback"
---

# 科研图表解析与溯源引擎（Scientific Figure Reading v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读与建模 → `build`，定量图按需加 1 条 `digitize`）**，控制在 **8–14 步**内完成交付；stdout 仅输出 25–40 行摘要，详情读 `/app/work/` 文件。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/figure_engine.py` 仅依赖 Python 3.9+ 标准库（纯离线、首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`）；可选 Pillow / NumPy 用于生成像素坐标网格图、四象限放大裁图、RGB 曲线追踪与叠点核验图，缺失时自动降级不崩溃。完整标定与保真口径见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键索引、范围核验与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/figure_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认文件名可重复传 `--material /input/<file>`。该命令自动完成：
1. **实际文件优先与 SHA-256 校验**：扫描 `/input/`（最深 4 层）所有图片与文本/表格材料，用纯标准库读取 PNG/JPEG/GIF/BMP/SVG 真实宽高与 SHA-256，与 `organizer_supplied_scope.required_actual_image_files`（含独立 `*scope*.json`）逐一比对，绝不按过期领域标签猜测图型。
2. **范围精准三分**：自动区分 ① 必做已供真实图片与 `required_literal_source_table_ids` 字面原表；② **仅在文字图注中出现、未提供像素文件的图（`unprovided_caption_only_figures`）**；③ 清单声明却缺失/哈希不符的真正缺口（`missing_required_images`）。
3. **阅图辅助、色彩/曝光画像与预填脚手架**：若安装 Pillow/NumPy，在 `/app/work/inspect/` 生成红 X / 蓝 Y 像素刻度图 `*_pxgrid.png`、四象限放大图 `*_q_*.png` 与主曲线 RGB 色彩/过曝比例画像（含可选 `tesseract` OCR 文字线索 `*_ocr.txt`）；同时支持 JATS XML `<table-wrap>` 与 `<fig>` 图注索引；写出 `/app/work/case-brief.md`、逐字原表 `/app/work/tables-literal.md`、预填 `/app/work/figure-spec.starter.json`、`/app/work/contract-summary.json` 以及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`（配 `.checkpoint_sha` 防绕过）。

---

## 第二步：实际阅图、可选像素标定与结构化建模

逐一打开 `/input/` 中的**真实图片**（及 `/app/work/inspect/*_pxgrid.png` 放大图），通读 `/app/work/case-brief.md` 与 `/app/work/tables-literal.md`，基于 `/app/work/figure-spec.starter.json` 写出 `/app/work/figure-spec.json` 与直答全部任务要求的 `/app/work/answer.md`。

### （可选）定量图 / 显微比例尺 OLS 标定（`digitize`）
遇到折线图、散点图、光谱图、柱状图、箱线图或带比例尺显微图时，按 [assets/calib-template.json](./assets/calib-template.json) 填入 >= 2 个刻度像素锚点 `(px, value)` 或比例尺端点 `(p1, p2)` 并运行：

```bash
python3 "$SKILL_ROOT/scripts/figure_engine.py" digitize \
  --calib /app/work/calib_fig1.json \
  --out /app/work/calib_fig1_out.json \
  --csv-out /app/work/calib_fig1_points.csv \
  --image /input/artifacts/fig1.png \
  --overlay /app/work/inspect/fig1_overlay.png
```

- 支持 `linear`、`log10`、`ln`、双 Y 轴（`y2_axis`）、反向轴、误差线上下端像素换算、柱状图基线高度换算（`bar_measurements`）、`scalebar` 比例尺换算及**光谱/曲线局部峰位自动检测（`peaks_detected`）**，自动计算拟合 $R^2$、RMS 残差与 `±0.75 px` 传播误差范围。
- 在 `figure-spec.json` 对应图条目的 `calibration_file` 指向 `calib_fig1_out.json` 即可自动合入；若生成了 `*_overlay.png`，务必复看确认红/绿点落在真实曲线/数据点上。

### 六条科学保真红线（直接决定 40 分实际效果与 25 分增益）

1. **实物照片 / 剖视示意图不硬套定量轴**：照片或结构示意图没有坐标轴/刻度/误差线时，将 `is_quantitative: false` 且对应轴 `applicable: false`、`scale: "not_applicable"`，重点准确描述可见部件、子图编号、标注文字、比例尺（若有）与剖面关系。
2. **未标注单位 ≠ 无量纲**：图中或表头未写单位时，设 `unit_status: "unlabeled_not_dimensionless"`、`unit: null`，并在 `uncertainties` 说明未报告，**绝不可擅自标为 `dimensionless`**；严防 `mV ↔ V`、`μm ↔ nm`、`kPa ↔ MPa` 量级混淆与对数轴误作线性轴。
3. **字面原表 100% 原样保留**：保留原表表头、分组、条件、单位、有效数字（`1.50` 不得改为 `1.5`）与列顺序；绝不凭物理直觉擅自修改数字或调换列。发现表内异常或正文/表格冲突时，原样保留并记入 `uncertainties.human_confirmation_needed`。
4. **未给像素的论文其他图只列缺口、不编数据、不误降 `partial`**：对 `unprovided_caption_only_figures`，只可引用文字图注且明确标 `pixel_file_supplied: false`，**严禁**推造其坐标点、误差线或原始曲线。**只要清单内所有已给真实图片与字面原表全部完成有边界解析，`status` 应为 `answered`**（仅当实际已给对象未解析完或缺失/损坏时才用 `partial`）。
5. **严格区分 6 类认知标签（`claims[].kind`）**：
   - `direct_readout`（图中直接可读标注/文字/峰位） · `pixel_approximate`（像素标定近似值，**必须附 `uncertainty` 或 `y_range`**，注明图中字形不等同真实峰形） · `literal_table`（原表逐字数值） · `reasonable_inference`（基于图中/表内证据的合理推断） · `undeterminable`（遮挡/裁剪/未报告无法判断） · `not_applicable` / `scope_gap` / `conflict`。
   - 每条主要结论必须附 `evidence`（原文短引文或图像读取路径）、`source_id`、`location`（精确 `paragraph_id` 或图片路径）与实验条件。
6. **三类边界分列**：在 `uncertainties` 中严格区分 `source_gap`（材料缺失/未供像素图）、`human_confirmation_needed`（模糊/冲突/歧义/无法解释单位）与 `runtime_blocked`（缺库/文件损坏）。

---

## 第三步：一键构建、12 项保真审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/figure_engine.py" build \
  --spec /app/work/figure-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，异常写入 `warnings` 与 `validation.json`，不卡死代理循环；如需严格拦截可加 `--strict`）。自动完成：
- **5 级无损原文短引对齐**（精确 → Unicode/断行连字符 → JATS 上下标空格守卫 → 省略号最长实词段 → 保数值句锚定；若 `paragraph_id` 写串则自动提示 `suggested_paragraph_id`）。
- **12 项确定性审计**：必做图片与原表覆盖率、原表数字逐 token 有效数字比对、未标注单位误标无量纲拦截、对数轴非正值与量级冲突预警、像素读数缺误差预警、未供像素图防编造检查、完成状态与契约枚举对齐、`additionalProperties: false` 适配，并清除 `.checkpoint_sha`。
- **完整产物输出（`/app/output/`）**：`result.json`、`figure-analysis-report.md`、`claims-evidence.csv`、`tables-literal.csv`、`validation.json`（含定量点时另出 `extracted-series.csv` 与 `reproduce_calibration.py`）。

若 `validation.json` 报告 `warnings`（如 `suggested_paragraph_id` 错位或表数字漂移），顺手修正 `figure-spec.json` 并重跑 `build` 一次即可；**最终回复中直接给出清晰的结构化图表/原表结论、带定位的证据依据、未供图缺口与局限说明、质量评分卡及 `/app/output/` 文件清单**。

---

## 异常处理原则

- **图片损坏 / 空文件 / 格式不受支持**：记录 `runtime_blocked`，继续完成可读图片与全部字面原表，诚实输出 `partial`（全部不可读则 `input_error` / `insufficient_evidence`），不编造任何读数。
- **无坐标刻度 / 图被裁剪 / 图例缺失 / 曲线严重重叠**：保留可读范围与可见相对趋势，将不可读量标为 `undeterminable` 并写清人工复核建议。
- **缺 Pillow / NumPy / PyMuPDF**：纯标准库仍可完成图片头与 SHA-256 校验、OLS 轴/比例尺标定、原表保真、5 级引文对齐与全套交付物生成。
