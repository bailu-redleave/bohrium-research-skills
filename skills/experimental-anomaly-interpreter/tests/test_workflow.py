#!/usr/bin/env python3
"""End-to-end verification tests (including real multi-sheet OOXML .xlsx parsing) for experimental-anomaly-interpreter."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import zipfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "anomaly_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _write_minimal_xlsx(path: pathlib.Path) -> None:
    """Create a real valid 2-sheet OOXML .xlsx workbook using pure stdlib zipfile."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
        zf.writestr("xl/sharedStrings.xml", '<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Sample</t></si><si><t>Assay_mg</t></si><si><t>B1</t></si><si><t>B2</t></si><si><t>B3</t></si><si><t>B4</t></si><si><t>B5</t></si></sst>')
        zf.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Assay_Main" sheetId="1" r:id="rId1"/><sheet name="Notes_Meta" sheetId="2" r:id="rId2"/></sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>')
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>100.1</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>100.4</v></c></row>'
            '<row r="4"><c r="A4" t="s"><v>4</v></c><c r="B4"><v>99.8</v></c></row>'
            '<row r="5"><c r="A5" t="s"><v>5</v></c><c r="B5"><v>100.2</v></c></row>'
            '<row r="6"><c r="A6" t="s"><v>6</v></c><c r="B6"><v>145.0</v></c></row>'
            '</sheetData></worksheet>',
        )
        zf.writestr(
            "xl/worksheets/sheet2.xml",
            '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>Note</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>Synthetic multi-sheet workbook test</t></is></c></row>'
            '</sheetData></worksheet>',
        )


class TestExperimentalAnomalyInterpreter(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_xlsx_matlab_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)

            # Generate real multi-sheet .xlsx, MATLAB .m script, and unreadable empty file inside temp input
            _write_minimal_xlsx(in_dir / "cefixime_assay_demo.xlsx")
            (in_dir / "plot_traces.m").write_text("% MATLAB helper\nload('traces.mat');\n", encoding="utf-8")
            (in_dir / "empty_trace.csv").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            sp_prof = json.loads((work / "statistical-profile.json").read_text(encoding="utf-8"))
            self.assertEqual(len(sp_prof["xlsx_profiles"]), 1)
            self.assertEqual(sp_prof["xlsx_profiles"][0]["sheet_count"], 2)
            sheet0_stats = sp_prof["xlsx_profiles"][0]["sheets"][0]["numeric_stats"]["Assay_mg"]
            self.assertEqual(sheet0_stats["iqr_outlier_count"], 1)

            ans_p = work / "answer.md"
            ans_p.write_text("No fabricated wet measurements, unmeasured replicates, or unproven causal claims are made.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_ANOMALY_INTERP_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Grounded strictly in provided files.",
                "executive_summary": "Localized S08 (62.4 N on CH2) and Assay_Main B5 (145.0 mg) outliers with ranked causes and executable checks.",
                "trends": [{"trend_id": "TR01", "metric": "peak_load_n", "direction_and_magnitude": "CH1 stable 30.8-31.6 N.", "interval_and_control": "Batch A vs B", "source_ref": "bending_summary.csv"}],
                "anomalies": [
                    {"anomaly_id": "AN01", "source_rel": "bending_summary.csv", "location_dimension": "Batch B / CH2 / S08", "observed_value": "62.4 N", "threshold_or_baseline": "1.5x IQR upper fence", "deviation_description": "2.0x CH1 median."},
                    {"anomaly_id": "AN02", "source_rel": "cefixime_assay_demo.xlsx", "location_dimension": "Sheet Assay_Main / Sample B5", "observed_value": "145.0 mg", "threshold_or_baseline": "IQR fence around 100.1 mg", "deviation_description": "+44.9pct above median."},
                ],
                "candidate_causes": [
                    {"rank": 1, "hypothesis": "CH2 2x gain offset", "supporting_evidence": ["Isolated to CH2"], "excluding_or_weakening_evidence": ["Gain log omitted"], "correlation_vs_causation_note": "Correlational until CH2 gain checked."},
                    {"rank": 2, "hypothesis": "Specimen loading/dilution error", "supporting_evidence": ["Explains single-sample spikes"], "excluding_or_weakening_evidence": ["Nominal table values normal"], "correlation_vs_causation_note": "Needs physical/dilution log audit."},
                ],
                "verification_steps": [{"step_id": "VS01", "target_file_or_log": "equipment_log.md & CH2 calibration table", "actionable_check": "Compare CH2 gain factor vs CH1 on 2025-02-10.", "expected_outcome": "Confirm or reject 2x offset."}],
                "followup_experiments": [{"exp_id": "FE01", "target_cause_or_gap": "CH2 gain factor", "proposed_change": "Run 3 reference bar replicates on CH1 and CH2.", "readout_criterion": "Ratio within 1.00 +- 0.02."}],
                "source_ambiguities": ["CH2 gain-multiplier setting omitted in equipment_log.md."],
                "evidence_quotes": [{"source_rel": "equipment_log.md", "verbatim_quote": "CH2 gain-multiplier setting was not logged on the run sheet"}],
                "exceptions": [{"source_rel": "empty_trace.csv", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Observational analysis only."],
                "change_log": ["Ran E2E multi-sheet XLSX & anomaly interpretation test."],
                "contract_fields": {},
            }
            sp = work / "anomaly-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_anomaly_audit.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
