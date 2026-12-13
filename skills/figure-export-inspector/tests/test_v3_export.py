#!/usr/bin/env python3
"""v3.0 tests for figure-export-inspector: size_in/flatten_transparency/min_file_size aliases,
multi-pass margin rescue, and honest external_software_verified flag."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "export_artwork.py"


class TestExportV3(unittest.TestCase):
    def test_v3_size_in_flatten_alpha_and_min_size(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            req = {
                "file_name": "fig_v3.pdf",
                "format": "PDF",
                "size_in": [3.5, 2.5],
                "flatten_transparency": True,
                "embed_fonts": True,
                "vector": True,
                "min_font_pt": 7,
                "min_line_width_pt": 0.6,
                "min_file_size_bytes": 500,
                "max_file_size_mb": 5.0,
                "required_text": ["Dose (mg/L)", "Response"],
            }
            req_p = root / "requirements.json"
            req_p.write_text(json.dumps(req, indent=2), encoding="utf-8")
            plot_p = root / "plot.py"
            plot_p.write_text(
                "import matplotlib.pyplot as plt\n"
                "def make_figure():\n"
                "    fig, ax = plt.subplots(figsize=(3.5, 2.5))\n"
                "    ax.plot([0, 1, 2], [1.0, 2.5, 4.0], lw=0.4)\n"
                "    ax.set_xlabel('Dose (mg/L)', fontsize=6)\n"
                "    ax.set_ylabel('Response', fontsize=6)\n"
                "    return fig\n",
                encoding="utf-8",
            )
            out = root / "out"
            prev = root / "reopened.png"
            r = subprocess.run([sys.executable, "-B", str(ENGINE), str(req_p), str(plot_p), str(out), "--preview", str(prev)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
            self.assertTrue(pf["all_pass"], pf)
            self.assertFalse(pf["measurements"]["external_software_verified"])
            self.assertAlmostEqual(pf["measurements"]["width_mm"], 88.9, delta=0.2)
            self.assertTrue(prev.is_file())


if __name__ == "__main__":
    unittest.main()
