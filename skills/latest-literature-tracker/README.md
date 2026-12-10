# Latest Literature Tracker (`latest-literature-tracker` v1.0.0)

Zero-dependency Python 3.9+ skill for watermark-based incremental literature tracking, canonical multi-source deduplication, preprint-to-published-to-erratum/retraction version-chain merging, fixed UTC window catch-up, and SHA-256 idempotent alert digests.

## Quickstart

```bash
# 1. Inventory prior/current snapshots & Crossref/EuropePMC records, link version chains
python3 scripts/tracker_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/trk_work \
  --output /tmp/trk_out

# 2. Build audited incremental diff, version chains, alert digest & verify_increment.py
python3 scripts/tracker_engine.py build \
  --spec /tmp/trk_work/tracker-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/trk_work/material-index.json \
  --work /tmp/trk_work \
  --output /tmp/trk_out \
  --strict
```

## Verification Suite

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
