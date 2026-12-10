# Multi-Paper Synthesizer (`multi-paper-synthesizer` v1.0.0)

Zero-dependency Python 3.9+ skill for common-field multi-document scientific comparison, `/input/comparison-workorder.json` parsing, exact `source_document_id` + `paragraph_id` provenance, 6-axis comparability gating (`task`, `metric`, `units`, `material`, `pollutant`, `budget`), anti-pooling enforcement, and cross-document conflict attribution.

## Quickstart

```bash
python3 scripts/synth_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/syn_work \
  --output /tmp/syn_out

python3 scripts/synth_engine.py build \
  --spec /tmp/syn_work/comparison-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/syn_work/material-index.json \
  --work /tmp/syn_work \
  --output /tmp/syn_out \
  --strict
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
