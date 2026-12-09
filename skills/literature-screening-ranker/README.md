# Literature Screening Ranker (`literature-screening-ranker` v1.0.0)

Deterministic all-record literature screening, 3-axis taxonomy classification, weighted score recomputation with explicit tie-breaking, duplicate/preprint consolidation, conflicting-opinion fixture adjudication, and 5-level verbatim quote grounding.

## Quick Start

```bash
python3 scripts/rank_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/demo_work \
  --output /tmp/demo_out

python3 scripts/rank_engine.py build \
  --spec assets/rank-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/demo_work/material-index.json \
  --work /tmp/demo_work \
  --output /tmp/demo_out --strict

python3 /tmp/demo_out/verify_ranking.py --top-k 3
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```

## Scope & Limitations

- Operates strictly on finite local candidate snapshots under `/input/`.
- Does not query live external literature databases, does not claim global literature recall, and does not fabricate human double-blind screening.
- PDF/DOCX extraction uses optional `PyMuPDF`/`python-docx` when present and cleanly quarantines unreadable/corrupt/encrypted files otherwise.
