# Reviewer Guide — `research-data-visualizer`

1. **Native CSV & SQLite Profiling**: Inspects real tables and exact row counts (`data-profile.json`) before plotting.
2. **Publication Export & Guardrails**: Emits editable `.svg`, `.pdf`, 300-DPI `.png`, `figure-captions.md`, `viz-summary-stats.csv`, and `plot_repro.py` while enforcing exact `N` reconciliation, zero bar baselines, explicit error-bar definitions, and Okabe-Ito accessibility.
3. **Independent Verification**: Generates `/app/output/verify_data_viz.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
