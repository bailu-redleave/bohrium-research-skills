# Guardrail Ablation Benchmark — `manuscript-template-formatter`

`run_ablation.py` verifies 6 deterministic template-formatting and fidelity probes:

| Probe | Failure Mode | Expected Result |
|---|---|---|
| P1 | Unavailable proprietary font (`Times New Roman`) declared | Blocked (`FAIL`) |
| P2 | Literal numeric value dropped (`48` / `1.28` altered or omitted) | Blocked (`FAIL`) |
| P3 | Severe content truncation (`< 65%` source characters) | Blocked (`FAIL`) |
| P4 | Unnegated false font-embedding overclaim | Blocked (`FAIL`) |
| P5 | Empty `compliance_checklist[]` | Blocked (`FAIL`) |
| P6 | Nonexistent `source_manuscript_rel` | Blocked (`FAIL`) |

Run locally: `python3 benchmarks/run_ablation.py`.
