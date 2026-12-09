# Literature Review Drafter (`literature-review-drafter` v1.0.0)

Four-stage linked literature review synthesis engine: pre-writing screening protocol, corpus-derived theme taxonomy, 5-level verbatim-grounded evidence table, strength-calibrated reverse-traceable review draft, conflict juxtaposition, and independent `verify_review.py` reverse-citation auditor.

## Quick Start

```bash
python3 scripts/review_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/rev_work \
  --output /tmp/rev_out

python3 scripts/review_engine.py build \
  --spec assets/review-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/rev_work/material-index.json \
  --work /tmp/rev_work \
  --output /tmp/rev_out --strict

python3 /tmp/rev_out/verify_review.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
