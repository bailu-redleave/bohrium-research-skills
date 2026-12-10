# Manuscript Argument Auditor (`manuscript-argument-auditor` v1.0.0)

Full-manuscript logic, argumentation, and cross-section consistency auditing engine featuring speaker-role separation (anti-false-positive), honest 6-facet status reporting (no forced defects), dual-anchor cross-section inconsistency verification, 4-tier justified severity, sentence-level actionable revisions, and standalone `verify_audit.py`.

## Quick Start

```bash
python3 scripts/audit_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/aud_work \
  --output /tmp/aud_out

python3 scripts/audit_engine.py build \
  --spec assets/audit-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/aud_work/material-index.json \
  --work /tmp/aud_work \
  --output /tmp/aud_out --strict

python3 /tmp/aud_out/verify_audit.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
