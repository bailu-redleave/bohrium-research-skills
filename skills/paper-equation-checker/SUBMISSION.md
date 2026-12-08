# SUBMISSION — 论文公式解析与数学推理核验引擎（`paper-equation-checker` v1.0.0）

## 1. 好任务

论文公式解析的核心痛点包括：① 从出版商 JATS XML / MathML 丢弃分式、上下标或括号层级；② 将常识猜测与原文显式变量定义混为一谈、将未标单位误标为无量纲；③ 推导跳过前提假设与跨式依赖；④ 数值代入心算出错，难辨正负号反转与 $10^k$ 单位前缀错；⑤ **在原快照确实缺少公式或可复算原始数据时强行反推公式或把未知变量填 `0` 凑数**。

## 2. 好作品

- **100% 纯 Python 3.9+ 标准库零依赖引擎**：[scripts/equation_engine.py](scripts/equation_engine.py) 内置：
  - **Presentation MathML → LaTeX 转换器**：直接解析 `artifacts/source-formulas.xml` 与 `publisher-source.xml`，精确还原 `<mfrac>` / `<msub>` / `<msup>` / `<msubsup>` / `<msqrt>` / `<mroot>` / `<mover>` / `<munder>` / `<munderover>` / `<mfenced>` / `<mtable>` 与全套希腊/数学符号，保留精确来源 `formula_id` 与括号平衡校验；
  - **AST 白名单安全数值复算器**（零 `eval()`，指数上限防 `9**9**9` DoS）：拒绝把 `null`/缺失变量静默填 `0`（返回 `not_computable_missing_input`），并自动诊断 `consistent` / `mismatch_sign_flip` / `mismatch_magnitude_10x` / `mismatch_numeric`；
  - **7 基本量纲 SI 校验器**（`[M, L, T, I, Θ, N, J]`）：校验 `lhs_unit` vs `rhs_unit` 是否同量纲及单位倍率；
  - **真实缺失分支自动识别**：无 MathML/LaTeX/图像公式时标 `formula_source_mode = "no_formula_source"` 并防止夸大标为 `answered`。
- **2+1 极简闭环**：`init` →（可选 `verify` 快速试算）→ `build`（10 项审计 + 5 级引文对齐 + 导出 `result.json`、`equation-report.md`、`variables-table.csv`、`numeric-checks.csv`、`claims-evidence.csv`、`validation.json`）。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（合成 XML 与合成算例，非正式评测案例）量化验证 5 项核心能力：
- **MathML → LaTeX 无损还原**：准确还原含分式、上下标、根式、希腊字母与矩阵的 JATS `<disp-formula>`（保留 ID 且括号平衡）；
- **安全数值诊断 + 防 DoS**：零 `eval()` 拦截 `9**9**9` 溢出，自动区分 `consistent`、`mismatch_sign_flip`、`mismatch_magnitude_10x`（$10^3$ 倍单位错）；
- **拒绝未知填 0**：变量为 `null` 时返回 `not_computable_missing_input`；
- **SI 量纲与倍率校验**：验证 `J == kg*m^2/s^2`（`ratio=1.0`）、`mV` vs `V`（`unit_scale_mismatch`, `ratio=0.001`）、`N` vs `J`（`dimension_mismatch`）；
- **真实缺失分支防夸大**：无公式快照尝试标 `answered` 时自动预警并降级为诚实 `partial`。
