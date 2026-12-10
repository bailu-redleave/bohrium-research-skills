# SUBMISSION — 论文公式解析与数学推理核验引擎（`paper-equation-checker` v3.0.0）

## 1. 好任务

科研文献中的数学公式解析直接决定读者能否正确复用模型、验证实验结论与发现论文笔误。基础 Agent 面对真实出版商 XML/PDF 论文时存在五大高频痛点：
1. **结构失真**：解析 JATS XML / Presentation MathML 时丢弃分式、上下标、矩阵 `<mtable>`、分段函数 `cases` 或多重脚本 `<mmultiscripts>`，或单个生僻节点异常导致整份 XML 解析中断；
2. **定义混淆与单位失真**：将常识猜测与原文显式变量定义混为一谈，将未标注单位误标为 `dimensionless`，且忽视同一符号在不同公式中的**重载/量纲冲突**；
3. **推导断层**：跳过近似假设、适用域与 `<xref>` 跨公式依赖关系；
4. **心算出错且不可复跑**：数值代入缺乏确定性复算与误差归因（难辨正负号反转、$10^k$ 单位前缀错、$2\pi / \frac{1}{2} / \ln 10$ 常数因子错），也没有独立可执行的复核脚本；
5. **缺失分支幻觉**：当原快照确实缺少公式表示、逐条预测或可复算原始数据时，强行反推不存在的公式或将未知变量填 `0` 凑数。

## 2. 好作品

- **100% 纯 Python 3.9+ 标准库零依赖引擎**（[scripts/equation_engine.py](scripts/equation_engine.py) + [scripts/core_guardrails.py](scripts/core_guardrails.py)，首行 `sys.dont_write_bytecode = True`，兼容只读 `/skills/weekly-skill`）：
  - **容错 Presentation MathML + `<tex-math>` 转换器**：直接解析 `artifacts/source-formulas.xml` 与 `publisher-source.xml`，支持 `<mfrac>`/`\binom`、`<msub>`/`<msup>`/`<msubsup>`、`<msqrt>`/`<mroot>`、`<mover>`/`<munder>`/`<munderover>`、`<mfenced>`、`<mtable>`/`<mlabeledtr>`、分段函数 `\begin{cases}`、`<mmultiscripts>`（含 `<mprescripts/>`）与 `<menclose>`，按 `formula_id` 去重并做**单公式异常隔离**；
  - **JATS XML 正文/表格 + 变量线索 + 跨式依赖图**：同步索引 XML `<abstract>`、`<sec>/<p>`（排除 `ref-list`）、`<table-wrap>`、公式上下文 `"where x denotes ..."` 候选定义，以及 `<xref ref-type="disp-formula">` 跨公式依赖关系；
  - **跨公式符号一致性审计**：自动捕获同一符号在不同公式中的 SI 量纲冲突与定义重载；
  - **AST 白名单安全数值复算器**（零 `eval()`，指数有界 `|b| <= 200` 防 DoS）：拒绝把 `null`/缺失变量静默填 `0`（返回 `not_computable_missing_input`），安全拦截含 `±` 非纯标量字符串，自动诊断 `consistent` / `mismatch_sign_flip` / `mismatch_magnitude_10x` / `mismatch_constant_factor`（$2\pi, 1/2, \sqrt{2}, \ln 10$）/ `mismatch_numeric`；
  - **7 基本量纲 SI 校验器（85+ 单位）**：支持 Unicode 上标（`m·s⁻¹`、`kg·m²·s⁻²`）、化学浓度（`M/mM/uM/nM`）、压力（`Pa/bar/atm/Torr`）、能量（`J/cal/eV/GeV`）等；
  - **真实缺失分支识别 + 显式指标预扫**：无公式快照标 `formula_source_mode = "no_formula_source"`，预扫正文显式报告指标供核验，并防止夸大标 `answered`；
  - **零转义多文件 `===` 块协议（`--blocks`）与 JSON 控制符自愈守卫**：支持原生单反斜杠编写 `\frac/\theta/\beta/\rho/\nabla/\times/\right`（彻底消除 JSON 单反斜杠被 `json.loads` 静默吞成 `\x0c`/`\t`/`\x08`/`\r`/`\n` 的灾难），同名 ID 幂等覆写、`formula_id` 省略 `latex:` 自动继承；即使传 `--spec` JSON 亦自动检测并修复控制符损毁；
  - **全篇变量定义挖掘 + 确定性信号预扫（`equation-signals.md`）**：跨全部段落与 `<table-wrap>` 挖掘候选变量定义与可代入参数簇；
  - **8 点域内 + 可选 SymPy 代数推导等价核验（`identity_checks`）**：按域约束（如 `E > 0, T > 0`）验证关键推导步骤 `lhs_expr == rhs_expr`，自动识别推导正负号错与常数因子漏乘，并同步导出 `identity-checks.csv` 与独立复跑 `reproduce_checks.py`；
  - **修复 `extract_latex_symbols` 分子/根式符号漏提缺陷**：不再误删 `\frac`/`\sqrt`/`\mathbf`/`\hat` 参数内的变量符号；
  - **独立可复跑产物**：除 `result.json`、`equation-report.md`、`formulas-catalog.csv`、`variables-table.csv`、`numeric-checks.csv`、`identity-checks.csv`、`dimension-checks.csv`、`claims-evidence.csv`、`validation.json` 外，自动导出零依赖可执行的 **`reproduce_checks.py`**。
