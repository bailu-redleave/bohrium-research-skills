# Minimal Runnable Demo（合成示例，非正式评测案例）

> `sample-case.json` 与 `sample-data.csv` 均为**最小合成演示数据**，用于验证 `init -> run -> reproduce_pipeline.py` 接口闭环，不冒充平台正式案例。

## 运行命令

```bash
python3 -B scripts/pipeline_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/da_demo_work \
  --output /tmp/da_demo_out

python3 -B scripts/pipeline_engine.py run \
  --spec /tmp/da_demo_work/pipeline-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/da_demo_work \
  --output /tmp/da_demo_out

python3 -B /tmp/da_demo_out/reproduce_pipeline.py \
  --engine scripts/pipeline_engine.py \
  --input examples/minimal-demo \
  --case examples/minimal-demo/sample-case.json \
  --work /tmp/da_repro_w --output /tmp/da_repro_o
```

## 示意输出摘要（示例）

- `init` 输出 `data-inventory.json`、`data-dictionary.starter.csv`、`case-brief.md`（显示 15 行 × 4 列，含 1 行精确重复与 1 个异常高值）及早期 `partial` 检查点。
- `run` 输出 `cleaned_data.csv`、`data-dictionary.csv`、`cleaning-ledger.csv`、`stats-summary.csv`、`metrics-registry.json`、`analysis-report.md`、`pipeline-spec.snapshot.json`、`reproduce_pipeline.py`、`validation.json` 与 `result.json`。
