# Paper Equation Checker (`paper-equation-checker` v2.0.0)

零外部依赖（纯 Python 3.9+ 标准库）的科研论文公式解析、变量溯源、跨公式符号一致性审计、SI 量纲校验与安全数值代入核验 Skill。

## 核心能力

1. **Presentation MathML & JATS `<tex-math>` 容错解析**：原生读取 `artifacts/source-formulas.xml` 与 `publisher-source.xml`，还原分式/`\binom`、上下标、根式、重音、括号、矩阵 `<mtable>`、分段函数 `\begin{cases}` 与 `<mmultiscripts>`，单公式 `try/except` 隔离，保留精确 `formula_id` 与括号/环境平衡检查。
2. **JATS XML 正文、表格与跨式依赖图**：自动抽取 `<abstract>`、`<sec>/<p>`（跳过 `<ref-list>`）、`<table-wrap>`、公式前后上下文、`"where x denotes ..."` 候选变量定义线索，以及 `<xref ref-type="disp-formula">` 跨公式依赖图；同步支持嵌套 JSON、MD/TXT/TeX 与可选 PyMuPDF PDF 解析。
3. **4 级变量定义来源与跨公式符号一致性**：区分 `author_defined` / `context_inferred` / `standard_constant` / `unreported`；拦截“未标单位误标为无量纲”；自动检出同一符号在不同公式中的 **SI 量纲冲突**与**定义重载**。
4. **AST 白名单安全数值复算（零 `eval()`）**：限制幂指数 `|b| <= 200` 防 DoS；拒绝把 `null`/缺失变量填 `0`（标 `not_computable_missing_input`）；自动诊断 `consistent`、`mismatch_sign_flip`、`mismatch_magnitude_10x`（$10^k$ 单位前缀错）、`mismatch_constant_factor`（$2\pi, 1/2, \sqrt{2}, \ln 10$）与 `mismatch_numeric`。
5. **7 基本量纲 SI 校验（85+ 单位）**：支持 `[M, L, T, I, Θ, N, J]` 向量比对与倍率换算，原生兼容 `m·s⁻¹`、`kg·m²·s⁻²` 等 Unicode 上标与 `·` 乘号。
6. **真实缺失分支保护**：遇到无公式 XML / LaTeX / 图像快照时自动标 `formula_source_mode = "no_formula_source"`，预扫显式报告的标量指标供核对，并拦截夸大 `answered` 降级为 `partial`。
7. **独立可复跑交付**：除 `result.json`、`equation-report.md` 及 5 份结构化 CSV 外，自动导出零依赖可执行的 **`reproduce_checks.py`**。

## 目录结构

| 路径 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | Agent 调用剧本（`init -> verify -> build` 2+1 命令闭环） |
| [SUBMISSION.md](SUBMISSION.md) | 提交自述（好任务 / 好作品 / 好效果） |
| [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md) | 5 分钟离线复核手册 |
| [scripts/equation_engine.py](scripts/equation_engine.py) | 主引擎（MathML/JATS 解析、符号冲突、AST 数值复算、SI 量纲、报告与 `reproduce_checks.py` 导出） |
| [scripts/core_guardrails.py](scripts/core_guardrails.py) | 通用 Harbor 护栏（严格 JSON、5 级引文对齐、`.checkpoint_sha`、合同适配与校验） |
| [references/mathml-and-si-rules.md](references/mathml-and-si-rules.md) | MathML 标签映射、85+ SI 单位表、误差诊断与缺失分支规范 |
| [assets/verify-template.json](assets/verify-template.json) | `verify` 子命令快速试算 JSON 模板 |
| [examples/minimal-demo/](examples/minimal-demo/README.md) | 可直接运行的合成输入与调用示例（非正式评测案例） |
| [benchmarks/run_ablation.py](benchmarks/run_ablation.py) | 7 组离线同输入消融基准（合成样本） |
| [tests/test_workflow.py](tests/test_workflow.py) | 8 项离线回归单元测试 |

## 快速开始

```bash
# 1. 初始化并解析 MathML / JATS XML
python3 -B scripts/equation_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/eq_work --output /tmp/eq_out

# 2. 快速试算数值与 SI 量纲
python3 -B scripts/equation_engine.py verify \
  --checks assets/verify-template.json --out /tmp/eq_verify.json

# 3. 审计并生成完整交付物（含 reproduce_checks.py）
python3 -B scripts/equation_engine.py build \
  --spec /tmp/eq_work/equation-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --work /tmp/eq_work --output /tmp/eq_out
```

## 依赖与限制

- **必需**：Python 3.9+ 标准库（纯离线，零 `pip` 硬依赖）。
- **可选**：`pymupdf`（仅用于 PDF 文本页提取，缺失时安全记录 `runtime_blocked` 不崩溃）。
- **限制**：不执行模糊图片的 OCR 公式识别（遇纯图公式需结合多模态读图并将不确定位点记入 `human_confirmation_needed`）；非纯线性单位换算（如 `°C ↔ K` 绝对温标偏移）需在表达式中显式加 `273.15`；不替代交互式符号定理证明器。

## 许可

MIT License（见 [LICENSE.txt](LICENSE.txt)）。
