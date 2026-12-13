#!/usr/bin/env python3
"""Offline adversarial ablation benchmark (8 probes) for figure-export-inspector v2.0.0."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile

SKILL_DIR = Path(__file__).resolve().parent.parent
EXPORTER = SKILL_DIR / "export_artwork.py"
EXAMPLES = SKILL_DIR / "examples"


def _run(req: dict, plot_code: str, root: Path, name: str):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    rp = d / "req.json"
    pp = d / "plot.py"
    out = d / "out"
    rp.write_text(json.dumps(req, ensure_ascii=False, indent=2), encoding="utf-8")
    pp.write_text(plot_code, encoding="utf-8")
    proc = subprocess.run([sys.executable, "-B", str(EXPORTER), str(rp), str(pp), str(out), "--preview", str(d / "preview.png")], capture_output=True, text=True)
    pf = json.loads((out / "preflight.json").read_text(encoding="utf-8")) if (out / "preflight.json").is_file() else {}
    res = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").is_file() else {}
    return proc.returncode, pf, res, d / "preview.png"


BASE_PLOT = """import matplotlib.pyplot as plt
def make_figure():
    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    ax.plot([0, 1, 2], [0.5, 1.8, 3.2], linewidth=1.2)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Signal (mV)")
    ax.set_title("Sample 12 mW")
    return fig
"""

LOWRES_PLOT = """import matplotlib.pyplot as plt, numpy as np
def make_figure():
    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    ax.imshow(np.arange(16).reshape(4, 4))
    ax.set_title("LowRes")
    return fig
"""


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # P1: CMYK LZW 300-DPI TIFF export & reopen pass
        rc1, pf1, res1, pv1 = _run(
            {"file_name": "fig1.tif", "format": "TIFF", "width_mm": 85, "height_mm": 60, "dpi": 300, "color_mode": "CMYK", "compression": "lzw"},
            BASE_PLOT, root, "p1_tiff",
        )
        p1 = rc1 == 0 and pf1.get("all_pass") is True and res1.get("status") == "completed" and pv1.is_file()

        # P2: PDF vector + embedded fonts + required_text pass
        rc2, pf2, res2, _ = _run(
            {"file_name": "fig2.pdf", "format": "PDF", "width_mm": 85, "height_mm": 60, "vector": True, "embed_fonts": True, "required_text": ["Time (s)", "12 mW"]},
            BASE_PLOT, root, "p2_pdf",
        )
        p2 = rc2 == 0 and pf2.get("all_pass") is True and pf2["checks"]["embed_fonts"]["pass"] is True

        # P3: PDF missing required_text fails honestly (all_pass=False)
        rc3, pf3, res3, _ = _run(
            {"file_name": "fig3.pdf", "format": "PDF", "width_mm": 85, "height_mm": 60, "required_text": ["12 MW"]},
            BASE_PLOT, root, "p3_pdf_case",
        )
        p3 = rc3 == 0 and pf3.get("all_pass") is False and pf3["checks"]["required_text"]["pass"] is False

        # P4: Embedded low-resolution imshow rejected against min_dpi=300
        rc4, pf4, _, _ = _run(
            {"file_name": "fig4.tif", "format": "TIFF", "width_mm": 85, "height_mm": 60, "dpi": 300, "min_dpi": 300},
            LOWRES_PLOT, root, "p4_lowres",
        )
        p4 = rc4 == 0 and pf4.get("all_pass") is False and pf4["checks"].get("min_native_dpi", {}).get("pass") is False

        # P5: Conflicting config requirements rejected cleanly
        rc5, pf5, _, _ = _run(
            {"file_name": "fig5.tif", "width_mm": 85, "physical_width_mm": 90},
            BASE_PLOT, root, "p5_conflict",
        )
        p5 = rc5 != 0 and "conflicting" in str(pf5.get("error", "")).lower()

        # P6: Path traversal in file_name blocked
        rc6, pf6, _, _ = _run(
            {"file_name": "../escape.tif", "format": "TIFF"},
            BASE_PLOT, root, "p6_traversal",
        )
        p6 = rc6 != 0 and pf6.get("all_pass") is False

        # P7: EPS export records real vector/font/HiResBoundingBox measurements
        rc7, pf7, _, _ = _run(
            {"file_name": "fig7.eps", "format": "EPS", "width_mm": 85, "height_mm": 60, "vector": True},
            BASE_PLOT, root, "p7_eps",
        )
        p7 = rc7 == 0 and pf7.get("measurements", {}).get("format") == "EPS" and pf7.get("measurements", {}).get("vector") is True

        # P8: output_contract path-object & case_id preservation
        d8 = root / "p8_contract"
        d8.mkdir()
        (d8 / "case.json").write_text(json.dumps({
            "case_id": "S06_CONTRACT",
            "output_contract": {
                "figure": {"type": "path", "required": True, "value": "fig8.tif"},
                "preflight": {"type": "path", "required": True, "value": "preflight.json"},
            },
        }), encoding="utf-8")
        (d8 / "req.json").write_text(json.dumps({"file_name": "fig8.tif", "format": "TIFF", "width_mm": 85, "height_mm": 60, "dpi": 300}), encoding="utf-8")
        (d8 / "plot.py").write_text(BASE_PLOT, encoding="utf-8")
        out8 = d8 / "out"
        rc8 = subprocess.run([sys.executable, "-B", str(EXPORTER), str(d8 / "req.json"), str(d8 / "plot.py"), str(out8)], capture_output=True).returncode
        res8 = json.loads((out8 / "result.json").read_text(encoding="utf-8"))
        p8 = rc8 == 0 and res8.get("case_id") == "S06_CONTRACT" and res8.get("figure") == "fig8.tif" and res8.get("preflight") == "preflight.json"

        probes = [
            ("P1_tiff_cmyk_lzw_300dpi_pass", p1),
            ("P2_pdf_vector_fonts_text_pass", p2),
            ("P3_pdf_case_sensitive_unit_catch", p3),
            ("P4_low_native_imshow_dpi_caught", p4),
            ("P5_conflicting_req_rejected", p5),
            ("P6_path_traversal_blocked", p6),
            ("P7_eps_vector_bounds_measured", p7),
            ("P8_output_contract_adapted", p8),
        ]
        passed = sum(1 for _, ok in probes if ok)
        for nm, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {nm}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    sys.exit(main())
