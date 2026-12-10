# paper-equation-checker

面向 **Bohrium Skill Arena（公式解析与数学推理，`challenge-7c37626c`）** 的纯标准库 MathML/LaTeX 公式解析、变量溯源、SI 量纲校验与安全数值代入核验 Skill。

## 核心能力
- **`init`**：原生解析 `source-formulas.xml` / `publisher-source.xml`（MathML → LaTeX + 括号平衡 + 符号表 + 来源 ID）与行间 LaTeX（跳过 `$50...$80` 货币），自动判别 `no_formula_source` 真实缺失分支并写入早期 `partial` 检查点。
- **`verify`**：AST 白名单安全数值代入（无 `eval()`、有界指数防 DoS、缺失变量禁填 `0`、自动诊断符号反转与 $10^k$ 单位错）+ 7 基本量纲 SI 一致性校验。
- **`build`**：执行 10 项审计 + 5 级无损原文短引对齐 + 缺失分支防夸大守卫 + 严格 `output_contract` 封装，导出 `result.json`、`equation-report.md`、`variables-table.csv`、`numeric-checks.csv`、`claims-evidence.csv`、`validation.json`。

## 快速验证
```bash
python3 -B scripts/equation_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
