# Scientific Code Runner (`scientific-code-runner` v1.0.0)

Zero-dependency Python 3.9+ skill for reproducible scientific analysis code generation, isolated execution with repeat-run determinism verification, environment provenance, and anti-silent-error auditing across CSV, TSV, and read-only SQLite research datasets.

## Quickstart

```bash
# 1. Profile dataset inputs read-only and snapshot environment
python3 scripts/code_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/demo_work \
  --output /tmp/demo_out

# 2. Run analysis script twice with fixed seed and save execution receipt
python3 scripts/code_engine.py run \
  --script examples/minimal-demo/sample_analysis.py \
  --label main_analysis \
  --repeats 2 \
  --seed 42 \
  --args "--input examples/minimal-demo/dataset.csv --out /tmp/demo_out/summary.csv" \
  --work /tmp/demo_work

# 3. Build audited deliverable bundle + standalone reproduce_analysis.py
python3 scripts/code_engine.py build \
  --spec /tmp/demo_work/code-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/demo_work/material-index.json \
  --work /tmp/demo_work \
  --output /tmp/demo_out \
  --strict
```

## Verification Suite

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```

## Structure

- `SKILL.md` — Agent operating procedure (3-step `init -> run -> build`)
- `scripts/code_engine.py` — Pure stdlib execution, AST hygiene, metric reconciliation & replay CLI generator
- `scripts/core_guardrails.py` — Shared Harbor contract adaptation, early checkpointing & LF JSON/text utilities
- `references/domain-rules.md` — Anti-silent-error taxonomy, assumption rules, and exception policy
- `assets/code-spec-template.json` — Minimal structured specification template
- `examples/minimal-demo/` — Self-contained synthetic demonstration case (explicitly labeled synthetic)
- `benchmarks/` — 6-probe ablation suite (`run_ablation.py`) & methodology (`BENCHMARK.md`)
- `tests/test_workflow.py` — End-to-end tests including read-only SQLite and `reproduce_analysis.py --rerun`
