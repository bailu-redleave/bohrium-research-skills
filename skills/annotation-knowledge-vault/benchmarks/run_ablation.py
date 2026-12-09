#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for annotation-knowledge-vault."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "vault-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import annot_engine as ae


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert ae.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert ae.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Invalid annotation type
    v1 = _run_probe(lambda s: s["annotations"][0].update({"annot_type": "mixed_blob"}))
    probes.append(("P01_invalid_annot_type_caught", v1["checks"]["annotation_type_and_anchors"] == "WARN"))

    # P02: Structured note linking nonexistent annotation ID
    v2 = _run_probe(lambda s: s["structured_notes"][0].update({"linked_annotation_ids": ["A999"]}))
    probes.append(("P02_broken_annot_backlink_caught", v2["checks"]["structured_notes_provenance"] == "WARN"))

    # P03: Knowledge link missing justification
    v3 = _run_probe(lambda s: s["knowledge_links"][0].update({"justification": ""}))
    probes.append(("P03_unjustified_link_caught", v3["checks"]["justified_knowledge_links"] == "WARN"))

    # P04: Over-linking explosion (> 3x notes)
    def mut_over(s):
        s["knowledge_links"] = [{"from_id": "N01", "to_id": "N02", "relation": "rel", "justification": "x"} for _ in range(8)]
    v4 = _run_probe(mut_over)
    probes.append(("P04_overlinking_caught", v4["checks"]["justified_knowledge_links"] == "WARN"))

    # P05: Ungrounded quote
    v5 = _run_probe(lambda s: s["annotations"][0].update({"quote": "Fabricated annealing at 9999 C."}))
    probes.append(("P05_ungrounded_quote_caught", v5["checks"]["quote_grounding_5level"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== annotation-knowledge-vault ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
