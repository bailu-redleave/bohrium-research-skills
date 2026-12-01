#!/usr/bin/env python3
"""Executable synthetic 3-paper demo for literature-evidence-graph v2.0.0.

Runs entirely inside a temporary directory unless --out-root is specified.
Demonstrates: bootstrap -> corpus digest/homonym alert -> prepare_fragment ->
suggest_alignments -> 2-paper merge -> 3rd-paper incremental merge -> audit ->
query -> export -> validate -> assemble_result -> validate_result.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

DEMO_DIR = Path(__file__).resolve().parent
SKILL_ROOT = DEMO_DIR.parents[1]
SCRIPTS = SKILL_ROOT / "scripts"


def run_cmd(args):
    proc = subprocess.run([sys.executable, "-B", *args], capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(args)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc.stdout


def write_json(path, payload):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", type=Path, help="Optional directory to keep demo work/output artifacts")
    args = parser.parse_args()

    temp = None
    if args.out_root:
        root = args.out_root.resolve()
        root.mkdir(parents=True, exist_ok=True)
    else:
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)

    work = root / "work"
    output = root / "output"
    case_id = "synthetic-demo-oer-3paper"

    try:
        # Phase 1: Bootstrap (index + corpus digest + homonym detection + partial checkpoint)
        boot_out = json.loads(
            run_cmd(
                [
                    str(SCRIPTS / "bootstrap_case.py"),
                    "--case", str(DEMO_DIR / "case.json"),
                    "--input", str(DEMO_DIR),
                    "--work", str(work),
                    "--output", str(output),
                ]
            )
        )
        print("[Phase 1] Bootstrap sources:", len(boot_out["sources"]), "homonym_alerts:", boot_out["analysis"]["homonym_alerts"])

        # Phase 2: Concise per-source drafts -> prepare_fragment (auto-hydrates metadata & verifies quotes)
        draft1 = {
            "case_id": case_id,
            "topic": "Synthetic alkaline OER electrocatalysts",
            "nodes": [
                {
                    "node_id": "p1-nife",
                    "type": "Material",
                    "canonical_name": "NiFe-LDH",
                    "scope": "concept",
                    "aliases": ["NiFe-LDH single crystal"],
                    "attributes": [
                        {
                            "name": "overpotential_10mA",
                            "value": 240,
                            "unit": "mV",
                            "source_id": "demo-oer-1",
                            "conditions": "1 M KOH, 25 °C, 10 mA cm-2",
                            "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.", "strength": "direct"}],
                        }
                    ],
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)", "strength": "direct"}],
                },
                {
                    "node_id": "p1-oer",
                    "type": "Task",
                    "canonical_name": "Oxygen Evolution Reaction",
                    "scope": "concept",
                    "aliases": ["OER"],
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "oxygen evolution reaction (OER)", "strength": "direct"}],
                },
                {
                    "node_id": "p1-ruo2",
                    "type": "Material",
                    "canonical_name": "RuO2",
                    "scope": "concept",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p1", "quote": "Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.", "strength": "secondary"}],
                },
                {
                    "node_id": "p1-sc",
                    "type": "Sample",
                    "canonical_name": "single crystal",
                    "scope": "study_instance",
                    "aliases": ["SC"],
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC)", "strength": "direct"}],
                },
                {
                    "node_id": "p1-iron-sites",
                    "type": "Concept",
                    "canonical_name": "iron edge sites",
                    "scope": "concept",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p3", "quote": "We hypothesize that iron edge sites may increase OER turnover frequency", "strength": "tentative"}],
                },
            ],
            "edges": [
                {
                    "edge_id": "p1-e1",
                    "subject": "p1-nife",
                    "predicate": "outperforms",
                    "object": "p1-ruo2",
                    "conditions": "OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV)",
                    "claim_type": "author_result",
                    "evidence_strength": "direct",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.", "strength": "direct"}],
                },
                {
                    "edge_id": "p1-e2",
                    "subject": "p1-nife",
                    "predicate": "applied_to",
                    "object": "p1-oer",
                    "conditions": "1 M KOH, 25 °C",
                    "claim_type": "author_result",
                    "evidence_strength": "direct",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)", "strength": "direct"}],
                },
                {
                    "edge_id": "p1-e3",
                    "subject": "p1-ruo2",
                    "predicate": "applied_to",
                    "object": "p1-oer",
                    "conditions": "1 M KOH (cited report, 290 mV)",
                    "claim_type": "cited_report",
                    "evidence_strength": "secondary",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p1", "quote": "Previous work by Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.", "strength": "secondary"}],
                },
                {
                    "edge_id": "p1-e4",
                    "subject": "p1-iron-sites",
                    "predicate": "increases",
                    "object": "p1-oer",
                    "conditions": "alkaline operation (unverified hypothesis)",
                    "claim_type": "author_hypothesis",
                    "evidence_strength": "tentative",
                    "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p3", "quote": "We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation.", "strength": "tentative"}],
                },
            ],
        }

        draft2 = {
            "case_id": case_id,
            "topic": "Synthetic alkaline OER electrocatalysts",
            "nodes": [
                {
                    "node_id": "p2-nife",
                    "type": "Material",
                    "canonical_name": "NiFe LDH",
                    "scope": "concept",
                    "attributes": [
                        {
                            "name": "overpotential_10mA",
                            "value": 215,
                            "unit": "mV",
                            "source_id": "demo-oer-2",
                            "conditions": "1 M KOH, 60 °C, 10 mA cm-2",
                            "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p2", "quote": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2", "strength": "direct"}],
                        }
                    ],
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.", "strength": "direct"}],
                },
                {
                    "node_id": "p2-oer",
                    "type": "Task",
                    "canonical_name": "OER",
                    "scope": "concept",
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "for OER benchmarking.", "strength": "direct"}],
                },
                {
                    "node_id": "p2-ruo2",
                    "type": "Material",
                    "canonical_name": "RuO2",
                    "scope": "concept",
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p2", "quote": "and outperforms RuO2.", "strength": "direct"}],
                },
                {
                    "node_id": "p2-sc",
                    "type": "Method",
                    "canonical_name": "spin coating",
                    "scope": "concept",
                    "aliases": ["SC"],
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "via spin coating (SC)", "strength": "direct"}],
                },
                {
                    "node_id": "p2-catx",
                    "type": "Sample",
                    "canonical_name": "Catalyst-X",
                    "scope": "study_instance",
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p3", "quote": "Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.", "strength": "direct"}],
                },
            ],
            "edges": [
                {
                    "edge_id": "p2-e1",
                    "subject": "p2-nife",
                    "predicate": "outperforms",
                    "object": "p2-ruo2",
                    "conditions": "1 M KOH, 60 °C, 10 mA cm-2 (215 mV)",
                    "claim_type": "author_result",
                    "evidence_strength": "direct",
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p2", "quote": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.", "strength": "direct"}],
                },
                {
                    "edge_id": "p2-e2",
                    "subject": "p2-nife",
                    "predicate": "applied_to",
                    "object": "p2-oer",
                    "conditions": "1 M KOH, 60 °C",
                    "claim_type": "author_result",
                    "evidence_strength": "direct",
                    "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.", "strength": "direct"}],
                },
            ],
        }

        draft3 = {
            "case_id": case_id,
            "topic": "Synthetic alkaline OER electrocatalysts",
            "nodes": [
                {
                    "node_id": "p3-nife",
                    "type": "Material",
                    "canonical_name": "NiFe-LDH",
                    "scope": "concept",
                    "attributes": [
                        {
                            "name": "overpotential_10mA",
                            "value": 285,
                            "unit": "mV",
                            "source_id": "demo-oer-3",
                            "conditions": "1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning)",
                            "evidence": [{"source_id": "demo-oer-3", "paragraph_id": "oer3-p1", "quote": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.", "strength": "direct"}],
                        }
                    ],
                    "evidence": [{"source_id": "demo-oer-3", "paragraph_id": "oer3-p1", "quote": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C", "strength": "direct"}],
                },
                {
                    "node_id": "p3-oer",
                    "type": "Task",
                    "canonical_name": "OER",
                    "scope": "concept",
                    "evidence": [{"source_id": "demo-oer-3", "paragraph_id": "oer3-p2", "quote": "tested for OER", "strength": "direct"}],
                },
                {
                    "node_id": "p3-catx",
                    "type": "Sample",
                    "canonical_name": "Catalyst-X",
                    "scope": "study_instance",
                    "evidence": [{"source_id": "demo-oer-3", "paragraph_id": "oer3-p2", "quote": "An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.", "strength": "direct"}],
                },
            ],
            "edges": [
                {
                    "edge_id": "p3-e1",
                    "subject": "p3-catx",
                    "predicate": "applied_to",
                    "object": "p3-oer",
                    "conditions": "所供正文未报告",
                    "claim_type": "author_result",
                    "evidence_strength": "direct",
                    "evidence": [{"source_id": "demo-oer-3", "paragraph_id": "oer3-p2", "quote": "An auxiliary specimen named Catalyst-X was tested for OER", "strength": "direct"}],
                }
            ],
        }

        for sid, draft in (("demo-oer-1", draft1), ("demo-oer-2", draft2), ("demo-oer-3", draft3)):
            dpath = work / f"draft-{sid}.json"
            gpath = work / f"graph-{sid}.json"
            write_json(dpath, draft)
            run_cmd([str(SCRIPTS / "prepare_fragment.py"), "--draft", str(dpath), "--index", str(work / "material-index.json"), "--source-id", sid, "--case-id", case_id, "--output", str(gpath)])
            run_cmd([str(SCRIPTS / "validate_graph.py"), "--graph", str(gpath), "--index", str(work / "material-index.json"), "--case-id", case_id, "--allow-incomplete-corpus", "--output", str(work / f"val-{sid}.json")])

        # Phase 3A: Align & Merge Paper 1 + Paper 2
        run_cmd([
            str(SCRIPTS / "suggest_alignments.py"),
            "--primary", str(work / "graph-demo-oer-1.json"),
            "--secondary", str(work / "graph-demo-oer-2.json"),
            "--hints", str(work / "extraction-hints.json"),
            "--output", str(work / "cand-12.json"),
            "--review-md", str(work / "review-12.md"),
            "--template-out", str(work / "tpl-12.json"),
        ])
        dec12 = {
            "decisions": [
                {
                    "primary_node_id": "p1-nife", "secondary_node_id": "p2-nife", "decision": "merged",
                    "rationale": "Both papers study the same NiFe layered double hydroxide electrocatalyst family (hyphenation variant).",
                    "evidence": [draft1["nodes"][0]["evidence"][0], draft2["nodes"][0]["evidence"][0]],
                },
                {
                    "primary_node_id": "p1-oer", "secondary_node_id": "p2-oer", "decision": "merged",
                    "rationale": "Paper 1 explicitly defines Oxygen Evolution Reaction (OER), matching OER in Paper 2.",
                    "evidence": [draft1["nodes"][1]["evidence"][0], draft2["nodes"][1]["evidence"][0]],
                },
                {
                    "primary_node_id": "p1-ruo2", "secondary_node_id": "p2-ruo2", "decision": "merged",
                    "rationale": "Same benchmark reference oxide material RuO2.",
                    "evidence": [draft1["nodes"][2]["evidence"][0], draft2["nodes"][2]["evidence"][0]],
                },
                {
                    "primary_node_id": "p1-sc", "secondary_node_id": "p2-sc", "decision": "kept_distinct",
                    "homonym_risk": True,
                    "rationale": "Homonym acronym collision: SC means 'single crystal' (Sample) in Paper 1 vs 'spin coating' (Method) in Paper 2.",
                    "evidence": [draft1["nodes"][3]["evidence"][0], draft2["nodes"][3]["evidence"][0]],
                },
            ],
            "conflicts": [
                {
                    "conflict_id": "x-homonym-sc",
                    "kind": "identity",
                    "description": "Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.",
                    "resolution": "kept_distinct",
                    "related_node_ids": ["p1-sc", "p2-sc"],
                    "related_edge_ids": [],
                    "evidence": [draft1["nodes"][3]["evidence"][0], draft2["nodes"][3]["evidence"][0]],
                }
            ],
        }
        write_json(work / "dec-12.json", dec12)
        run_cmd([
            str(SCRIPTS / "merge_graphs.py"),
            "--primary", str(work / "graph-demo-oer-1.json"),
            "--secondary", str(work / "graph-demo-oer-2.json"),
            "--decisions", str(work / "dec-12.json"),
            "--output", str(work / "merged-12.json"),
        ])

        # Phase 3B: Incrementally Merge Paper 3 onto merged-12 (zero renumbering!)
        run_cmd([
            str(SCRIPTS / "suggest_alignments.py"),
            "--primary", str(work / "merged-12.json"),
            "--secondary", str(work / "graph-demo-oer-3.json"),
            "--hints", str(work / "extraction-hints.json"),
            "--output", str(work / "cand-123.json"),
            "--review-md", str(work / "review-123.md"),
            "--template-out", str(work / "tpl-123.json"),
        ])
        dec123 = {
            "decisions": [
                {
                    "primary_node_id": "p1-nife", "secondary_node_id": "p3-nife", "decision": "merged",
                    "rationale": "Same general NiFe-LDH material concept; overpotential values remain source- and condition-scoped.",
                    "evidence": [draft1["nodes"][0]["evidence"][0], draft3["nodes"][0]["evidence"][0]],
                },
                {
                    "primary_node_id": "p1-oer", "secondary_node_id": "p3-oer", "decision": "merged",
                    "rationale": "Same OER task concept.",
                    "evidence": [draft1["nodes"][1]["evidence"][0], draft3["nodes"][1]["evidence"][0]],
                },
                {
                    "primary_node_id": "p2-catx", "secondary_node_id": "p3-catx", "decision": "candidate_unresolved",
                    "rationale": "Both papers name a specimen 'Catalyst-X' but neither discloses composition or batch accession.",
                    "evidence": [draft2["nodes"][4]["evidence"][0], draft3["nodes"][2]["evidence"][0]],
                },
            ],
            "conflicts": [
                {
                    "conflict_id": "x-nife-overpotential",
                    "kind": "numeric",
                    "description": "At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV for NiFe-LDH single crystal whereas demo-oer-3 reports 285 mV for commercial NiFe-LDH under carbonate poisoning.",
                    "resolution": "both_retained",
                    "source_ids": ["demo-oer-1", "demo-oer-3"],
                    "related_node_ids": ["p1-nife"],
                    "related_edge_ids": [],
                    "evidence": [
                        draft1["nodes"][0]["attributes"][0]["evidence"][0],
                        draft3["nodes"][0]["attributes"][0]["evidence"][0],
                    ],
                }
            ],
        }
        write_json(work / "dec-123.json", dec123)
        run_cmd([
            str(SCRIPTS / "merge_graphs.py"),
            "--primary", str(work / "merged-12.json"),
            "--secondary", str(work / "graph-demo-oer-3.json"),
            "--decisions", str(work / "dec-123.json"),
            "--output", str(output / "knowledge-graph.json"),
            "--audit-output", str(work / "graph-audit.json"),
            "--audit-md", str(work / "graph-audit.md"),
        ])

        # Phase 4: Execute 5 queries
        query_plan = {
            "queries": [
                {"query_id": "q1", "question": "Which materials outperform RuO2 as author_result?", "type": "relation", "predicate": "outperforms", "object": "p1-ruo2", "claim_type": "author_result"},
                {"query_id": "q2", "question": "Compare all three papers' statements and metrics on NiFe-LDH.", "type": "compare", "node": "p1-nife"},
                {"query_id": "q3", "question": "Trace shortest path from iron edge sites to OER via increases.", "type": "path", "from": "p1-iron-sites", "to": "p1-oer", "predicate": "increases", "directed": True},
                {"query_id": "q4", "question": "List all recorded conflicts, homonyms, and unresolved identities.", "type": "conflicts_and_uncertainties"},
                {"query_id": "q5", "question": "Is a direct contradicts edge reported between NiFe-LDH and RuO2?", "type": "relation", "subject": "p1-nife", "object": "p1-ruo2", "predicate": "contradicts"},
            ]
        }
        write_json(output / "query-plan.json", query_plan)
        run_cmd([
            str(SCRIPTS / "query_graph.py"),
            "--graph", str(output / "knowledge-graph.json"),
            "--queries", str(output / "query-plan.json"),
            "--output", str(output / "query-results.json"),
            "--markdown", str(output / "query-results.md"),
        ])

        # Phase 5: Export, validate, assemble result, validate result
        run_cmd([str(SCRIPTS / "export_graph.py"), "--graph", str(output / "knowledge-graph.json"), "--output-dir", str(output), "--basename", "knowledge-graph"])
        run_cmd([
            str(SCRIPTS / "validate_graph.py"),
            "--graph", str(output / "knowledge-graph.json"),
            "--index", str(work / "material-index.json"),
            "--candidates", str(work / "cand-12.json"),
            "--candidates", str(work / "cand-123.json"),
            "--query-plan", str(output / "query-plan.json"),
            "--query-results", str(output / "query-results.json"),
            "--case-id", case_id,
            "--output", str(output / "validation.json"),
        ])
        run_cmd([
            str(SCRIPTS / "assemble_result.py"),
            "--case", str(DEMO_DIR / "case.json"),
            "--graph", str(output / "knowledge-graph.json"),
            "--query-results", str(output / "query-results.json"),
            "--graph-validation", str(output / "validation.json"),
            "--output-dir", str(output),
            "--index", str(work / "material-index.json"),
            "--copy-index",
            "--output", str(output / "result.json"),
        ])
        val_res = json.loads(
            run_cmd([
                str(SCRIPTS / "validate_result.py"),
                "--case", str(DEMO_DIR / "case.json"),
                "--result", str(output / "result.json"),
                "--graph", str(output / "knowledge-graph.json"),
                "--query-results", str(output / "query-results.json"),
                "--graph-validation", str(output / "validation.json"),
                "--output-dir", str(output),
                "--output", str(output / "result-validation.json"),
            ])
        )
        print("[Phase 5] Final result validation:", val_res)
        assert val_res["valid"] is True
        print("Synthetic 3-paper demo completed successfully!")
    finally:
        if temp is not None:
            temp.cleanup()


if __name__ == "__main__":
    main()
