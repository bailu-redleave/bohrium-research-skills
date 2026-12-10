# Reading Benchmark Evaluator (`reading-benchmark-evaluator` v1.0.0)

Zero-dependency Python 3.9+ skill for source-conditioned scientific reading benchmark authoring, 0/1/2 rubric scoring, end-to-end item traceability, aggregate arithmetic verification, failure-case cataloging, and version comparability governance.

## Quickstart

```bash
python3 scripts/bench_eval_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/bm_work \
  --output /tmp/bm_out

python3 scripts/bench_eval_engine.py build \
  --spec /tmp/bm_work/bench-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/bm_work/material-index.json \
  --work /tmp/bm_work \
  --output /tmp/bm_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
