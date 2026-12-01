# LaTeX 六大方向修复与学术排版指南

在 `tex_audit.py` 静态预检或 `tex_build.py` 报错定位后，按失败子系统查阅对应规则。始终以赛题指定模板、原文科学含义与真实编译证据为最高优先级。

## 1. 源码结构与宏包加载顺序

- **保留原模板类**：严禁将期刊/会议/学位论文 `.cls` 降级为 `article` 换取编译通过。先查 `tex_audit.py` 输出的 `class_preloaded_packages`，确认模板类已预加载哪些宏包及参数。
- **消除 `Option clash`**：当 `.cls` 已加载 `xcolor` / `hyperref` / `geometry` / `natbib` 时，在 `\documentclass` **之前**使用 `\PassOptionsToPackage{opts}{pkg}`，或合并重复 `\usepackage` 声明，禁止重复传冲突选项。
- **关键加载顺序**：
  1. 编码/字体与基础排版：`fontspec`/`xeCJK`（XeLaTeX/LuaLaTeX）或 `inputenc`/`fontenc`（pdfLaTeX）、`geometry`、`xcolor`、`graphicx`、`amsmath`/`amssymb`/`amsthm`、`booktabs`/`tabularx`/`longtable`/`multirow`、`siunitx`、`algorithm`/`listings`、`natbib` 或 `biblatex`（二者互斥）。
  2. **`hyperref` 尽量靠后加载**（必须在 `amsmath`/`amsthm`/`geometry`/`float`/`longtable`/`listings`/`subcaption` 之后）。
  3. **`cleveref`、`glossaries`、`bookmark`、`hypcap` 必须在 `hyperref` 之后加载**。
- **子文件与路径**：多文件工程优先使用相对路径；`\include{chapters/ch1}` 会在构建目录生成对应子目录的 `.aux`，不要把 `\include` 嵌套在另一个 `\include` 内（子文件内部改用 `\input`）。

## 2. 数学公式与符号规范

- **对齐与多行**：使用 `amsmath` 的 `equation`、`align`、`split`、`multline`、`gather`；`align` 中仅在对齐锚点处放 `&`，末行不要留多余 `\\`（否则生成空编号行）。跨行公式中的伸缩括号不能跨行配对 `\left`/`\right`，应在同一行配对 `\right.`/`\left.` 或改用固定尺寸 `\big`/`\Big`/`\bigg`。
- **编号与引用**：`\label{eq:...}` 必须放在带编号环境内且不能与 `\nonumber`/`\notag` 同行；正文用 `\eqref{eq:...}`（或模板约定的引用宏），严禁手写固定编号 `(1)`。
- **正斜体与单位规范**：
  - 标量变量斜体（$x, T, \alpha$）；标准数学算子正体（`\sin, \cos, \log, \exp, \max, \arg\max`）。
  - 描述性文本下标正体（$E_{\mathrm{kin}}, v_{\text{max}}$，而非 $E_{kin}$）；物理单位正体且与数值间留窄空格（`\qty{94.7}{\percent}`、`\SI{12.3}{\milli\meter}` 或 `12.3\,\mathrm{mm}`）。
  - 向量/矩阵与微分算子沿用原稿与目标期刊约定，不擅自篡改物理量含义。
- **定理与证明**：需要 `proof` 或自定义 `theorem`/`lemma` 时检查 `.cls` 是否已定义，避免 `Command \proof already defined` 冲突。

## 3. 表格与浮动体

- **标准三线表**：加载 `booktabs`，仅用 `\toprule`、`\midrule`、`\bottomrule` 及局部 `\cmidrule(lr){2-4}`；**不加竖线 `|`**。
- **严禁靠 `\resizebox`/`\scalebox` 掩盖宽表**：
  - 优先采用 `tabularx`（`\begin{tabularx}{\textwidth}{l X r r}`）或固定宽度 `p{...}`/`m{...}` 列自动换行；双栏期刊宽表改用 `table*` 跨双栏；跨页长表改用独立的 `longtable`（**绝不能把 `longtable` 套在 `table` 浮动体内**），并用 `\endfirsthead`/`\endhead` 重复表头。
  - 列数必须与每行 `&` 和 `\multicolumn{k}{align}{text}` 总跨度严格一致；保留原稿全部有效数字、正负号、不确定度（`±`）与单位，不通过四舍五入硬塞列宽。
- **浮动体标签顺序**：在 `table`/`table*`/`figure`/`figure*` 中，**`\caption{...}` 必须先于 `\label{...}`**（否则 `\ref` 解析为所在章节编号而非图表编号）。在 `longtable` 中，`\caption{...}\label{...}\\` 放于表头首行。
- **图像格式**：`pdflatex` 原生支持 PDF/PNG/JPG（不直接支持 SVG/WebP/BMP，EPS 依赖转换）；`xelatex`/`lualatex` 原生支持 PDF/PNG/JPG。核查 `\graphicspath` 与文件名大小写。

## 4. 引用与参考文献

- **区分后端**：
  - `biblatex` 默认使用 **`biber`**（除非显式声明 `backend=bibtex` 或 `backend=bibtex8`），编译轮次为 `engine → biber → engine → engine`。
  - 传统 `\bibliography{refs}` + `\bibliographystyle{...}`（含 `natbib`）使用 **`bibtex`**，编译轮次为 `engine → bibtex → engine → engine`。
- **`.bib` 卫生**：修复重复键、字段漏逗号、大括号不配对；在 `title`/`journal`/`booktitle`/`publisher` 中把字面 `&`、`%` 转义为 `\&`、`\%`；专有名词/缩写（如 `{LaTeX}`, `{DNA}`, `{RNA}`）在 `title` 中用 `{...}` 保护大小写。
- **不伪造元数据**：缺失 DOI、页码、卷期或作者时绝不编造；若引用键在 `.bib` 中缺失，先查 `tex_audit.py` 的模糊匹配拼写建议，确属材料缺失则明确标注并交人工确认。

## 5. 模板适配、Unicode 与字体

- **引擎判定优先级**：`% !TEX program` 注释 / 赛题指定引擎 > `luacode`/`luatexja`（`lualatex`）> `ctexart`/`ctexbook`/高校学位论文类/`fontspec`/`xeCJK`/`ctex`/`unicode-math`/`polyglossia`（`xelatex`）> 默认 `pdflatex`。
- **中文与字体**：中文稿件优先用 `xelatex` + `ctex` 或模板自带中文字体配置；若出现 `Missing character` 或 `Font ... not found`，用 `fc-list :lang=zh` 核实容器实际可用字体，不得静默删掉非 ASCII 科学文本。记录任何字体替换及其视觉影响。
- **必填元数据核查**：逐项对照模板要求检查标题、作者、单位、通讯作者、摘要、关键词、基金致谢、利益冲突/数据可用性声明及章节层级，但不得虚构材料中不存在的邮箱、ORCID 或基金号。

## 6. 编译根因与可重复构建

- **按独立根因修复**：先修 `missing_class`/`missing_package`、最早的未闭合 `{`/环境/数学定界符、表列溢出与 `.bib` 失败，再看剩余日志；不要被下游 20 条级联 `Undefined control sequence` 误导。
- **可复现交付**：最终构建必须在交付源码目录上使用 `--clean`（无陈旧 `.aux`/`.toc`/`.fls`），并通过 `build-report.json` 留存 TeX 发行版、引擎版本、模板与宏包日期/版本、字体嵌入清单、精确编译命令与轮次及源码/PDF 哈希。
