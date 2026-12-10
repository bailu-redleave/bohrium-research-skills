#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, sqlite3, subprocess, tempfile, unittest

ENGINE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "zotero_sdk_engine.py"


class TestZoteroAgent(unittest.TestCase):
    def test_e2e_ris_sqlite_readonly_and_image_only_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()

            db_p = inp / "zotero.sqlite"
            c = sqlite3.connect(str(db_p))
            c.execute("CREATE TABLE items (itemID INTEGER PRIMARY KEY, key TEXT)")
            c.execute("INSERT INTO items VALUES (1, 'ABCD1234')")
            c.commit(); c.close()

            (inp / "refs.ris").write_text("TY  - JOUR\nTI  - Perovskite Stability\nAU  - Lin, A.\nPY  - 2025\nDO  - 10.1000/perov\nER  -\n", encoding="utf-8")
            (inp / "patent_scan.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<< /Subtype /Image >>endobj\n%%EOF\n")
            case_p = inp / "case.json"
            case_p.write_text(json.dumps({"case_id": "C03-readonly", "access_mode": "readonly"}), encoding="utf-8")

            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertTrue(idx["readonly_policy_detected"])
            self.assertEqual(len(idx["ris_records"]), 1)
            self.assertTrue(any(p["is_image_only"] for p in idx["pdf_checks"]))

            spec = json.loads((work / "zotero-spec.starter.json").read_text(encoding="utf-8"))
            spec["library_qa_answers"] = [{"question": "What is item 1?", "item_key": "ABCD1234", "quote": "Perovskite Stability"}]
            spec["operation_trace"].append({"step_id": "S2", "action": "enforce_readonly_and_flag_image_patent", "after_state": "sha256_unchanged", "status": "ok"})
            sp = work / "zotero-spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(subprocess.run([sys.executable, str(out / "verify_zotero_agent.py")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
