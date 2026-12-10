# Systematic Screening Auditor (`systematic-screening-auditor` v1.0.0)

Zero-dependency Python 3.9+ skill for versioned PRISMA systematic literature screening, canonical duplicate clustering, coded exclusion reasons, dual-reviewer conflict arbitration, and exact count-closure verification.

## Quickstart

```bash
python3 scripts/screening_audit_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/sys_work \
  --output /tmp/sys_out

python3 scripts/screening_audit_engine.py build \
  --spec /tmp/sys_work/screening-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/sys_work/material-index.json \
  --work /tmp/sys_work \
  --output /tmp/sys_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
