#!/usr/bin/env python3
from __future__ import annotations
import sys; sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

RENDER = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "render_diagram.py"

class TestRenderDiagramV2(unittest.TestCase):
    def test_vertical_and_horizontal_topological_svg_png(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            rel = d / "relations.json"
            rel.write_text(json.dumps({
                "nodes": [{"id": "A", "label": "Input Data"}, {"id": "B", "label": "Feature Extract"}, {"id": "C", "label": "Prediction"}],
                "edges": [{"source": "A", "target": "B", "label": "preprocess"}, {"source": "B", "target": "C", "label": "infer"}],
            }), encoding="utf-8")
            for orient in ("vertical", "horizontal"):
                svg = d / f"fig_{orient}.svg"
                png = d / f"fig_{orient}.png"
                r = subprocess.run([sys.executable, str(RENDER), "--relations", str(rel), "--out-svg", str(svg), "--out-png", str(png), "--orientation", orient], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                txt = svg.read_text(encoding="utf-8")
                self.assertIn('data-source="A" data-target="B"', txt)
                self.assertIn('data-source="B" data-target="C"', txt)
                self.assertIn('marker-end="url(#arrow)"', txt)

if __name__ == "__main__":
    unittest.main()
