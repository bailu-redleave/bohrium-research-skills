---
name: paper-equation-checker
description: >-
  面向科研论文公式解析、变量溯源、分步推导解释、跨公式符号一致性审计、SI 量纲校验与安全数值代入核验的零依赖引擎：原生解析出版商 JATS XML 与 Presentation MathML（artifacts/source-formulas.xml、publisher-source.xml）及 <tex-math> 交叉对照（支持分式、上下标、根式、矩阵 <mtable>、分段函数 cases、多重脚本 <mmultiscripts> 与单公式异常隔离），同步索引 XML 正文/表格、上下文 "where x denotes ..." 变量线索与 <xref> 跨式依赖图；自动识别无公式快照真实缺失分支并预扫显式报告指标（拒绝反推公式或把未知填 0）；执行 AST 白名单安全数值复算（诊断正负号反转、10^k 单位量级错与 2π/0.5/ln(10) 常数因子错）与 7 基本量纲 85+ 单位 SI 一致性检验，并导出可独立复跑的 reproduce_checks.py。不适用于全文翻译、从零绘制数据图或文献检索。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib only (no eval, bounded pow); optional PyMuPDF"
---

# 论文公式解析与数学推理核验引擎（Paper Equation Checker v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读建模写 `equation-spec.json` 与 `answer.md` → `build`，按需用 `verify` 快速试算）**，控制在 **8–14 步**内完成交付；stdout 仅吐 25–40 行高信号摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/equation_engine.py` **100% 纯 Python 3.9+ 标准库**（首行 `sys.dont_write_bytecode = True`，零 `eval()`，指数有界防 DoS，兼容只读 `/skills/weekly-skill`）。完整 MathML 映射、85+ SI 单位表与误差诊断口径见 [references/mathml-and-si-rules.md](./references/mathml-and-si-rules.md)。

---

## 第一步：一键解析 MathML/JATS XML、上下文/依赖图与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（以实际论文数学对象为准，不按旧学科标签补写），再运行：

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **原生 MathML + `<tex-math>` 容错解析**：优先解析 `artifacts/source-formulas.xml` 并用 `artifacts/publisher-source.xml` 自动补齐上下文与 `<tex-math>` 交叉对照（按 `formula_id` 去重，**单公式 `try/except` 隔离**，防止单个生僻节点丢弃整份 XML）。精确还原 `<mfrac>`（含无横线 `\binom`）、`<msub>`/`<msup>`/`<msubsup>`、`<msqrt>`/`<mroot>`、`<mover>`/`<munder>`/`<munderover>`、`<mfenced>`、`<mtable>`/`<mlabeledtr>`（含 `{` 引导的分段函数 `\begin{cases}`）、`<mmultiscripts>`（含 `<mprescripts/>`）与 `<menclose>`。
2. **JATS XML 正文、表格与跨式依赖图**：自动抽取 XML 中的 `<abstract>`、`<sec>/<p>`（跳过参考文献 `ref-list` 防噪声）、`<table-wrap>`、公式前后上下文段落、`"where x is/denotes ..."` 候选变量定义线索，以及 `<xref ref-type="disp-formula" rid="...">` 跨公式依赖关系；同时递归索引嵌套 JSON `sections/paragraphs/tables`、MD/TXT/TeX 与 PDF（若装 PyMuPDF）。
3. **行间 LaTeX 提取（防货币误判）**：提取 `$$...$$`、`\[...\]`、`\begin{equation|align|gather}`，跳过 `$50...$80` 货币区间。
4. **模式判别与显式指标预扫（`formula_source_mode`）**：
   - `mathml_xml_present` / `latex_text_present` / `image_only_formulas` → 正常逐式解析、变量溯源、推导与复算；
   - **`no_formula_source`（真实缺失分支）** → 明确预警，同时在 `case-brief.md` 列出论文正文/表格中所有**显式报告的标量指标**（`F1 / AUC / R^2 / RMSE / p / n / CI` 等）供逐条核对！**严禁反推不存在的公式、严禁把缺失变量填 `0`！**
5. **脚手架与检查点**：写出 `/app/work/formulas-extracted.md`、`/app/work/case-brief.md`、`/app/work/equation-spec.starter.json`（已预填 `depends_on` 与候选变量线索）及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：变量溯源、分步推导与安全数值/量纲核验

通读 `/app/work/formulas-extracted.md`、`/app/work/case-brief.md` 与原论文段落，基于 `equation-spec.starter.json` 写出 `/app/work/equation-spec.json` 与详实解答 `/app/work/answer.md`。中途试算可运行：

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" verify \
  --checks /app/work/quick-checks.json --out /app/work/quick-checks-out.json
