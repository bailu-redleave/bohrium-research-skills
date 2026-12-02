# 核心解析方法、技术边界与对照基准说明

本文档说明 `literature-document-parser` v2.2.0 相对基础 PDF 文本提取（如直接调用 `PyMuPDF get_text()` 或朴素 XY-cut）及历史版本的实质性方法改进，以及适用边界与可复现自测方法。

## 1. 五项核心方法改进

### 1.1 栏沟投影 + 跨栏块切分 + 通栏分带阅读顺序（`layout_engine.py`）
- **解决痛点**：学术 PDF 常见“顶部通栏标题/摘要 + 中部双栏/三栏正文 + 底部通栏图表 + 左侧 90° 旋转 arXiv 水印 + 栏内大段间距”。朴素 `get_text()` 与普通 XY-cut 会把栏内大段落空隙误切为通栏水平分隔线，导致左右栏交错串读，或把旋转水印混入正文。
- **方法**：
  1. 先按文本方向向量 `dir`、边缘位置与跨页重复规律，过滤旋转边注水印、审稿行号、期刊顶栏/版权栏与页眉页脚（保留于独立清单，不丢弃）。
  2. 基于非通栏正文行建立 1-pt 分辨率水平占用直方图，带 1-pt 斜体悬挑容差与噪声阈值检测 2 栏或 3 栏栏沟，验证双侧垂直重叠与有效栏宽。
  3. 对误跨栏合并的块，仅当所有行在栏沟处均存在 ≥14 pt 空隙时才拆分为左右独立块，保留原始 span 与 bbox。
  4. 以真正横跨栏沟的通栏元素（标题、摘要、跨栏图表）为垂直边界划分水平带；带内按栏严格从左到右、从上到下排序；执行完备性不变量检查，确保 0 丢块。
  5. 保留原始行不改写，同时生成 `continuations` 记录跨栏/跨页连字符断词与句法续接。

### 1.2 矢量规则三线表（Booktabs）+ 混合表格重建与跨页合并（`table_engine.py`）
- **解决痛点**：绝大多数科研论文使用**三线表（无竖线）**与 `\multicolumn` 多层表头，标准 `PyMuPDF find_tables()` 默认依赖竖线而漏检或坍缩为单列。
- **方法**：
  1. 从 `page.get_drawings()` 提取水平/垂直线段与细填充矩形，识别对齐的顶线、中线、底线与局部 `cmidrule` 子表头横线。
  2. 仅基于**数据体行**的水平投影反推列边界，避免跨列总表头破坏列切分。
  3. 结合 `cmidrule` 区间与表头文本横跨宽度恢复 `colspan`；识别首列分组空续行并标注 `rowspan_candidate`（保留原始 `null`）。
  4. 与 `PyMuPDF find_tables()`、`pdfplumber` 及表题锚定无边框检测器按 IoU 融合优选，记录引擎分歧 `fallback_review_candidate`，自动配对表题与表注，导出 Markdown 与保留 `colspan`/`rowspan` 的 HTML。
  5. 识别相邻页续表（同表号、`continued`/`续表`、重复表头、同列数），保持逐页原始表独立的同时生成带逐行页码/来源行 ID 的 `logical_tables`。

### 1.3 基线几何上下标重建、符号解码与公式编号配对（`formula_engine.py`）
- **解决痛点**：直接拼接 PDF 文本会使 `10^{-5}` 变成 `10-5`、`CO_{2}` 变成 `CO2`、`E_{total} = m c^{2}` 变成 `E total = m c 2`，且 PyMuPDF 常因基线偏移将上下标拆成独立行；朴素正则还常把句末年份 `(2023)` 与引文 `[12]` 误判为公式。
- **方法**：
  1. 入库阶段归并同块内垂直重叠、水平不重叠的上下标微行，同时严格保护堆叠分式不被压扁。
  2. 按字符加权 72 分位字号与主基线计算每个 span 的 `size_ratio`、基线位移与框中心位移（规避 PyMuPDF 合成前导空格的 `origin` 污染），非破坏性生成 `rich_text`（`^{...}` / `_{...}`）并解码传统 Adobe `Symbol` 字体。
  3. 识别短水平矢量分式线夹持的分子/分母构成 `\frac{num}{den}`；将右侧边栏独立公式编号 `(1)` 与同行公式精确配对，剔除年份与正文引文误报；为传统 TeX 数学字体与替换字形打上 `glyph_risk` 审计标签。

