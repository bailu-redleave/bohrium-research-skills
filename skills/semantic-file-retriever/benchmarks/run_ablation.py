#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for semantic-file-retriever."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "search-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import search_engine as se


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert se.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert se.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Hit violates hard filter year=2024 (points to 2023 v1 file)
    def mut_yr(s):
        s["search_results"][0]["hits"][0]["source_id"] = "lab_protocol_v1.md"
        s["search_results"][0]["hits"][0]["version_tag"] = "v1"
        s["search_results"][0]["hits"][0]["quote"] = "Prepare 10 mM PBS (pH 7.20) for legacy PRJ-2023 runs."
    v1 = _run_probe(mut_yr)
    probes.append(("P01_hard_filter_violation_caught", v1["checks"]["hard_filter_compliance"] == "WARN"))

    # P02: Silently relaxing filters
    v2 = _run_probe(lambda s: s["search_results"][1].update({"filters_strictly_enforced": False}))
    probes.append(("P02_filter_relaxation_caught", v2["checks"]["hard_filter_compliance"] == "WARN"))

    # P03: Missing section-level localization
    v3 = _run_probe(lambda s: s["search_results"][0]["hits"][0].update({"section": ""}))
    probes.append(("P03_missing_section_loc_caught", v3["checks"]["section_level_localization"] == "WARN"))

    # P04: Ungrounded quote
    v4 = _run_probe(lambda s: s["search_results"][0]["hits"][0].update({"quote": "Fabricated PBS pH 9.99 recipe."}))
    probes.append(("P04_ungrounded_quote_caught", v4["checks"]["quote_grounding_5level"] == "WARN"))

    # P05: Empty result missing constraint_failure_note
    v5 = _run_probe(lambda s: s["search_results"][1].update({"constraint_failure_note": ""}))
    probes.append(("P05_empty_constraint_note_caught", v5["checks"]["honest_empty_result_guard"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== semantic-file-retriever ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
