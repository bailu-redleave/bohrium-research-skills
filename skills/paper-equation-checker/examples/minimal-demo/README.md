# Minimal Runnable Demo（合成示例，非正式评测案例）

> 本目录内 `sample-case.json` 与 `sample-material.json` 均为**最小合成演示输入**，用于验证接口与完整 `init -> verify -> build -> reproduce_checks.py` 流程，不冒充平台正式案例。

## 运行命令

```bash
python3 -B scripts/equation_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/eq_demo_work \
  --output /tmp/eq_demo_out

python3 -B scripts/equation_engine.py verify \
  --checks assets/verify-template.json \
  --out /tmp/eq_demo_work/verify.json

python3 -B scripts/equation_engine.py build \
  --spec /tmp/eq_demo_work/equation-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --work /tmp/eq_demo_work \
  --output /tmp/eq_demo_out

python3 -B /tmp/eq_demo_out/reproduce_checks.py
```

## 示意输出摘要（示例）

- `init` 检测到行间公式 `P1-EQ1`（`\eta = \frac{P_{\text{out}}}{P_{\text{in}}}`），跳过无关货币区间，写出 `/tmp/eq_demo_work/formulas-extracted.md`、`case-brief.md`、`equation-spec.starter.json` 与早期 `partial` 检查点。
- `build` 导出 `result.json`、`equation-report.md`、`formulas-catalog.csv`、`variables-table.csv`、`numeric-checks.csv`、`dimension-checks.csv`、`claims-evidence.csv`、`reproduce_checks.py` 与 `validation.json`，并清除 `.checkpoint_sha`。
