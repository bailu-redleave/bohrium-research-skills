# Biological Mechanism & Pathway Diagram Studio (`bio-pathway-diagram-studio`)

Zero-dependency Python 3.9+ Skill for generating and non-destructively editing biological mechanism/signaling pathway diagrams and source-data charts as layered editable SVG + real rendered PDF & 300-DPI PNG, with biological polarity audits, compartment layout, legend bijection, and 5-level quote provenance.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
