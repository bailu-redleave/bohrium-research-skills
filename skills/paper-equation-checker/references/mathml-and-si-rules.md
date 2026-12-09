# MathML 转换、SI 量纲与公式核验参考手册（v2.0.0）

## 1. Presentation MathML → LaTeX 映射规范

| MathML 标签 | 转换规则 | 关键边界处理 |
|---|---|---|
| `<mi>`, `<mn>`, `<mo>` | 映射全套希腊字母、运算符与黑板粗体（`ℝ/ℕ/ℤ/ℂ/ℏ/Å`）；识别 `KNOWN_FUNCS` 输出 `\operatorname{...}` | 支持 `mathvariant`（`bold`→`\mathbf`、`double-struck`→`\mathbb`、`script`→`\mathcal`） |
| `<mfrac>` | `\frac{num}{den}` | `linethickness="0"`（含 `0px/0pt/0em`）自动输出 `\binom{num}{den}` |
| `<msub>`, `<msup>`, `<msubsup>` | `{base}_{sub}`, `{base}^{sup}`, `{base}_{sub}^{sup}` | 显式花括号防止多字符上下标错位 |
| `<msqrt>`, `<mroot>` | `\sqrt{...}`, `\sqrt[deg]{rad}` | 保留嵌套根式层级 |
| `<mover>`, `<munder>`, `<munderover>` | `\hat/\tilde/\bar/\vec/\dot/\ddot/\overbrace/\underbrace/\underline` | 其余回退 `\overset` / `\underset` |
| `<mfenced>` | `\left<open> ... \right<close>` | `open="{"` 且 `close=""` 且唯一子元素 `<mtable>` → **`\begin{cases}...\end{cases}`** |
| `<mrow>` | 顺序拼接 | `<mo>{</mo><mtable>...</mtable>` 自动识别为 **`\begin{cases}...\end{cases}`** |
| `<mtable>` | `\begin{matrix}...\end{matrix}` | 支持 `<mtr>` 与带标号 `<mlabeledtr>`（自动剥离首列标签单元格） |
| `<mmultiscripts>` | `{}_{pre\_sub}^{pre\_sup}{base}_{post\_sub}^{post\_sup}` | 完整支持 `<mprescripts/>` 与 `<none/>` 占位（如核素 ${}_{6}^{14}\text{C}$） |
| `<menclose>` | `radical`→`\sqrt`、`top`→`\overline`、`box`→`\boxed` | 其他透传内部内容 |
| `<alternatives>` | 同时检查 `<tex-math>` 与 `<mml:math>` | 优先保留原生 `<tex-math>` 并在 `formulas-extracted.md` 附 MathML 转换对照 |

> **容错铁律**：`_extract_formulas_and_context_from_xml` 对每条公式独立 `try/except` 隔离，单条畸形节点记入 `parse_failures`（`runtime_blocked`），绝不丢弃同文件其余公式。

## 2. 7 基本量纲 SI 向量表（`[M, L, T, I, Θ, N, J]`）

- 写法支持：`*`、`/`、`^`、`**`、括号、`·` / `⋅` / `×` / `\cdot`、`per`、空格乘积（`kg m s^-2`）及 **Unicode 上标**（`m·s⁻¹`、`kg·m²·s⁻²`、`cm⁻³`）。
- 常用内置单位：
  - **无量纲/比例**：`1`, `dimensionless`, `rad`, `sr`, `deg`, `%`/`pct` (`1e-2`), `ppm` (`1e-6`), `ppb` (`1e-9`)
  - **长度/面积/体积**：`km..fm`, `Ang`/`Å` (`1e-10 m`), `ha`, `L`, `dL`, `mL`, `uL`, `nL`
  - **质量**：`t`, `kg`, `g`, `mg`, `ug`, `ng`, `pg`, `fg`, `Da`, `kDa`
  - **时间/频率**：`fs..s`, `min`, `h`/`hr`, `d`/`day`, `yr`, `Hz..THz`, `rpm`, `Bq`
  - **电磁**：`kA..pA`, `C`, `mC`, `MV..uV`, `Ohm`/`Ω`/`kOhm`/`MOhm`, `S`/`mS`/`uS`, `F..pF`, `T`/`mT`/`uT`/`G`, `Wb`, `H`
  - **温度/物质的量/浓度**：`K`, `mol..pmol`, `M` (`1000 mol/m³`), `mM`, `uM`, `nM`, `pM`（注：摄氏度绝对温标含 `+273.15` 偏移，请在数值表达式显式转换）
  - **力学/能量/功率/剂量**：`N`/`kN`/`mN`, `Pa`/`hPa`/`kPa`/`MPa`/`GPa`, `bar`/`mbar`, `atm`, `Torr`/`mmHg`, `J`/`kJ`/`MJ`/`mJ`/`uJ`, `cal`/`kcal`, `eV`/`keV`/`MeV`/`GeV`/`TeV`, `W`/`kW`/`MW`/`mW`/`uW`/`nW`, `Gy`/`Sv`

