# Figure Export Inspector (`figure-export-inspector` v2.0.0)

面向 **S06 科研绘图·规范导出与文件检查**（`challenge-aa714625`）的规范导出与独立重开预检 Skill。

## 调用方式
```bash
python3 export_artwork.py <requirements.json> <plot.py> <output_dir> [--preview /app/work/reopened.png]
```

## 离线复核
需要 Python 3.9+、Matplotlib、Pillow（PDF 核验需 PyMuPDF，EPS 渲染与 PDF CMYK 转换可选 Ghostscript）。

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
