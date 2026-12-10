# Academic Translation & Bilingual Writing Fidelity Engine (`academic-bilingual-translator`)

Zero-dependency Python 3.9+ Skill for high-fidelity academic translation and parallel bilingual drafting with deterministic terminology locking, significant-digit/operator/compound-unit/sci-token/cross-ref verification, and hedge-preservation guardrails.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
