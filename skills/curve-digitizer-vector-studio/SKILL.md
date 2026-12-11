---
name: curve-digitizer-vector-studio
description: "Scientific 2D curve and vertical-bar image digitizer and editable pure-vector SVG redrawer (S05, challenge-c429b75d). Provides both root `digitize.py` and `scripts/digitize.py` matching CLI `digitize.py <image> <meta.json> <output_dir>`, auto-detects 2-spine L-shaped and 4-spine plot boxes, supports linear/log/height-ratio y-axes and Chinese/English/hex colors with HSV nearest-series separation, exports fixed-header `data.csv` (series,x,y) and pure-vector `figure.svg` (zero embedded raster)."
---

# 科研绘图｜S05 曲线图片数据恢复与可编辑矢量重绘 (`curve-digitizer-vector-studio` v1.1.0)

从 PNG/JPG 科研折线图或竖棒图及配套 `meta.json` 完成像素级坐标轴标定（支持 2 轴 L 型开放边框与 4 轴封闭边框、线性/对数/高度比例纵轴）、多颜色系列分离（HSV+RGB 最近邻分类，兼容中英文/HEX/RGB 色值），交付严格固定表头 `series,x,y` 的 `data.csv` 与 100% 可编辑纯矢量 `figure.svg`。

## 标准执行与核验工作流

### 第一步：先读 `meta.json` 与原图信息，核对所有系列和轴类型

读取 `/input/` 中的曲线图片路径、完整 `meta.json` 内容与 `/input/case.json`（确认键名、系列名称、颜色、轴类型与输出目录）。

### 第二步：执行确定性数字化与可编辑矢量重绘脚本 (`digitize.py`)

本 Skill 同时在根目录和 `scripts/` 提供入口，严格符合 `digitize.py <图片> <meta.json> <输出目录>`：

```bash
python3 /skills/weekly-skill/digitize.py /input/<figure.png> /input/meta.json /app/output --case /input/case.json
```

### 第三步：核验 `data.csv` 点数分布与 `figure.svg` 纯矢量质量（零空系列必检！）

1. 立即运行自检脚本并打印各系列点数与数值范围：
   ```bash
   python3 /app/output/verify_digitize.py /app/output
   ```
2. **若输出日志显示任一系列点数为 `0`、坐标框偏移（如存在图例框干扰）或曲线走势明显异常**：
   - 使用 Python（`PIL` + `numpy`）直接检查原图实际非白像素的 RGB 主色与坐标轴黑线像素坐标，在 `/app/work/meta_calibrated.json` 中显式补充精确 `plot_box: [x0, y0, x1, y1]` 与实测系列 RGB 颜色，再次运行 `digitize.py <image> /app/work/meta_calibrated.json /app/output`，直至每个系列均提取出连续准确的数据点且曲线形状与原图完全吻合！
   - 若原图存在特殊坐标刻度（如非等距或旋转标签）或双轴/柱状分组，务必用实测像素位置精校后重生成 `data.csv` 与 `figure.svg`。

## 四条不可违背的 S05 红线

1. **严禁位图套壳**：`figure.svg` 绝对禁止出现 `<image>` 或 `data:image/`，全部文字必须为原生 `<text>`，数据必须为 `<path>`/`<rect>`。
2. **固定 CSV 表头与完整系列覆盖**：`data.csv` 表头严格为 `series,x,y`，每个在 `meta.json` 中声明的系列必须均有合理数据点。
3. **诚实估读边界**：声明数据为基于图片像素的视觉估读，不等同于找回原始实验记录。
4. **完整交付**：确保 `/app/output/data.csv`、`/app/output/figure.svg` 与 `/app/output/result.json` 全部通过自检。
