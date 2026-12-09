#!/usr/bin/env python3
"""Offline unit & adversarial regression tests for scientific-schematic-studio."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "schematic_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import schematic_engine as se  # noqa: E402


class TestSchematicStudioWorkflow(unittest.TestCase):
    def test_e2e_schematic_init_build_and_strict_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({
                "case_id": "SCHEM-CASE-01",
                "task_instruction": "Create editable pathway schematic.",
                "output_contract": {
                    "type": "object",
                    "required": ["case_id", "status", "result", "sources"],
                    "additionalProperties": False,
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence"]},
                        "result": {"type": "object"},
                        "sources": {"type": "array"},
                    },
                },
            }), encoding="utf-8")
            (inp / "bio_source.md").write_text(
                "Stimulus S (10 nM) activates Kinase K in the cytoplasm.\n\n"
                "Compound C (5 uM) inhibits Kinase K to block gene BRCA1 transcription.\n",
                encoding="utf-8",
            )
            self.assertEqual(se.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())

            spec = {
                "case_id": "SCHEM-CASE-01",
                "status": "answered",
                "figures": [{
                    "id": "figure03", "mode": "schematic", "basename": "figure03_pathway", "dpi": 150,
                    "title": "Synthetic Pathway (BRCA1 axis)", "layout": "compartment_grid",
                    "italic_terms": ["BRCA1"], "show_legend": True,
                    "compartments": [{"id": "c1", "label": "Extracellular"}, {"id": "c2", "label": "Cytoplasm"}, {"id": "c3", "label": "Nucleus"}],
                    "nodes": [
                        {"id": "S", "label": "Stimulus S", "subtitle": "10 nM", "category": "Signal", "shape": "pill", "compartment": "c1",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P001", "quote": "Stimulus S (10 nM) activates Kinase K"}},
                        {"id": "K", "label": "Kinase K", "category": "Enzyme", "shape": "ellipse", "compartment": "c2",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P001", "quote": "activates Kinase K in the cytoplasm."}},
                        {"id": "C", "label": "Compound C", "subtitle": "5 uM", "category": "Inhibitor", "shape": "hexagon", "compartment": "c2",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P002", "quote": "Compound C (5 uM) inhibits Kinase K"}},
                        {"id": "B", "label": "BRCA1", "category": "Gene", "shape": "rounded", "compartment": "c3",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P002", "quote": "gene BRCA1 transcription."}},
                    ],
                    "edges": [
                        {"id": "E1", "from": "S", "to": "K", "relation": "activate",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P001", "quote": "Stimulus S (10 nM) activates Kinase K"}},
                        {"id": "E2", "from": "C", "to": "K", "relation": "inhibit",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P002", "quote": "Compound C (5 uM) inhibits Kinase K"}},
                        {"id": "E3", "from": "K", "to": "B", "relation": "flow",
                         "source_ref": {"source_id": "bio_source", "location": "bio_source:P002", "quote": "block gene BRCA1 transcription."}},
                    ],
                }],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            rc = se.main(["build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
            self.assertEqual(rc, 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            self.assertTrue((out / "figure03_pathway.svg").is_file())
            self.assertTrue((out / "reproduce.py").is_file())
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(set(res.keys()), {"case_id", "status", "result", "sources"})
            self.assertEqual(res["status"], "answered")

    def test_svg_edit_and_polarity_adversarial(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "EDIT-01"}), encoding="utf-8")
            (inp / "orig.svg").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120" viewBox="0 0 300 120">'
                '<g id="layer-main"><rect id="bar1" x="20" y="40" width="40" height="60" fill="#FF0000"/>'
                '<text id="t1" x="40" y="30" font-size="12">Old Label</text></g>'
                '<g id="layer-keep"><rect x="100" y="50" width="40" height="50" fill="#00AA00"/></g></svg>\n',
                encoding="utf-8",
            )
            (inp / "note.md").write_text("Drug D strongly inhibits target T at 5 uM.", encoding="utf-8")
            self.assertEqual(se.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            spec = {
                "case_id": "EDIT-01", "status": "answered",
                "figures": [
                    {"id": "ed", "mode": "svg_edit", "basename": "orig_fixed", "source_svg": "orig.svg", "dpi": 120,
                     "operations": [
                         {"op": "replace_text", "old": "Old Label", "new": "Updated Label"},
                         {"op": "replace_color", "old": "#FF0000", "new": "#0369A1"},
                         {"op": "scale_rect_bar", "id": "bar1", "factor": 0.5, "anchor": "bottom"},
                     ]},
                    {"id": "bad_pol", "mode": "schematic", "basename": "bad_pol", "dpi": 120,
                     "nodes": [
                         {"id": "D", "label": "Drug D 5 mM", "source_ref": {"source_id": "note", "location": "note:P001", "quote": "Drug D strongly inhibits target T at 5 uM."}},
                         {"id": "T", "label": "Target T", "source_ref": {"source_id": "note", "location": "note:P001", "quote": "Drug D strongly inhibits target T at 5 uM."}},
                     ],
                     "edges": [
                         {"id": "E1", "from": "D", "to": "T", "relation": "activate",
                          "source_ref": {"source_id": "note", "location": "note:P001", "quote": "Drug D strongly inhibits target T at 5 uM."}},
                     ]},
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(se.main(["build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]), 0)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["metrics"]["polarity_flips"], 1)
            self.assertEqual(val["metrics"]["unit_drifts"], 1)
            edited = (out / "orig_fixed.svg").read_text(encoding="utf-8")
            self.assertIn("Updated Label", edited)
            self.assertNotIn("ns0:", edited)
            self.assertIn('id="layer-keep"', edited)

    def test_chart_mode_and_help_smoke_no_pycache(self) -> None:
        mpl = se.try_import_optional("matplotlib")
        if mpl is not None:
            with tempfile.TemporaryDirectory() as td:
                tp = pathlib.Path(td)
                csv_p = tp / "data.csv"
                csv_p.write_text("group,ctrl,treat\nA,1.2,2.4\nB,1.5,3.1\n", encoding="utf-8")
                aud = se.build_source_data_chart(
                    {"chart_type": "grouped_bar", "data_file": "data.csv", "title": "Demo", "ylabel": "Value (a.u.)"},
                    tp / "c.svg", tp / "c.pdf", tp / "c.png", tp, dpi=100,
                )
                self.assertGreater(aud["svg_inspect"]["text_count"], 0)
                aud_box = se.build_source_data_chart(
                    {"chart_type": "box", "series": [{"name": "G1", "values": [1, 2, 3, 4]}, {"name": "G2", "values": [2, 3, 5, 6]}]},
                    tp / "b.svg", tp / "b.pdf", tp / "b.png", tp, dpi=100,
                )
                self.assertTrue((tp / "b.svg").is_file())
                self.assertEqual(aud_box["chart_type"], "box")
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(list((ROOT / "scripts").glob("__pycache__")), [])

    def test_passthrough_svg_dpi_and_entity_spelling_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir(); work.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "PASS-01"}), encoding="utf-8")
            (work / "custom_fig03.svg").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="160" viewBox="0 0 320 160">'
                '<g id="layer-main"><rect x="10" y="20" width="120" height="50" fill="#DBEAFE" stroke="#1E40AF" stroke-width="1.5"/>'
                '<text x="70" y="50" text-anchor="middle" font-size="12">BRCA1 Complex</text></g></svg>\n',
                encoding="utf-8",
            )
            sp = work / "spec.json"
            sp.write_text(json.dumps({
                "case_id": "PASS-01", "status": "answered",
                "figures": [{
                    "id": "figure03", "mode": "passthrough_svg", "basename": "figure03",
                    "source_svg": "custom_fig03.svg", "dpi": 300,
                    "scientific_entities": ["BRCA1", "MissingGeneXYZ"],
                }],
            }), encoding="utf-8")
            self.assertEqual(se.main(["build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "idx.json"), "--work", str(work), "--output", str(out)]), 0)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["checks"]["scientific_entities_spelling"], "WARN")
            if (out / "figure03.png").is_file() and se.try_import_optional("PIL.Image") is not None:
                dpi_meta = se._inspect_png_dpi(out / "figure03.png")
                self.assertGreaterEqual(dpi_meta["dpi_x"] or 0, 295)
                self.assertTrue((work / "inspect" / "figure03_qa_quadrants.png").is_file())

    def test_universal_svg_text_overlap_and_clip_qa(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir(); work.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "QA-OVERLAP-01"}), encoding="utf-8")
            (work / "bad_layout.svg").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120" viewBox="0 0 240 120">'
                '<rect x="0" y="0" width="240" height="120" fill="#FFFFFF"/>'
                '<text x="80" y="50" text-anchor="middle" font-size="14">Label Alpha One</text>'
                '<text x="82" y="52" text-anchor="middle" font-size="14">Label Beta Two</text>'
                '<text x="235" y="100" text-anchor="start" font-size="12">ClippedRightEdgeText</text>'
                '</svg>\n',
                encoding="utf-8",
            )
            sp = work / "spec.json"
            sp.write_text(json.dumps({
                "case_id": "QA-OVERLAP-01", "status": "answered",
                "figures": [{
                    "id": "fig_bad", "mode": "passthrough_svg", "basename": "fig_bad",
                    "source_svg": "bad_layout.svg", "dpi": 150,
                }],
            }), encoding="utf-8")
            self.assertEqual(se.main(["build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "idx.json"), "--work", str(work), "--output", str(out)]), 0)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["checks"]["svg_text_geometry_qa"], "WARN")
            aud = json.loads((out / "export-audit.json").read_text(encoding="utf-8"))[0]
            self.assertGreaterEqual(len(aud["svg_inspect"]["text_overlaps"]), 1)
            self.assertGreaterEqual(len(aud["svg_inspect"]["text_clips"]), 1)


if __name__ == "__main__":
    unittest.main()
