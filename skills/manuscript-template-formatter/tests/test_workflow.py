#!/usr/bin/env python3
"""End-to-end tests for manuscript-template-formatter (Markdown -> Liberation Serif DOCX -> round-trip)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest
import zipfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "format_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"


class TestManuscriptTemplateFormatter(unittest.TestCase):
    def test_e2e_format_docx_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp = root / "input"
            work = root / "work"
            out = root / "output"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())

            r_init = subprocess.run(
                [sys.executable, str(ENGINE), "init", "--case", str(inp / "sample-case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            spec = {
                "case_id": "DEMO_FMT_01",
                "source_manuscript_rel": "draft_manuscript.md",
                "title": "Rapid Thermal Annealing of Porous Silica Films",
                "template_spec": {
                    "template_name": "Standard Scientific Journal Template",
                    "columns": 2,
                    "font_family": "Liberation Serif",
                    "font_size_pt": 11.0,
                    "line_spacing": 1.15,
                    "margins_mm": 25.4,
                    "heading_numbering": "1 / 1.1",
                    "caption_style": "Figure N. / Table N.",
                    "reference_style": "Numbered [1]",
                    "font_substitution_note": "Uses supplied Liberation Serif; unavailable proprietary fonts are not embedded.",
                },
                "formatted_sections": [
                    {
                        "level": 1,
                        "heading": "1. Abstract",
                        "content": "We evaluate 48 porous silica thin-film specimens annealed at 450 C for 30 min. Mean refractive index shifted from 1.24 to 1.28 (SD = 0.02), as summarized in Table 1 and Figure 1.",
                    },
                    {
                        "level": 1,
                        "heading": "2. Methods",
                        "content": "All 48 wafers were measured by spectroscopic ellipsometry across 400 to 800 nm.\n\nFigure 1. Refractive index distribution across 48 annealed porous silica wafers.\n\nTable 1. Summary of optical parameters before and after 450 C annealing (n = 48).",
                    },
                    {
                        "level": 1,
                        "heading": "3. References",
                        "content": "[1] Doe, J. et al. Optical characterization of porous silica films. J. Mater. Sci. 2024; 59: 112-120.",
                    },
                ],
                "compliance_checklist": [
                    {"item_id": "FMT01", "dimension": "font", "requirement": "Use supplied Liberation Serif", "status": "applied", "evidence_note": "word/styles.xml"},
                    {"item_id": "FMT02", "dimension": "content", "requirement": "Zero lost prose or numbers", "status": "verified", "evidence_note": "exact numeric match"},
                ],
                "change_log": [
                    {"change_id": "CHG01", "scope": "layout", "action": "Formatted to 2-column Liberation Serif 11pt DOCX."}
                ],
                "exceptions": [],
                "contract_fields": {},
            }
            sp = work / "format-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_build = subprocess.run(
                [
                    sys.executable, str(ENGINE), "build",
                    "--spec", str(sp),
                    "--case", str(inp / "sample-case.json"),
                    "--input", str(inp),
                    "--index", str(work / "material-index.json"),
                    "--work", str(work),
                    "--output", str(out),
                    "--strict",
                    "--no-preview",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r_build.returncode, 0, r_build.stdout + r_build.stderr)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["font_applied"], "Liberation Serif")
            self.assertTrue(res["numeric_fidelity"]["exact"])

            # Verify generated DOCX contains Liberation Serif and is a valid ZIP
            docx_p = out / "formatted-manuscript.docx"
            self.assertTrue(docx_p.is_file())
            with zipfile.ZipFile(docx_p, "r") as zf:
                styles = zf.read("word/styles.xml").decode("utf-8")
                self.assertIn("Liberation Serif", styles)
                doc = zf.read("word/document.xml").decode("utf-8")
                self.assertIn("1.28", doc)

            # Verify standalone verify_formatting.py passes
            r_ver = subprocess.run([sys.executable, str(out / "verify_formatting.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
