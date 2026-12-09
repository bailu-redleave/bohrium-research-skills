# Research Archive Governor (`research-archive-governor` v1.0.0)

Non-destructive scientific research materials ingestion, 6-dimension metadata governance, SHA-256 content-hash deduplication, acyclic version lineage reconstruction, real archive materialization under `/app/output/archive/`, and independent `verify_archive.py` / `rollback_archive.py` CLIs.

## Quick Start

```bash
python3 scripts/archive_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/arch_work \
  --output /tmp/arch_out

python3 scripts/archive_engine.py build \
  --spec assets/archive-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/arch_work/material-index.json \
  --work /tmp/arch_work \
  --output /tmp/arch_out --strict

python3 /tmp/arch_out/verify_archive.py --output-dir /tmp/arch_out --input-dir examples/minimal-demo
python3 /tmp/arch_out/rollback_archive.py --output-dir /tmp/arch_out
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
