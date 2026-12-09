# Claim Evidence Verifier (`claim-evidence-verifier` v1.0.0)

Deterministic literature evidence grounding and scientific claim verification Skill designed for Bohrium DeepSeek Harness (`Python 3.9+` stdlib core; optional silent `PyMuPDF` / `python-docx`).

## Quick Start

```bash
python3 scripts/verify_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/cev_work \
  --output /tmp/cev_out

python3 scripts/verify_engine.py build \
  --spec assets/verify-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/cev_work/material-index.json \
  --work /tmp/cev_work \
  --output /tmp/cev_out
```

## Capabilities & 10 Deterministic Guardrails

1. **Exact Claims Ingestion**: Reads `/input/claims-to-verify.json` (treats claims strictly as questions to audit, never as ground truth) and tracks 100% claim coverage.
2. **Corpus Indexing & Cross-Section Candidate Ranking**: Splits `.md`/`.txt`/`.json`/`.csv`/`.tsv`/`.xml`/`.docx`/`.pdf` into section+page+paragraph IDs with IDF+numeric+section-diverse candidate retrieval.
3. **4-Level Verdict Taxonomy**: Strictly validates `supported`, `partially_supported`, `contradicted`, `insufficient_evidence`.
4. **Compound Sub-Claim Decomposition & Aggregation Guard**: Checks `fact`/`comparison`/`causal`/`scope` sub-claims and enforces logical parent-child verdict aggregation.
5. **5-Level Lossless Quote Grounding**: Verifies verbatim quotes via `snap_quote_5level` and suggests nearest paragraph on mismatch.
6. **Unsupported Extrapolation vs. Contradiction Guard**: Catches untested extrapolations misclassified as `contradicted`.
7. **Negation, Significance & Comparator Direction Guard**: Catches positive `supported` verdicts backed by null/non-significant or opposite-direction quotes.
8. **Unit Scale Fidelity Guard**: Catches silent unit drift (`mg/L` vs `µg/L`, `mM` vs `µM`).
9. **Dual-Source Conflict & Secondary-Citation Guard**: Requires both source locations + quotes for conflicts and flags unqualified `supported` verdicts or unverified secondary-only citations.
10. **Strict Harness Contract Compliance**: Enforces `case_id`, status enum mapping, `additionalProperties=false`, and early partial checkpoint cleanup.

## Verification & Local Tests

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
