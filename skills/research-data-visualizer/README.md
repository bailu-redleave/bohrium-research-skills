# Research Data Visualizer (`research-data-visualizer`)

Zero-dependency Python 3.9+ core (+ optional Matplotlib publication backend) for profiling CSV/TSV/SQLite scientific datasets and generating reproducible, colorblind-safe editable SVG, PDF, and 300-DPI PNG publication figures with standalone captions and provenance audits.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