### 1.4 论文 front-matter 元数据、字号分层章节与参考文献切分（`structure_engine.py`）
- 合并多行主标题，在识别章节前先切分作者与单位（防止 `1 Institute of AI...` 误判为第 1 节），提取摘要、关键词、DOI、arXiv ID。
- 支持英文编号、罗马编号（IEEE）、附录/字母子节、中文编号（`一、`、`（一）`、`第一章`）及无编号标题的字号聚类分级；聚类非表格矢量绘图生成 `vector_figure_region` 与图注配对；通过脚注分隔线与低位小字号分离脚注；在参考文献节内按编号或悬挂缩进切分条目并提取 DOI/URL。

### 1.5 扫描/乱码页分类、确定性图像预处理与双层审计（`ocr_engine.py`）
- 不仅检测低字符页，还通过替换字符比例、`(cid:)`、PUA 字符与整页大图覆盖率识别 `scanned_no_text`、`scanned_with_text_layer` 与 `garbled_font_encoding`。
- 300 DPI 渲染后执行灰度化 -> 自动对比度 -> 投影方差纠偏（±5°）-> 非锐化掩模 -> Otsu 自适应二值化；主识别（`--psm 3`）置信度偏低时自动用增强灰度图以 `--psm 6` 重试择优；输出可疑字符（低置信度与 `O`/`0`、`l`/`1` 数字混淆）及原生层/OCR 层差异 `dual_layer_diff`。

## 2. 边界与局限

- 无 PyMuPDF 时自动回退到 Poppler `pdftotext -bbox-layout`，此时缺失字号、基线、嵌入图与矢量规则（`qc_report.json["backend_capabilities"]` 会如实反映）。
- 极复杂的无横线多嵌套不规则表格、复杂多行矩阵/积分上下限、手写公式与加密无密码 PDF 仍需 `render_inspect.py` 视觉确认或诚实标记 `partial` / `unreadable`。

## 3. 可复现 5 维同输入对照基准（本地合成测试集）

运行 `python3 tests/benchmark_compare.py` 可在本地动态合成的 5 类科研版式样例集（非正式比赛案例）上复现定量对比，亦可运行 `python3 examples/generate_samples.py --output-dir /tmp/samples` 一键生成可复用样例 PDF。以下为 `v2.2.0` 实测对照记录（Python 3.14 + PyMuPDF 1.28.2）：

| 维度与指标 | Raw `PyMuPDF get_text()` | 历史基线 `#126354` | **`v2.2.0`** |
|---|---:|---:|---:|
| CLI 纯 JSON 标准输出 | True | False（stdout 提示污染） | **True** |
| 1. 交错流双栏 + 越界公式阅读顺序准确率 | 85.71% | 85.71% | **100.00%** |
| 1. 旋转水印/页眉隔离 & 页眉横线防假表 | False / True | False / False | **True / True** |
| 2. Booktabs 三线表 & 多层合并表头（`colspan="2"`） | 0 / False | 0 / False | **2 / True** |
| 2. 底纹表格 + 单元格紧邻换行合并 & 跨页续表合并 | False / False | False / False | **True / True** |
| 2. 表格单元格关键值召回率 | 0.0% | 0.0% | **100.0%** |
| 3. 跨栏/跨页合段 `structured_paper.json` & 参考文献切分 | False / 0 | False / 0 | **True / 2** |
| 4. 上下标保真率（6 处）& 堆叠分式重建 | 0.0% / False | 0.0% / False | **100.0% / True** |
| 4. 句末年份 `(2023)` 公式误报 & 混排字距保真 | — / True | True / True | **False / True** |
| 5. 中文扫描 OSD 脚本探测 & 自动 `quote→page` 落盘核验 | False / False | False / False | **True / True** |
