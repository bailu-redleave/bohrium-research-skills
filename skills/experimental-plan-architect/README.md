# Experimental Plan Architect (`experimental-plan-architect` v1.0.0)

Zero-dependency Python 3.9+ skill for constraint-bound experimental plan generation and iterative refinement across all 6 mandatory design pillars with real cost/schedule arithmetic, finite parameter domains, confounder-mapped controls, and executable stop-loss fallbacks.

## Quickstart

```bash
python3 scripts/plan_gen_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/pln_work \
  --output /tmp/pln_out

python3 scripts/plan_gen_engine.py build \
  --spec /tmp/pln_work/plan-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/pln_work/material-index.json \
  --work /tmp/pln_work \
  --output /tmp/pln_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
