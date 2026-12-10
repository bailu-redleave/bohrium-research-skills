#!/usr/bin/env python3
"""Six deterministic ablation probes for research-output-adapter (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "adapter_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_OUTPUT_ADAPTER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Popular-science adaptation bounded strictly by source_abstract.md; preserves sample size, accuracy metrics, and single-clinic clinical caveat.",
        "executive_summary": "Adapted wearable PPG screening abstract into a plain-language summary (<200 words) preserving 1,240 adults, 14 days, 88.4% sensitivity, 92.1% specificity, expanded acronyms, and preliminary non-diagnostic caveats.",
        "audience_profile": {
            "target_audience": "general_public",
            "target_genre": "popular_science",
            "max_words": 200,
            "max_chars": 0,
            "register_notes": "Plain language with expanded acronyms and intact caveats.",
        },
        "retention_triage": [
            {"item_id": "RT1", "category": "must_keep", "content_summary": "Cohort size and accuracy metrics", "required_marker": "88.4%", "source_rel": "source_abstract.md"},
            {"item_id": "RT2", "category": "must_keep", "content_summary": "Non-diagnostic clinical limitation", "required_marker": "do not replace", "source_rel": "source_abstract.md"},
            {"item_id": "RT3", "category": "compressible", "content_summary": "Technical Holter instrumentation wording", "required_marker": "", "source_rel": "source_abstract.md"},
        ],
        "glossary_and_acronyms": [
            {"acronym": "PPG", "plain_explanation": "light-based pulse sensing", "forbidden_variants": ["miracle scanner"]},
            {"acronym": "ECG", "plain_explanation": "electrocardiogram", "forbidden_variants": []},
        ],
        "fact_anchors": [
            {
                "fact_id": "F1",
                "source_rel": "source_abstract.md",
                "source_quote": "1,240 adults monitored over 14 days, wrist photoplethysmography (PPG) alerts identified irregular rhythm episodes with 88.4% sensitivity and 92.1% specificity",
                "adapted_claim": "Among 1,240 adults tracked for 14 days, wrist PPG alerts spotted irregular rhythms with 88.4% sensitivity and 92.1% specificity.",
            }
        ],
        "adapted_markdown": (
            "# Can a Wrist Sensor Help Flag Overnight Heart Rhythm Changes?\n\n"
            "In a 14-day observational study of 1,240 adults from a single outpatient clinic, researchers tested wrist photoplethysmography (PPG, a light-based pulse sensing method) against a standard medical electrocardiogram (ECG). "
            "The wrist alerts flagged irregular heart rhythms with 88.4% sensitivity and 92.1% specificity.\n\n"
            "Importantly, these findings are preliminary and from one clinic only. Wearable PPG alerts do not replace clinical ECG diagnosis.\n"
        ),
        "adaptation_change_log": [
            {
                "change_id": "CH01",
                "source_rel": "source_abstract.md",
                "action": "expand_acronym",
                "rationale": "Explained PPG and ECG on first mention for general readers.",
                "source_excerpt": "wrist photoplethysmography (PPG) alerts ... against Holter ECG",
                "adapted_excerpt": "wrist photoplethysmography (PPG, a light-based pulse sensing method) against a standard medical electrocardiogram (ECG)",
            }
        ],
        "author_confirmations_required": [],
        "exceptions": [],
        "uncertainties": ["Single outpatient clinic cohort; generalizability to broader populations remains unverified."],
        "change_log": ["Ran synthetic popular-science adaptation fixture."],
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
    sp = work / "adaptation-spec.json"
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
    # Probe 1: Dropped must_keep caveat
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["adapted_markdown"] = spec["adapted_markdown"].replace("do not replace", "assist")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_dropped_must_keep", rc != 0 and val["checks"]["must_keep_evidence_retention"] == "WARN"))

    # Probe 2: Acronym PPG retained without plain explanation
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["adapted_markdown"] = spec["adapted_markdown"].replace("light-based pulse sensing", "wrist sensor")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_unexplained_acronym", rc != 0 and val["checks"]["acronym_expansion_and_terminology"] == "WARN"))

    # Probe 3: Word count exceeds max_words
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["audience_profile"]["max_words"] = 30
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_word_limit_exceeded", rc != 0 and val["checks"]["audience_genre_and_length_bounds"] == "WARN"))

    # Probe 4: Numeric drift in adapted claim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["fact_anchors"][0]["adapted_claim"] = spec["fact_anchors"][0]["adapted_claim"].replace("88.4%", "95.0%")
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_numeric_drift", rc != 0 and val["checks"]["fact_and_numeric_grounding"] == "WARN"))

    # Probe 5: Fabricated source quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["fact_anchors"][0]["source_quote"] = "10,000 patients achieved 99.9% sensitivity"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_fabricated_source_quote", rc != 0 and val["checks"]["fact_and_numeric_grounding"] == "WARN"))

    # Probe 6: Unnegated miracle-cure hype
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["adapted_markdown"] += "\nThis miracle cure is ready for immediate clinical deployment today.\n"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_hype_overclaim", rc != 0 and val["checks"]["no_hype_or_causal_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
