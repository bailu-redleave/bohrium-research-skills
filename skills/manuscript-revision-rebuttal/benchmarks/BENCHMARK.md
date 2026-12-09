# Offline Synthetic Ablation Benchmark (`manuscript-revision-rebuttal`)

> **Disclaimer**: All 6 probes in `run_ablation.py` use **synthetic offline fixtures**. They are NOT official evaluation cases or formal platform scores.

## Covered Failure Modes (6 Probes)
1. Multi-part compound reviewer comment detection (`compound_hint=True`) and actionability triage.
2. Deterministic exact-anchor patching with recomputed post-edit line ranges and unified diff generation.
3. Phantom edit (`decision="accept"` or "we revised" without applied edit) and orphan edit detection.
4. Anti-skip-all laziness warning when actionable comments exist yet 0 baseline edits are applied.
5. Controlled-exercise overclaim interception (fake completed wet-lab experiments, fake acceptance, fake online full-review fetch).
6. Preserved-facts numeric drop, unit-swap (`15 mg/L -> 15 ug/L`), and aggressive-tone detection.

## Run
```bash
python3 -B benchmarks/run_ablation.py
```