- **2+1 紧凑工作流**：`init` →（按需 `verify`）→ `build`（默认非阻断 `rc=0`，严格门禁加 `--strict`），8–14 步内完成交付。
- **适用边界**：不适用于全文翻译、从零绘制数据图、联网文献检索或替代纯手工符号定理证明。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（全部为合成 XML 与合成算例，非正式评测案例）实跑 **10/10 PASS**（新增 `A8` 分子/根式符号保留、`A9` JSON 控制符 LaTeX 自愈、`A10` 8 点推导等价核验）：

| 消融项 | 模拟基础 Agent 典型缺陷 | 加载本 Skill 引擎实测结果 |
|---|---|---|
| `A1_mathml_fraction_sqrt_greek` | 丢失分式/上下标或希腊符号 | 无损还原 `\eta`, `\frac`, `\sqrt`，括号平衡 `true` |
| `A2_matrix_piecewise_and_multiscripts` | `<mtable>` 矩阵/分段函数与 `<mmultiscripts>` 错乱或崩溃 | 精确还原 `\begin{matrix}`、`\begin{cases}` 与同位素前后上下标 |
| `A3_jats_context_tables_and_xref_dag` | 漏读 `publisher-source.xml` 正文/表格与 `<xref>` 依赖 | 自动提取 XML 段落、表格、`"where ..."` 线索与跨式 `depends_on` 边 |
| `A4_symbol_overloading_conflict` | 忽视同符号跨公式单位/定义冲突 | 自动检出 `unit_dimension_conflict`（如 `k` 混用 `s^-1` 与 `J/K`） |
| `A5_numeric_diagnosis_and_dos_guard` | 心算出错、难辨因子错、裸 `eval()` DoS | 拦截 `9**9**9`，准确区分 `consistent` / `sign_flip` / `10^k` / `2*pi` / `ln(10)` |
| `A6_no_zero_fill_and_si_unicode` | 缺失变量填 `0`、Unicode 上标单位难解析 | `null` → `not_computable_missing_input`；正确校验 `J == kg·m²·s⁻²` 与 `mV` vs `V` |
| `A7_missing_formula_branch_guard` | 无公式快照夸大报 `answered`、误把 `$50..$80` 当公式 | 跳过货币、预扫 `F1 = 0.84`、自动将夸大 `answered` 降级为 `partial` |

配套 [tests/test_workflow.py](tests/test_workflow.py) 提供 **8 项离线回归单测**（含 `reproduce_checks.py` 实际子进程复跑与 [examples/minimal-demo/](examples/minimal-demo/README.md) 合成示例端到端实跑）。
