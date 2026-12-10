# Experimental Anomaly Interpreter (`experimental-anomaly-interpreter` v1.0.0)

Zero-dependency Python 3.9+ skill for 5-section experimental result interpretation and anomaly investigation across multi-sheet `.xlsx` workbooks, batch CSV/TSV traces, MATLAB `.m` scripts, and scientific papers.

## Quickstart

```bash
python3 scripts/anomaly_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/anom_work \
  --output /tmp/anom_out

python3 scripts/anomaly_engine.py build \
  --spec /tmp/anom_work/anomaly-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/anom_work/material-index.json \
  --work /tmp/anom_work \
  --output /tmp/anom_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
