---
name: figure-export-inspector
description: Export journal-ready TIFF, PDF or EPS figures from a trusted matplotlib make_figure() script and independently reopen and audit every technical specification (physical size, DPI, color mode, compression, transparency, embedded fonts, line width, native raster DPI, required text, and canvas clipping) into preflight.json and contract-compliant result.json.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ with Matplotlib, Pillow (optional PyMuPDF / Ghostscript)"
---

# 科研绘图｜S06 规范导出与文件检查（v3.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。详尽格式检查细则与配置别名表见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **输入只读与安全边界**：仅执行组织方提供、已审阅的可信作图脚本（含 `make_figure()`）；严禁修改 `/input/` 或执行网络/无关写盘操作；完整保留原数据、坐标轴语义与图例。
2. **真文件回读，严禁虚报通过**：`preflight.json` 每一项 `required` / `measured` / `pass` 与 `all_pass` 均须来自对实际落盘成品文件的独立重开读取；无法量测的指标（如缺 Ghostscript 时的 EPS 渲染）必须保留 `null` 与 `false`，绝不可谎称“已验证外部软件兼容”或用改 DPI 标签冒充原生高分辨率。
3. **契约对齐**：交付 `file_name` 指定图稿、`preflight.json` 与满足 `/input/case.json` `output_contract` 的 `result.json`。

## 第 1 步：核对技术要求与作图脚本
读取 `/input/case.json`、`/input/task.md`、技术要求 JSON 与作图脚本。确认 `file_name`、格式（TIFF/PDF/EPS）、物理尺寸（自动支持 mm/cm/in 换算）、DPI、色彩模式（RGB/CMYK/Gray/RGBA）、压缩、透明度、字号/字体嵌入、最小线宽、文件大小上下限与 `required_text`。

## 第 2 步：执行规范导出与独立重开预检

```bash
ROOT=/skills/weekly-skill
python3 "$ROOT/export_artwork.py" /input/requirements.json /input/plot.py /app/output --preview /app/work/reopened.png
```

按实际输入文件名替换参数（标准 3 位置参数完全兼容，`--preview` 可选生成由**成品文件重新渲染**的预览 PNG）。脚本自动：
- 先写早期 `partial` 检查点，调用 `make_figure()` 并按规则统一物理画布（兼容 `size_mm`/`size_cm`/`size_in`、`flatten_transparency` 与 `min_file_size_*` 别名）、最小字号/线宽与两轮内缩防裁切（保持物理尺寸不变，锁定 `pdf.fonttype=42`、`ps.fonttype=42`）；
- TIFF 支持精确像素/毫米反推整数 DPI、CMYK/Gray/RGBA 色彩转换与 LZW/Deflate/Raw 压缩；PDF 支持 Ghostscript CMYK/Gray 转换（可用时）；
- 独立重开成品文件，实测像素、两向 DPI、CMYK/RGB/Gray、嵌入式位图按 PDF 放置矩阵两轴折算的真实采样密度、内嵌 `imshow` 源数组 `native_image_dpi`、字体嵌入、缺字、透明度、矢量路径与 `required_text` 词/数字边界，写出 `/app/output/preflight.json` 与 `/app/output/result.json`。

## 第 3 步：目视复核预览与定点修正
1. 打开 `/app/work/reopened.png` 目视检查四边留白、负号、希腊字母、上下标、图例与线条无裁切无遮挡；读取 `/app/output/preflight.json` 逐项核对 `checks`、`warnings` 与 `all_pass`。
2. 若 `all_pass` 为 `false`，仅调整布局边距、标签间距、字号、线宽或输出参数（不篡改科学数据），重跑 `export_artwork.py` 直至通过；若受限于原始位图分辨率不足或容器缺外部渲染器，如实保留 `all_pass=false`、`status="partial"` 及详细原因。
3. 核对 `/app/output/result.json` 的 `case_id` 与所有 `output_contract` 字段无误后简洁总结每项实测值与通过状态。
