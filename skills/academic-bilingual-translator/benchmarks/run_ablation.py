#!/usr/bin/env python3
"""Six deterministic ablation probes for academic-bilingual-translator (v1.0.1)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "translation_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_ACADEMIC_TRANSLATION_SYNTHETIC_01",
        "status": "answered",
        "translation_direction": "en->zh",
        "scope_boundary": "Faithful EN->ZH academic translation bounded strictly by source_manuscript.md.",
        "executive_summary": "Translated 3 units from English to Chinese with locked terminology (pyroptosis -> 细胞焦亡), exact numeric/operator/unit/sci-token preservation, and faithful epistemic hedging.",
        "terminology_glossary": [
            {
                "source_term": "pyroptosis",
                "locked_translation": "细胞焦亡",
                "abbreviation": "",
                "forbidden_variants": ["细胞烈解", "热性细胞死亡"],
                "discipline_note": "Standard Chinese biomedical term.",
            },
            {
                "source_term": "inflammasome",
                "locked_translation": "炎症小体",
                "abbreviation": "",
                "forbidden_variants": ["发炎体"],
                "discipline_note": "Standard immunology translation.",
            },
        ],
        "aligned_units": [
            {
                "unit_id": "source_manuscript_U001",
                "source_rel": "source_manuscript.md",
                "unit_type": "heading",
                "source_text": "# Pyroptosis Signaling Under Fine Particulate Exposure",
                "translated_text": "# 细颗粒物暴露下的细胞焦亡信号通路",
                "preserve_numeric_check": True,
                "notes": "Locked pyroptosis -> 细胞焦亡.",
            },
            {
                "unit_id": "source_manuscript_U002",
                "source_rel": "source_manuscript.md",
                "unit_type": "body_paragraph",
                "source_text": "As shown in Fig. 2a, exposure to PM2.5 at 10.50 mg/kg significantly elevated IL-6 levels (p < 0.05) compared with the control group [1].",
                "translated_text": "如图 2a 所示，与对照组相比，10.50 mg/kg 的 PM2.5 暴露显著升高了 IL-6 水平（p < 0.05）[1]。",
                "preserve_numeric_check": True,
                "notes": "Preserved 10.50, mg/kg, PM2.5, IL-6, p < 0.05, Fig. 2a -> 图 2a, [1].",
            },
            {
                "unit_id": "source_manuscript_U003",
                "source_rel": "source_manuscript.md",
                "unit_type": "body_paragraph",
                "source_text": "These preliminary findings may suggest an association between CO2 co-exposure and inflammasome activation rather than direct causation.",
                "translated_text": "这些初步结果提示，CO₂ 联合暴露可能与炎症小体激活存在相关性，但并不构成直接因果关系。",
                "preserve_numeric_check": True,
                "notes": "Preserved preliminary hedge and CO2 -> CO₂ normalization.",
            },
        ],
        "translator_notes": [
            {"unit_id": "source_manuscript_U003", "note": "Preserved cautious hedge 'may suggest' as '提示...可能' rather than causal assertion."}
        ],
        "exceptions": [],
        "uncertainties": ["Reference [1] full bibliography entry was not included in source_manuscript.md."],
        "change_log": ["Translated and verified 3 synthetic bilingual units."],
        "contract_fields": {},
    }


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    return in_dir, work, out, _baseline_spec()


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "translation-spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    r = _cli([
        "build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"),
        "--input", str(in_dir), "--index", str(work / "material-index.json"),
        "--work", str(work), "--output", str(out), "--strict",
    ])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # Probe 1: Forbidden term variant leak
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][0]["translated_text"] = "# 细颗粒物暴露下的细胞烈解信号通路"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_forbidden_term_variant", rc != 0 and val["checks"]["terminology_locking"] == "WARN"))

    # Probe 2: Significant-digit rounding (10.50 -> 10.5)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][1]["translated_text"] = spec["aligned_units"][1]["translated_text"].replace("10.50", "10.5")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_sigfig_rounding", rc != 0 and val["checks"]["numeric_sigfig_fidelity"] == "WARN"))

    # Probe 3: Compound-unit denominator mutation (mg/kg -> mg/L)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][1]["translated_text"] = spec["aligned_units"][1]["translated_text"].replace("mg/kg", "mg/L")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_compound_unit_mutation", rc != 0 and val["checks"]["operator_scitoken_compound_unit_fidelity"] == "WARN"))

    # Probe 4: Sci-token drift (PM2.5 -> PM10)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][1]["translated_text"] = spec["aligned_units"][1]["translated_text"].replace("PM2.5", "PM10")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_sci_token_drift", rc != 0 and val["checks"]["operator_scitoken_compound_unit_fidelity"] == "WARN"))

    # Probe 5: Cross-reference drift (图 2a -> 图 2b)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][1]["translated_text"] = spec["aligned_units"][1]["translated_text"].replace("图 2a", "图 2b")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_crossref_drift", rc != 0 and val["checks"]["crossref_and_citation_fidelity"] == "WARN"))

    # Probe 6: Hedge escalation (may suggest -> 确凿证明)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["aligned_units"][2]["translated_text"] = "这些初步结果确凿证明 CO₂ 联合暴露导致炎症小体激活。"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_hedge_escalation", rc != 0 and val["checks"]["hedge_and_claim_strength_fidelity"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
