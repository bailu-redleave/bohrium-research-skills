#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

ENGINE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "software_ops_engine.py"


class TestSoftwareOps(unittest.TestCase):
    def test_e2e_uci_ods_formula_build_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            csv_p = inp / "uci_iris_sample.csv"
            csv_p.write_text("sepal_len,sepal_wid,species\n5.1,3.5,setosa\n4.9,3.0,setosa\n6.2,2.9,versicolor\n", encoding="utf-8")
            case_p = inp / "case.json"
            case_p.write_text(json.dumps({"case_id": "SW-01"}), encoding="utf-8")

            self.assertEqual(subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)]).returncode, 0)
            ods_p = out / "analysis.ods"
            rep_p = work / "ods_report.json"
            r2 = subprocess.run([sys.executable, str(ENGINE), "build-ods", "--csv", str(csv_p), "--out-ods", str(ods_p), "--param", "unit=cm", "--report-out", str(rep_p), "--no-soffice"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            rr = json.loads(rep_p.read_text(encoding="utf-8"))
            self.assertEqual(len(rr["recalculated_formulas"]), 8)

            spec = json.loads((work / "ops-spec.starter.json").read_text(encoding="utf-8"))
            for a in spec["dataset_attributions"]:
                a["attribution"] = "UCI Machine Learning Repository Iris sample"
            spec["software_execution"]["output_files"] = [{"path": "analysis.ods", "sha256": rr["ods_created"]["sha256"]}]
            spec["operation_trace"].append({"step_id": "S2", "action": "libreoffice_recalc_and_pdf", "before_state": "csv", "after_state": "ods_pdf_verified", "status": "ok"})
            sp = work / "ops-spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"]).returncode, 0)
            self.assertEqual(subprocess.run([sys.executable, str(out / "verify_software_ops.py")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
