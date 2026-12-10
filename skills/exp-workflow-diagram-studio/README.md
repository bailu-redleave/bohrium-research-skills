# Experimental Setup & Research Workflow Diagram Studio (`exp-workflow-diagram-studio`)

Zero-dependency Python 3.9+ Skill generating and non-destructively editing experimental setup schematics, technical-route workflow diagrams, and source-data charts as layered editable SVG + real rendered PDF & 300-DPI PNG.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
