# Citation Snowball Tracer (`citation-snowball-tracer` v1.0.0)

Zero-dependency Python 3.9+ skill for forward/backward multi-hop citation snowballing, co-citation & bibliographic-coupling discovery, cross-version identity resolution, homonym disambiguation, and verifiable BFS shortest-path lineage over retained reference graphs.

## Quickstart

```bash
# 1. Inventory paper nodes & retained reference graphs, detect candidate version clusters
python3 scripts/citation_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/cit_work \
  --output /tmp/cit_out

# 2. Build audited citation edge table, BFS path JSON & verify_citation_graph.py
python3 scripts/citation_engine.py build \
  --spec /tmp/cit_work/citation-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/cit_work/material-index.json \
  --work /tmp/cit_work \
  --output /tmp/cit_out \
  --strict
```

## Local Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