## 3. 变量定义来源四分法（`definition_origin`）

| 标签 | 适用条件 | 必需字段 |
|---|---|---|
| `author_defined` | 原文显式给出符号含义（含正文、表格表头或图注） | `definition` + `location` + 原文逐字 `evidence` |
| `context_inferred` | 原文未逐字定义，但可由上下文与邻近公式唯一推断 | `definition` + 推断依据说明 |
| `standard_constant` | 国际公认数学/物理常数（$\pi, e, k_B, R, N_A, h, \hbar, c, g_0$） | `definition` + 常用数值/单位 |
| `unreported` | 原文未定义且无法唯一确定（**严禁伪装成 `author_defined`**） | `unit_status: "unlabeled_not_dimensionless"` |

- **未标注单位守卫**：符号未写单位时统一设 `unit: null`、`unit_status: "unlabeled_not_dimensionless"`，绝不擅自填 `"dimensionless"`。
- **跨公式符号冲突类型**：`unit_dimension_conflict`（量纲向量不兼容）、`unit_scale_notation_diff`（同量纲不同单位写法）、`definition_overloading`（跨式定义词集 Jaccard `< 0.2`）。

## 4. 数值核验状态与误差诊断分类

| `status` | 判定条件 | 典型科研含义 |
|---|---|---|
| `consistent` | `abs_err <= abs_tol` 或 `rel_err <= rel_tol`（默认 `2%`） | 在舍入/报告容差内与原文一致 |
| `mismatch_sign_flip` | `computed ≈ -reported`（`<= 2%`） | 正负号反转 / 方向约定相反 |
| `mismatch_magnitude_10x` | `log10(computed / reported)` 接近非零整数（`±0.08`） | 单位前缀错（如 `mV` 当 `V`、`%` 当小数） |
| `mismatch_constant_factor` | 比值接近 `2, 1/2, π, 2π, √2, ln(10)`（`±3%`） | 缺/多系数、`log10` 与 `ln` 混用、角频率与频率混用 |
| `mismatch_numeric` | 其余数值偏差 | 论文笔误、隐含中间舍入或隐藏参数 |
| `not_computable_missing_input` | 任意变量为 `null` / `NA` / 未绑定 | 原文缺输入，**拒绝静默填 `0`** |
| `eval_error` | 非纯标量字符串（如 `"3.2 ± 0.1"`）、除零、指数超 `200` | 需人工拆出纯标量或记录公式奇点 |

## 5. 真实缺失分支处置协议（`no_formula_source`）

当输入快照既无 `source-formulas.xml` / `publisher-source.xml` MathML 节点，也无行间 LaTeX 或公式图片时：
1. **核验全部显式报告事实**：利用 `case-brief.md` 预扫出的 `explicit_metrics`，逐条核对样本量、性能指标（`F1/AUC/R^2/RMSE`）、$p$ 值、置信区间与实验条件并附逐字短引；
2. **明确列出不可验证项**：将依赖缺失公式表示、缺失逐条预测或缺失原始数据的推导/复算写入 `uncertainties.source_gap`；
3. **诚实状态**：`status` 必须填 `partial` 或 `insufficient_evidence`，**严禁**反推脑补公式或把未知变量填 `0`。
