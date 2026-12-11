---
name: curve-digitizer-vector-studio
description: "Standalone scientific 2D curve and vertical-bar image digitizer and editable pure-vector SVG redrawer (S05, challenge-c429b75d). Ships self-contained single-file `digitize.py` (at both root and `scripts/`, zero local imports) matching `digitize.py <image> <meta.json> <output_dir>`, detects 2/4-spine plot boxes, supports linear/log/height-ratio y-axes and numeric/categorical bar charts, separates Chinese/English/hex colors via HSV nearest-series, and emits fixed-header `data.csv` (series,x,y) plus pure-vector `figure.svg` (zero embedded raster)."
---

# 科研绘图｜S05 曲线图片数据恢复与可编辑矢量重绘 (`curve-digitizer-vector-studio` v1.2.0)

从 PNG/JPG 科研折线图或竖棒图及配套 `meta.json` 完成坐标轴标定（支持 2 轴 L 型与 4 轴封闭边框、线性/对数/高度比例纵轴及类别竖棒图）、多颜色系列分离（HSV+RGB 最近邻，兼容中英文/HEX/RGB 色值），输出固定表头 `series,x,y` 的 `data.csv` 与 100% 可编辑纯矢量 `figure.svg`。

## 标准执行与核验工作流

### 第一步：定位输入图片、`meta.json` 与输出目录，并就地部署独立脚本 `digitize.py`

1. 检查 `/input/` 与当前工作目录中的曲线图片（`.png`/`.jpg`）、`meta.json` 及 `/input/case.json`（若存在）。
2. 将本 Skill 的**零外部本地依赖单文件脚本**复制一份到输出目录（供平台或人工随时按 `digitize.py <图片> <meta.json> <输出目录>` 直接复跑）：
   ```bash
   cp /skills/weekly-skill/digitize.py /app/output/digitize.py
   chmod +x /app/output/digitize.py
   ```
   （若 Skill 挂载路径不是 `/skills/weekly-skill`，先用 `find / -maxdepth 3 -name digitize.py 2>/dev/null` 定位并复制。）

### 第二步：执行 `digitize.py <图片> <meta.json> <输出目录>` 并严格核验结果

```bash
python3 /app/output/digitize.py <image_path> <meta.json_path> /app/output
python3 /app/output/verify_digitize.py /app/output
```

### 第三步：非空系列与视觉精度自检（必要时精校重跑）

1. 检查 `/app/output/data.csv`：确认表头严格为 `series,x,y`，且 `meta.json` 中的**每一个系列**均有连续合理的 `(x, y)` 数值，数值范围与 `meta.json` 坐标刻度匹配。
2. 若日志显示任一系列点数为 `0`、坐标框存在明显偏移或颜色漂移：
   - 用 Python（`PIL` + `numpy`）读取原图实测像素坐标框 `plot_box: [x0, y0, x1, y1]` 及各系列真实 RGB 主色，将校准参数写入 `/app/work/meta_calibrated.json` 后重跑 `digitize.py`，或按真实图像特征就地微调 `/app/output/digitize.py` 后复测至全部系列精度达标。
3. 核查 `/app/output/figure.svg`：确认所有坐标轴文字、刻度、标题和图例均为原生 `<text>`，曲线/竖棒为 `<path>`/`<rect>`，**零 `<image>` / `data:image/` 位图嵌入**。

## 四条不可违背的 S05 红线

1. **独立可复跑 CLI**：同时在 Skill 根目录、`scripts/` 与 `/app/output/digitize.py` 提供零本地模块依赖的 `digitize.py <图片> <meta.json> <输出目录>`。
2. **严禁位图套壳**：`figure.svg` 绝对禁止嵌入原图位图，文字与数据图元必须真正可编辑。
3. **固定表头与完整系列**：`data.csv` 表头严格为 `series,x,y`，不遗漏任一声明系列。
4. **诚实估读边界**：明确声明恢复数据为对图片的视觉估读，不等同于找回丢失的原始实验记录。
