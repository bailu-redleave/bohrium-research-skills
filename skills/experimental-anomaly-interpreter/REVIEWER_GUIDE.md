# Reviewer Guide — `experimental-anomaly-interpreter` (`v1.0.0`)

## Core Audit Mechanisms

1. **Zero-Dependency Multi-Sheet `.xlsx` + Batch Trace Statistical Profiling** (`_parse_xlsx_stdlib`, `_profile_numeric_columns`):
   - Parses OOXML `.xlsx` workbooks directly via stdlib `zipfile` + `xml.etree.ElementTree`, computes robust median/IQR outlier previews per numeric column, and summarizes large trace batches cleanly inside 32 KB `corpus-digest.md`.
2. **Five-Section Structured Audit & Causal Rigor** (`cmd_build`):
   - Requires non-empty `trends[]`, `anomalies[]` (with exact file/sheet/sample/batch/channel location + quantitative threshold), strictly ranked `1..k` `candidate_causes[]` (supporting + excluding evidence + `correlation_vs_causation_note`), concrete non-vague `verification_steps[]`, and targeted `followup_experiments[]`.
3. **Ambiguity Retention & Independent Verification** (`/app/output/verify_anomaly_audit.py`):
   - Preserves source unit/method/threshold ambiguities explicitly and verifies anomaly ledger, monotonic rankings, and input SHA-256 immutability independently.