```

### 七条公式解析与数学核验红线

1. **公式结构保真，逐 ID 对账**：`source-formulas.xml` 是公式节点子集而非线性化答案；覆盖全部 `<disp-formula>`（引擎自动检查遗漏 ID），保留精确 `formula_id`、编号、上下标、括号层级、矩阵与分段条件，核对 `latex_balanced == true`（若同时存在 MathML 与 `<tex-math>`，不一致处须说明）。
2. **变量表 100% 覆盖且严格标注定义来源（`definition_origin`）**：
   - `author_defined`（原文显式给出，必附 `location` 与逐字 `evidence`）
   - `context_inferred`（结合上下文合理推断，明确写明依据）
   - `standard_constant`（公认物理/数学常数，如 $k_B, \pi, e, \hbar$）
   - `unreported`（原文未定义，**不得按常识伪装成原文定义！**）
   - 未标注单位设 `unit_status: "unlabeled_not_dimensionless"`、`unit: null`（**未标单位 ≠ 无量纲**）。
3. **跨公式符号一致性检查（`symbol_conflicts`）**：引擎自动检测同一符号在不同公式中是否被赋予**不兼容 SI 量纲**或**冲突定义**（符号重载，如 $k$ 在 Eq.1 为速率常数 `s^-1`、Eq.4 为玻尔兹曼常数 `J/K`），须在 `answer.md` 显式披露消歧。
4. **分步推导显式列前提与跨式依赖**：在 `derivation_steps` 写清每一步的代数/微积分操作、上游 `depends_on` 公式 ID、所用近似/假设与边界条件（如稳态、线性化、i.i.d.、$x \ll 1$、非负域）。
5. **可复算公式必做安全数值代入（`numeric_checks`）**：填入 Python 风格表达式 `expr`（如 `(a + b) / sqrt(c)`）、纯标量 `variables` 与 `reported_value`（勿把 `±` 或单位文字混入数字）；引擎自动实算并诊断：
   - `consistent` · `mismatch_sign_flip`（正负号反转） · `mismatch_magnitude_10x`（$10^k$ 单位前缀错） · `mismatch_constant_factor`（缺/多 $2\pi$、$1/2$、$\sqrt{2}$、$\ln 10$） · `mismatch_numeric`。
   - **缺失输入传 `null`，引擎标 `not_computable_missing_input`，绝不填 `0`！**
6. **SI 量纲一致性检验（`dimension_checks`）**：支持 85+ 单位、`m·s⁻¹` Unicode 上标、`kJ/mol`、`eV/GeV`、`mM/uM`、`bar/atm/Torr` 等，用 7 基本量纲向量 `[M,L,T,I,Θ,N,J]` 校验 `lhs_unit` vs `rhs_unit` 是否同量纲及换算倍率。
7. **诚实处置真实缺失分支**：若案例快照确实缺少公式表示、逐条预测或可复算原始数据，**先完整核对并引用所有明确报告的指标、样本量、实验条件与表格数字**，再对依赖缺失对象的推导/复算明确写入 `uncertainties.source_gap` 并如实标 `status: "partial"` 或 `"insufficient_evidence"`，绝不冒充完整复现。

---

## 第三步：一键审计、复算、导出与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" build \
  --spec /app/work/equation-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，严格拦截加 `--strict`）。自动执行 **12 项审计**（LaTeX 括号/环境平衡、主公式覆盖率、未定义符号、跨公式符号冲突/重载、未标单位防误标无量纲、实时 AST 数值重算、SI 量纲校验、变量与结论 5 级原文短引对齐 + 跨段 `suggested_location` 提示、缺失分支防夸大降级、`output_contract` 严格适配并清除 `.checkpoint_sha`），导出：
- `result.json`、`equation-report.md`（含完整公式/变量/推导/数值/量纲 Markdown 表格）、`formulas-catalog.csv`、`variables-table.csv`、`numeric-checks.csv`、`dimension-checks.csv`、`claims-evidence.csv`、**`reproduce_checks.py`（可独立复跑的零依赖核验脚本）**、`validation.json`。

若 `validation.json` 报告 `suggested_location` 错段、遗漏主公式或符号冲突预警，顺手微调并重跑 `build` 一次；最终回复直陈核心公式 LaTeX、变量定义与来源标签表、跨式依赖与符号一致性、分步推导与前提、数值代入与量纲核验结论、缺失分支/局限边界及 `/app/output/` 文件清单。

---

## 异常处理原则

- **MathML 局部节点异常 / 图像模糊截断**：单公式隔离记入 `runtime_blocked` / `human_confirmation_needed`，保留其余可读公式与原表并标注模糊位点。
- **表达式缺变量 / 含 `±` 非纯标量 / 除零 / 负底数非整数幂 / 指数溢出**：返回 `not_computable_missing_input` 或 `eval_error` 并附明确诊断，绝不崩溃或填 `0`。
