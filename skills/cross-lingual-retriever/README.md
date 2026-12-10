# Cross-Lingual Literature Retriever (`cross-lingual-retriever`)

Zero-dependency Python 3.9+ Skill for bidirectional cross-lingual research literature retrieval, controlled terminology expansion with back-translation checks, canonical work-vs-view deduplication, and `source/DOI/version/body_language/attribution` provenance preservation.

## Quickstart

```bash
python3 scripts/cross_lingual_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/xling/work \
  --output /tmp/xling/output

python3 scripts/cross_lingual_engine.py build \
  --spec /tmp/xling/work/cross-lingual-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/xling/work/material-index.json \
  --work /tmp/xling/work \
  --output /tmp/xling/output \
  --strict
```

## Verification & Ablations

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## Scope & Limitations

- Operates strictly on local `/input/` corpus files without fabricating live database coverage, unseen-language retrieval, or external new studies.
- Distinguishes original bodies, publisher full translations, English abstract-only views, and byte-identical exact duplicates so deduplicated work counts remain accurate.
- All files under `examples/minimal-demo/` are synthetic fixtures for offline verification only.
