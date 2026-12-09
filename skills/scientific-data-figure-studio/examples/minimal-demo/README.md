# Minimal Runnable Demo（合成示例，非正式评测案例）

> `sample-case.json`、`sample-source-data.csv` 与 `sample-spec.json` 均为**最小合成演示输入**，用于验证 `init -> build -> reproduce_figure.py` 完整闭环，不冒充平台正式案例。

## 运行命令

```bash
python3 -B scripts/chart_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/fig_demo_work \
  --output /tmp/fig_demo_out

python3 -B scripts/chart_engine.py build \
  --spec examples/minimal-demo/sample-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/fig_demo_work \
  --output /tmp/fig_demo_out

python3 -B /tmp/fig_demo_out/reproduce_figure.py \
  --engine scripts/chart_engine.py \
  --input examples/minimal-demo \
  --case examples/minimal-demo/sample-case.json \
  --work /tmp/fig_repro_w --output /tmp/fig_repro_o
```

## 示意输出摘要（示例）

- 输出可编辑矢量 `demo_yield.svg`（`svg.fonttype='none'`）、`demo_yield.pdf`、`demo_yield.png`（`300 DPI`，装有 Matplotlib 时）、`element-provenance.csv`（`max_abs_diff=0.0`）、`change-log.json`、`chart-spec.snapshot.json`、`reproduce_figure.py`（复跑校验 SVG SHA-256）、`figure-delivery-report.md`、`validation.json` 与 `result.json`。
