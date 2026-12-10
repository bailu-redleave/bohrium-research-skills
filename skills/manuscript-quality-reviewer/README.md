# Manuscript Quality Reviewer (`manuscript-quality-reviewer` v1.0.0)

Zero-dependency Python 3.9+ skill for 6-facet scientific manuscript quality, structural-alignment, factual-consistency, and publishability review with substantive-vs-reporting-vs-normative classification and dual-anchor quote grounding.

## Quickstart

```bash
python3 scripts/quality_review_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/mqr_work \
  --output /tmp/mqr_out

python3 scripts/quality_review_engine.py build \
  --spec /tmp/mqr_work/review-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/mqr_work/material-index.json \
  --work /tmp/mqr_work \
  --output /tmp/mqr_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
