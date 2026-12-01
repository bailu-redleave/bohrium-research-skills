# LaTeX Academic Workbench (`latex-academic-workbench`)

面向科研论文与技术文档的 **LaTeX 学术写作、模板适配、静态诊断、级联根因编译与来源保真核验 Skill**（`v2.0.0`）。

## 解决的核心问题

针对科研 LaTeX 任务中“**编译得通、改得对、交得可用、复现得了**”以及“**完成产物，也保留来源**”五大目标，将传统依赖多轮试错编译的被动排错流程重构为 **静态预检 → 精准编写/修复 → 级联编译+版本锁 → 端到端保真与合同校验** 闭环：

1. **编译前秒查 6 类结构根因 (`scripts/tex_audit.py`)**：
   - 解析本地 `.cls`/`.sty` 预加载宏包，提前拦截 `Option clash`、`hyperref`/`cleveref` 加载顺序错位及互斥宏包（`natbib` vs `biblatex`、`subcaption` vs `subfig`）。
   - 精确校验 `\begin`/`\end`、大括号 `{}`、段落 `$` 与 `\left`/`\right` 平衡，以及未编号数学环境中的 `\label` 与 `align` 末尾多余 `\\`。
   - 完整解析 `tabular`/`tabularx`/`longtable`/`array` 列定义（含 `*{N}{...}`、`@{...}`、`p{...}`、`S[...]`）并逐行核算 `&` 与 `\multicolumn` 跨列总和，提前暴露 `Extra alignment tab`、`\label` 位于 `\caption` 之前、`\resizebox` 缩表掩盖及缺失图片。
   - 状态机解析 `.bib` 文件（语法错误、重复键、缺失必填字段、未转义 `&`/`%`），核对全工程 `\cite*`/`\ref`/`\label` 并给出拼写模糊匹配建议。
2. **级联根因多轮编译 + 可复现版本锁 (`scripts/tex_build.py`)**：
   - 自动识别 `% !TEX program`、`ctexart`/中文 thesis 类、`fontspec`/`xeCJK`/`luacode` 与未配 `CJKutf8` 的中文内容，正确选择 `pdflatex`/`xelatex`/`lualatex` 与 `bibtex`/`bibtex8`/`biber`/`makeindex`。
   - 79 列 TeX 日志自动解包 + 括号文件栈追踪 + 独立根因与下游级联错误分组，一次暴露全部独立报错并附带源码上下文。
   - 自动从 `.log`/`.fls`/`pdfinfo`/`pdffonts` 提取 TeX 引擎、模板类、全部宏包日期/版本、本地依赖、嵌入字体与回放命令，形成可复现环境清单，支持 `--deterministic` 与 `--verify-repro` 双构建比对。
   - 内置 PDF 后检（`??`/`[?]`、原始 LaTeX 泄漏、空白页、按 `pt` 分级的 Overfull 盒与高风险页面自动渲染）。
3. **端到端事实溯源 + Diff 变更记录 + 完整合同校验 (`scripts/tex_verify.py`)**：
   - 跨 `[科研底稿/数据] ↔ [交付 .tex] ↔ [编译 PDF 文本]` 抽取并规范化关键数值、百分比与科学计数法，生成 `source_fidelity` 溯源映射，标记遗漏数值与未溯源新增数值。
   - 自动计算原始工程与交付源码的统一 Diff（`source_diff`），生成可独立复核的变更记录。
   - 完整支持 JSON Schema Draft 7/2020-12 常用约束与 Bohrium `--harness-contract`，并校验源码树与 PDF 的 SHA-256 哈希绑定。

## 目录结构

```text
latex-academic-workbench/
├── SKILL.md                                  # Agent 执行主手册
├── README.md                                 # 使用、架构与离线自测说明
├── scripts/
│   ├── tex_core.py                           # 公共 TeX/BibTeX 扫描与依赖闭包引擎
│   ├── tex_audit.py                          # 工具 1：编译前静态与工具链一键审计
│   ├── tex_build.py                          # 工具 2：级联根因编译、环境锁与 PDF 后检
│   └── tex_verify.py                         # 工具 3：数值溯源、源码 Diff 与交付校验
├── references/
│   ├── repair-and-typesetting-guide.md       # 6 大方向修复与学术排版指南
│   ├── writing-and-provenance-guide.md       # 学术写作、模板迁移与来源映射指南
│   └── evaluation-and-repro-guide.md         # 可复现构建与公平对照复核清单
├── assets/
│   ├── change_log.template.json              # 结构化修改记录模板
│   └── source_map.template.json              # 事实与来源映射模板
├── examples/minimal_case/                    # 最小可运行示意样例（明确非正式赛题）
└── tests/test_suite.py                       # 离线单元测试套件
```

## 安装与运行环境

- **安装**：将本目录完整复制到目标 Agent 的 Skill 目录（评测平台默认挂载至 `/skills/weekly-skill`），无需编译或 `pip install`。
- **Python 依赖**：Python 3.9+ 标准库，零外部包依赖，零网络调用。
- **外部工具（按实际任务需要）**：TeX Live / MacTeX / MiKTeX（`pdflatex`/`xelatex`/`lualatex`/`bibtex`/`biber`/`makeindex`）或缓存齐备的 `tectonic`，以及可选 Poppler（`pdftotext`/`pdfinfo`/`pdffonts`/`pdftoppm`）。缺失工具时自动降级并记录阻塞证据。

## 快速自检（离线）

在 Skill 根目录运行完整单元测试与最小示意样例审计：

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/tex_audit.py --project examples/minimal_case/project --input examples/minimal_case
```

## 适用边界与维护

- 静态审计面向常见标准 LaTeX/BibTeX 结构，不对任意自定义 TeX 宏做图灵完备展开；动态路径、复杂多 AUX 与专有字体需以真实编译日志及页面渲染为准。
- 维护原则：保持所有脚本零第三方依赖与无副作用（永不编辑输入稿件），更新 CLI 参数或报告 schema 时同步维护 `SKILL.md` 与 `tests/test_suite.py`，并坚持不在 Skill 中硬编码任何特定案例答案。
