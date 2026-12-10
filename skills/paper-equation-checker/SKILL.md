---
name: paper-equation-checker
description: >-
  面向科研论文公式解析、变量全篇溯源、分步推导等价核验、跨公式符号一致性审计、SI 量纲校验与安全数值代入核验的零依赖引擎：原生解析出版商 JATS XML/Presentation MathML（source-formulas.xml、publisher-source.xml）及 <tex-math> 交叉对照，全篇挖掘变量定义线索与可代入参数簇（equation-signals.md），支持零转义多文件 === 块协议（--blocks，原生单反斜杠写 \frac/\theta/\beta/\rho/\nabla 彻底杜绝 JSON 转义静默损毁），执行 8 点域内+可选 SymPy 代数推导等价核验（identity_checks）、AST 安全数值复算（正负号/10^k/2π/ln10 诊断，缺失值拒填 0）与 7 基本量纲 SI 校验，导出可独立复跑 reproduce_checks.py。不适用于全文翻译、重绘数据图或文献检索。
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core (no eval, bounded pow); optional PyMuPDF/SymPy"
---

# 论文公式解析与数学推理核验引擎（Paper Equation Checker v3.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 零转义 `===` 块文件建模 + `answer.md` → `build`，按需 `verify` 试算）**，控制在 **6–12 步**内交付；禁止手写含大量双反斜杠 `\\frac` 的巨型 JSON！

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/equation_engine.py` **100% 纯 Python 3.9+ 标准库**（首行 `sys.dont_write_bytecode = True`，零 `eval()`，指数有界防 DoS，可选静默调用 `pymupdf`/`sympy`）。MathML 与 SI 规则见 [references/mathml-and-si-rules.md](./references/mathml-and-si-rules.md)，零转义块样例见 [assets/equation-blocks-template.txt](./assets/equation-blocks-template.txt)。

---

## 第一步：一键解析 MathML/JATS XML、全篇变量预扫与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（数学对象以实际论文为准，不按旧学科标签补写），再运行：

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **原生 MathML + `<tex-math>` 单公式隔离解析**：优先解析 `artifacts/source-formulas.xml` 并以 `artifacts/publisher-source.xml` 补齐上下文、`<tex-math>` 与 `<xref ref-type="disp-formula">` 依赖图；支持 `<mfrac>`/`\binom`、上下标、根式、矩阵 `<mtable>`/`<mlabeledtr>`、分段函数 `cases`、`<mmultiscripts>` 与行间 LaTeX（跳过 `$50...$80` 货币）。
2. **全篇变量定义与可代入参数预扫（`equation-signals.md`）**：跨全篇正文与 `<table-wrap>` 挖掘 `"where x denotes ..."` 等候选定义（附 `paragraph_id` 与原文短引）及同段多参数赋值簇（如 `m=3, a=4`）。
3. **缺失分支自动识别（`formula_source_mode`）**：若为 **`no_formula_source`**（真实缺失分支），预警并列出全篇显式报告标量指标（`F1/AUC/R²/RMSE/p/n/CI`），**严禁反推公式或把未知填 `0`**。
4. 写出 `/app/work/formulas-extracted.md`、`/app/work/equation-signals.md`、`/app/work/equation-blocks.starter.txt`（零转义块脚手架）、`equation-spec.starter.json` 及早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：用零转义 `===` 块协议完成变量溯源、推导等价与数值/量纲核验

精读 `formulas-extracted.md`、`equation-signals.md` 与原文段落，写出 **1–2 个零转义纯文本块文件**（如 `/app/work/eq_01.txt`）及详实解答 `/app/work/answer.md`（也可 `verify` 中途试算）：
- **零反斜杠转义痛点**：直接写原生单反斜杠 `\frac`, `\theta`, `\beta`, `\rho`, `\nabla`, `\times`, `\right`（彻底消除 JSON 中 `\frac` 被静默吞成控制符的灾难！）；`=== formula <id>` 省略 `latex:` 时自动继承 `init` 提取结果；多文件同名 ID 幂等覆写。

### 七条数学解析与推理核验红线

1. **公式结构保真，逐 ID 对账**：覆盖全部 `<disp-formula>`，保留精确 `formula_id`、编号、上下标、括号层级、矩阵与分段条件，核对 `latex_balanced == true`（MathML 与 `<tex-math>` 不一致处须披露）。
2. **变量表 100% 覆盖与来源四分类（`definition_origin`）**：`author_defined`（必附 `location` 与逐字 `evidence`） / `context_inferred` / `standard_constant` / `unreported`（**不得把常识伪装成原文定义**）；未标单位设 `unit_status: unlabeled_not_dimensionless`、`unit: null`（**未标单位 ≠ 无量纲**）。
3. **跨公式符号冲突消歧（`symbol_conflicts`）**：引擎自动检测同一符号跨公式量纲冲突或定义重载（如 `k` 既作速率常数 `s^-1` 又作玻尔兹曼常数 `J/K`），须在 `answer.md` 显式消歧。
4. **分步推导 + 机器等价核验（`=== identity`）**：在 `derivation_steps` 写清上游 `depends_on`、假设、近似与边界条件；对关键代数变形或化简写 `=== identity ID1`（`lhs_expr`, `rhs_expr`, `domain`），引擎自动执行 **8 点域内数值等价检测 + 可选 SymPy 符号化简核验**（即时抓出推导正负号错与漏乘常数因子）。
5. **可复算公式必做安全数值代入（`=== numcheck`）**：填 Python 风格 `expr`、纯标量 `variables`（如 `m=3.0, a=4.0`，**缺失传 `null` 绝不填 `0`**）与 `reported_value`；引擎实算并诊断 `consistent` / `mismatch_sign_flip` / `mismatch_magnitude_10x` / `mismatch_constant_factor`（$2\pi, 1/2, \sqrt{2}, \ln 10$）。
6. **SI 量纲一致性检验（`=== dimcheck`）**：7 基本量纲 `[M,L,T,I,Θ,N,J]` 覆盖 85+ 单位与 Unicode 上标（`kg·m²·s⁻²`、`kJ/mol`、`eV`、`mM`）。
7. **诚实处置真实缺失分支**：若快照确无公式表示、逐条预测或可复算原始数据，先完整核对并引用全部显式指标、样本量与实验条件，再对缺失推导/复算写入 `uncertainties.source_gap` 并如实标 `partial` 或 `insufficient_evidence`。

---

## 第三步：一键审计、复算、导出与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/equation_engine.py" build \
  --blocks /app/work/eq_01.txt \
  --answer-file /app/work/answer.md \
  --case /input/case.json --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

（同样兼容 `--spec equation-spec.json` 并自动检测修复 JSON 单反斜杠控制符损毁，以及 `--answers` 动态补填契约字段。）默认非阻断收敛（`rc=0`，严格拦截加 `--strict`），输出：
- `result.json`、`equation-report.md`、`formulas-catalog.csv`、`variables-table.csv`、`numeric-checks.csv`、`identity-checks.csv`、`dimension-checks.csv`、`claims-evidence.csv`、**`reproduce_checks.py`（独立复跑数值与等价核验）**、`validation.json`。

若 `validation.json` 报告漏覆盖主公式、`suggested_location` 错段、符号冲突或推导/数值不符，追加小修复块 `eq_fix.txt` 重跑 `build` 一次；最终回复直陈公式 LaTeX、变量来源表、跨式依赖与冲突、推导步骤与等价/数值/量纲核验结论、缺失分支边界及 `/app/output/` 清单。

---

## 异常处理原则

- **MathML 单节点异常 / 图像模糊截断**：单公式隔离记入 `runtime_blocked` / `human_confirmation_needed`，保留其余可读公式与原表。
- **缺变量 / 含 `±` 非标量 / 除零 / 负底数分数幂 / 指数溢出**：返回 `not_computable_missing_input` 或 `eval_error` 并附诊断，绝不崩溃或填 `0`。
