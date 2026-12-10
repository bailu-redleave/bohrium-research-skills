---
name: curve-digitizer-vector-studio
description: "Scientific 2D curve and vertical-bar image digitizer and editable vector SVG redrawer (S05, challenge-c429b75d). Implements required runtime CLI `digitize.py <image> <meta.json> <output_dir>`, auto-detects axis bounding boxes, supports linear/log/height-ratio vertical scales, separates multi-color series into fixed-header `data.csv` (series,x,y), redraws 100pct editable pure-vector `figure.svg` (real <text> + <path>/<rect>, zero embedded raster), and enforces honest visual-estimation boundaries."
---

# 科研绘图｜S05 曲线图片数据恢复与可编辑矢量重绘 (`curve-digitizer-vector-studio` v1.0.0)

从 PNG/JPG 科研折线图或竖棒图及配套 `meta.json` 自动完成坐标轴标定（支持线性轴、对数轴与坐标框高度比例轴）、多颜色系列分离、数据估读导出（固定表头 `series,x,y` 的 `data.csv`）与真正可编辑的纯矢量 `figure.svg` 重绘。

## 标准调用工作流

### 第一步：读取 `/input/case.json`、`meta.json` 与原图信息

确认 `/input/` 中曲线图片路径、`meta.json` 中的坐标刻度/轴类型/轴名称/系列名称与颜色，以及 `/input/case.json` 的 `output_contract`。

### 第二步：执行确定性数字化与可编辑矢量重绘脚本 (`digitize.py`)

```bash
python3 /skills/weekly-skill/scripts/digitize.py   /input/<figure.png>   /input/meta.json   /app/output   --case /input/case.json
```

脚本自动完成：
1. **坐标框与轴标定**：读取 `meta.json` 坐标范围/刻度（或自动检测坐标轴黑线边框），支持 `linear`、`log`（对数轴）及 `ratio`（按坐标框高度比例）。
2. **多系列颜色分离与数据提取**：按 `meta.json` 颜色分离各曲线或竖棒系列，输出严格固定表头 **`series,x,y`** 的 `/app/output/data.csv`。
3. **100% 可编辑纯矢量重绘**：输出 `/app/output/figure.svg`，全部坐标轴文字、刻度、标题与图例均为原生 `<text>` 元素，曲线/竖棒为真实 `<path>`/`<rect>` 矢量图元，**严禁嵌入原 PNG/JPG 位图**！
4. **独立自检**：运行 `python3 /app/output/verify_digitize.py /app/output`，确认表头、矢量图元与零位图嵌入全部通过；若原图有特殊双轴/图例遮挡，可在脚本参数中微调 `plot_box` 或色差容差后重跑并目视核对。

## 四条不可违背的 S05 红线

1. **严禁位图套壳**：`figure.svg` 绝对禁止包含 `<image>` 嵌入原图，所有文字必须可编辑。
2. **固定 CSV 表头**：`data.csv` 表头严格为 `series,x,y`。
3. **诚实估读边界**：明确声明恢复数据是对图片像素的视觉估读，不等同于找回丢失的原始实验记录。
4. **完整契约交付**：交付 `/app/output/data.csv`、`/app/output/figure.svg`、`/app/output/result.json` 及 `verify_digitize.py`。
