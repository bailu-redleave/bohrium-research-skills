# Domain Rules — Experimental Result Interpretation & Anomaly Investigation

## 1. Five Mandatory Interpretation Sections

1. **Trends (`trends[]`)**: Direction, inflection/plateau, quantitative magnitude, control reference, and source file/sheet.
2. **Anomalies (`anomalies[]`)**: Exact `source_rel`, `location_dimension` (sheet/sample/batch/channel/split/trace), `observed_value`, explicit statistical or protocol `threshold_or_baseline`, and `deviation_description`.
3. **Evidence-Ranked Candidate Causes (`candidate_causes[]`)**: Monotonic ranks `1..k`, `supporting_evidence[]`, `excluding_or_weakening_evidence[]`, and `correlation_vs_causation_note`.
4. **Executable Verification Steps (`verification_steps[]`)**: Concrete file, column, equipment log, or rerun check executable by a second researcher (never vague "check data quality").
5. **Follow-Up Experiments (`followup_experiments[]`)**: Targeted next-round control, sampling density, parameter range, or replicate change mapped to unresolved causes/gaps.

## 2. Epistemic & Ambiguity Discipline

- Never fabricate wet-lab measurements, unmeasured replicates, or unproven causal certainty.
- Explicitly retain source unit, method, or threshold ambiguities in `source_ambiguities[]` instead of silently guessing.
