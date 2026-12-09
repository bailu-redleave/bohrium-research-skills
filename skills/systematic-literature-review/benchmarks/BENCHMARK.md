# Offline Synthetic Ablation Benchmark (`systematic-literature-review`)

> **Disclaimer**: All cases in `run_ablation.py` are **synthetic offline control probes** designed to test deterministic guardrails against common baseline LLM failure modes. They are NOT formal evaluation test cases or official platform scores.

## Covered Failure Modes (6 Probes)
1. Exact DOI + near-title duplicate detection preventing PRISMA inflation.
2. Boolean query syntax validation and local dry-run missed-included recall alert.
3. PRISMA 2020 flow-count conservation discrepancy detection.
4. Eligibility clause contradiction (`include` citing `EC1`) and reasonless exclusion detection.
5. Dual-pass screening disagreement tracking and exact Cohen's kappa calculation.
6. Preserved-number unit-swap drift (`15 mg/L` vs `15 ug/L`) and bounded-scope overclaim interception.

## Run
```bash
python3 -B benchmarks/run_ablation.py
```
