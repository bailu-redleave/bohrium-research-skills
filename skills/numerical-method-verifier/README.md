# Numerical Method Verifier (`numerical-method-verifier` v1.0.0)

Deterministic Python 3.9+ stdlib workflow for executing supplied candidate numerical methods, checking results against pre-specified tolerances, attributing discrepancies, and enforcing bounded-scope reproducibility reporting.

## Quick Start

```bash
python3 scripts/repro_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo --work /tmp/nmv_work --output /tmp/nmv_out

python3 scripts/repro_engine.py run \
  --script examples/minimal-demo/method_rk4.py --label method_rk4 --repeats 2 --work /tmp/nmv_work
python3 scripts/repro_engine.py run \
  --script examples/minimal-demo/method_euler.py --label method_euler --repeats 2 --work /tmp/nmv_work

python3 scripts/repro_engine.py build \
  --spec assets/repro-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo --index /tmp/nmv_work/material-index.json \
  --work /tmp/nmv_work --output /tmp/nmv_out
```

## Verification & Local Tests

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
