# Evidence-Linked Paper QA (`evidence-linked-paper-qa` v1.0.0)

Zero-dependency Python 3.9+ numbered-paragraph scientific paper QA engine with 100% question coverage, `reported` vs `inferred` claim stratification, 5-level lossless quote grounding, numeric-token fidelity checks, dual output (`/app/output/result.json` + `/app/answers.json`), and standalone `verify_qa.py`.

## Quick Start

```bash
python3 scripts/qa_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/qa_work \
  --output /tmp/qa_out

python3 scripts/qa_engine.py build \
  --spec assets/qa-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/qa_work/material-index.json \
  --work /tmp/qa_work \
  --output /tmp/qa_out --strict

python3 /tmp/qa_out/verify_qa.py
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
