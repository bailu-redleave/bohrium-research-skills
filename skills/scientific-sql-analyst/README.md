# Scientific SQL Analyst (`scientific-sql-analyst` v1.0.0)

Zero-dependency Python 3.9+ (`sqlite3`) read-only scientific database introspection, live SQL execution, 1-to-many join inflation detection, coded-categorical aggregation guard, and reproducible query replay engine.

## Quick Start

```bash
python3 scripts/sql_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/sql_work \
  --output /tmp/sql_out

python3 scripts/sql_engine.py build \
  --spec assets/sql-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/sql_work/material-index.json \
  --work /tmp/sql_work \
  --output /tmp/sql_out --strict

python3 /tmp/sql_out/reproduce_queries.py --output-dir /tmp/sql_out --input-dir examples/minimal-demo
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
