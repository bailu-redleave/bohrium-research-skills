#!/usr/bin/env python3
from __future__ import annotations
import sys; sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

MVP = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "reader_client_mvp.py"

class TestReaderClientMvpV2(unittest.TestCase):
    def test_reader_html_page_map_and_annotations_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            inp, out = d / "input", d / "output"
            inp.mkdir()
            sp, idx = d / "spec.json", d / "idx.json"
            idx.write_text(json.dumps({"paper_id": "P1", "paragraphs": [{"paragraph_id": "P1-01", "section": "Results", "text": "Efficiency reached 24.3%."}]}), encoding="utf-8")
            sp.write_text(json.dumps({"case_id": "RC-01", "answers": [{"question_id": "Q1", "status": "answered", "claims": [{"kind": "reported", "text": "24.3% efficiency", "evidence": [{"paragraph_id": "P1-01", "quote": "Efficiency reached 24.3%."}]}]}]}), encoding="utf-8")
            r = subprocess.run([sys.executable, str(MVP), "--spec", str(sp), "--index", str(idx), "--input", str(inp), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("jumpTo('P1-01')", (out / "reader-client.html").read_text(encoding="utf-8"))
            self.assertTrue((out / "annotations-vault.json").is_file())
            self.assertTrue((out / "page-map.json").is_file())

if __name__ == "__main__":
    unittest.main()
