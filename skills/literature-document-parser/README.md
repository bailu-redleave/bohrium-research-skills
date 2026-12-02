# 阅读01｜文献文档解析（`literature-document-parser` v2.2.0）

面向真实科研 PDF 的高保真、全证据链解析 Skill。采用模块化纯 Python 架构，重点突破科研论文解析中的五大高频难题：**多栏与通栏阅读顺序**、**三线表（Booktabs）/底纹表/多层表头/跨页续表重建**、**公式上下标与特殊符号保真**、**论文元数据与多级章节/参考文献结构化**、以及**扫描版与乱码 PDF 的预处理 OCR 与双层审计**，并直接导出可读的 `structured_paper.json` 与 `clean_paper.md`。

## 目录结构

```text
literature-document-parser/
├── SKILL.md                              # Agent 调用入口与完整科研 PDF 证据链协议
├── README.md                             # 本说明文档
├── GITHUB_URL.txt                        # 公开仓库链接
├── scripts/
│   ├── parse_pdf.py                      # 主解析入口与产物编排器（PyMuPDF -> pdfplumber -> Poppler 三级后端）
│   ├── pdf_utils.py                      # 几何、哈希、stdout 隔离等公共工具
│   ├── layout_engine.py                  # 栏沟投影、跨栏块切分、通栏分带排序、水印/页眉页脚过滤、跨栏/跨页续接
│   ├── table_engine.py                   # PyMuPDF + Booktabs 矢量规则/底纹表 + pdfplumber + 无边框后备 + 跨页合并 + HTML/MD
│   ├── formula_engine.py                 # 同行上下标微行归并、基线几何 ^{}/_{} 重建、Symbol 解码、堆叠分式、公式编号配对
│   ├── structure_engine.py               # 首页元数据（标题/作者/单位/摘要/DOI）、多级章节聚类、矢量图区域、脚注、参考文献切分
│   ├── export_engine.py                  # 统一出版级 structured_paper.json 与 clean_paper.md 导出（含跨栏/跨页合段与覆盖统计）
│   ├── ocr_engine.py                     # 扫描/乱码页分类、图像预处理（灰度/对比度/纠偏/Otsu）、OSD 中文脚本探测与双层比对
│   ├── find_evidence.py                  # 多 PDF / 多层 / 连字与断词 / 表格与公式联合证据回查
│   ├── render_inspect.py                 # 面向表格、公式、图表或 QC 告警目标的高 DPI 精准裁图
│   └── validate_result.py                # 早期检查点初始化与交付合同/路径/页码/锚点/引文-页码落盘核验
├── references/
│   ├── output-contract.md                # 结果合同、证据粒度、状态语义与写回前检查
│   ├── task-playbooks.md                 # 五类科研解析任务速查卡
│   └── methodology-and-benchmarks.md     # 核心解析方法、适用边界与 5 类版式同输入对照基准说明
├── examples/
│   ├── generate_samples.py               # 一键生成 3 份可复现合成科研样例 PDF（非正式测试案例）
│   ├── minimal_case.json                 # 合成最小输入样例（非正式测试案例）
│   └── minimal_output_example.json       # 合成最小输出示意（非正式案例答案）
└── tests/
    ├── test_suite.py                     # 覆盖全部五大方向与真实期刊对抗版式的 32 项自动化测试套件
    └── benchmark_compare.py              # 与基础 PyMuPDF get_text() 及历史版本的 5 维同输入定量对照基准
```

## 快速调用

### 1. 解析 PDF

```sh
python3 scripts/parse_pdf.py \
  --input path/to/paper.pdf \
  --output path/to/fresh_parsed_dir \
  --ocr auto --ocr-lang auto
```

