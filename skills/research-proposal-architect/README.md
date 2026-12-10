# Research Proposal & Study Plan Architect (`research-proposal-architect`)

Zero-dependency Python 3.9+ Skill for drafting editable 7-element research proposals and study plans with 1-to-1 Question-Objective-Route-Milestone-Outcome alignment, budget/schedule feasibility closure, trigger-based risk fallbacks, and lossless quote grounding.

## Quickstart

```bash
python3 scripts/proposal_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/proposal/work \
  --output /tmp/proposal/output

python3 scripts/proposal_engine.py build \
  --spec /tmp/proposal/work/proposal-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/proposal/work/material-index.json \
  --work /tmp/proposal/work \
  --output /tmp/proposal/output \
  --strict
```

## Verification & Ablations

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
