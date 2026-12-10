# Offline Ablation Benchmark（合成对照基准说明）

运行 [run_ablation.py](./run_ablation.py) 对 **5 组公式解析与核验痛点** 做同输入实测（合成样例，非正式评测案例）：
1. **A1** — MathML `<disp-formula>` → 结构化 LaTeX 无损还原（分式/上下标/希腊字母/根式）
2. **A2** — AST 安全数值诊断（`consistent`、`mismatch_sign_flip`、`mismatch_magnitude_10x`）+ `9**9**9` DoS 拦截
3. **A3** — 缺失变量 `null` 拒绝填 `0`（返回 `not_computable_missing_input`）
4. **A4** — 7 基本量纲 SI 一致性与单位倍率（`J == kg*m^2/s^2`, `mV` vs `V`, `N` vs `J`）
5. **A5** — `no_formula_source` 真实缺失分支防夸大降级（`answered -> partial`）