常用参数：
- `--backend auto|pymupdf|pdftotext`：默认 `auto`（优先 PyMuPDF，缺失时自动回退 Poppler `pdftotext -bbox-layout`）。
- `--ocr auto|always|never`：默认 `auto`，自动识别无文字层扫描页、低文字量页及 `(cid:)` / PUA / `\ufffd` 乱码页。
- `--ocr-lang auto|eng|chi_sim+eng|...`：默认 `auto`，结合已安装 Tesseract 语言包与文档字符脚本自动选择。
- `--first-page N --last-page M`：限定物理页范围（1-based），仍保留原 PDF 物理页码。
- `--dpi 300`：OCR 渲染分辨率（72–600）。
- `--no-tables`：跳过表格提取（仅在明确无需表格时使用）。

### 2. 回查原文证据

```sh
python3 scripts/find_evidence.py \
  --document path/to/fresh_parsed_dir/document.json \
  --quote "computational savings" \
  --match-mode typography --text-layer both \
  --tables path/to/fresh_parsed_dir/tables.json \
  --formulas path/to/fresh_parsed_dir/formulas.json \
  --source-pdf path/to/paper.pdf
```

### 3. 精准裁切高风险表格/公式/扫描页

```sh
python3 scripts/render_inspect.py \
  --pdf path/to/paper.pdf \
  --parsed-dir path/to/fresh_parsed_dir \
  --flagged-only --output path/to/crops --dpi 260
```

### 4. 初始化与交付校验

```sh
python3 scripts/validate_result.py init --case case.json --input input_dir --output output_dir
python3 scripts/validate_result.py check --harness-contract \
  --case case.json --result output_dir/result.json \
  --output-dir output_dir --parsed-dir output_dir/parsed --source-pdf path/to/paper.pdf
```

## 依赖与环境兼容性

| 组件 | 必需性 | 说明与安装方式 |
|---|---|---|
| Python 3.10+ | 必需 | 全部调度、结构分析、证据查找与校验均基于标准库 |
| PyMuPDF (`pymupdf` / `fitz`) | 推荐（主后端） | 提供 span 字号/基线、矢量规则（三线表与分式）、嵌入图/矢量图、原生裁图与 `find_tables()`；独立安装：`pip install pymupdf` |
| Poppler (`pdftotext`, `pdftoppm`) | 可选（后备后端） | 无 PyMuPDF 时自动使用 `pdftotext -bbox-layout` 提取词坐标；缺少字体度量与矢量规则时会在 `qc_report.json` 中诚实标注 |
| `pdfplumber` | 可选 | 作为复杂网格表格的交叉验证补充引擎；独立安装：`pip install pdfplumber` |
| `Pillow` + `NumPy` | 可选 | 启用扫描件图像预处理（灰度、自动对比度、投影纠偏、锐化与 Otsu 二值化）；缺失时优雅退回原始 PNG OCR |
| `Tesseract` CLI | 仅扫描页需要 | 用于无文字层或乱码字体页面的 OCR；缺失时保留原层并报告 `ocr_unavailable` |

> 所有脚本均不联网、不自动修改环境依赖、不执行 PDF 内嵌脚本。

## 本地验证与同输入对照

```sh
python3 tests/test_suite.py
python3 tests/benchmark_compare.py
```

- `tests/test_suite.py`：动态生成真实多栏学术 PDF（含跨栏标题、旋转 arXiv 水印、三线表 + `cmidrule` 多层表头 + 表格脚注、跨页续表、基线上下标与堆叠分式、Symbol 字体希腊字母、脚注分隔线、编号参考文献、模拟低质量扫描页与乱码页、多 PDF 证据查找及合同校验），端到端验证全链路。
- `tests/benchmark_compare.py`：在相同合成多版式测试集上定量对比 `PyMuPDF raw get_text()` 基线与本解析器，输出阅读顺序逆序率、三线表与续表单元格召回/精确率、上下标保真率、公式误报率与页眉水印污染率。

## 适用范围与局限

- 适用于 born-digital 及可渲染/可 OCR 的中英文科研 PDF。
- 极端不规则无边框无线索表格、高度复杂多行矩阵/化学结构式、低分辨率手写体与加密无密码 PDF 需结合 `render_inspect.py` 视觉复核或如实报告 `partial` / `unreadable`。
- 示例与测试全部使用脚本动态合成的虚拟内容，不含任何正式比赛测试案例或预制答案。
