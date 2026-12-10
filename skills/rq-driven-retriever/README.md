# Research-Question-Driven Retriever (`rq-driven-retriever` v1.0.0)

Zero-dependency Python 3.9+ skill for decomposing complex research questions into Kahn-DAG query plans, controlled term expansion, multi-round retrieval tracking, explicit stopping-rule governance, and 100% all-record screening with 5-level lossless quote grounding.

## Quickstart

```bash
# 1. Inventory local snapshot records & cluster duplicates
python3 scripts/rq_search_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/rq_work \
  --output /tmp/rq_out

# 2. Build verified retrieval bundle + screening-ledger.csv + query-plan-dag.json + verify_search_plan.py
python3 scripts/rq_search_engine.py build \
  --spec /tmp/rq_work/rq-plan.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/rq_work/material-index.json \
  --work /tmp/rq_work \
  --output /tmp/rq_out \
  --strict
```

## Local Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
