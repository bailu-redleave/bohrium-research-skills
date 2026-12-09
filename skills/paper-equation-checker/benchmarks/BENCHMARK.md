# Offline Same-Input Ablation Benchmark (`paper-equation-checker` v2.0.0)

> **声明**：本目录全部测试输入均为**合成算例与合成 JATS/MathML XML 片段**，仅用于离线复核本 Skill 的确定性工程能力，**不代表且不冒充平台正式隐藏案例或正式评测分数**。

## 运行命令

```bash
python3 -B benchmarks/run_ablation.py
```

## 7 组同输入对照项

1. **`A1_mathml_fraction_sqrt_greek`**：Presentation MathML 分式、嵌套根式、上下标与希腊字母 `\eta` 无损还原及括号平衡校验。
2. **`A2_matrix_piecewise_and_multiscripts`**：`<mtable>` 矩阵、`<mfenced open="{" close="">` 分段函数 `\begin{cases}` 及 `<mmultiscripts>`（含 `<mprescripts/>` 核素记号）解析回归验证。
3. **`A3_jats_context_tables_and_xref_dag`**：从 `publisher-source.xml` 提取正文段落（排除 `<ref-list>`）、`<table-wrap>`、`<alternatives><tex-math>`、`"where ... denotes ..."` 变量线索及 `<xref ref-type="disp-formula">` 跨式依赖图。
4. **`A4_symbol_overloading_conflict`**：跨公式同名符号 SI 量纲冲突（`s^-1` vs `J/K`）与定义重载自动检测。
5. **`A5_numeric_diagnosis_and_dos_guard`**：零 `eval()` 拦截 `9**9**9` 指数 DoS，并准确区分 `consistent`、`mismatch_sign_flip`、`mismatch_magnitude_10x`（$10^k$ 前缀错）与 `mismatch_constant_factor`（$2\pi$ 与 $\ln 10$）。
6. **`A6_no_zero_fill_and_si_unicode`**：缺失变量 `null` 返回 `not_computable_missing_input`（绝不填 `0`）；7 基本量纲 SI 解析支持 Unicode 上标（`kg·m²·s⁻² == J`）、倍率（`mV/V = 0.001`）与异量纲拦截（`kJ/mol` vs `N`）。
7. **`A7_missing_formula_branch_guard`**：跳过 `$50 million ... $80 million` 货币误判、预扫显式指标 `F1 = 0.84`、自动将缺失分支上的夸大 `answered` 降级为 `partial`。
