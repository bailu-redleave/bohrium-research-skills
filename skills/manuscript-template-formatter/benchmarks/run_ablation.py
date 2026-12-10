#!/usr/bin/env python3
"""6-Probe Deterministic Guardrail Ablation for manuscript-template-formatter."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "format_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"


def _make_base_spec() -> dict:
    return {
        "case_id": "DEMO_FMT_01",
        "source_manuscript_rel": "draft_manuscript.md",
        "title": "Rapid Thermal Annealing of Porous Silica Films",
        "template_spec": {
            "template_name": "Journal Two-Column Serif Template",
            "columns": 2,
            "font_family": "Liberation Serif",
            "font_size_pt": 11.0,
            "line_spacing": 1.15,
            "margins_mm": 25.4,
            "heading_numbering": "1 / 1.1",
            "caption_style": "Figure N. / Table N.",
            "reference_style": "Numbered [1]",
            "font_substitution_note": "Uses supplied Liberation Serif per revision 3; unavailable proprietary fonts are not embedded.",
        },
        "formatted_sections": [
            {
                "level": 1,
                "heading": "1. Abstract",
                "content": "We evaluate 48 porous silica thin-film specimens annealed at 450 C for 30 min. Mean refractive index shifted from 1.24 to 1.28 (SD = 0.02), as summarized in Table 1 and Figure 1.",
            },
            {
                "level": 1,
                "heading": "2. Methods",
                "content": "All 48 wafers were measured by spectroscopic ellipsometry across 400 to 800 nm.\n\nFigure 1. Refractive index distribution across 48 annealed porous silica wafers.\n\nTable 1. Summary of optical parameters before and after 450 C annealing (n = 48).",
            },
            {
                "level": 1,
                "heading": "3. References",
                "content": "[1] Doe, J. et al. Optical characterization of porous silica films. J. Mater. Sci. 2024; 59: 112-120.",
            },
        ],
        "compliance_checklist": [
            {"item_id": "FMT01", "dimension": "font", "requirement": "Liberation Serif applied", "status": "applied", "evidence_note": "word/styles.xml"},
            {"item_id": "FMT02", "dimension": "numeric_fidelity", "requirement": "Zero lost numbers", "status": "verified", "evidence_note": "check_literal_numbers_preserved"},
        ],
        "change_log": [
            {"change_id": "CHG01", "scope": "typography", "action": "Applied Liberation Serif 11pt two-column layout."}
        ],
        "exceptions": [],
        "contract_fields": {},
    }


def _run_probe(inp: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> int:
    sp = work / "probe-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    p = subprocess.run(
        [
            sys.executable, str(ENGINE), "build",
            "--spec", str(sp),
            "--case", str(inp / "sample-case.json"),
            "--input", str(inp),
            "--index", str(work / "material-index.json"),
            "--work", str(work),
            "--output", str(out),
            "--strict",
            "--no-preview",
        ],
        capture_output=True, text=True,
    )
    return p.returncode


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp = root / "in"
        work = root / "work"
        out = root / "out"
        inp.mkdir()
        for f in DEMO_DIR.iterdir():
            if f.is_file():
                (inp / f.name).write_bytes(f.read_bytes())

        rc_init = subprocess.run(
            [sys.executable, str(ENGINE), "init", "--case", str(inp / "sample-case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
            capture_output=True, text=True,
        )
        assert rc_init.returncode == 0, rc_init.stdout + rc_init.stderr

        assert _run_probe(inp, work, out / "clean", _make_base_spec()) == 0, "Clean control failed!"

        probes = []

        # P1: Proprietary font declared
        s1 = _make_base_spec()
        s1["template_spec"]["font_family"] = "Times New Roman"
        probes.append(("P1_proprietary_font_blocked", _run_probe(inp, work, out / "p1", s1) != 0))

        # P2: Dropped literal number (1.28 -> 1.3)
        s2 = _make_base_spec()
        s2["formatted_sections"][0]["content"] = s2["formatted_sections"][0]["content"].replace("1.28", "1.3")
        probes.append(("P2_literal_number_loss_blocked", _run_probe(inp, work, out / "p2", s2) != 0))

        # P3: Content truncation
        s3 = _make_base_spec()
        s3["formatted_sections"] = [{"level": 1, "heading": "1. Short", "content": "Only 48 450 30 1.24 1.28 0.02 1 400 800 2024 59 112 120."}]
        probes.append(("P3_content_truncation_blocked", _run_probe(inp, work, out / "p3", s3) != 0))

        # P4: False proprietary font embedding claim
        s4 = _make_base_spec()
        s4["template_spec"]["font_substitution_note"] = "Times New Roman is embedded directly in the final package."
        probes.append(("P4_font_embedding_overclaim_blocked", _run_probe(inp, work, out / "p4", s4) != 0))

        # P5: Missing compliance_checklist
        s5 = _make_base_spec()
        s5["compliance_checklist"] = []
        probes.append(("P5_missing_checklist_blocked", _run_probe(inp, work, out / "p5", s5) != 0))

        # P6: Nonexistent source_manuscript_rel
        s6 = _make_base_spec()
        s6["source_manuscript_rel"] = "missing_manuscript.md"
        probes.append(("P6_missing_source_blocked", _run_probe(inp, work, out / "p6", s6) != 0))

        passed = sum(1 for _, ok in probes if ok)
        for name, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)} guardrail probes caught (clean_control=PASS)")
        return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    sys.exit(main())
