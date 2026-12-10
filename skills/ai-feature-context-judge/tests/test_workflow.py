#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest, zipfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "docx_candidate_judge.py"

def _make_demo_docx(path: pathlib.Path):
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:commentRangeStart w:id="1"/><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>里程碑式突破</w:t></w:r><w:commentRangeEnd w:id="1"/></w:p>'
        '<w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>其一，记录温度；其二，记录时长。</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:comment w:id="1" w:author="Editor"><w:p><w:r><w:t>C01-1 疑似夸张强调语</w:t></w:r></w:p></w:comment>'
        '</w:comments>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
        zf.writestr("word/comments.xml", comments_xml.encode("utf-8"))

class TestContextJudge(unittest.TestCase):
    def test_docx_comments_groups_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            _make_demo_docx(inp / "C01_case.docx")
            (inp / "input.json").write_text(json.dumps({
                "case_id": "C01",
                "candidate_groups": [{"id": "C01-8", "members": ["其一，", "其二，"]}],
            }, ensure_ascii=False), encoding="utf-8")
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            inv = json.loads((work / "candidates-inventory.json").read_text(encoding="utf-8"))
            self.assertIn("C01-1", inv["detected_candidate_ids"])
            self.assertIn("C01-8", inv["detected_candidate_ids"])
            self.assertEqual(len(inv["docx_records"][0]["comments"]), 1)

            spec = {
                "case_id": "C01",
                "expected_candidate_ids": ["C01-1", "C01-8"],
                "judgments": [
                    {"candidate_id": "C01-1", "observed_feature": "夸大强调", "verdict": "应修改", "contextual_function": "无信息修辞包装", "traceable_evidence": "里程碑式突破", "handling_direction": "改为具体数据陈述", "is_grouped_candidate": False},
                    {"candidate_id": "C01-8", "observed_feature": "段内序数枚举", "verdict": "应保留", "contextual_function": "交代实验记录步骤", "traceable_evidence": "其一，记录温度；其二，记录时长。", "handling_direction": "保留原序数", "is_grouped_candidate": True},
                ],
                "uncertainties": [],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "input.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_context_judgment.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
