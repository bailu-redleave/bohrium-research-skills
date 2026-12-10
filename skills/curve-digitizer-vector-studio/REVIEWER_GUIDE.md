# Reviewer Guide — `curve-digitizer-vector-studio` (`v1.0.0`)

1. **Required CLI** (`scripts/digitize.py`): Accepts `<image> <meta.json> <output_dir>`, outputs `data.csv` (`series,x,y`), editable vector `figure.svg`, `result.json`, and `verify_digitize.py`.
2. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
