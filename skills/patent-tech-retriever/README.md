# Patent & Technical Literature Retriever (`patent-tech-retriever` v1.0.0)

Zero-dependency Python 3.9+ skill for patent and scientific literature retrieval, canonical patent number normalization, non-exhaustive family-link tracking, source-located claim-version & WO merged-OCR boundary retention, offline legal-status epistemic bounds, and 3-tier authorization hygiene.

## Quickstart

```bash
# 1. Inventory patent records, USPTO facsimiles, WO OCR files & scientific comparison papers
python3 scripts/patent_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/pat_work \
  --output /tmp/pat_out

# 2. Build audited patent ledger, family/claims JSON & verify_patent_audit.py
python3 scripts/patent_engine.py build \
  --spec /tmp/pat_work/patent-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/pat_work/material-index.json \
  --work /tmp/pat_work \
  --output /tmp/pat_out \
  --strict
```

## Local Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
