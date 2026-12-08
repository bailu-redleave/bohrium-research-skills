---
name: paper-equation-checker
description: >-
  面向科研论文公式解析、变量溯源、分步推导解释、SI 量纲校验与安全数值代入核验的零依赖引擎：原生解析出版商 JATS XML 与 MathML（artifacts/source-formulas.xml、publisher-source.xml）为结构化 LaTeX（保留分式、上下标、根式、矩阵、希腊字母与来源 ID），自动识别无公式/无原始可复算数据的真实缺失分支（拒绝反推公式或把未知填 0），区分原文定义/上下文推断/常识常数，执行 AST 白名单安全数值复算（自动诊断正负号反转与 10^k 单位量级错）与 7 基本量纲 SI 一致性检验。不适用于全文翻译、从零绘制数据图或文献检索。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib only (no eval, bounded pow); optional PyMuPDF"
---

# 论文公式解析与数学推理核验引擎（Paper Equation Checker v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读建模写 `equation-spec.json` 与 `answer.md` → `build`，按需用 `verify` 快速试算）**，控制在 **8–14 步**内完成交付。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/equation_engine.py` **100% 纯 Python 3.9+ 标准库**（首行 `sys.dont_write_bytecode = True`，零 `eval()`，指数有界防 DoS）。MathML 转换与 SI 量纲符号表见 [references/mathml-and-si-rules.md](./references/mathml-and-si-rules.md)。

---

## 第一步：一键解析 MathML XML / LaTeX、识别缺失分支与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（以实际论文数学对象为准，不按旧学科标签补写），再运行：

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **原生 MathML → 结构化 LaTeX**：优先解析 `artifacts/source-formulas.xml` 与 `artifacts/publisher-source.xml`（及任意 `.xml/.mml/.nxml`，按来源 `formula_id` 去重），精确还原 `<mfrac>`、`<msub>`、`<msup>`、`<msubsup>`、`<msqrt>`、`<mroot>`、`<mover>`、`<munder>`、`<munderover>`、`<mfenced>`、`<mtable>` 与全套希腊/数学 Unicode 符号，并保留 `<disp-formula>` / `<inline-formula>` 来源 ID 与编号。
2. **行间 LaTeX 提取（防货币误判）**：从 `.json`/`.md`/`.tex`/`.txt` 提取 `$$...$$`、`\[...\]`、`\begin{equation}`，跳过 `$50...$80` 货币区间。
3. **自动判别公式来源模式（`formula_source_mode`）**：
   - `mathml_xml_present` / `latex_text_present` / `image_only_formulas` → 正常逐式解析、变量溯源、推导与复算；
   - **`no_formula_source`（真实缺失分支）** → 明确预警！**严禁反推不存在的公式、严禁把缺失变量填 `0` 凑数！**
4. **预填脚手架与早期检查点**：写出 `/app/work/formulas-extracted.md`、`/app/work/case-brief.md`、`/app/work/equation-spec.starter.json` 及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：变量溯源、分步推导与安全数值/量纲核验

通读 `/app/work/formulas-extracted.md`、`/app/work/case-brief.md` 与原论文段落，基于 `equation-spec.starter.json` 写出 `/app/work/equation-spec.json` 与详实解答 `/app/work/answer.md`。需要中途试算时可运行：

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" verify \
  --checks /app/work/quick-checks.json --out /app/work/quick-checks-out.json
```

### 六条公式解析与数学核验红线

1. **公式结构保真，逐 ID 对账**：`source-formulas.xml` 是公式节点子集而非线性化答案；保留精确 `formula_id`、编号、上下标、括号层级、矩阵与分段条件，确认 `latex_balanced == true`。
2. **变量表 100% 覆盖且严格标注定义来源（`definition_origin`）**：
   - `author_defined`（原文显式给出，必附 `location` 与逐字 `evidence`）
   - `context_inferred`（结合上下文合理推断，明确写明依据）
   - `standard_constant`（公认物理/数学常数，如 $k_B, \pi, e$）
   - `unreported`（原文未定义，**不得按常识伪装成原文定义！**）
   - 未标注单位设 `unit_status: "unlabeled_not_dimensionless"`、`unit: null`（**未标单位 ≠ 无量纲**）。
3. **分步推导显式列前提与跨式依赖**：在 `derivation_steps` 写清每一步的代数/微积分操作、引用的上游 `depends_on` 公式 ID、所用近似/假设与边界条件（如稳态、线性化、独立同分布、$x \ll 1$）。
4. **可复算公式必做安全数值代入（`numeric_checks`）**：填入 Python 风格表达式 `expr`（如 `(a + b) / sqrt(c)`）、`variables` 与 `reported_value`；引擎**自动实算**并诊断 `consistent` / `mismatch_sign_flip`（正负号反转）/ `mismatch_magnitude_10x`（$10^k$ 单位前缀错）/ `mismatch_numeric`。**缺失输入传 `null`，引擎标 `not_computable_missing_input`，绝不填 `0`！**
5. **SI 量纲一致性检验（`dimension_checks`）**：对含物理单位的公式填 `lhs_unit` 与 `rhs_unit`（如 `"J"` vs `"kg*m^2/s^2"`、`"mV"` vs `"V"`），引擎用 7 基本量纲向量 `[M,L,T,I,Θ,N,J]` 校验是否同量纲及换算倍率。
6. **诚实处置真实缺失分支**：若案例快照确实缺少公式表示、逐条预测或可复算原始数据，先核对所有**明确报告的指标、样本量与实验条件**，再对依赖缺失对象的推导/复算明确写入 `uncertainties.source_gap` 并如实标 `status: "partial"` 或 `"insufficient_evidence"`，绝不冒充完整复现。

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

默认非阻断收敛（`rc=0`，严格拦截加 `--strict`）。自动执行 **10 项审计**（LaTeX 括号匹配、未定义符号预警、单位守卫、实时数值重算、SI 量纲校验、5 级原文短引对齐与错段提示、缺失分支防夸大降级、`output_contract` 严格适配并清除 `.checkpoint_sha`），导出：
- `result.json`、`equation-report.md`、`variables-table.csv`、`numeric-checks.csv`、`claims-evidence.csv`、`validation.json`。

最终回复直接呈现核心公式 LaTeX、变量定义与来源标签表、分步推导与假设、数值代入与量纲核验结论、缺失分支/局限边界及 `/app/output/` 文件清单。

---

## 异常处理原则

- **MathML 解析异常或公式图像模糊/截断**：记录 `runtime_blocked` / `human_confirmation_needed`，保留可读部分并明确标注模糊位点。
- **表达式缺变量 / 除零 / 负底数非整数幂 / 指数溢出**：返回 `not_computable_missing_input` 或 `eval_error` 并保留诊断说明，绝不崩溃或填 0。
