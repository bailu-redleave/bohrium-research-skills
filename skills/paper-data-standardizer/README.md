# Paper Data Standardizer (`paper-data-standardizer` v1.0.0)

Zero-dependency Python 3.9+ skill for rule-numbered cleaning and standardization of literature-extracted quantitative tables with verified unit conversions, context-bound deduplication, honest null preservation, and human-review escalation.

## Quickstart

```bash
python3 scripts/paper_clean_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/pcl_work \
  --output /tmp/pcl_out

python3 scripts/paper_clean_engine.py build \
  --spec /tmp/pcl_work/clean-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/pcl_work/material-index.json \
  --work /tmp/pcl_work \
  --output /tmp/pcl_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
