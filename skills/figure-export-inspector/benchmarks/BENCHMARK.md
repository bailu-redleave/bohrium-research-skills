# Offline Adversarial Ablation Benchmark (`figure-export-inspector` v2.0.0)

Run:

```bash
python3 -B benchmarks/run_ablation.py
```

Verifies 8 deterministic probes across TIFF (CMYK/LZW/300 DPI), PDF (vector/embedded fonts/case-sensitive `required_text`), EPS (vector + HiResBoundingBox), native `imshow` resolution enforcement, conflicting/malicious config interception, and `output_contract` adaptation.
