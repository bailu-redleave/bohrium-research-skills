# Reviewer Guide — `browser-software-agent-bench`

1. Inspect `scripts/browser_cua_engine.py`: `ScientificHTMLParser`, `audit_mv3_manifest`, `cmd_download_checkpoint` (atomic commit + 2nd-run idempotence + 404 + `changed_identity_refused`), and `validate_spec`.
2. Run `python3 -B -m unittest discover -s tests -v` and `python3 -B benchmarks/run_ablation.py`.
