#!/usr/bin/env python3
"""v2.0 tests for shared PPT engine: structured speaker notes + pacing staging numbers,
omitted_items & backup_qa export, fixfit overflow shrinking, and output_contract pptx filename alignment."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "ppt_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import evidence
import native_deck


class TestPptV2Features(unittest.TestCase):
    def test_structured_notes_and_staging_numbers_do_not_false_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())
            # Override case.json with custom pptx output filename contract
            (inp / "sample-case.json").write_text(
                json.dumps({
                    "case_id": "PPT_V2_CONTRACT",
                    "output_contract": {"deck": {"type": "path", "value": "custom-talk.pptx"}},
                }),
                encoding="utf-8",
            )
            r1 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "sample-case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {
                "case_id": "PPT_V2_CONTRACT",
                "mode": "from_template",
                "deck_title": "Catalyst-Free Upcycling",
                "audience": "Chemistry symposium",
                "time_budget_minutes": 4,
                "slide_count_target": 1,
                "slides": [
                    {
                        "slide_number": 1,
                        "layout_index": 0,
                        "narrative_role": "headline_result",
                        "title": "91.4% Recovery Exceeds 72.0% Baseline",
                        "bullets": ["Achieves 91.4% monomer recovery (SD = 1.8%) vs 72.0% pyrolysis."],
                        "seconds": 175,
                        "speaker_notes": {
                            "transition": "Open Slide 1 within 30 seconds by framing the energy challenge.",
                            "emphasis": "Contrast 91.4% against 72.0% conventional pyrolysis.",
                            "backup": "Step 2 details reactor bounds if asked.",
                        },
                        "source_anchors": [
                            {"source_rel": "demo_paper.md", "locator": "Abstract", "quote": "achieving 91.4% monomer recovery (SD = 1.8%) compared with 72.0% for conventional pyrolysis."}
                        ],
                        "uncertainty_note": "Bench-scale 50 mL batch limit.",
                    }
                ],
                "omitted_items": ["Supplementary sensitivity table omitted for 4-minute budget."],
                "backup_qa": [
                    {"question": "How does solvent purity confound yield?", "answer": "All 64 batches used controlled reagent-grade solvent."},
                    {"question": "Does this generalize beyond 50 mL?", "answer": "Pilot scale-up was explicitly untested."},
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [
                    sys.executable, "-B", str(ENGINE), "build",
                    "--spec", str(sp), "--case", str(inp / "sample-case.json"),
                    "--input", str(inp), "--index", str(work / "material-index.json"),
                    "--work", str(work), "--output", str(out), "--strict", "--no-preview",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertTrue((out / "custom-talk.pptx").is_file())
            notes_md = (out / "speaker-notes.md").read_text(encoding="utf-8")
            self.assertIn("Deliberately Omitted Material", notes_md)
            self.assertIn("Backup Q&A", notes_md)
            self.assertIn("Transition:", notes_md)
            pa = json.loads((out / "page-audit.json").read_text(encoding="utf-8"))
            self.assertEqual(pa["pacing"]["usable_seconds"], 180.0)
            rv = subprocess.run([sys.executable, "-B", str(out / "verify_pptx_deck.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

    def test_fixfit_shrinks_overflow_runs_respecting_floor(self):
        try:
            import contextlib
            with contextlib.redirect_stdout(sys.stderr):
                from pptx import Presentation
                from pptx.util import Inches, Pt
        except ImportError as exc:
            raise RuntimeError(f"python-pptx required: {exc}") from exc
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "deck.pptx"
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[5])
            tb = sl.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(8.0), Inches(2.0))
            para = tb.text_frame.paragraphs[0]
            run = para.add_run()
            run.text = "Dense scientific bullet " * 12
            run.font.size = Pt(24)
            prs.save(str(p))
            rep = native_deck.fixfit_slides(p, [1], pass_idx=1)
            self.assertEqual(len(rep), 1)
            prs2 = Presentation(str(p))
            new_pt = prs2.slides[0].shapes[-1].text_frame.paragraphs[0].runs[0].font.size.pt
            self.assertLess(new_pt, 24.0)
            self.assertGreaterEqual(new_pt, 12.0)

    def test_notes_jaccard_flags_parroting(self):
        bullets = ["Monomer recovery reached 91.4 percent across sixty four laboratory batches"]
        self.assertGreater(evidence.notes_jaccard(bullets, bullets[0]), 0.9)
        self.assertLess(evidence.notes_jaccard(bullets, "Explain why catalyst-free heating avoids toxic waste."), 0.3)


if __name__ == "__main__":
    unittest.main()
