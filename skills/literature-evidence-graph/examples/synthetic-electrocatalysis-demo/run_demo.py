#!/usr/bin/env python3
"""Executable synthetic 3-paper demo showcasing the v3.0 2-command kg_engine.py workflow.

Runs entirely inside a temporary directory unless --out-root is specified.
Demonstrates: kg_engine.py init -> compact kg-spec.json -> kg_engine.py build -> verify.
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
ENGINE = SKILL_ROOT / "scripts" / "kg_engine.py"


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
        # Command 1: kg_engine.py init
        init_out = json.loads(
            run_cmd([
                str(ENGINE), "init",
                "--case", str(DEMO_DIR / "case.json"),
                "--input", str(DEMO_DIR),
                "--work", str(work),
                "--output", str(output),
            ])
        )
        print("[Command 1: init] sources:", len(init_out["sources"]), "seeds:", init_out["seed_counts"])

        # Compact declarative spec (notice: ZERO copied SHA-256, ZERO duplicated dual-source alignment quotes!)
        questions = json.loads((DEMO_DIR / "sample-questions.json").read_text(encoding="utf-8"))["questions"]
        spec = {
            "case_id": case_id,
            "topic": "Synthetic alkaline OER electrocatalysts (3-paper incremental demo)",
            "sources": {
                "demo-oer-1": {
                    "nodes": [
                        {
                            "id": "p1-nife", "type": "Material", "name": "NiFe-LDH", "scope": "concept",
                            "aliases": ["NiFe-LDH single crystal"],
                            "attrs": [{"name": "overpotential_10mA", "value": 240, "unit": "mV", "cond": "1 M KOH, 25 °C, 10 mA cm-2", "p": "oer1-p2", "q": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C."}],
                            "ev": [{"p": "oer1-p2", "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)"}],
                        },
                        {"id": "p1-oer", "type": "Task", "name": "Oxygen Evolution Reaction", "scope": "concept", "aliases": ["OER"], "ev": [{"p": "oer1-p2", "q": "oxygen evolution reaction (OER)"}]},
                        {"id": "p1-ruo2", "type": "Material", "name": "RuO2", "scope": "concept", "ev": [{"p": "oer1-p1", "q": "Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.", "strength": "secondary"}]},
                        {"id": "p1-sc", "type": "Sample", "name": "single crystal", "scope": "study_instance", "aliases": ["SC"], "ev": [{"p": "oer1-p2", "q": "NiFe-LDH single crystal (SC)"}]},
                        {"id": "p1-iron-sites", "type": "Concept", "name": "iron edge sites", "scope": "concept", "ev": [{"p": "oer1-p3", "q": "We hypothesize that iron edge sites may increase OER turnover frequency", "strength": "tentative"}]},
                    ],
                    "edges": [
                        {"id": "p1-e1", "s": "p1-nife", "p": "outperforms", "o": "p1-ruo2", "cond": "OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV)", "claim": "author_result", "ev": [{"p": "oer1-p2", "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C."}]},
                        {"id": "p1-e2", "s": "p1-nife", "p": "applied_to", "o": "p1-oer", "cond": "1 M KOH, 25 °C", "claim": "author_result", "ev": [{"p": "oer1-p2", "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)"}]},
                        {"id": "p1-e3", "s": "p1-ruo2", "p": "applied_to", "o": "p1-oer", "cond": "1 M KOH (cited report, 290 mV)", "claim": "cited_report", "ev": [{"p": "oer1-p1", "q": "Previous work by Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH."}]},
                        {"id": "p1-e4", "s": "p1-iron-sites", "p": "increases", "o": "p1-oer", "cond": "alkaline operation (unverified hypothesis)", "claim": "author_hypothesis", "ev": [{"p": "oer1-p3", "q": "We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation."}]},
                    ],
                },
                "demo-oer-2": {
                    "nodes": [
                        {
                            "id": "p2-nife", "type": "Material", "name": "NiFe LDH", "scope": "concept",
                            "attrs": [{"name": "overpotential_10mA", "value": 215, "unit": "mV", "cond": "1 M KOH, 60 °C, 10 mA cm-2", "p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2"}],
                            "ev": [{"p": "oer2-p1", "q": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking."}],
                        },
                        {"id": "p2-oer", "type": "Task", "name": "OER", "scope": "concept", "ev": [{"p": "oer2-p1", "q": "for OER benchmarking."}]},
                        {"id": "p2-ruo2", "type": "Material", "name": "RuO2", "scope": "concept", "ev": [{"p": "oer2-p2", "q": "and outperforms RuO2."}]},
                        {"id": "p2-sc", "type": "Method", "name": "spin coating", "scope": "concept", "aliases": ["SC"], "ev": [{"p": "oer2-p1", "q": "via spin coating (SC)"}]},
                        {"id": "p2-catx", "type": "Sample", "name": "Catalyst-X", "scope": "study_instance", "ev": [{"p": "oer2-p3", "q": "Reference sample Catalyst-X was also screened without disclosing its exact metal ratio."}]},
                    ],
                    "edges": [
                        {"id": "p2-e1", "s": "p2-nife", "p": "outperforms", "o": "p2-ruo2", "cond": "1 M KOH, 60 °C, 10 mA cm-2 (215 mV)", "claim": "author_result", "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2."}]},
                        {"id": "p2-e2", "s": "p2-nife", "p": "applied_to", "o": "p2-oer", "cond": "1 M KOH, 60 °C", "claim": "author_result", "ev": [{"p": "oer2-p1", "q": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking."}]},
                    ],
                },
                "demo-oer-3": {
                    "nodes": [
                        {
                            "id": "p3-nife", "type": "Material", "name": "NiFe-LDH", "scope": "concept",
                            "attrs": [{"name": "overpotential_10mA", "value": 285, "unit": "mV", "cond": "1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning)", "p": "oer3-p1", "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning."}],
                            "ev": [{"p": "oer3-p1", "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C"}],
                        },
                        {"id": "p3-oer", "type": "Task", "name": "OER", "scope": "concept", "ev": [{"p": "oer3-p2", "q": "tested for OER"}]},
                        {"id": "p3-catx", "type": "Sample", "name": "Catalyst-X", "scope": "study_instance", "ev": [{"p": "oer3-p2", "q": "An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied."}]},
                    ],
                    "edges": [
                        {"id": "p3-e1", "s": "p3-catx", "p": "applied_to", "o": "p3-oer", "cond": "所供正文未报告", "claim": "author_result", "ev": [{"p": "oer3-p2", "q": "An auxiliary specimen named Catalyst-X was tested for OER"}]},
                    ],
                },
            },
            "alignments": [
                {"primary": "p1-nife", "secondary": "p2-nife", "decision": "merged", "rationale": "Same NiFe layered double hydroxide material class (hyphenation variant)."},
                {"primary": "p1-oer", "secondary": "p2-oer", "decision": "merged", "rationale": "Paper 1 defines Oxygen Evolution Reaction (OER), matching Paper 2 OER."},
                {"primary": "p1-ruo2", "secondary": "p2-ruo2", "decision": "merged", "rationale": "Same RuO2 reference benchmark oxide."},
                {"primary": "p1-sc", "secondary": "p2-sc", "decision": "kept_distinct", "homonym_risk": True, "rationale": "Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2."},
                {"primary": "p1-nife", "secondary": "p3-nife", "decision": "merged", "rationale": "Same NiFe-LDH material concept; overpotential values kept source- and condition-scoped."},
                {"primary": "p1-oer", "secondary": "p3-oer", "decision": "merged", "rationale": "Same OER task concept."},
                {"primary": "p2-catx", "secondary": "p3-catx", "decision": "candidate_unresolved", "rationale": "Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession."},
            ],
            "conflicts": [
                {"id": "x-homonym-sc", "kind": "identity", "resolution": "kept_distinct", "nodes": ["p1-sc", "p2-sc"], "description": "Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2."},
                {"id": "x-nife-overpotential", "kind": "numeric", "resolution": "both_retained", "sources": ["demo-oer-1", "demo-oer-3"], "nodes": ["p1-nife"], "description": "At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning)."},
            ],
            "queries": [{k: v for k, v in q.items() if k != "category"} for q in questions],
            "answer": (
                "【合成示例输出】三篇增量图谱完成构建（零 ID 重编）：NiFe-LDH 在 demo-oer-1 (oer1-p2, 25 °C, 240 mV) 与 "
                "demo-oer-2 (oer2-p2, 60 °C, 215 mV) 中均直接优于 RuO2；Gomez et al. 的 RuO2 290 mV 为转述 (oer1-p1, cited_report)；"
                "铁边缘位点增效为作者推测 (oer1-p3, author_hypothesis)。同名缩写 SC 在两篇中分别为 single crystal 与 spin coating，已保持独立并记 identity 冲突；"
                "demo-oer-3 报告商业 NiFe-LDH 在 25 °C 下受碳酸盐毒化达 285 mV (oer3-p1)，已保留双方数值冲突；Catalyst-X 因缺少组分证据记为 candidate_unresolved。"
            ),
        }
        write_json(work / "kg-spec.json", spec)

        # Command 2: kg_engine.py build (ONE shot: hydrate + align + 3-paper merge + audit + query + export + validate + assemble + validate_result!)
        build_out = json.loads(
            run_cmd([
                str(ENGINE), "build",
                "--spec", str(work / "kg-spec.json"),
                "--case", str(DEMO_DIR / "case.json"),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(output),
            ])
        )
        print("[Command 2: build] valid:", build_out["valid"], "counts:", build_out["counts"])
        assert build_out["valid"] is True

        # Optional Command 3: standalone verify
        ver_out = json.loads(
            run_cmd([str(ENGINE), "verify", "--case", str(DEMO_DIR / "case.json"), "--index", str(output / "material-index.json"), "--output", str(output)])
        )
        assert ver_out["valid"] is True
        print("Synthetic 3-paper v3.0 2-command demo completed successfully!")
    finally:
        if temp is not None:
            temp.cleanup()


if __name__ == "__main__":
    main()
