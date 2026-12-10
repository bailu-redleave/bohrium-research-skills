# Experimental Feasibility Auditor (`experimental-feasibility-auditor` v1.0.0)

Zero-dependency Python 3.9+ skill for auditing versioned experimental plans across 7 mandatory constraints, 4-state resource availability, real cost/schedule arithmetic, finite parameter-domain bounds, and executable go/conditional/no-go verdicts.

## Quickstart

```bash
# 1. Inventory scientific sources, resource contracts & versioned candidate plans
python3 scripts/feasibility_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/feas_work \
  --output /tmp/feas_out

# 2. Build audited feasibility matrix, reconciled cost/schedule & verify_feasibility.py
python3 scripts/feasibility_engine.py build \
  --spec /tmp/feas_work/feasibility-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/feas_work/material-index.json \
  --work /tmp/feas_work \
  --output /tmp/feas_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
