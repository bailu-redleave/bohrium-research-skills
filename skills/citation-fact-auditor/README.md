# Citation & Fact Auditor (`citation-fact-auditor` v1.0.0)

Zero-dependency Python 3.9+ skill for 6-facet scientific manuscript citation-support and factual-claim auditing with 4-state support verdicts, speaker-role attribution, lossless quote grounding, and zero planted defects.

## Quickstart

```bash
python3 scripts/fact_audit_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/cfa_work \
  --output /tmp/cfa_out

python3 scripts/fact_audit_engine.py build \
  --spec /tmp/cfa_work/audit-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/cfa_work/material-index.json \
  --work /tmp/cfa_work \
  --output /tmp/cfa_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
