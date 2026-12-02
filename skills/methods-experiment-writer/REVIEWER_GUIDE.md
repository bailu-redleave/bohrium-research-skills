# 5-Minute Offline Reviewer Guide — `methods-experiment-writer` (`v2.0.0`)

Verify package integrity, determinism, Python 3.8+ compatibility, and contract compliance offline in under 5 minutes.

## 1. Package Integrity Check

Confirm the unpacked root contains `SKILL.md` (with YAML frontmatter), `README.md`, `REVIEWER_GUIDE.md`, `LICENSE.txt`, `GITHUB_URL.txt`, `scripts/evidence_audit.py`, `assets/`, `references/`, `tests/test_evidence_audit.py`, and zero `__pycache__`, `.pyc`, or symlinks.

## 2. Run the Full Offline Regression Suite

From the `methods-experiment-writer/` root directory:

```bash
python3 -B -m unittest discover -s tests -v
```

All tests use temporary synthetic inputs, Python 3.8+ standard library only, zero network calls, and `ast.parse(..., feature_version=(3, 8))` syntax verification.

## 3. Key Capabilities (`v2.0.0`)

- `scripts/evidence_audit.py init` / `extract`: Multi-source pre-scan (JSON + JSON Pointer, YAML, TOML/INI, Python AST `argparse`/seeds, Shell CLI overrides, UTF-8/UTF-16/GB18030 & head+tail oversized logs, CSV/TSV/JSONL split-sum checks, DOCX & silent PDF outlines) producing `source_digest.json` and `extraction_brief.md` plus non-overwriting early checkpointing.
- `scripts/evidence_audit.py sync`: Deterministic derivation of `parameter_table.csv`, `evidence_map.md`, and `author_queries.md` from `evidence_ledger.json`.
- `scripts/evidence_audit.py audit --sync --harness-contract`: Contract validation (`run_metadata.json` for `additionalProperties: false`), JSON Pointer & line-range quote verification, LaTeX scientific notation & thousand-separator numeric auditing, compact & compound unit checks, comparator bound direction checks, conflict disclosure checks, and `.docx` XML run/table auditing.

## 4. Scope Disclaimer

All examples in `references/` and fixtures in `tests/` are synthetic illustrations for offline verification; no official challenge cases or pre-baked answers are bundled.
