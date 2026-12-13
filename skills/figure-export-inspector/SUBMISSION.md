# 科研绘图·规范导出与文件检查（v2.0）

## 好任务

科研插图在绘图软件预览正常，但导出交付期刊时常出现物理尺寸偏差、DPI 不达标、CMYK/灰度模式错误、字体未嵌入、边缘标签被裁、EPS/PDF 无法正常渲染或低分辨率位图靠改文件头冒充 300 DPI 等问题。本 Skill 面向“从已有可信 Matplotlib `make_figure()` 脚本按给定技术规格导出 TIFF/PDF/EPS 并独立重开预检”的交付闭环，不篡改科学数据，也不虚报未实际执行的外部软件兼容性检查。

## 好作品

入口 [SKILL.md](SKILL.md) 配合根目录标准调用脚本 [export_artwork.py](export_artwork.py)（严格支持 `export_artwork.py <要求.json> <作图脚本.py> <输出目录>` 及可选 `--preview`）与 [references/domain-rules.md](references/domain-rules.md)：
1. **严格配置归一与物理尺寸锁定**：自动解析 mm/cm/in 换算、键名别名与像素-毫米反推整数 DPI，遇冲突要求主动拦截；导出前按规则保底最小线宽与字号，并在轻微越界时温和内缩边距防裁切且不破坏物理画布尺寸；强制 `pdf.fonttype=42`/`ps.fonttype=42`。
2. **三格式独立重开实测**：TIFF 实测双向 DPI、位深、通道、CMYK/Gray/RGB 与压缩；PDF 用 PyMuPDF 实测页框、矢量、字体嵌入流、缺字、按放置矩阵两轴折算的旋转图像采样密度、未扁平化透明与保留数字/词边界的 `required_text`（支持 Ghostscript CMYK/Gray 转换）；EPS 实测 `HiResBoundingBox`、Type 42 字体、色彩指令并在有 Ghostscript 时真渲染回读。
3. **如实报告与契约交付**：写出逐项 `required` / `measured` / `pass` 与 `all_pass` 的 `preflight.json`，以及适配 `output_contract` 的 `result.json`。

## 好效果

全部验证基于本地合成脚本离线完成（未接触平台隐藏素材）：
- **单元测试**：通过 `tests/` 全部 16 项离线测试（覆盖 TIFF/PDF/EPS、像素-毫米反推 DPI、旋转位图放置矩阵 DPI、`imshow` 低原生分辨率拦截、缺字/透明/越界、大小写敏感 `required_text` 词边界、冲突配置拒绝），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 8 项探针。
- **已知限制**：EPS 完整栅格渲染及 PDF CMYK/Gray 转换依赖容器安装 Ghostscript，缺失时脚本如实记录限制，绝不伪造通过。

## v3.0.0 增量升级说明

- v3.0.0 迭代：扩展 `size_in`/`size_cm`/`flatten_transparency`/`min_file_size_*` 等配置别名、支持两轮物理尺寸不变的内缩防裁切、增强 EPS 文本提取与显式 `external_software_verified: false` 诚实标记（17/17 单元测试通过）。
