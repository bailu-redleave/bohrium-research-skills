#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "digitize.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import digitize as dg

def main():
    probes = []
    # P1: Linear axis exact mapping
    v1 = dg._pix_to_val(150.0, 100.0, 200.0, {"min": 0.0, "max": 10.0, "scale": "linear"}, invert=False)
    probes.append(("P1_linear_calibration", abs(v1 - 5.0) < 1e-6))
    # P2: Log10 axis exact mapping
    v2 = dg._pix_to_val(150.0, 100.0, 200.0, {"min": 1.0, "max": 100.0, "scale": "log"}, invert=True)
    probes.append(("P2_log_calibration", abs(v2 - 10.0) < 1e-6))
    # P3: Ratio axis mapping
    v3 = dg._pix_to_val(125.0, 100.0, 200.0, {"min": 0.0, "max": 1.0, "scale": "ratio"}, invert=True)
    probes.append(("P3_ratio_calibration", abs(v3 - 0.75) < 1e-6))

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        out = root / "out"
        meta = root / "meta.json"
        meta.write_text(json.dumps({
            "case_id": "P_BAR", "title": "Bar Test",
            "x_axis": {"min": 0, "max": 3, "scale": "linear", "label": "Group"},
            "y_axis": {"min": 0, "max": 100, "scale": "linear", "label": "Val"},
            "series": [{"name": "Bars", "color": "#D55E00", "type": "bar", "sample_points": [[1, 40], [2, 80]]}],
        }), encoding="utf-8")
        # P4: Bar chart vector <rect> + clean verify
        r = subprocess.run([sys.executable, str(ENGINE), str(root / "absent.png"), str(meta), str(out)], capture_output=True, text=True)
        svg = (out / "figure.svg").read_text(encoding="utf-8") if (out / "figure.svg").is_file() else ""
        probes.append(("P4_bar_vector_svg", r.returncode == 0 and "<rect" in svg and "<text" in svg))
        # P5: verify_digitize rejects embedded <image>
        (out / "figure.svg").write_text("<svg><image href='data:image/png;base64,AAA'/></svg>", encoding="utf-8")
        r5 = subprocess.run([sys.executable, str(out / "verify_digitize.py"), str(out)], capture_output=True, text=True)
        probes.append(("P5_embedded_raster_blocked", r5.returncode != 0))
        # P6: verify_digitize rejects wrong CSV header
        (out / "figure.svg").write_text(svg, encoding="utf-8")
        (out / "data.csv").write_text("colA,colB,colC\n1,2,3\n", encoding="utf-8")
        r6 = subprocess.run([sys.executable, str(out / "verify_digitize.py"), str(out)], capture_output=True, text=True)
        probes.append(("P6_bad_csv_header_blocked", r6.returncode != 0))

    passed = sum(1 for _, ok in probes if ok)
    for n, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
    print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
    return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
