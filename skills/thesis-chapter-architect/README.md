# Thesis & Long-Form Chapter Architect (`thesis-chapter-architect`)

Zero-dependency Python 3.9+ Skill for editing sectioned thesis working chapters, executing `/input/organizer-edit-workorder.json` targets, enforcing cross-chapter terminology/symbol/numbering consistency, preserving author intent with minimal grounded diffs, and tracking verifiable claim-to-source provenance.

## Quickstart

```bash
python3 scripts/thesis_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/thesis/work \
  --output /tmp/thesis/output

python3 scripts/thesis_engine.py build \
  --spec /tmp/thesis/work/thesis-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/thesis/work/material-index.json \
  --work /tmp/thesis/work \
  --output /tmp/thesis/output \
  --strict
```

## Verification & Ablations

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## Scope & Limitations

- Designed for offline local workflows over sectioned editable working chapters rather than claiming a finalized complete thesis.
- All files under `examples/minimal-demo/` are synthetic fixtures for local verification only.
