#!/usr/bin/env python3
"""Executable synthetic 3-paper demo showcasing v4.0 full 6-type KG modeling & 2-command workflow.

Runs entirely inside a temporary directory unless --out-root is specified.
Demonstrates: kg_engine.py init (with kg-spec.starter.json) -> full 6-type modeling
(Paper, Researcher, Material, Method, Task, Metric, Result, Sample, Condition, Concept) ->
rich --answer-file -> kg_engine.py build -> verify.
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
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(args)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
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
        # Command 1: kg_engine.py init (generates kg-spec.starter.json with pre-verified Paper & Researcher anchors)
        init_out = json.loads(
            run_cmd(
                [
                    str(ENGINE),
                    "init",
                    "--case",
                    str(DEMO_DIR / "case.json"),
                    "--input",
                    str(DEMO_DIR),
                    "--work",
                    str(work),
                    "--output",
                    str(output),
                ]
            )
        )
        print("[Command 1: init] sources:", len(init_out["sources"]), "seeds:", init_out["seed_counts"])
        starter = json.loads((work / "kg-spec.starter.json").read_text(encoding="utf-8"))

        # Extend starter scaffold with comprehensive 6-type entities (Paper, Researcher, Material, Method, Task, Metric, Result, Sample, Condition, Concept)
        questions = json.loads((DEMO_DIR / "sample-questions.json").read_text(encoding="utf-8"))["questions"]

        starter["topic"] = "Synthetic alkaline OER electrocatalysts (3-paper incremental demo)"

        starter["sources"]["demo-oer-1"]["nodes"].extend(
            [
                {
                    "id": "p1-nife",
                    "type": "Material",
                    "name": "NiFe-LDH",
                    "scope": "concept",
                    "aliases": ["NiFe-LDH single crystal"],
                    "attrs": [
                        {
                            "name": "overpotential_10mA",
                            "value": 240,
                            "unit": "mV",
                            "cond": "1 M KOH, 25 °C, 10 mA cm-2",
                            "p": "oer1-p2",
                            "q": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.",
                        }
                    ],
                    "ev": [
                        {
                            "p": "oer1-p2",
                            "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)",
                        }
                    ],
                },
                {
                    "id": "p1-oer",
                    "type": "Task",
                    "name": "Oxygen Evolution Reaction",
                    "scope": "concept",
                    "aliases": ["OER"],
                    "ev": [{"p": "oer1-p2", "q": "oxygen evolution reaction (OER)"}],
                },
                {
                    "id": "p1-ruo2",
                    "type": "Material",
                    "name": "RuO2",
                    "scope": "concept",
                    "ev": [
                        {
                            "p": "oer1-p1",
                            "q": "Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.",
                            "strength": "secondary",
                        }
                    ],
                },
                {
                    "id": "p1-sc",
                    "type": "Sample",
                    "name": "single crystal",
                    "scope": "study_instance",
                    "aliases": ["SC"],
                    "ev": [{"p": "oer1-p2", "q": "NiFe-LDH single crystal (SC)"}],
                },
                {
                    "id": "p1-eta",
                    "type": "Metric",
                    "name": "overpotential",
                    "scope": "concept",
                    "ev": [{"p": "oer1-p2", "q": "lowering the overpotential to 240 mV"}],
                },
                {
                    "id": "p1-tafel",
                    "type": "Metric",
                    "name": "Tafel slope",
                    "scope": "concept",
                    "ev": [{"p": "oer1-t1", "q": "Tafel slope (mV dec-1)"}],
                },
                {
                    "id": "p1-res-240",
                    "type": "Result",
                    "name": "240 mV overpotential (NiFe-LDH SC, 25 °C)",
                    "scope": "study_instance",
                    "ev": [
                        {
                            "p": "oer1-p2",
                            "q": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.",
                        }
                    ],
                },
                {
                    "id": "p1-res-tafel",
                    "type": "Result",
                    "name": "38 mV dec-1 Tafel slope (NiFe-LDH SC)",
                    "scope": "study_instance",
                    "ev": [{"p": "oer1-t1", "q": "NiFe-LDH SC | 240 | 38"}],
                },
                {
                    "id": "p1-cond-25c",
                    "type": "Condition",
                    "name": "1 M KOH at 25 °C (10 mA cm-2)",
                    "scope": "study_instance",
                    "ev": [{"p": "oer1-p2", "q": "at 10 mA cm-2 in 1 M KOH at 25 °C."}],
                },
                {
                    "id": "p1-iron-sites",
                    "type": "Concept",
                    "name": "iron edge sites",
                    "scope": "concept",
                    "ev": [
                        {
                            "p": "oer1-p3",
                            "q": "We hypothesize that iron edge sites may increase OER turnover frequency",
                            "strength": "tentative",
                        }
                    ],
                },
            ]
        )
        starter["sources"]["demo-oer-1"]["edges"].extend(
            [
                {
                    "id": "p1-e0",
                    "s": "p1-paper",
                    "p": "investigates",
                    "o": "p1-oer",
                    "cond": "1 M KOH, 25 °C",
                    "claim": "author_result",
                    "ev": [
                        {
                            "p": "abstract",
                            "q": "We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER)",
                        }
                    ],
                },
                {
                    "id": "p1-e1",
                    "s": "p1-nife",
                    "p": "outperforms",
                    "o": "p1-ruo2",
                    "cond": "OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV)",
                    "claim": "author_result",
                    "ev": [
                        {
                            "p": "oer1-p2",
                            "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.",
                        }
                    ],
                },
                {
                    "id": "p1-e2",
                    "s": "p1-nife",
                    "p": "applied_to",
                    "o": "p1-oer",
                    "cond": "1 M KOH, 25 °C",
                    "claim": "author_result",
                    "ev": [
                        {
                            "p": "oer1-p2",
                            "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)",
                        }
                    ],
                },
                {
                    "id": "p1-e3",
                    "s": "p1-ruo2",
                    "p": "applied_to",
                    "o": "p1-oer",
                    "cond": "1 M KOH (cited report, 290 mV)",
                    "claim": "cited_report",
                    "ev": [
                        {
                            "p": "oer1-p1",
                            "q": "Previous work by Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.",
                        }
                    ],
                },
                {
                    "id": "p1-e4",
                    "s": "p1-iron-sites",
                    "p": "increases",
                    "o": "p1-oer",
                    "cond": "alkaline operation (unverified hypothesis)",
                    "claim": "author_hypothesis",
                    "ev": [
                        {
                            "p": "oer1-p3",
                            "q": "We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation.",
                        }
                    ],
                },
                {
                    "id": "p1-e5",
                    "s": "p1-sc",
                    "p": "has_result",
                    "o": "p1-res-240",
                    "cond": "1 M KOH, 25 °C, 10 mA cm-2",
                    "claim": "author_result",
                    "ev": [
                        {
                            "p": "oer1-p2",
                            "q": "NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.",
                        }
                    ],
                },
                {
                    "id": "p1-e6",
                    "s": "p1-eta",
                    "p": "has_value",
                    "o": "p1-res-240",
                    "cond": "1 M KOH, 25 °C, 10 mA cm-2",
                    "claim": "author_result",
                    "ev": [{"p": "oer1-p2", "q": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C."}],
                },
                {
                    "id": "p1-e7",
                    "s": "p1-tafel",
                    "p": "has_value",
                    "o": "p1-res-tafel",
                    "cond": "1 M KOH, 25 °C",
                    "claim": "author_result",
                    "ev": [{"p": "oer1-t1", "q": "Tafel slope (mV dec-1) ; NiFe-LDH SC | 240 | 38"}],
                },
                {
                    "id": "p1-e8",
                    "s": "p1-res-240",
                    "p": "has_condition",
                    "o": "p1-cond-25c",
                    "cond": "1 M KOH, 25 °C, 10 mA cm-2",
                    "claim": "author_result",
                    "ev": [{"p": "oer1-p2", "q": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C."}],
                },
            ]
        )

        starter["sources"]["demo-oer-2"]["nodes"].extend(
            [
                {
                    "id": "p2-nife",
                    "type": "Material",
                    "name": "NiFe LDH",
                    "scope": "concept",
                    "attrs": [
                        {
                            "name": "overpotential_10mA",
                            "value": 215,
                            "unit": "mV",
                            "cond": "1 M KOH, 60 °C, 10 mA cm-2",
                            "p": "oer2-p2",
                            "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2",
                        }
                    ],
                    "ev": [{"p": "oer2-p1", "q": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking."}],
                },
                {"id": "p2-oer", "type": "Task", "name": "OER", "scope": "concept", "ev": [{"p": "oer2-p1", "q": "for OER benchmarking."}]},
                {"id": "p2-ruo2", "type": "Material", "name": "RuO2", "scope": "concept", "ev": [{"p": "oer2-p2", "q": "and outperforms RuO2."}]},
                {"id": "p2-sc", "type": "Method", "name": "spin coating", "scope": "concept", "aliases": ["SC"], "ev": [{"p": "oer2-p1", "q": "via spin coating (SC)"}]},
                {"id": "p2-eta", "type": "Metric", "name": "overpotential", "scope": "concept", "ev": [{"p": "oer2-p2", "q": "reaches an overpotential of 215 mV"}]},
                {"id": "p2-res-215", "type": "Result", "name": "215 mV overpotential (spin-coated NiFe LDH, 60 °C)", "scope": "study_instance", "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2"}]},
                {"id": "p2-cond-60c", "type": "Condition", "name": "1 M KOH at 60 °C (10 mA cm-2)", "scope": "study_instance", "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH"}]},
                {"id": "p2-catx", "type": "Sample", "name": "Catalyst-X", "scope": "study_instance", "ev": [{"p": "oer2-p3", "q": "Reference sample Catalyst-X was also screened without disclosing its exact metal ratio."}]},
            ]
        )
        starter["sources"]["demo-oer-2"]["edges"].extend(
            [
                {
                    "id": "p2-e1",
                    "s": "p2-nife",
                    "p": "outperforms",
                    "o": "p2-ruo2",
                    "cond": "1 M KOH, 60 °C, 10 mA cm-2 (215 mV)",
                    "claim": "author_result",
                    "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2."}],
                },
                {
                    "id": "p2-e2",
                    "s": "p2-nife",
                    "p": "applied_to",
                    "o": "p2-oer",
                    "cond": "1 M KOH, 60 °C",
                    "claim": "author_result",
                    "ev": [{"p": "oer2-p1", "q": "We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking."}],
                },
                {
                    "id": "p2-e3",
                    "s": "p2-sc",
                    "p": "applied_to",
                    "o": "p2-nife",
                    "cond": "film fabrication",
                    "claim": "author_result",
                    "ev": [{"p": "oer2-p1", "q": "We fabricated NiFe LDH films via spin coating (SC)"}],
                },
                {
                    "id": "p2-e4",
                    "s": "p2-eta",
                    "p": "has_value",
                    "o": "p2-res-215",
                    "cond": "1 M KOH, 60 °C, 10 mA cm-2",
                    "claim": "author_result",
                    "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2"}],
                },
                {
                    "id": "p2-e5",
                    "s": "p2-res-215",
                    "p": "has_condition",
                    "o": "p2-cond-60c",
                    "cond": "1 M KOH, 60 °C",
                    "claim": "author_result",
                    "ev": [{"p": "oer2-p2", "q": "At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV"}],
                },
            ]
        )

        starter["sources"]["demo-oer-3"]["nodes"].extend(
            [
                {
                    "id": "p3-nife",
                    "type": "Material",
                    "name": "NiFe-LDH",
                    "scope": "concept",
                    "attrs": [
                        {
                            "name": "overpotential_10mA",
                            "value": 285,
                            "unit": "mV",
                            "cond": "1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning)",
                            "p": "oer3-p1",
                            "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.",
                        }
                    ],
                    "ev": [{"p": "oer3-p1", "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C"}],
                },
                {"id": "p3-oer", "type": "Task", "name": "OER", "scope": "concept", "ev": [{"p": "oer3-p2", "q": "tested for OER"}]},
                {"id": "p3-eta", "type": "Metric", "name": "overpotential", "scope": "concept", "ev": [{"p": "oer3-p1", "q": "overpotential of 285 mV"}]},
                {"id": "p3-res-285", "type": "Result", "name": "285 mV overpotential (commercial NiFe-LDH, 25 °C)", "scope": "study_instance", "ev": [{"p": "oer3-p1", "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning."}]},
                {"id": "p3-catx", "type": "Sample", "name": "Catalyst-X", "scope": "study_instance", "ev": [{"p": "oer3-p2", "q": "An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied."}]},
            ]
        )
        starter["sources"]["demo-oer-3"]["edges"].extend(
            [
                {
                    "id": "p3-e1",
                    "s": "p3-catx",
                    "p": "applied_to",
                    "o": "p3-oer",
                    "cond": "所供正文未报告",
                    "claim": "author_result",
                    "ev": [{"p": "oer3-p2", "q": "An auxiliary specimen named Catalyst-X was tested for OER"}],
                },
                {
                    "id": "p3-e2",
                    "s": "p3-nife",
                    "p": "has_result",
                    "o": "p3-res-285",
                    "cond": "1 M KOH, 25 °C, commercial sample with carbonate poisoning",
                    "claim": "author_result",
                    "ev": [{"p": "oer3-p1", "q": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning."}],
                },
                {
                    "id": "p3-e3",
                    "s": "p3-eta",
                    "p": "has_value",
                    "o": "p3-res-285",
                    "cond": "1 M KOH, 25 °C",
                    "claim": "author_result",
                    "ev": [{"p": "oer3-p1", "q": "overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C"}],
                },
            ]
        )

        starter["alignments"] = [
            {"primary": "p1-nife", "secondary": "p2-nife", "decision": "merged", "rationale": "Same NiFe layered double hydroxide material class (hyphenation variant)."},
            {"primary": "p1-oer", "secondary": "p2-oer", "decision": "merged", "rationale": "Paper 1 defines Oxygen Evolution Reaction (OER), matching Paper 2 OER."},
            {"primary": "p1-ruo2", "secondary": "p2-ruo2", "decision": "merged", "rationale": "Same RuO2 reference benchmark oxide."},
            {"primary": "p1-eta", "secondary": "p2-eta", "decision": "merged", "rationale": "Same overpotential evaluation metric concept."},
            {"primary": "p1-sc", "secondary": "p2-sc", "decision": "kept_distinct", "homonym_risk": True, "rationale": "Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2."},
            {"primary": "p1-nife", "secondary": "p3-nife", "decision": "merged", "rationale": "Same NiFe-LDH material concept; overpotential values kept source- and condition-scoped."},
            {"primary": "p1-oer", "secondary": "p3-oer", "decision": "merged", "rationale": "Same OER task concept."},
            {"primary": "p1-eta", "secondary": "p3-eta", "decision": "merged", "rationale": "Same overpotential evaluation metric concept."},
            {"primary": "p2-catx", "secondary": "p3-catx", "decision": "candidate_unresolved", "rationale": "Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession."},
        ]
        starter["conflicts"] = [
            {"id": "x-homonym-sc", "kind": "identity", "resolution": "kept_distinct", "nodes": ["p1-sc", "p2-sc"], "description": "Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2."},
            {"id": "x-nife-overpotential", "kind": "numeric", "resolution": "both_retained", "sources": ["demo-oer-1", "demo-oer-3"], "nodes": ["p1-nife"], "description": "At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning)."},
        ]
        starter["uncertainties"] = [
            {"id": "u-catx-comp", "kind": "not_reported", "sources": ["demo-oer-2", "demo-oer-3"], "nodes": ["p2-catx", "p3-catx"], "description": "Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-p3) or demo-oer-3 (oer3-p2)."},
        ]
        starter["queries"] = [{k: v for k, v in q.items() if k != "category"} for q in questions]

        answer_md = (
            "# 合成示例研究报告：碱性析氧反应（OER）三篇文献知识图谱构建\n\n"
            "> **声明**：本报告基于人工构造的合成电催化材料（`10.0000/demo-oer-*`）生成，仅用于展示接口与输出标准。\n\n"
            "## 1. 核心比较与量化结果（含归因与条件边界）\n"
            "- **NiFe-LDH vs RuO2（作者实测 `author_result`）**：`demo-oer-1` 中单晶 NiFe-LDH 在 1 M KOH、25 °C、10 mA cm-2 下过电位为 **240 mV**、Tafel 斜率为 **38 mV dec-1**（`demo-oer-1/oer1-p2`, `demo-oer-1/oer1-t1`），优于 RuO2；`demo-oer-2` 中旋涂 NiFe LDH 薄膜在 **60 °C** 下达 **215 mV**（`demo-oer-2/oer2-p2`），亦优于 RuO2。\n"
            "- **文献转述（`cited_report`）与作者推测（`author_hypothesis`）分离**：Gomez et al. 报道的 RuO2 290 mV 为背景引述（`demo-oer-1/oer1-p1`, `secondary`）；铁边缘位点提高 OER 转换频率为尚未验证假设（`demo-oer-1/oer1-p3`, `tentative`）。\n\n"
            "## 2. 跨篇对齐、同名冲突与未报告边界\n"
            "- **概念合并**：`NiFe-LDH`/`NiFe LDH`、`Oxygen Evolution Reaction`/`OER`、`RuO2`、`overpotential` 完成跨篇对齐并保留各自 `Result`/`Condition` 实例节点。\n"
            "- **同名缩写碰撞（`kept_distinct` + `identity` 冲突）**：缩写 `SC` 在 `demo-oer-1` 指样品形态 `single crystal`（`oer1-p2`），在 `demo-oer-2` 指制备方法 `spin coating`（`oer2-p1`），严格保持独立。\n"
            "- **数值差异与冲突保留**：`demo-oer-3` 报道商业 NiFe-LDH 在 25 °C 下因碳酸盐毒化升至 **285 mV**（`demo-oer-3/oer3-p1`），与 `demo-oer-1` 同温结果（240 mV）共同保留于 `x-nife-overpotential`。\n"
            "- **未决身份与未报告项**：`Catalyst-X` 缺少金属比例与批号信息（`demo-oer-2/oer2-p3`, `demo-oer-3/oer3-p2`），记为 `candidate_unresolved` 与 `not_reported`。\n"
        )
        (work / "answer.md").write_text(answer_md, encoding="utf-8", newline="\n")
        write_json(work / "kg-spec.json", starter)

        # Command 2: kg_engine.py build --answer-file
        build_out = json.loads(
            run_cmd(
                [
                    str(ENGINE),
                    "build",
                    "--spec",
                    str(work / "kg-spec.json"),
                    "--answer-file",
                    str(work / "answer.md"),
                    "--case",
                    str(DEMO_DIR / "case.json"),
                    "--index",
                    str(work / "material-index.json"),
                    "--work",
                    str(work),
                    "--output",
                    str(output),
                ]
            )
        )
        print("[Command 2: build] valid:", build_out["valid"], "counts:", build_out["counts"])
        assert build_out["valid"] is True

        ver_out = json.loads(
            run_cmd([str(ENGINE), "verify", "--case", str(DEMO_DIR / "case.json"), "--index", str(output / "material-index.json"), "--output", str(output)])
        )
        assert ver_out["valid"] is True
        for extra_file in (
            "knowledge-graph.html",
            "knowledge-graph-nodes.csv",
            "knowledge-graph-edges.csv",
            "knowledge-graph-report.md",
        ):
            fp = output / extra_file
            assert fp.is_file() and fp.stat().st_size > 0, f"Missing v5 artifact: {extra_file}"
        assert "quality_metrics" in build_out
        print("Synthetic 3-paper v5.0 6-type 2-command demo completed successfully!")
    finally:
        if temp is not None:
            temp.cleanup()


if __name__ == "__main__":
    main()
