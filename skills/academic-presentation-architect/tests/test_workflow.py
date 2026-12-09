#!/usr/bin/env python3
"""Offline regression suite for academic-presentation-architect v2.0.0."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import pathlib
import struct
import subprocess
import tempfile
import unittest
import zipfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "deck_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import deck_engine as de


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def _write_tiny_png(path: pathlib.Path, w: int, h: int) -> None:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x20\x60\xb0" * w for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b""))


class TestAcademicPresentationArchitect(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["build"]):
            self.assertEqual(_run(*sub, "--help").returncode, 0)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_bilingual_bigram_jaccard_and_word_count(self):
        self.assertGreater(de._jaccard("我们的方法提升准确率15%", "我们的方法提升准确率15%"), 0.99)
        self.assertLess(de._jaccard("我们的方法提升准确率15%", "请看右侧折线图，在三个测试集上都观察到稳定增益，下面过渡到消融实验。"), 0.2)
        self.assertGreater(de._word_count_mixed("Hello world 测试"), 2)

    def test_ooxml_inspector_detects_bounds_and_overlap(self):
        emu = 914400
        with tempfile.TemporaryDirectory() as td:
            zp = pathlib.Path(td) / "t.pptx"
            sxml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<p:cSld><p:spTree>'
                f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="RightEdge"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(8*emu)}" y="{int(1*emu)}"/><a:ext cx="{int(4*emu)}" cy="{int(2*emu)}"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>OOB</a:t></a:r></a:p></p:txBody></p:sp>'
                f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="Stack"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(8.1*emu)}" y="{int(1.1*emu)}"/><a:ext cx="{int(1.5*emu)}" cy="{int(1.5*emu)}"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>Overlap</a:t></a:r></a:p></p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:sld>'
            )
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("ppt/presentation.xml", f"<p:presentation xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'><p:sldSz cx='{10*emu}' cy='{int(7.5*emu)}'/></p:presentation>")
                zf.writestr("ppt/slides/slide1.xml", sxml)
            info = de.inspect_pptx_ooxml(zp)
            self.assertEqual(info["slide_size_in"], [10.0, 7.5])
            self.assertEqual(len(info["oob_issues"]), 1)
            self.assertEqual(len(info["overlap_issues"]), 1)

    def test_12_point_audit_catches_generic_title_overclaim_and_numeric_drift(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_json_lf(inp / "case.json", {"case_id": "AUD-12"})
            cg.write_json_lf(inp / "src.json", {"paragraphs": [
                {"paragraph_id": "P1", "text": "Measured yield reached 81.4% under catalyst B."},
                {"paragraph_id": "P2", "text": "Control baseline achieved 52.0% yield."},
            ]})
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            cg.write_json_lf(wrk / "spec.json", {
                "case_id": "AUD-12", "output_stem": "aud",
                "presentation_meta": {"title": "T", "audience_type": "conference_talk", "target_slide_count": 2, "target_duration_min": 5.0},
                "slides": [{
                    "slide_no": 1, "section": "Results", "duration_min": 2.0,
                    "action_title": "实验结果", "key_claim": "确凿证明产率达到 94.7%",
                    "evidence_strength": "tentative", "bullets": ["产率 94.7%"],
                    "speaker_notes": "这里口语介绍背景与对照组差异，引导听众查看表格。",
                    "sources": [{"source_id": "S", "location": "P1", "evidence": "Control baseline achieved 52.0% yield."}],
                }],
                "qa_prep": [],
            })
            self.assertEqual(_run("build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-render").returncode, 0)
            val = cg.read_json_strict(out / "validation.json")
            wtxt = "\n".join(val["warnings"])
            for tag in ("A1 slide_count", "A2 pacing", "A7 slide 1", "A8 qa_prep", "A9 slide 1", "A10 slide 1", "A11 slide 1"):
                self.assertIn(tag, wtxt)

    def test_jats_xml_and_nested_json_ingestion(self):
        with tempfile.TemporaryDirectory() as td:
            inp = pathlib.Path(td)
            cg.write_text_lf(
                inp / "paper.xml",
                '<?xml version="1.0" encoding="UTF-8"?><article><body><p id="xp1">Primary finding shows 12.5% gain across cohorts.</p>'
                '<table-wrap id="xt1"><table><tr><th>Metric</th><th>0.88</th></tr></table></table-wrap>'
                '</body><back><ref-list><ref><p>Ignore bibliography text here.</p></ref></ref-list></back></article>',
            )
            units, fails = de._collect_text_units(inp)
            self.assertEqual(fails, [])
            ids = {u["paragraph_id"] for u in units}
            self.assertIn("xp1", ids)
            self.assertIn("xt1", ids)
            self.assertFalse(any("Ignore bibliography" in u["text"] for u in units))

    def test_dynamic_4_3_template_portrait_image_table_and_adapt_trim(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            img_p = inp / "tall_fig.png"
            _write_tiny_png(img_p, 80, 240)  # 1:3 tall portrait figure!
            self.assertEqual(de._read_image_size(img_p), (80, 240))
            cg.write_json_lf(inp / "case.json", {"case_id": "T43"})
            cg.write_json_lf(inp / "p.json", {"paragraphs": [{"paragraph_id": "P1", "text": "Retention was 94.2% at 20 cycles."}]})

            pptx_mod = cg.try_import_optional("pptx")
            start_pptx = None
            if pptx_mod is not None:
                from pptx import Presentation  # type: ignore
                from pptx.util import Inches  # type: ignore
                prs = Presentation()
                prs.slide_width = Inches(10.0)
                prs.slide_height = Inches(7.5)
                for k in range(4):
                    sl = prs.slides.add_slide(prs.slide_layouts[1])
                    sl.shapes.title.text = f"Old Slide {k+1}"
                    sl.placeholders[1].text = "Old legacy body text to replace"
                start_pptx = inp / "starting_4_3.pptx"
                prs.save(str(start_pptx))

            spec = {
                "case_id": "T43", "output_stem": "adapted",
                "template_pptx": str(start_pptx) if start_pptx else None,
                "edit_mode": "adapt_existing" if start_pptx else "from_scratch",
                "trim_extra_slides": True,
                "presentation_meta": {"title": "4:3 Test", "audience_type": "conference_talk", "target_slide_count": 2, "target_duration_min": 4.0},
                "slides": [
                    {
                        "slide_no": 1, "section": "Results", "duration_min": 2.0,
                        "action_title": "Coating retains 94.2% permeability across 20 cycles",
                        "key_claim": "Retention stays at 94.2%.",
                        "evidence_strength": "direct",
                        "bullets": ["94.2% retention at 20 cycles."],
                        "figure_refs": ["tall_fig.png"], "figure_caption": "Fig 1. Tall portrait demo",
                        "kpi_callouts": [{"label": "Retention", "value": "94.2%"}, {"label": "Cycles", "value": "20"}],
                        "speaker_notes": "Walk through the portrait figure on the right and highlight sustained flux.",
                        "sources": [{"source_id": "P", "location": "P1", "evidence": "Retention was 94.2% at 20 cycles."}],
                    },
                    {
                        "slide_no": 2, "section": "Comparison", "duration_min": 2.0,
                        "action_title": "Coated membrane outperforms uncoated baseline table",
                        "key_claim": "Higher durability across metrics.",
                        "evidence_strength": "direct",
                        "table": {"headers": ["Variant", "Retention"], "rows": [["Coated", "94.2%"], ["Bare", "65.5%"]]},
                        "bullets": ["Consistent gain with low variance."],
                        "speaker_notes": "Compare the two rows in detail and transition to limitations.",
                        "sources": [{"source_id": "P", "location": "P1", "evidence": "Retention was 94.2%"}],
                    },
                ],
                "qa_prep": [
                    {"q_id": "Q1", "category": "methods", "question": "q1", "answer_points": ["a1"]},
                    {"q_id": "Q2", "category": "controls", "question": "q2", "answer_points": ["a2"]},
                    {"q_id": "Q3", "category": "limits", "question": "q3", "answer_points": ["a3"]},
                ],
            }
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            cg.write_json_lf(wrk / "spec.json", spec)
            pb = _run("build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-render")
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            val = cg.read_json_strict(out / "validation.json")
            if pptx_mod is not None:
                info = de.inspect_pptx_ooxml(out / "adapted.pptx")
                self.assertEqual(info["slide_count"], 2)  # Trimmed 4 -> 2!
                self.assertEqual(info["slide_size_in"], [10.0, 7.5])
                self.assertEqual(info["oob_issues"], [], f"OOB on 4:3: {info['oob_issues']}")
                self.assertEqual(info["overlap_issues"], [], f"Overlaps on 4:3: {info['overlap_issues']}")
            else:
                self.assertTrue((out / "adapted-preview.html").is_file())
            self.assertTrue(val["valid"])

    def test_minimal_demo_fixture_runs_end_to_end(self):
        demo = ROOT / "examples" / "minimal-demo"
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            wrk, out = b / "wk", b / "out"
            self.assertEqual(_run("init", "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertEqual(_run("build", "--spec", str(wrk / "deck-spec.starter.json"), "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out), "--no-render").returncode, 0)
            self.assertTrue((out / "content-selection-matrix.csv").is_file())
            self.assertTrue((out / "slide-evidence-map.csv").is_file())
            self.assertTrue((out / "presentation-preview.html").is_file())

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("7/7 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
