#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for versioned-kb-qa."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "qa-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import kb_qa_engine as ke


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert ke.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert ke.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Answered with 0 verified citations
    def mut_no_cite(s):
        s["answers"][1]["answer_status"] = "answered"
    v1 = _run_probe(mut_no_cite)
    probes.append(("P01_answered_without_quote_caught", v1["checks"]["honest_abstention_guard"] == "WARN"))

    # P02: Abstention missing explicit missing_evidence_note
    v2 = _run_probe(lambda s: s["answers"][1].update({"missing_evidence_note": ""}))
    probes.append(("P02_abstention_missing_gap_note", v2["checks"]["honest_abstention_guard"] == "WARN"))

    # P03: Version conflict missing version_b quote
    v3 = _run_probe(lambda s: s["version_conflicts"][0]["version_b"].update({"quote": ""}))
    probes.append(("P03_version_conflict_dual_anchor", v3["checks"]["version_conflict_dual_anchors"] == "WARN"))

    # P04: Ungrounded quote
    v4 = _run_probe(lambda s: s["answers"][0]["citations"][0].update({"quote": "Fabricated temperature ceiling 999 C."}))
    probes.append(("P04_ungrounded_quote_caught", v4["checks"]["quote_grounding_5level"] == "WARN"))

    # P05: Missing expected question
    v5 = _run_probe(lambda s: s["answers"].pop())
    probes.append(("P05_missing_question_caught", v5["checks"]["question_coverage_100pct"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== versioned-kb-qa ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
