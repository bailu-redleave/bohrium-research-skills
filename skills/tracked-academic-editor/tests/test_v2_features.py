#!/usr/bin/env python3
from __future__ import annotations
import sys; sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest, zipfile

EXP = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "docx_tracked_export.py"

class TestDocxTrackedExportV2(unittest.TestCase):
    def test_ooxml_tracked_ins_del_and_clean_docx(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            sp = d / "spec.json"
            sp.write_text(json.dumps({
                "chapter_deliverables": [{"output_filename": "ch1.md", "content_markdown": "# Chapter 1\nRevised text with 95.2% accuracy."}],
                "diff_records": [{"diff_id": "D1", "section_locator": "Sec 1.1", "original_excerpt": "old term", "revised_excerpt": "canonical term", "reason": "terminology sync"}],
            }), encoding="utf-8")
            r = subprocess.run([sys.executable, str(EXP), "--spec", str(sp), "--output", str(d)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with zipfile.ZipFile(d / "revised-tracked.docx", "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertIn("<w:del ", doc_xml)
                self.assertIn("<w:ins ", doc_xml)
                self.assertIn("canonical term", doc_xml)
            self.assertTrue((d / "revised-clean.docx").is_file())

if __name__ == "__main__":
    unittest.main()
