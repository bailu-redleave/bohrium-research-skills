# Topic Novelty Evaluator (`topic-novelty-evaluator` v1.0.0)

Four-pillar decision-ready scientific topic evaluation engine: falsifiable RQ decomposition, prior-work comparison matrix with explicit incomparability notes, bounded novelty taxonomy, conditional feasibility & risk audit, counter-evidence accounting, and 5-level verbatim quote grounding.

## Quick Start

```bash
python3 scripts/eval_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/topic_work \
  --output /tmp/topic_out

python3 scripts/eval_engine.py build \
  --spec assets/eval-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/topic_work/material-index.json \
  --work /tmp/topic_work \
  --output /tmp/topic_out --strict

python3 /tmp/topic_out/verify_evaluation.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```

## Scope & Limitations

- Operates strictly on bounded finite corpora and explicit proposal/constraint scenarios under `/input/`.
- Never claims global literature completeness/novelty or completed physical experiments.
