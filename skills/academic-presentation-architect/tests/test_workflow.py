#!/usr/bin/env python3
"""Offline regression suite for academic-presentation-architect."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import pathlib
import subprocess
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "deck_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestAcademicPresentationArchitect(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["build"]):
            self.assertEqual(_run(*sub, "--help").returncode, 0)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_full_clean_workflow_with_strict_schema(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            # Minimal starting template .pptx
            with zipfile.ZipFile(inp / "template.pptx", "w") as zf:
                zf.writestr("ppt/presentation.xml", '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldSz cx="12192000" cy="6858000"/></p:presentation>')
                zf.writestr("ppt/slideLayouts/slideLayout1.xml", '<p:sldLayout xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld name="Cover"/></p:sldLayout>')
            case = {
                "case_id": "SLD-01",
                "output_contract": {
                    "type": "object", "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence"]},
                        "result": {"type": "object"}, "claims": {"type": "array"}, "uncertainties": {"type": "object"},
                    },
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            cg.write_json_lf(inp / "paper.json", {"paragraphs": [
                {"paragraph_id": "S1", "text": "Catalyst X lowers overpotential by 64 mV at 10 mA cm-2."},
                {"paragraph_id": "S2", "text": "Stability held for 120 h in 1 M KOH; acidic durability not tested."},
            ]})
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertFalse(cg.validate_harness_contract(out / "result.json", case_path=inp / "case.json", work_dir=wrk)["valid"])
            spec = {
                "case_id": "SLD-01",
                "template_pptx": None,
                "edit_mode": "from_scratch",
                "presentation_meta": {"title": "Catalyst X Defense", "audience_type": "thesis_defense", "target_duration_min": 3.0, "target_slide_count": 2},
                "slides": [
                    {"slide_no": 1, "section": "Results", "duration_min": 1.5, "action_title": "Catalyst X lowers overpotential by 64 mV", "key_claim": "64 mV drop at 10 mA cm-2", "evidence_strength": "direct", "bullets": ["Overpotential drops 64 mV at 10 mA cm-2"], "speaker_notes": "Let us inspect our benchmark polarization curve showing clear activity gain over standard oxide.", "sources": [{"source_id": "P", "location": "S1", "evidence": "lowers overpotential by 64 mV"}]},
                    {"slide_no": 2, "section": "Limitations", "duration_min": 1.5, "action_title": "Alkaline stability reaches 120 h; acid untested", "key_claim": "120 h stability in 1 M KOH", "evidence_strength": "direct", "bullets": ["120 h in 1 M KOH", "Acidic medium not yet tested"], "speaker_notes": "Before concluding, we highlight scope boundaries: long-term testing was solely alkaline, motivating future acid validation.", "sources": [{"source_id": "P", "location": "S2", "evidence": "120 h in 1 M KOH"}]},
                    {"slide_no": 3, "section": "Backup", "is_backup": True, "duration_min": 0.0, "action_title": "Backup protocol details", "key_claim": "KOH electrolyte", "evidence_strength": "background", "bullets": ["1 M KOH"], "speaker_notes": "Show only if asked about electrolyte.", "sources": [{"source_id": "P", "location": "S2", "evidence": "1 M KOH"}]},
                ],
                "qa_prep": [
                    {"q_id": "Q1", "category": "limitations", "question": "Does it survive acid?", "answer_points": ["Not tested in supplied paper."], "ref_slide_no": 2, "backup_slide_no": 3, "source_id": "P", "location": "S2"},
                    {"q_id": "Q2", "category": "data", "question": "At what current density?", "answer_points": ["10 mA cm-2."], "ref_slide_no": 1, "backup_slide_no": None, "source_id": "P", "location": "S1"},
                ],
            }
            cg.write_json_lf(wrk / "deck.json", spec)
            cg.write_text_lf(wrk / "ans.md", "2 main slides + 1 backup slide aligned to 3 min defense slot.")
            pb = _run("build", "--spec", str(wrk / "deck.json"), "--answer-file", str(wrk / "ans.md"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-render")
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["result"]["quality_scorecard"]["evidence_grounding_rate"], 1.0)
            self.assertTrue((out / "slide-evidence-map.csv").is_file())
            self.assertTrue((out / "speaker-notes.md").is_file())
            self.assertTrue((out / "qa-prep.md").is_file())
            self.assertFalse((wrk / ".checkpoint_sha").exists())

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("5/5 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
