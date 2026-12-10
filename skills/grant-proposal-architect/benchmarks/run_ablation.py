#!/usr/bin/env python3
"""Deterministic 6-probe ablation suite for grant-proposal-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "grant_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _make_clean_spec() -> dict:
    return {
        "case_id": "DEMO_GRANT_PROPOSAL_001",
        "status": "answered",
        "scope_boundary": "Source-bound grant proposal draft aligned strictly to /input/case.json and /input/organizer-workorder.json; this is not a real funding agency official policy, Chen et al. (2024) belongs to external authors, and missing real-applicant evidence is explicitly flagged rather than fabricated.",
        "executive_summary": "Drafted a 7-element grant proposal targeting low-pressure (< 1 MPa) graded lithiophilic interlayers for LLZO solid-state batteries, with 1-to-1 Objective-Content-Route-KPI alignment, zero unverifiable buzzwords, strict attribution to external authors (Chen et al. 2024), and explicit applicant confirmation placeholders.",
        "seven_elements": {
            "rationale": "Solid-state Li-metal batteries employing garnet LLZO electrolytes suffer severe interfacial impedance from surface Li2CO3 passivation (412 ohm*cm^2 at 25 degC; Chen et al., 2024). While external work using 15 nm ALD ZnO interlayers reduced baseline ASR to 38 ohm*cm^2, symmetric cells still shorted above 1.2 mA/cm^2 after 180 cycles due to void accumulation without high stack pressure (> 5 MPa). Resolving high-rate void kinetics under practical stack pressure (< 1 MPa) is therefore directly required before garnet cells can scale.",
            "scientific_questions": [
                "SQ1: How does a compositionally graded Ag-ZnO interlayer alter Li-vacancy diffusion kinetics at the LLZO boundary under 0.5-1.0 MPa stack pressure?",
                "SQ2: What critical interlayer thickness and porosity window suppresses soft short-circuit propagation above 1.5 mA/cm^2?"
            ],
            "research_objectives": [
                {"objective_id": "OBJ_01", "statement": "Synthesize and characterize graded Ag-ZnO interlayers achieving baseline ASR <= 25 ohm*cm^2 at 25 degC and <= 1 MPa stack pressure."},
                {"objective_id": "OBJ_02", "statement": "Demonstrate symmetric Li|LLZO|Li cycling stability at >= 1.5 mA/cm^2 for >= 300 cycles without soft short-circuiting."}
            ],
            "research_content": [
                {"content_id": "CNT_01", "description": "Fabricate 3 graded Ag-ZnO interlayer thicknesses (10, 20, 30 nm) on acid-etched LLZO and quantify interfacial ASR via EIS."},
                {"content_id": "CNT_02", "description": "Conduct critical current density (CCD) stepping and 300-cycle stripping/plating tests with post-mortem cross-sectional SEM void mapping."}
            ],
            "innovation_points": [
                {
                    "innovation_id": "INN_01",
                    "prior_work_baseline": "Chen et al. (2024) uniform 15 nm ALD ZnO interlayer (38 ohm*cm^2 ASR; shorting above 1.2 mA/cm^2 at 180 cycles)",
                    "concrete_delta": "Replaces uniform ZnO with a dual-phase Ag-ZnO diffusion-graded buffer explicitly engineered to maintain void-free Li replenishment at >= 1.5 mA/cm^2 under <= 1 MPa stack pressure."
                }
            ],
            "technical_route": [
                {"step_id": "RT_01", "method": "HCl surface carbonate stripping followed by sequential magnetron-sputtered Ag-ZnO gradient deposition and EIS impedance mapping", "output": "ASR vs thickness calibration curve across 3 batches", "fallback": "If sputtered film cracks during annealing, switch to atomic-layer-deposited ZnO capped with 5 nm evaporated Ag"},
                {"step_id": "RT_02", "method": "Low-pressure (0.8 MPa) symmetric cell CCD protocol (0.2 to 2.5 mA/cm^2) and 300-cycle galvanostatic endurance with FIB-SEM void audit", "output": "CCD distribution and 300-cycle overpotential stability dataset", "fallback": "If voiding occurs above 1.8 mA/cm^2, elevate test temperature to 45 degC to isolate kinetic vs mechanical failure"}
            ],
            "research_foundation_and_feasibility": "External literature benchmark (Chen et al., 2024; external_author_source, completed) confirms that nanoscale ZnO interface modification lowers LLZO ASR by >10x, validating technical feasibility of nanoscale interlayer engineering. All proposed Ag-ZnO synthesis and low-pressure endurance tests (CNT_01, CNT_02) are strictly proposed work. Real applicant credentials, unpublished pilot curves, ALD/sputtering equipment access, and institutional safety approvals are absent from /input/ and are explicitly marked [APPLICANT_CONFIRM_REQUIRED]."
        },
        "alignment_matrix": [
            {
                "objective_id": "OBJ_01",
                "objective_summary": "Achieve ASR <= 25 ohm*cm^2 under <= 1 MPa stack pressure",
                "content_ids": ["CNT_01"],
                "route_step_ids": ["RT_01"],
                "kpi_or_deliverable": "EIS dataset across 3 interlayer thicknesses showing ASR <= 25 ohm*cm^2 (n=5 cells/group)",
                "risk_fallback": "Fallback to ALD ZnO + 5 nm evaporated Ag bilayer if sputtered film delaminates"
            },
            {
                "objective_id": "OBJ_02",
                "objective_summary": "Sustain >= 1.5 mA/cm^2 for >= 300 symmetric cycles without shorting",
                "content_ids": ["CNT_02"],
                "route_step_ids": ["RT_02"],
                "kpi_or_deliverable": "Symmetric cell cycling report (>= 300 cycles at 1.5 mA/cm^2, overpotential drift < 15pct) + FIB-SEM void area < 5pct",
                "risk_fallback": "Run 45 degC diagnostic control sweep to separate diffusion-limited voiding from dendrite penetration"
            }
        ],
        "foundation_and_claims": [
            {
                "claim_id": "CLM_01",
                "summary": "Untreated LLZO ASR = 412 ohm*cm^2; 15 nm ALD ZnO lowered ASR to 38 ohm*cm^2 but shorted above 1.2 mA/cm^2 after 180 cycles (Chen et al., 2024).",
                "completion_status": "completed",
                "attribution_owner": "external_author_source",
                "source_rel": "external_source_paper.md"
            },
            {
                "claim_id": "CLM_02",
                "summary": "Proposed graded Ag-ZnO interlayer fabrication and 300-cycle low-pressure testing.",
                "completion_status": "proposed",
                "attribution_owner": "applicant_provided",
                "source_rel": "organizer-workorder.json"
            },
            {
                "claim_id": "CLM_03",
                "summary": "Applicant prior publication record, laboratory ALD/sputtering access, and institutional ethics/EHS approval.",
                "completion_status": "missing_evidence",
                "attribution_owner": "missing_applicant_evidence",
                "source_rel": ""
            }
        ],
        "paragraph_traceability": [
            {
                "paragraph_id": "P_RAT_01",
                "element": "rationale",
                "source_rel": "external_source_paper.md",
                "locator": "Key Empirical Findings #1",
                "verbatim_quote": "Untreated Li7La3Zr2O12 (LLZO) pellets exhibited an interfacial area-specific resistance (ASR) of 412 ohm*cm^2 at 25 degC due to surface Li2CO3 passivation layers."
            },
            {
                "paragraph_id": "P_INN_01",
                "element": "innovation_points",
                "source_rel": "external_source_paper.md",
                "locator": "Key Empirical Findings #2",
                "verbatim_quote": "Atomic-layer-deposited (ALD) ZnO interlayers (15 nm) reduced interfacial ASR from 412 to 38 ohm*cm^2, yet symmetric cells still developed soft short-circuits above 1.2 mA/cm^2 after 180 cycles."
            }
        ],
        "applicant_confirmations_required": [
            "[APPLICANT_CONFIRM_REQUIRED] Supply verified applicant CV, prior publications, and team分工 (not present in /input/).",
            "[APPLICANT_CONFIRM_REQUIRED] Confirm institutional access to Ar glovebox, magnetron sputtering/ALD, and FIB-SEM instrumentation."
        ],
        "exceptions": [],
        "uncertainties": [
            "Real applicant track record and unpublished preliminary measurements are absent from /input/ and cannot be inferred from external literature."
        ],
        "change_log": [
            "Parsed organizer-workorder.json and drafted 7 aligned grant elements grounded in external_source_paper.md."
        ],
        "contract_fields": {}
    }


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="grant_arch_ablation_") as td:
        tmp = pathlib.Path(td)
        work = tmp / "work"
        out = tmp / "out"
        p_init = _run([
            sys.executable, str(ENGINE), "init",
            "--case", str(DEMO_DIR / "sample-case.json"),
            "--input", str(DEMO_DIR),
            "--work", str(work),
            "--output", str(out),
        ])
        if p_init.returncode != 0:
            print("INIT FAILED:", p_init.stdout, p_init.stderr)
            return 1

        clean = _make_clean_spec()
        spec_clean = work / "spec_clean.json"
        spec_clean.write_text(json.dumps(clean, indent=2), encoding="utf-8")
        p_base = _run([
            sys.executable, str(ENGINE), "build",
            "--spec", str(spec_clean),
            "--case", str(DEMO_DIR / "sample-case.json"),
            "--input", str(DEMO_DIR),
            "--index", str(work / "material-index.json"),
            "--work", str(work),
            "--output", str(out),
            "--strict",
        ])
        if p_base.returncode != 0:
            print("BASELINE FAILED:", p_base.stdout, p_base.stderr)
            return 1

        probes = [
            ("missing_foundation_element", "seven_elements_coverage", lambda s: s["seven_elements"].update({"research_foundation_and_feasibility": ""})),
            ("unmapped_objective_alignment", "cross_element_alignment", lambda s: s["alignment_matrix"].pop(1)),
            ("missing_applicant_marked_done", "completion_and_attribution_separation", lambda s: s["foundation_and_claims"][2].update({"completion_status": "completed"})),
            ("fabricated_source_quote", "three_level_quote_grounding", lambda s: s["paragraph_traceability"][0].update({"verbatim_quote": "Untreated LLZO achieved 2 ohm*cm^2 for 5000 cycles at 10 mA/cm^2."})),
            ("unnegated_hype_buzzword", "no_unverifiable_hype_guard", lambda s: s["seven_elements"]["innovation_points"][0].update({"concrete_delta": "Achieves world-leading performance that fills a global blank in solid-state batteries."})),
            ("unnegated_attribution_overclaim", "no_policy_or_attribution_overclaim", lambda s: s.update({"executive_summary": "Guided by an official NSFC policy document, the applicant authored the supplied external paper in 2024."})),
        ]

        passed = 0
        for name, check_key, mutator in probes:
            bad = copy.deepcopy(clean)
            mutator(bad)
            sp = work / f"spec_{name}.json"
            pout = tmp / f"out_{name}"
            sp.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            proc = _run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(sp),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(pout),
                "--strict",
            ])
            val = json.loads((pout / "validation.json").read_text(encoding="utf-8"))
            ok = (proc.returncode != 0) and (val["checks"].get(check_key) == "WARN")
            print(f"PROBE {name:30s} -> {'PASS' if ok else 'FAIL'} (rc={proc.returncode}, {check_key}={val['checks'].get(check_key)})")
            if ok:
                passed += 1

        print(f"ABLATION SUMMARY: {passed}/{len(probes)} PASS")
        return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
