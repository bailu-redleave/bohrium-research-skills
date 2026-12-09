#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for literature-library-curator."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "curator-plan-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import curator_engine as ce


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert ce.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        plan = copy.deepcopy(TEMPLATE)
        mutator(plan)
        sp = work / "plan.json"
        sp.write_text(json.dumps(plan), encoding="utf-8")
        assert ce.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "library-inventory.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Missing real input file
    v1 = _run_probe(lambda p: p["items"].pop())
    probes.append(("P01_missing_input_file_caught", v1["checks"]["input_file_coverage_100pct"] == "WARN"))

    # P02: Fabricated placeholder DOI
    v2 = _run_probe(lambda p: p["items"][0].update({"doi": "10.0000/fake-doi"}))
    probes.append(("P02_fabricated_doi_caught", v2["checks"]["no_fabricated_metadata"] == "WARN"))

    # P03: Exact SHA-256 duplicate omitted from version_relationships
    v3 = _run_probe(lambda p: p.update({"version_relationships": []}))
    probes.append(("P03_missing_exact_dup_link", v3["checks"]["dedup_and_version_lineage"] == "WARN"))

    # P04: Unreadable file silently marked copy_primary & omitted from exceptions
    def mut_unr(p):
        p["items"][3]["action"] = "copy_primary"
        p["exceptions"] = []
    v4 = _run_probe(mut_unr)
    probes.append(("P04_unreadable_quarantine_honesty", v4["checks"]["unreadable_quarantine_honesty"] == "WARN" and v4["checks"]["no_fabricated_metadata"] == "WARN"))

    # P05: Uncontrolled tag explosion
    v5 = _run_probe(lambda p: p["items"][0]["tags"].append("random_uncontrolled_tag_99"))
    probes.append(("P05_uncontrolled_tag_caught", v5["checks"]["controlled_tag_taxonomy"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== literature-library-curator ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
