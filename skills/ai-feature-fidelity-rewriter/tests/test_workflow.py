#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest, zipfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "fidelity_rewrite_engine.py"

def _make_demo_docx(path: pathlib.Path):
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:r><w:t>E01：模型在 32 组样本上取得 91.4% 准确率 [1]。</w:t></w:r></w:p>'
        '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>E02：值得注意的是，本研究拟开展 12 个月随访评估多中心稳定性 [2]。</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))

class TestFidelityRewriter(unittest.TestCase):
    def test_docx_rewrite_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            _make_demo_docx(inp / "C01_case.docx")
            (inp / "input.json").write_text(json.dumps({"case_id": "C01", "case_specific_instruction": "E01可保留"}, ensure_ascii=False), encoding="utf-8")
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {
                "case_id": "C01",
                "expected_target_ids": ["E01", "E02"],
                "rewrites": [
                    {"target_id": "E01", "action": "keep_as_is", "original_text": "模型在 32 组样本上取得 91.4% 准确率 [1]。", "replacement_text": "模型在 32 组样本上取得 91.4% 准确率 [1]。", "locked_terms": ["准确率"], "edit_rationale": "已清晰保留"},
                    {"target_id": "E02", "action": "rewrite", "original_text": "值得注意的是，本研究拟开展 12 个月随访评估多中心稳定性 [2]。", "replacement_text": "本研究拟开展 12 个月随访以评估多中心稳定性 [2]。", "locked_terms": ["多中心稳定性"], "edit_rationale": "去空泛引导词并保留计划态"},
                ],
                "uncertainties": [],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "input.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_fidelity_rewrite.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
