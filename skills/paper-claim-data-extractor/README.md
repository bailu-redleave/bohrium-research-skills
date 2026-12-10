# Paper Claim & Data Extractor (`paper-claim-data-extractor` v1.0.0)

Schema-driven scientific paper claim and data extraction engine driven by `/input/target-fields.json`, enforcing 100% `field_id` coverage, absent-field-not-zero protection, verbatim scalar/unit/condition/comparator binding, epistemic stratification, 5-level quote grounding, and standalone `verify_extraction.py`.

## Quick Start

```bash
python3 scripts/extract_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/ext_work \
  --output /tmp/ext_out

python3 scripts/extract_engine.py build \
  --spec assets/extract-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/ext_work/material-index.json \
  --work /tmp/ext_work \
  --output /tmp/ext_out --strict

python3 /tmp/ext_out/verify_extraction.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
