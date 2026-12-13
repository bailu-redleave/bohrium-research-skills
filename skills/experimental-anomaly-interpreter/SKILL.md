---
name: experimental-anomaly-interpreter
description: Five-section experimental result interpretation and anomaly investigation across multi-sheet Excel (.xlsx) workbooks, batch CSV/TSV traces, MATLAB (.m) scripts, and full papers — with pure-stdlib OOXML sheet profiling, robust IQR outlier screening, localized anomaly attribution, evidence-ranked candidate causes with correlation-vs-causation guards, executable second-person verification steps, and explicit source-ambiguity retention. Use when interpreting experimental readings, locating sample/batch/channel anomalies, ranking root-cause hypotheses, and planning targeted follow-up checks.
---

# Experimental Anomaly Interpreter (`v1.1.2`)

Transform raw experimental readings, multi-sheet `.xlsx` workbooks, batch trace directories, MATLAB scripts, and full papers into a verifiable 5-section scientific audit: **Trends -> Localized Anomalies -> Evidence-Ranked Causes -> Executable Verification Steps -> Follow-Up Experiments**.

## Fast 2-Step Workflow

### Step 1: Profile Multi-Sheet Workbooks, Traces & Papers (`init`)

```bash
python3 /skills/weekly-skill/scripts/anomaly_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/statistical-profile.json`. Inspect every `.xlsx` sheet header/row count, batch trace directory count, MATLAB/script parameters, IQR outlier previews, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate 5-Section Interpretation Spec & Build Verified Bundle (`build`)

Update `/app/work/anomaly-spec.starter.json` -> `/app/work/anomaly-spec.json`:
- **`trends[]`**: Direction, magnitude, inflection/plateau interval, control comparison, and `source_ref` (not passive reading narration).
- **`anomalies[]`**: Localize EVERY real anomaly by `source_rel`, `location_dimension` (sheet/sample/batch/channel/well/split/trace), `observed_value`, explicit `threshold_or_baseline`, and `deviation_description`.
- **`candidate_causes[]`**: Rank hypotheses strictly `1..k` by evidence strength with `supporting_evidence[]`, `excluding_or_weakening_evidence[]`, and `correlation_vs_causation_note`.
- **`verification_steps[]`**: Give concrete, second-person executable checks (`target_file_or_log`, non-vague `actionable_check`, `expected_outcome` — never vague "check data quality").
- **`followup_experiments[]`**: Link each proposed control/replicate/parameter adjustment to `target_cause_or_gap` and `readout_criterion`.
- **`source_ambiguities[]`**, **`evidence_quotes[]`**, and **`contract_fields`**: Retain source unit/method/threshold ambiguities explicitly, ground verbatim quotes, and populate custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/anomaly_engine.py build \
  --spec /app/work/anomaly-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output
```

Default non-blocking build (`rc=0`); inspect `/app/output/validation.json`, fix any flagged issue, and rebuild until `PASS`.

## Non-Negotiable Scientific Interpretation Rules

1. **Bind Every Anomaly to File + Dimension + Threshold**: Never report floating anomalies without exact file/sheet/sample/batch/channel coordinates and quantitative deviation vs baseline/replicates.
2. **Rank & Falsify Candidate Causes**: Present competing hypotheses ranked `1..k` with both supporting and excluding evidence; never conflate correlation with confirmed physical causality.
3. **Executable Second-Person Checks Only**: Name the exact file, column, log, or control check someone else can re-run immediately.
4. **No Fabricated Wet Data & Retain Source Ambiguities**: Never invent missing replicates, wet-lab measurements, or unverified causes; explicitly document ambiguous source units, methods, or thresholds.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 5 structured sections, source ambiguities, grounded quotes, and scorecard)
- `interpretation-report.md`, `anomaly-ledger.csv`, `ranked-causes-and-checks.json`, `statistical-profile.json`, `operations-log.json`, `validation.json`
- Standalone `verify_anomaly_audit.py` (verifies anomaly ledger, monotonic cause ranking, executable checks, and input SHA-256 immutability)

In your final reply, concisely present the 5 sections (key trends, localized anomalies with thresholds, evidence-ranked causes with correlation caveats, executable verification checks, follow-up experiments), retained source ambiguities, and `/app/output/` deliverables.
