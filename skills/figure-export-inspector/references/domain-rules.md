# S06 规范导出与文件检查 — 按格式核验规则与别名字典

## 1. 三类格式独立回读清单
- **TIFF**：重开实测像素宽高、X/Y 双向 DPI、物理毫米尺寸、色彩模式（`RGB`/`RGBA`/`CMYK`/`L`）、压缩算法（`tiff_lzw`/`tiff_adobe_deflate`/`raw`/`packbits`）、位深（`bit_depth`）、通道数、页数、透明度与文件体积；当配置同时给像素与毫米但省去 DPI 时反推满足四舍五入的整数 DPI；对 `imshow` 内嵌位图基于源数组像素与图中实际占用尺寸计算 `native_image_dpi`，严禁靠改文件头 DPI 标签谎称原生高分辨率。
- **PDF**：用 PyMuPDF 独立重开实测页框毫米尺寸、矢量路径、最小线宽与最小字号、字体流嵌入（`embed_fonts`）与缺字检测（`\ufffd` 及 glyph 0）、按 PDF 图像放置矩阵两轴长度折算旋转/缩放后的最小真实采样 DPI、未扁平化透明与软蒙版、实际色彩操作符（`DeviceRGB`/`DeviceCMYK`/`DeviceGray`）以及按行保留数字/词边界的 `required_text`。
- **EPS**：解析 `%%HiResBoundingBox` 物理尺寸、矢量 `lineto` 指令、`setlinewidth` 最小线宽、Type 42 嵌入字体流与色彩指令（`setcmykcolor`/`setrgbcolor`/`setgray`），并在系统存在 Ghostscript（`gs`/`gswin64c`）时真渲染回读非空与边距；缺少 Ghostscript 时如实记录 `readable: null` 与诊断提示，绝不伪造通过。

## 2. 常见配置键名自动归一
支持自动归一 `physical_width_mm`/`width_in`/`width_cm`/`size_mm`、`resolution_dpi`/`min_resolution_dpi`、`color_model`/`colour_mode`/`colorspace`、`tiff_compression`、`require_embedded_fonts`/`font_embedding`、`require_vector`/`preserve_vector`、`min_stroke_width_pt`/`min_linewidth_pt`、`max_size_mb`/`max_size_kb`/`max_bytes` 及嵌套 `{"required": true, "value": ...}` 结构；同一语义键给出矛盾要求时主动报错拦截。
