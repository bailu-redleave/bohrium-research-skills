# Systematic Review Pipeline (`systematic-review-pipeline` v1.0.0)

PRISMA-grade 5-stage systematic literature review engine: structured Boolean search protocol, versioned clause-level eligibility criteria, 100% two-stage screening with exact PRISMA arithmetic reconciliation, multi-dimension quality appraisal with 5-level verbatim quotes, reverse-traceable `[EV-xx]` synthesis, and standalone `verify_prisma.py`.

## Quick Start

```bash
python3 scripts/prisma_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/prisma_work \
  --output /tmp/prisma_out

python3 scripts/prisma_engine.py build \
  --spec assets/prisma-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/prisma_work/material-index.json \
  --work /tmp/prisma_work \
  --output /tmp/prisma_out --strict

python3 /tmp/prisma_out/verify_prisma.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
