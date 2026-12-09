# systematic-literature-review (v1.0.0)

Offline, deterministic **Systematic Literature Review & PRISMA 2020** engine for DeepSeek Harness / Harbor evaluations (`challenge-51977f9b`).

## Features
- Multi-format zero-dependency ingestion: JSON, CSV/TSV, BibTeX (`.bib`), RIS (`.ris`), JATS XML, DOCX, Markdown/TXT, plus optional silent `pymupdf` for PDF.
- Exact (DOI / PMID / arXiv / normalized title) and near-duplicate (token Jaccard `>= 0.88`) detection.
- Recursive-descent boolean query parser (zero `eval()`) with syntax verification and local-corpus dry-run recall against included studies.
- Deterministic PRISMA 2020 flow-count conservation, Mermaid diagram emission, and dual-pass Cohen's kappa calculation.
- Versioned `IC/EC` clause priority validation, domain-level quality/RoB appraisal checks, conflict matrix export, 5-level lossless quote alignment, unit-swap drift check, and bounded-scope overclaim guard.

## Quick Start
```bash
python3 scripts/review_engine.py init --case /input/case.json --input /input --work /app/work --output /app/output
# Inspect /app/work/case-brief.md and edit /app/work/review-spec.starter.json -> /app/work/review-spec.json
python3 scripts/review_engine.py build --spec /app/work/review-spec.json --answer-file /app/work/answer.md --case /input/case.json --index /app/work/material-index.json --work /app/work --output /app/output
```

## Verification
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## License
MIT (see [LICENSE.txt](./LICENSE.txt)).
