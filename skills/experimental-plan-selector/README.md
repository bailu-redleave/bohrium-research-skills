# Experimental Plan Selector (`experimental-plan-selector` v1.0.0)

Zero-dependency Python 3.9+ skill for aligned side-by-side experimental plan comparison, full-lifecycle cost/schedule arithmetic, hard-constraint elimination, weighted scoring with sensitivity analysis, and explicit rejection rationales.

## Quickstart

```bash
python3 scripts/selector_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/sel_work \
  --output /tmp/sel_out

python3 scripts/selector_engine.py build \
  --spec /tmp/sel_work/selection-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/sel_work/material-index.json \
  --work /tmp/sel_work \
  --output /tmp/sel_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
