# Academic Literature Retriever (`academic-lit-retriever`)

Zero-dependency Python 3.9+ Skill for multi-round academic literature retrieval, Crossref/EuropePMC/publisher DOI deduplication, reference-graph tracking, and honest offline incremental-import accounting.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
