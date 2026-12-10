#!/usr/bin/env python3
"""Unified 2-command engine for literature-evidence-graph v3.0.

Subcommands:
  init   - Index multi-format inputs (JSON/XML/MD/TXT/PDF), detect existing graphs,
           run deterministic automated pre-extraction (authors, papers, abbreviations,
           homonym alerts, quantitative metrics/units, table rows, citation/hedge cues),
           emit per-source reading sheets + case-brief.md + early partial checkpoint.
  build  - Compile one compact declarative kg-spec.json (for 1, 2, or N papers, or
           incremental update onto --base-graph): hydrate metadata, snap/relocate exact
           quotes, audit cross-paper alignment candidates, merge incrementally with zero
           ID renumbering, run quality/conflict audit, execute deterministic queries,
           export GraphML/MD/SVG/PNG, validate graph & query replay, assemble adaptive
           output_contract result.json, and validate final result in ONE command.
  verify - Re-run full graph, audit, query replay, and output_contract verification.
"""

import argparse
import copy
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import analyze_corpus
import assemble_result
import audit_graph
import bootstrap_case
import export_graph
import material_index
import merge_graphs
import prepare_fragment
import query_graph
import suggest_alignments
import validate_graph
import validate_result

MEASUREMENT_RE = re.compile(
    r"((?:[A-Za-z0-9\u4e00-\u9fff\-/]+\s+){0,4}"
    r"(?:±\s*)?-?\d+(?:\.\d+)?(?:\s*±\s*\d+(?:\.\d+)?)?\s*"
    r"(?:%|wt%|at%|mol%|eV|meV|mV|V|mA\s*cm[-−]2|mA/cm2|mAh\s*g[-−]1|mAh|Wh|K|°C|MPa|GPa|Pa|nm|μm|µm|um|mm|cm|ms|ns|ps|s|min|h|Hz|kHz|MHz|GHz|mg|g|kg|mL|L|mol|mmol|μM|nM|ppm|ppb|kcal|kJ)\b)"
)
METRIC_VALUE_RE = re.compile(
    r"(\b(?:AUC|AUROC|AUPRC|F1|RMSE|MAE|MSE|R2|R²|BLEU|ROUGE|accuracy|precision|recall|overpotential|Tafel slope|efficiency|yield|selectivity)\b"
    r"[^.;]{0,45}?\d+(?:\.\d+)?(?:\s*%)?)",
    re.IGNORECASE,
)


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def write_json_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(str(tmp), str(path))


def detect_existing_graphs(input_dir):
    """Detect any pre-existing knowledge graph JSON in /input (for incremental update cases)."""
    input_dir = Path(input_dir).resolve()
    found = []
    skip_names = set(material_index.DEFAULT_MATERIALS) | material_index.CONTROL_JSON_NAMES
    for p in sorted(input_dir.glob("*.json")):
        if p.name.lower() in skip_names:
            continue
        try:
            data = load_json(p)
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get("nodes"), list) and isinstance(data.get("edges"), list):
            if any(k in data for k in ("schema_version", "sources", "alignments")) or (
                data["nodes"] and isinstance(data["nodes"][0], dict) and ("node_id" in data["nodes"][0] or "id" in data["nodes"][0])
            ):
                found.append(
                    {
                        "path": str(p),
                        "sources": [s.get("source_id") for s in data.get("sources", []) if isinstance(s, dict)],
                        "nodes": len(data.get("nodes", [])),
                        "edges": len(data.get("edges", [])),
                    }
                )
    return found


def extract_task_questions(task_path):
    """Extract explicit questions or numbered task items from task.md if present."""
    if not task_path or not Path(task_path).is_file():
        return []
    text = Path(task_path).read_text(encoding="utf-8-sig")
    items = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^(?:\d+[.)、]|[-*]\s*Q\d+|Q\d+[:：])", s) or s.endswith(("?", "？")):
            items.append(s[:220])
    return items[:20]


def extract_verified_seeds(index, hints):
    """Deterministic 100%-quote-grounded pre-extraction seeds from indexed passages."""
    by_source_paras = {}
    for p in index.get("paragraphs", []):
        by_source_paras.setdefault(p["source_id"], []).append(p)

    paper_and_author_seeds = []
    measurement_seeds = []
    table_seeds = []

    for src in index.get("sources", []):
        sid = src["source_id"]
        paras = by_source_paras.get(sid, [])
        anchor_para = paras[0] if paras else None
        if anchor_para:
            anchor_quote = anchor_para["text"][:140].strip()
            paper_and_author_seeds.append(
                {
                    "source_id": sid,
                    "type": "Paper",
                    "canonical_name": src.get("title"),
                    "doi": src.get("doi"),
                    "authors": src.get("authors", []),
                    "anchor_paragraph_id": anchor_para["paragraph_id"],
                    "anchor_quote": anchor_quote,
                }
            )
        for para in paras:
            pid = para["paragraph_id"]
            text = para.get("text", "")
            if para.get("locator_type") == "table":
                table_seeds.append(
                    {
                        "source_id": sid,
                        "paragraph_id": pid,
                        "section": para.get("section"),
                        "text": text[:360],
                    }
                )
            seen_m = set()
            for rx in (MEASUREMENT_RE, METRIC_VALUE_RE):
                for m in rx.finditer(text):
                    frag = m.group(1).strip(" ,;.")
                    if len(frag) < 3 or frag in seen_m:
                        continue
                    seen_m.add(frag)
                    snippet = analyze_corpus.sentence_snippet(text, m.start(), m.end(), max_len=200)
                    measurement_seeds.append(
                        {
                            "source_id": sid,
                            "paragraph_id": pid,
                            "section": para.get("section"),
                            "expression": frag,
                            "quote": snippet,
                        }
                    )

    return {
        "paper_and_author_seeds": paper_and_author_seeds,
        "abbreviation_seeds": hints.get("abbreviations", []),
        "homonym_alerts": hints.get("homonym_alerts", []),
        "cross_paper_abbreviation_matches": hints.get("cross_paper_abbreviation_matches", []),
        "measurement_seeds": measurement_seeds[:120],
        "table_seeds": table_seeds[:40],
        "cross_paper_shared_terms": hints.get("cross_paper_shared_terms", [])[:40],
    }


def render_case_brief(case_id, case_mode, index, hints, seeds, contract_summary, source_sheets, existing_graphs, task_questions):
    lines = [
        f"# Case Action Brief: `{case_id}`",
        "",
        f"- **Detected Mode**: `{case_mode}`",
        f"- **Indexed Sources**: {len(index.get('sources', []))} | **Indexed Passages**: {len(index.get('paragraphs', []))}",
        f"- **Output Contract Required Fields**: `{contract_summary.get('required_fields') or list(contract_summary.get('declared_properties', {}).keys()) or 'default schema'}`"
        f" (additionalProperties={'allowed' if contract_summary.get('additional_properties_allowed') else 'FALSE'})",
        "",
    ]

    if existing_graphs:
        lines.extend(["## Existing Graph(s) Detected in `/input`", ""])
        for eg in existing_graphs:
            lines.append(f"- `{eg['path']}` — sources={eg['sources']}, nodes={eg['nodes']}, edges={eg['edges']} (pass `--base-graph` to `kg_engine.py build` for incremental update)")
        lines.append("")

    # Critical alerts
    alerts = []
    for item in index.get("missing_materials") or []:
        alerts.append(f"- **MISSING MATERIAL**: `{item.get('source_id')}` — {item.get('reason')}")
    for item in index.get("parse_failures") or []:
        alerts.append(f"- **PARSE FAILURE**: `{item.get('path')}` — {item.get('reason')}")
    for item in index.get("duplicate_conflicts") or []:
        alerts.append(f"- **PARAGRAPH TEXT CONFLICT**: `{item['source_id']}/{item['paragraph_id']}` ({len(item.get('variants', []))} variants — auto-recorded on build)")
    for item in hints.get("homonym_alerts") or []:
        alerts.append(f"- **HOMONYM COLLISION**: `{item['abbreviation']}` -> `{json.dumps(item['expansions_by_source'], ensure_ascii=False)}` (MUST keep distinct + add `identity` conflict!)")
    if alerts:
        lines.extend(["## Critical Alerts", "", *alerts, ""])

    lines.extend(["## Sources & Clean Reading Sheets", "", "| source_id | DOI | Title | Authors | Passages | Reading Sheet |", "|---|---|---|---|---:|---|"])
    for src in index.get("sources", []):
        sid = src["source_id"]
        lines.append(
            f"| `{sid}` | {src.get('doi') or 'none'} | {str(src.get('title') or '').replace('|', '/')} | "
            f"{'; '.join(src.get('authors') or []).replace('|', '/') or 'none'} | {src.get('paragraph_count', 0)} | `{source_sheets.get(sid, '')}` |"
        )
    lines.append("")

    if task_questions:
        lines.extend(["## Detected Questions / Deliverables in `task.md`", ""])
        for q in task_questions[:12]:
            lines.append(f"- {q}")
        lines.append("")

    if seeds["abbreviation_seeds"]:
        lines.extend(["## Pre-Extracted Abbreviations (Verified Quotes in `pre-extracted-seeds.json`)", ""])
        for ab in seeds["abbreviation_seeds"][:25]:
            lines.append(f"- `{ab['abbreviation']}` = **{ab['long_form']}** (`{ab['source_id']}/{ab['paragraph_id']}`)")
        lines.append("")

    if seeds["measurement_seeds"]:
        lines.extend(["## Pre-Extracted Quantitative Measurements & Metrics (Top 30)", ""])
        for ms in seeds["measurement_seeds"][:30]:
            lines.append(f"- `{ms['source_id']}/{ms['paragraph_id']}`: **{ms['expression']}** — “{ms['quote'][:140]}”")
        lines.append("")

    if seeds["table_seeds"]:
        lines.extend(["## Pre-Extracted Tables", ""])
        for tb in seeds["table_seeds"][:15]:
            lines.append(f"- `{tb['source_id']}/{tb['paragraph_id']}` ({tb.get('section')}): {tb['text'][:200]}")
        lines.append("")

    lines.extend(
        [
            "## Next Step: Build `/app/work/kg-spec.json` (Start from `/app/work/kg-spec.starter.json`) and Run `kg_engine.py build`",
            "",
            "- Starter scaffold `/app/work/kg-spec.starter.json` already pre-populates verified `Paper` & `Researcher` nodes and `authored_by` edges.",
            "- Expand with full domain entities (`Material`, `Method`, `Task`, `Metric`, `Result`, `Sample`, `Dataset`, `Condition`), directed edges with `cond` and `claim`, `alignments`, `conflicts`, `uncertainties`, and ≥3 `queries`.",
            "- Write a comprehensive point-by-point scientific report in `/app/work/answer.md` and pass `--answer-file /app/work/answer.md`.",
            "",
        ]
    )
    return "\n".join(lines)


NODE_TYPE_ALIASES = {
    "researcher": "Researcher",
    "researchers": "Researcher",
    "author": "Researcher",
    "authors": "Researcher",
    "scientist": "Researcher",
    "investigator": "Researcher",
    "paper": "Paper",
    "article": "Paper",
    "study": "Paper",
    "publication": "Paper",
    "document": "Paper",
    "source": "Paper",
    "material": "Material",
    "materials": "Material",
    "catalyst": "Material",
    "electrocatalyst": "Material",
    "compound": "Material",
    "chemical": "Material",
    "molecule": "Material",
    "protein": "Material",
    "gene": "Material",
    "drug": "Material",
    "substrate": "Material",
    "electrode": "Material",
    "reagent": "Material",
    "polymer": "Material",
    "nanomaterial": "Material",
    "method": "Method",
    "methods": "Method",
    "methodology": "Method",
    "algorithm": "Method",
    "model": "Method",
    "architecture": "Method",
    "framework": "Method",
    "technique": "Method",
    "protocol": "Method",
    "approach": "Method",
    "pipeline": "Method",
    "assay": "Method",
    "task": "Task",
    "tasks": "Task",
    "benchmark": "Task",
    "application": "Task",
    "problem": "Task",
    "objective": "Task",
    "metric": "Metric",
    "metrics": "Metric",
    "indicator": "Metric",
    "measurement": "Metric",
    "measure": "Metric",
    "score": "Metric",
    "property": "Metric",
    "result": "Result",
    "results": "Result",
    "finding": "Result",
    "findings": "Result",
    "conclusion": "Result",
    "conclusions": "Result",
    "outcome": "Result",
    "performance": "Result",
    "observation": "Result",
    "sample": "Sample",
    "specimen": "Sample",
    "cohort": "Sample",
    "dataset": "Dataset",
    "corpus": "Dataset",
    "benchmark_dataset": "Dataset",
    "condition": "Condition",
    "conditions": "Condition",
    "parameter": "Condition",
    "environment": "Condition",
    "setting": "Condition",
    "concept": "Concept",
    "mechanism": "Concept",
    "theory": "Concept",
    "phenomenon": "Concept",
    "other": "Other",
}

PREDICATE_ALIASES = {
    "uses": "uses",
    "use": "uses",
    "employs": "uses",
    "utilizes": "uses",
    "adopts": "uses",
    "requires": "uses",
    "investigates": "investigates",
    "investigate": "investigates",
    "studies": "investigates",
    "analyzes": "investigates",
    "explores": "investigates",
    "examines": "investigates",
    "evaluates": "evaluates",
    "evaluate": "evaluates",
    "tests": "evaluates",
    "tested_on": "evaluates",
    "evaluated_on": "evaluates",
    "benchmarked_on": "evaluates",
    "measures": "measures",
    "measure": "measures",
    "quantifies": "measures",
    "reports": "reports",
    "report": "reports",
    "presents": "reports",
    "shows": "reports",
    "demonstrates": "reports",
    "achieves": "reports",
    "yields": "reports",
    "exhibits": "reports",
    "compares_with": "compares_with",
    "compare_with": "compares_with",
    "compared_with": "compares_with",
    "compared_to": "compares_with",
    "outperforms": "outperforms",
    "outperform": "outperforms",
    "beats": "outperforms",
    "exceeds": "outperforms",
    "surpasses": "outperforms",
    "superior_to": "outperforms",
    "supports": "supports",
    "support": "supports",
    "confirms": "supports",
    "corroborates": "supports",
    "validates": "supports",
    "contradicts": "contradicts",
    "contradict": "contradicts",
    "refutes": "contradicts",
    "conflicts_with": "contradicts",
    "disagrees_with": "contradicts",
    "has_result": "has_result",
    "has_value": "has_value",
    "has_condition": "has_condition",
    "applied_to": "applied_to",
    "targets": "applied_to",
    "trained_on": "applied_to",
    "part_of": "part_of",
    "component_of": "part_of",
    "belongs_to": "part_of",
    "authored_by": "authored_by",
    "written_by": "authored_by",
    "causes": "causes",
    "cause": "causes",
    "leads_to": "causes",
    "results_in": "causes",
    "induces": "causes",
    "increases": "increases",
    "increase": "increases",
    "improves": "increases",
    "enhances": "increases",
    "raises": "increases",
    "boosts": "increases",
    "decreases": "decreases",
    "decrease": "decreases",
    "reduces": "decreases",
    "lowers": "decreases",
    "inhibits": "decreases",
    "suppresses": "decreases",
    "other": "other",
}


def _normalize_node_type(raw_type):
    if raw_type in validate_graph.NODE_TYPES:
        return raw_type, None
    key = re.sub(r"[\s\-]+", "_", str(raw_type or "").strip().lower())
    if key in NODE_TYPE_ALIASES:
        return NODE_TYPE_ALIASES[key], f"Normalized node type from '{raw_type}' to '{NODE_TYPE_ALIASES[key]}'"
    if raw_type:
        return "Other", f"Preserved custom entity type '{raw_type}'"
    return "Concept", None


def _normalize_predicate(raw_pred, raw_label=None):
    if raw_pred in validate_graph.PREDICATES:
        return raw_pred, raw_label
    key = re.sub(r"[\s\-]+", "_", str(raw_pred or "").strip().lower())
    if key in PREDICATE_ALIASES:
        return PREDICATE_ALIASES[key], raw_label
    if raw_pred:
        return "other", raw_label or str(raw_pred).strip()
    return "other", raw_label or "related_to"


def _normalize_claim_type(raw_claim):
    if raw_claim in validate_graph.VALID_CLAIM_TYPES:
        return raw_claim
    key = re.sub(r"[\s\-]+", "_", str(raw_claim or "").strip().lower())
    mapping = {
        "direct": "author_result",
        "direct_result": "author_result",
        "empirical": "author_result",
        "finding": "author_result",
        "interpretation": "author_interpretation",
        "hypothesis": "author_hypothesis",
        "speculation": "author_hypothesis",
        "tentative": "author_hypothesis",
        "cited": "cited_report",
        "citation": "cited_report",
        "literature": "cited_report",
        "secondary": "cited_report",
    }
    return mapping.get(key, "author_result")


def _build_starter_spec(case_id, case_title, index, seeds, task_questions, hints=None):
    """Build a ready-to-extend kg-spec.starter.json with pre-verified Paper, Researcher anchors & alignment hints."""
    sources_block = {}
    seed_by_sid = {s["source_id"]: s for s in (seeds.get("paper_and_author_seeds") or [])}
    author_nodes_by_norm = {}
    for idx, src in enumerate(index.get("sources", []), 1):
        sid = src["source_id"]
        prefix = f"p{idx}"
        nodes = []
        edges = []
        seed = seed_by_sid.get(sid)
        title = src.get("title") or ""
        if seed and title and title != "Title not supplied in parsed metadata":
            ev_anchor = [{"p": seed["anchor_paragraph_id"], "q": seed["anchor_quote"]}]
            paper_id = f"{prefix}-paper"
            nodes.append(
                {
                    "id": paper_id,
                    "type": "Paper",
                    "name": title,
                    "scope": "study_instance",
                    "ev": ev_anchor,
                }
            )
            for a_idx, author in enumerate(src.get("authors") or [], 1):
                auth_id = f"{prefix}-auth{a_idx}"
                nodes.append(
                    {
                        "id": auth_id,
                        "type": "Researcher",
                        "name": author,
                        "scope": "concept",
                        "ev": ev_anchor,
                    }
                )
                edges.append(
                    {
                        "id": f"{prefix}-e-auth{a_idx}",
                        "s": paper_id,
                        "p": "authored_by",
                        "o": auth_id,
                        "cond": "Document author metadata",
                        "claim": "author_result",
                        "ev": ev_anchor,
                    }
                )
                na = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(author).casefold())
                if na:
                    author_nodes_by_norm.setdefault(na, []).append({"source_id": sid, "node_id": auth_id, "name": author})
        sources_block[sid] = {"nodes": nodes, "edges": edges}

    pre_cands = []
    for _, hits in sorted(author_nodes_by_norm.items()):
        if len({h["source_id"] for h in hits}) >= 2:
            pre_cands.append(
                {
                    "kind": "shared_author",
                    "primary": hits[0]["node_id"],
                    "secondary": hits[1]["node_id"],
                    "name": hits[0]["name"],
                    "recommended_decision": "merged",
                }
            )
    for m in (hints or {}).get("cross_paper_abbreviation_matches") or []:
        pre_cands.append(
            {
                "kind": "shared_abbreviation",
                "abbreviation": m.get("abbreviation"),
                "shared_expansion": m.get("shared_expansion"),
                "sources": m.get("sources"),
                "recommended_decision": "merged",
            }
        )
    for h in (hints or {}).get("homonym_alerts") or []:
        pre_cands.append(
            {
                "kind": "homonym_collision",
                "abbreviation": h.get("abbreviation"),
                "expansions_by_source": h.get("expansions_by_source"),
                "recommended_decision": "kept_distinct",
                "note": "Must keep distinct and add 'identity' conflict!",
            }
        )

    return {
        "case_id": case_id or "",
        "topic": case_title or "Scientific literature knowledge graph",
        "_starter_notes": {
            "instructions": "Extend each source's nodes/edges with domain entities (Material, Method, Task, Metric, Result, Sample, Dataset, Condition) and relations, add alignment decisions, conflicts, uncertainties, and >=3 queries (including cross-paper compare). Pass rich answer via --answer-file /app/work/answer.md.",
            "task_questions_detected": task_questions,
            "pre_detected_cross_paper_candidates": pre_cands,
        },
        "sources": sources_block,
        "alignments": [],
        "conflicts": [],
        "uncertainties": [],
        "queries": [],
        "answer": "",
        "extra_contract_fields": {},
    }


def cmd_init(args):
    case = load_json(args.case) if args.case.is_file() else {}
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    index_path = work_dir / "material-index.json"
    explicit = [str(m) for m in (args.material or [])] or None
    index = material_index.build_index(args.input, explicit)
    write_json_atomic(index_path, index)

    existing_graphs = detect_existing_graphs(args.input)
    hints = analyze_corpus.analyze_index(index)
    hints_path = work_dir / "extraction-hints.json"
    write_json_atomic(hints_path, hints)

    sources_dir = work_dir / "sources"
    source_sheets = analyze_corpus.write_per_source_sheets(index, hints, sources_dir) if index.get("paragraphs") else {}

    digest_path = work_dir / "corpus-digest.md"
    digest_path.write_text(analyze_corpus.render_digest_markdown(index, hints, source_files=source_sheets), encoding="utf-8", newline="\n")

    seeds = extract_verified_seeds(index, hints)
    seeds_path = work_dir / "pre-extracted-seeds.json"
    write_json_atomic(seeds_path, seeds)

    props, req, addl = bootstrap_case._schema_props(case.get("output_contract", {})) if isinstance(case, dict) else ({}, [], True)
    contract_summary = {
        "case_id": case_id,
        "has_custom_contract": bool(props),
        "required_fields": req,
        "declared_properties": {
            k: {
                "type": v.get("type") if isinstance(v, dict) else None,
                "enum": v.get("enum") if isinstance(v, dict) else None,
                "items_type": (v.get("items") or {}).get("type") if isinstance(v, dict) and isinstance(v.get("items"), dict) else None,
            }
            for k, v in props.items()
        },
        "additional_properties_allowed": addl is not False,
    }
    write_json_atomic(work_dir / "contract-summary.json", contract_summary)

    # Determine case mode
    if existing_graphs:
        case_mode = "incremental_update"
    elif len(index.get("sources", [])) < 2 or index.get("missing_materials") or index.get("parse_failures"):
        case_mode = "single_paper_or_partial"
    else:
        case_mode = "multi_paper_build"

    task_questions = extract_task_questions(Path(args.input) / "task.md")
    starter_path = work_dir / "kg-spec.starter.json"
    case_title = case.get("title") if isinstance(case, dict) else None
    starter_spec = _build_starter_spec(case_id, case_title, index, seeds, task_questions, hints=hints)
    write_json_atomic(starter_path, starter_spec)
    starter_blocks_path = work_dir / "kg-blocks.starter.txt"
    starter_blocks_path.write_text(_render_kg_starter_blocks(starter_spec), encoding="utf-8", newline="\n")

    brief_path = work_dir / "case-brief.md"
    brief_path.write_text(
        render_case_brief(case_id, case_mode, index, hints, seeds, contract_summary, source_sheets, existing_graphs, task_questions),
        encoding="utf-8",
        newline="\n",
    )

    # Non-overwriting early partial result.json checkpoint
    result_path = output_dir / "result.json"
    if result_path.exists():
        checkpoint = "preserved_existing"
    else:
        early = {}
        if case_id is not None:
            early["case_id"] = case_id
        for k, prop in props.items():
            if k != "case_id":
                early[k] = bootstrap_case._placeholder(k, prop)
        for r in req:
            if r not in early:
                early[r] = bootstrap_case._placeholder(r, props.get(r))
        if addl is not False:
            early.setdefault("status", "partial")
            early.setdefault("sources", index.get("sources", []))
            early.setdefault("uncertainties", ["Early init checkpoint; scientific extraction and build in progress."])
        write_json_atomic(result_path, early)
        checkpoint = "created_partial"

    summary = {
        "status": "ok" if not index.get("errors") else "index_errors",
        "case_id": case_id,
        "case_mode": case_mode,
        "brief_path": str(brief_path),
        "starter_spec_path": str(starter_path),
        "starter_blocks_path": str(starter_blocks_path),
        "seeds_path": str(seeds_path),
        "index_path": str(index_path),
        "source_sheets": source_sheets,
        "existing_graphs": existing_graphs,
        "sources": [
            {"source_id": s["source_id"], "doi": s.get("doi"), "title": s.get("title"), "paragraphs": s.get("paragraph_count", 0)}
            for s in index.get("sources", [])
        ],
        "seed_counts": {
            "abbreviations": len(seeds["abbreviation_seeds"]),
            "homonym_alerts": len(seeds["homonym_alerts"]),
            "measurements": len(seeds["measurement_seeds"]),
            "tables": len(seeds["table_seeds"]),
            "shared_terms": len(seeds["cross_paper_shared_terms"]),
        },
        "missing_materials": index.get("missing_materials", []),
        "parse_failures": index.get("parse_failures", []),
        "duplicate_conflicts": len(index.get("duplicate_conflicts", [])),
        "errors": index.get("errors", []),
        "result_checkpoint": checkpoint,
    }
    write_json_atomic(work_dir / "bootstrap-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 2 if index.get("errors") else 0


# ---------------------------------------------------------------------------
# Compact spec compilation helpers
# ---------------------------------------------------------------------------

def _expand_evidence(raw_ev, default_source, default_strength="direct"):
    out = []
    for item in raw_ev or []:
        if not isinstance(item, dict):
            continue
        rec = {
            "source_id": item.get("source_id") or item.get("src") or default_source,
            "paragraph_id": item.get("paragraph_id") or item.get("p") or item.get("pid"),
            "quote": item.get("quote") or item.get("q") or "",
            "strength": item.get("strength") or default_strength,
        }
        for opt in ("section", "locator_type", "page", "table_or_figure", "verbatim_mention"):
            if item.get(opt) is not None:
                rec[opt] = item[opt]
        out.append(rec)
    return out


def _expand_source_fragment(sid, src_block, case_id, topic):
    nodes = []
    for raw_n in src_block.get("nodes") or []:
        nid = raw_n.get("node_id") or raw_n.get("id")
        ev = _expand_evidence(raw_n.get("evidence") or raw_n.get("ev"), sid, raw_n.get("default_strength", "direct"))
        attrs = []
        for raw_a in raw_n.get("attributes") or raw_n.get("attrs") or []:
            if not isinstance(raw_a, dict):
                continue
            a_ev = _expand_evidence(raw_a.get("evidence") or raw_a.get("ev"), raw_a.get("source_id") or sid, "direct")
            if not a_ev and (raw_a.get("p") or raw_a.get("paragraph_id")) and (raw_a.get("q") or raw_a.get("quote")):
                a_ev = _expand_evidence([raw_a], raw_a.get("source_id") or sid, "direct")
            attr_obj = {
                "name": raw_a.get("name"),
                "value": raw_a.get("value"),
                "unit": raw_a.get("unit"),
                "source_id": raw_a.get("source_id") or sid,
                "conditions": raw_a.get("conditions") or raw_a.get("cond") or "所供正文未报告",
            }
            if a_ev:
                attr_obj["evidence"] = a_ev
            attrs.append(attr_obj)
        norm_type, type_note = _normalize_node_type(raw_n.get("type", "Concept"))
        scope_val = raw_n.get("scope", "concept")
        if scope_val not in ("concept", "study_instance"):
            scope_val = "study_instance" if norm_type in ("Paper", "Result", "Sample") else "concept"
        node_obj = {
            "node_id": nid,
            "type": norm_type,
            "canonical_name": raw_n.get("canonical_name") or raw_n.get("name") or "",
            "scope": scope_val,
            "aliases": list(raw_n.get("aliases") or []),
            "source_ids": list(raw_n.get("source_ids") or [sid]),
            "attributes": attrs,
            "evidence": ev,
        }
        if type_note and not raw_n.get("definition_note"):
            node_obj["definition_note"] = type_note
        for opt in ("surface_forms", "attribution", "definition_note"):
            if raw_n.get(opt) is not None:
                node_obj[opt] = raw_n[opt]
        nodes.append(node_obj)

    edges = []
    for raw_e in src_block.get("edges") or []:
        eid = raw_e.get("edge_id") or raw_e.get("id")
        origin_val = str(raw_e.get("origin") or "").strip().lower()
        modality_val = str(raw_e.get("modality") or "").strip().lower()
        claim = _normalize_claim_type(
            "cited_report" if origin_val == "cited" else (
                "author_hypothesis" if modality_val == "hypothesis" else (raw_e.get("claim_type") or raw_e.get("claim") or "author_result")
            )
        )
        strength = raw_e.get("evidence_strength") or raw_e.get("strength")
        if claim == "cited_report":
            strength = "secondary"
        elif claim == "author_hypothesis" or modality_val in ("hedged", "speculative"):
            strength = "tentative"
        elif strength not in validate_graph.VALID_STRENGTHS:
            strength = "direct"
        ev = _expand_evidence(raw_e.get("evidence") or raw_e.get("ev"), sid, strength)
        norm_pred, norm_pred_label = _normalize_predicate(
            raw_e.get("predicate") or raw_e.get("p"),
            raw_e.get("predicate_label"),
        )
        # Computed-never-declared strength guard (EXIST-D pattern): inspect verbatim quotes for citation / hedge / causal-from-association overclaims
        if raw_e.get("auto_compute_strength", True) and claim == "author_result" and strength == "direct":
            q_joined = " ".join(str(x.get("quote") or "") for x in ev)
            if q_joined:
                if audit_graph.CITATION_RE.search(q_joined):
                    claim = "cited_report"
                    strength = "secondary"
                elif audit_graph.SPECULATION_RE.search(q_joined):
                    strength = "tentative"
                elif norm_pred in audit_graph.CAUSAL_PREDICATES and audit_graph.ASSOC_ONLY_RE.search(q_joined) and not audit_graph.CAUSAL_WORDING_RE.search(q_joined):
                    strength = "tentative"
                for item in ev:
                    item["strength"] = strength
        edge_obj = {
            "edge_id": eid,
            "subject": raw_e.get("subject") or raw_e.get("s"),
            "predicate": norm_pred,
            "object": raw_e.get("object") or raw_e.get("o"),
            "conditions": raw_e.get("conditions") or raw_e.get("cond") or "所供正文未报告",
            "claim_type": claim,
            "evidence_strength": strength,
            "source_ids": list(raw_e.get("source_ids") or [sid]),
            "evidence": ev,
        }
        if norm_pred == "other" or norm_pred_label:
            edge_obj["predicate_label"] = norm_pred_label or str(raw_e.get("predicate") or raw_e.get("p") or "related_to")
        if raw_e.get("metric_context"):
            edge_obj["metric_context"] = raw_e["metric_context"]
        edges.append(edge_obj)

    return {
        "schema_version": "1.0",
        "case_id": case_id,
        "topic": topic,
        "sources": [],
        "nodes": nodes,
        "edges": edges,
        "alignments": list(src_block.get("alignments") or []),
        "conflicts": list(src_block.get("conflicts") or []),
        "uncertainties": list(src_block.get("uncertainties") or []),
        "change_log": list(src_block.get("change_log") or []),
    }


def _expand_conflict(raw_c, idx_num, node_lookup, edge_lookup, id_remap=None):
    id_remap = id_remap or {}
    rel_nodes = [id_remap.get(n, n) for n in (raw_c.get("related_node_ids") or raw_c.get("nodes") or [])]
    rel_edges = [id_remap.get(e, e) for e in (raw_c.get("related_edge_ids") or raw_c.get("edges") or [])]
    ev = _expand_evidence(raw_c.get("evidence") or raw_c.get("ev"), None, "direct")
    if not ev:
        target_srcs = set(raw_c.get("source_ids") or raw_c.get("sources") or [])
        # Auto-bind verbatim evidence from related edges / attributes / nodes
        for eid in rel_edges:
            eobj = edge_lookup.get(eid)
            if eobj and eobj.get("evidence"):
                for eitem in eobj["evidence"]:
                    if not target_srcs or eitem.get("source_id") in target_srcs:
                        ev.append(copy.deepcopy(eitem))
                        break
        for nid in rel_nodes:
            nobj = node_lookup.get(nid)
            if not nobj:
                continue
            seen_s = {x.get("source_id") for x in ev}
            if raw_c.get("kind") == "numeric":
                for attr in nobj.get("attributes") or []:
                    asid = attr.get("source_id")
                    if asid not in seen_s and (not target_srcs or asid in target_srcs) and attr.get("evidence"):
                        ev.append(copy.deepcopy(attr["evidence"][0]))
                        seen_s.add(asid)
            for eitem in nobj.get("evidence") or []:
                esid = eitem.get("source_id")
                if esid not in seen_s and (not target_srcs or esid in target_srcs):
                    ev.append(copy.deepcopy(eitem))
                    seen_s.add(esid)
    # Deduplicate evidence
    ev = merge_graphs.object_unique(ev)
    out = {
        "conflict_id": raw_c.get("conflict_id") or raw_c.get("id") or f"x-{idx_num:03d}",
        "kind": raw_c.get("kind", "qualitative"),
        "description": raw_c.get("description") or raw_c.get("desc") or "",
        "resolution": raw_c.get("resolution", "both_retained"),
        "related_node_ids": merge_graphs.ordered_unique(rel_nodes),
        "related_edge_ids": merge_graphs.ordered_unique(rel_edges),
        "evidence": ev,
    }
    if raw_c.get("source_ids") or raw_c.get("sources"):
        out["source_ids"] = list(raw_c.get("source_ids") or raw_c.get("sources"))
    return out


def _expand_uncertainty(raw_u, idx_num, id_remap=None):
    id_remap = id_remap or {}
    rel_nodes = [id_remap.get(n, n) for n in (raw_u.get("related_node_ids") or raw_u.get("nodes") or [])]
    rel_edges = [id_remap.get(e, e) for e in (raw_u.get("related_edge_ids") or raw_u.get("edges") or [])]
    ev = _expand_evidence(raw_u.get("evidence") or raw_u.get("ev"), None, "direct")
    pids = list(raw_u.get("paragraph_ids") or [e["paragraph_id"] for e in ev if e.get("paragraph_id")])
    sids = list(raw_u.get("source_ids") or raw_u.get("sources") or [e["source_id"] for e in ev if e.get("source_id")])
    return {
        "uncertainty_id": raw_u.get("uncertainty_id") or raw_u.get("id") or f"u-{idx_num:03d}",
        "kind": raw_u.get("kind", "not_reported"),
        "description": raw_u.get("description") or raw_u.get("desc") or "",
        "source_ids": merge_graphs.ordered_unique(sids),
        "paragraph_ids": merge_graphs.ordered_unique(pids),
        "related_node_ids": merge_graphs.ordered_unique(rel_nodes),
        "related_edge_ids": merge_graphs.ordered_unique(rel_edges),
        "evidence": ev,
    }


def _auto_augment_queries(queries, graph):
    """Ensure >=3 valid executed queries (incl. cross-paper compare if multi-source)."""
    qlist = copy.deepcopy(queries or [])
    used_ids = {q.get("query_id") for q in qlist if isinstance(q, dict)}
    added = []

    def next_qid(prefix="q-auto"):
        n = 1
        while f"{prefix}-{n}" in used_ids:
            n += 1
        qid = f"{prefix}-{n}"
        used_ids.add(qid)
        return qid

    sources = graph.get("sources", [])
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])

    # Ensure cross-source compare if multi-source and none present
    if len(sources) > 1 and not any(q.get("type") == "compare" for q in qlist):
        multi_node = next((n for n in nodes if len(n.get("source_ids", [])) >= 2), None)
        if multi_node:
            q = {
                "query_id": next_qid("q-cmp"),
                "question": f"How do the supplied papers compare on {multi_node['canonical_name']}?",
                "type": "compare",
                "node": multi_node["node_id"],
            }
            qlist.append(q)
            added.append(q["query_id"])
        elif len(nodes) >= 2:
            s0 = sources[0]["source_id"]
            s1 = sources[1]["source_id"]
            n0 = next((n for n in nodes if s0 in n.get("source_ids", [])), nodes[0])
            n1 = next((n for n in nodes if s1 in n.get("source_ids", []) and n["node_id"] != n0["node_id"]), nodes[1])
            q = {
                "query_id": next_qid("q-cmp"),
                "question": f"Compare {n0['canonical_name']} and {n1['canonical_name']} across sources.",
                "type": "compare",
                "nodes": [n0["node_id"], n1["node_id"]],
            }
            qlist.append(q)
            added.append(q["query_id"])

    if len(qlist) < 3 and edges:
        pred = edges[0]["predicate"]
        q = {
            "query_id": next_qid("q-rel"),
            "question": f"Which grounded '{pred}' relations are reported in the supplied papers?",
            "type": "relation",
            "predicate": pred,
        }
        qlist.append(q)
        added.append(q["query_id"])

    if len(qlist) < 3:
        q = {
            "query_id": next_qid("q-aud"),
            "question": "What conflicts, homonym boundaries, or uncertainties are recorded in the graph?",
            "type": "conflicts_and_uncertainties",
        }
        qlist.append(q)
        added.append(q["query_id"])

    if len(qlist) < 3 and nodes:
        q = {
            "query_id": next_qid("q-ent"),
            "question": f"Which graph node represents {nodes[0]['canonical_name']}?",
            "type": "find_entity",
            "name": nodes[0]["canonical_name"],
        }
        qlist.append(q)
        added.append(q["query_id"])

    return qlist, added


def _snap_ev_quotes(ev_list, para_map):
    for ev in ev_list or []:
        if not isinstance(ev, dict):
            continue
        sid = ev.get("source_id")
        pid = ev.get("paragraph_id")
        quote = ev.get("quote", "")
        if not sid or not pid or not quote:
            continue
        for cand in para_map.get((sid, pid), []):
            snapped, _ = prepare_fragment.snap_quote_in_text(quote, cand.get("text", ""))
            if snapped:
                ev["quote"] = snapped
                if not ev.get("section") and cand.get("section"):
                    ev["section"] = cand["section"]
                break


def _rescue_cross_source_compare_query(current, existing_queries):
    """Build a guaranteed cross-source compare query when multi-source graph lacks one."""
    used_ids = {q.get("query_id") for q in existing_queries if isinstance(q, dict)}
    n = 1
    while f"q-cmp-rescue-{n}" in used_ids:
        n += 1
    qid = f"q-cmp-rescue-{n}"

    nodes = current.get("nodes", [])
    edges = current.get("edges", [])
    node_map = {node["node_id"]: node for node in nodes}

    # Count distinct sources of incident edges + attributes for each node
    stmt_sources = {nid: set() for nid in node_map}
    for edge in edges:
        for ev in edge.get("evidence") or []:
            esid = ev.get("source_id")
            if esid:
                stmt_sources.setdefault(edge["subject"], set()).add(esid)
                stmt_sources.setdefault(edge["object"], set()).add(esid)
    for nid, node in node_map.items():
        for attr in node.get("attributes") or []:
            if attr.get("source_id"):
                stmt_sources[nid].add(attr["source_id"])

    multi_stmt_nodes = [
        (len(stmt_sources[nid]), nid)
        for nid, srcs in stmt_sources.items()
        if len(srcs) >= 2
    ]
    if multi_stmt_nodes:
        multi_stmt_nodes.sort(key=lambda item: (-item[0], item[1]))
        target_id = multi_stmt_nodes[0][1]
        return {
            "query_id": qid,
            "question": f"Compare statements and metrics for {node_map[target_id]['canonical_name']} across papers.",
            "type": "compare",
            "node": target_id,
        }

    # Otherwise select one active node from each of two distinct sources
    by_src = {}
    for nid, srcs in sorted(stmt_sources.items()):
        for s in sorted(srcs):
            by_src.setdefault(s, []).append(nid)
    if len(by_src) >= 2:
        src_keys = sorted(by_src.keys())
        n0 = by_src[src_keys[0]][0]
        n1 = next((x for x in by_src[src_keys[1]] if x != n0), by_src[src_keys[1]][0])
        return {
            "query_id": qid,
            "question": f"Compare {node_map[n0]['canonical_name']} ({src_keys[0]}) and {node_map[n1]['canonical_name']} ({src_keys[1]}) across sources.",
            "type": "compare",
            "nodes": sorted({n0, n1}),
        }
    return None


def _write_progressive_partial(case, output_dir, graph, reason_msg, index):
    """Update result.json with real extracted nodes in partial status if build stops early."""
    if not graph or not graph.get("nodes"):
        return
    contract = case.get("output_contract") if isinstance(case, dict) else None
    fields = assemble_result.contract_fields(contract) if contract else dict(assemble_result.DEFAULT_FIELDS)
    addl_allowed = assemble_result._additional_properties_allowed(contract)
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else graph.get("case_id")
    uncertainties = list(graph.get("uncertainties") or []) + [
        {
            "uncertainty_id": "u-partial-build",
            "kind": "unresolved_relation",
            "description": reason_msg,
            "source_ids": [s.get("source_id") for s in graph.get("sources", []) if s.get("source_id")],
            "paragraph_ids": [],
            "related_node_ids": [],
            "related_edge_ids": [],
            "evidence": [],
        }
    ]
    partial_graph = copy.deepcopy(graph)
    partial_graph["uncertainties"] = uncertainties
    dummy_qp = {"case_id": case_id, "graph_sha256": query_graph.graph_hash(partial_graph), "query_count": 0, "queries": [], "invalid_query_count": 0}
    dummy_val = {"valid": False, "mode": "partial", "errors": [{"code": "partial_checkpoint", "message": reason_msg}]}
    assembled = assemble_result.assemble_result(
        case,
        partial_graph,
        dummy_qp,
        dummy_val,
        output_dir,
        draft={"status": "partial", "run_status": "partial", "answer": f"Partial graph checkpoint ({len(partial_graph['nodes'])} nodes, {len(partial_graph['edges'])} edges): {reason_msg}"},
        index=index,
    )
    if addl_allowed or "status" in fields or "run_status" in fields:
        write_json_atomic(output_dir / "result.json", assembled)


_KG_BLOCK_HDR_RE = re.compile(r"^(?:===|@@)\s+([A-Za-z][A-Za-z0-9_-]*)(?:\s+(.+?))?\s*$")
_KG_BLOCK_KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)\s*:\s*(.*)$")
_KG_ALLOWED_FIELDS = {
    "meta": {"case_id", "topic", "status", "answer"},
    "entity": {"node_id", "id", "source", "source_id", "name", "canonical_name", "type", "scope", "aliases", "surface_forms", "ev", "paragraph_id", "quote", "attrs", "attributes"},
    "edge": {"edge_id", "id", "source", "source_id", "s", "subject", "p", "predicate", "predicate_label", "o", "object", "cond", "conditions", "claim", "claim_type", "strength", "evidence_strength", "origin", "modality", "ev", "paragraph_id", "quote"},
    "align": {"alignment_id", "id", "primary", "primary_node_id", "secondary", "secondary_node_id", "decision", "rationale", "allow_instance_merge", "homonym_risk"},
    "conflict": {"conflict_id", "id", "kind", "nodes", "related_node_ids", "edges", "related_edge_ids", "sources", "source_ids", "description", "resolution", "ev", "quote"},
    "uncertainty": {"uncertainty_id", "id", "kind", "nodes", "related_node_ids", "edges", "related_edge_ids", "sources", "source_ids", "description", "ev", "quote"},
    "query": {"query_id", "id", "type", "question", "node", "nodes", "name", "subject", "source", "object", "target", "from", "to", "predicate", "predicates", "relation", "source_id", "claim_type", "evidence_strength", "min_strength", "max_depth", "directed", "type_filter", "scope", "kind"},
}


def _parse_kg_blocks(text):
    blocks = []
    cur = None
    cur_key = None
    cur_buf = []

    def _flush_field():
        nonlocal cur_key, cur_buf
        if cur is not None and cur_key is not None:
            val = "\n".join(cur_buf).strip("\n")
            if cur_key in cur["fields"]:
                prev = cur["fields"][cur_key]
                cur["fields"][cur_key] = prev + [val] if isinstance(prev, list) else [prev, val]
            else:
                cur["fields"][cur_key] = val
        cur_key = None
        cur_buf = []

    def _flush_block():
        nonlocal cur
        _flush_field()
        if cur is not None:
            blocks.append(cur)
        cur = None

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        hm = _KG_BLOCK_HDR_RE.match(raw)
        if hm:
            _flush_block()
            cur = {"kind": hm.group(1).lower(), "id": (hm.group(2) or "").strip(), "fields": {}}
            continue
        if cur is None:
            continue
        kv = _KG_BLOCK_KV_RE.match(raw)
        if kv:
            ck = kv.group(1).lower()
            wf = _KG_ALLOWED_FIELDS.get(cur["kind"])
            if wf is None or ck in wf:
                _flush_field()
                cur_key = ck
                v0 = kv.group(2)
                if v0 != "":
                    cur_buf.append(v0)
                continue
        if cur_key is not None:
            cur_buf.append(raw)
    _flush_block()
    return blocks


def _render_kg_starter_blocks(starter_spec):
    """Render zero-escape `===` block DSL starter for multi-file per-paper authoring."""
    lines = [
        "# Zero-Escape KG Blocks (split across p1.txt, p2.txt, align_queries.txt; later same-ID blocks override earlier ones!)",
        "# Evidence strength is computed automatically from claim/origin/modality & verbatim quote cues.",
        "",
        "=== meta",
        f"case_id: {starter_spec.get('case_id', '')}",
        f"topic: {starter_spec.get('topic', '')}",
        "",
    ]
    for sid, blk in (starter_spec.get("sources") or {}).items():
        lines.append(f"# --- Source: {sid} ---")
        for n in (blk.get("nodes") or []):
            ev0 = (n.get("ev") or [{}])[0] if isinstance(n.get("ev"), list) else {}
            lines.extend([
                f"=== entity {n.get('id', '')}",
                f"source: {sid}",
                f"name: {n.get('name', '')}",
                f"type: {n.get('type', 'Concept')}",
                f"scope: {n.get('scope', 'concept')}",
                f"ev: {ev0.get('p', '')}",
                f"quote: {ev0.get('q', '')}",
                "",
            ])
        for e in (blk.get("edges") or []):
            ev0 = (e.get("ev") or [{}])[0] if isinstance(e.get("ev"), list) else {}
            lines.extend([
                f"=== edge {e.get('id', '')}",
                f"source: {sid}",
                f"s: {e.get('s', '')}",
                f"p: {e.get('p', '')}",
                f"o: {e.get('o', '')}",
                f"cond: {e.get('cond', '')}",
                f"claim: {e.get('claim', 'author_result')}",
                f"ev: {ev0.get('p', '')}",
                f"quote: {ev0.get('q', '')}",
                "",
            ])
    lines.extend([
        "# === align a-001",
        "# primary: s1-n1",
        "# secondary: s2-n1",
        "# decision: merged | kept_distinct | candidate_unresolved",
        "# rationale: Cite explicit shared definition or homonym expansion evidence",
        "",
        "# === query q-001",
        "# type: compare | relation | path | subgraph | attribute | conflicts_and_uncertainties | unsupported | find_entity",
        "# question: How do the supplied papers compare on ...?",
        "# node: s1-n1",
        "",
    ])
    return "\n".join(lines)


def _split_csv_tokens(raw):
    if isinstance(raw, list):
        out = []
        for x in raw:
            out.extend(_split_csv_tokens(x))
        return out
    return [t.strip() for t in re.split(r"[,;\n]+", str(raw or "")) if t.strip()]


def _parse_block_ev(fields, default_sid=None):
    ev_raw = fields.get("ev") or fields.get("paragraph_id")
    q_raw = fields.get("quote")
    if not ev_raw and not q_raw:
        return []
    ev_list = ev_raw if isinstance(ev_raw, list) else [ev_raw or ""]
    q_list = q_raw if isinstance(q_raw, list) else [q_raw or ""]
    out = []
    for idx in range(max(len(ev_list), len(q_list))):
        er = str(ev_list[idx] if idx < len(ev_list) else ev_list[-1]).strip()
        qr = str(q_list[idx] if idx < len(q_list) else q_list[-1]).strip()
        if not er and not qr:
            continue
        if "|" in er and not qr:
            p_part, qr = er.split("|", 1)
            er, qr = p_part.strip(), qr.strip()
        sid = default_sid
        pid = er
        if "/" in er:
            s_part, p_part = er.split("/", 1)
            sid, pid = s_part.strip(), p_part.strip()
        item = {"p": pid, "q": qr}
        if sid:
            item["s"] = sid
        out.append(item)
    return out


def load_spec_from_blocks(block_paths, base_spec=None, index=None):
    """Load/merge zero-escape `===` KG block files with idempotent ID override."""
    spec = copy.deepcopy(base_spec) if isinstance(base_spec, dict) else {
        "case_id": "", "topic": "", "sources": {}, "alignments": [],
        "conflicts": [], "uncertainties": [], "queries": [], "answer": "", "extra_contract_fields": {},
    }
    default_sids = [s["source_id"] for s in (index or {}).get("sources", []) if isinstance(s, dict) and s.get("source_id")]
    sources_map = {}
    for sid, blk in (spec.get("sources") or {}).items():
        sources_map[sid] = {
            "nodes": {str(n.get("node_id") or n.get("id")): dict(n) for n in (blk.get("nodes") or []) if isinstance(n, dict)},
            "edges": {str(e.get("edge_id") or e.get("id")): dict(e) for e in (blk.get("edges") or []) if isinstance(e, dict)},
        }
    align_map = {str(a.get("alignment_id") or f"a-{i}"): dict(a) for i, a in enumerate(spec.get("alignments") or [], 1) if isinstance(a, dict)}
    conf_map = {str(c.get("conflict_id") or c.get("id") or f"x-{i}"): dict(c) for i, c in enumerate(spec.get("conflicts") or [], 1) if isinstance(c, dict)}
    unc_map = {str(u.get("uncertainty_id") or u.get("id") or f"u-{i}"): dict(u) for i, u in enumerate(spec.get("uncertainties") or [], 1) if isinstance(u, dict)}
    q_map = {str(q.get("query_id") or q.get("id") or f"q-{i}"): dict(q) for i, q in enumerate(spec.get("queries") or [], 1) if isinstance(q, dict)}

    def _fstr(f, k):
        v = f.get(k)
        if v is None:
            return ""
        return "\n".join(str(x) for x in v) if isinstance(v, list) else str(v)

    def _infer_sid(f, bid):
        sid = (_fstr(f, "source") or _fstr(f, "source_id")).strip()
        if sid:
            return sid
        ev0 = _fstr(f, "ev").strip()
        if "/" in ev0:
            return ev0.split("/", 1)[0].strip()
        for dsid in default_sids:
            if bid and bid.lower().startswith(dsid.lower() + "-"):
                return dsid
        return default_sids[0] if default_sids else "S1"

    for bp in block_paths:
        raw = Path(bp).read_text(encoding="utf-8-sig")
        for blk in _parse_kg_blocks(raw):
            kind, bid, f = blk["kind"], blk["id"], blk["fields"]
            if kind == "meta":
                for mk in ("case_id", "topic", "status", "answer"):
                    if mk in f and _fstr(f, mk).strip():
                        spec[mk] = _fstr(f, mk).strip()
            elif kind == "entity":
                nid = bid or _fstr(f, "node_id").strip() or _fstr(f, "id").strip()
                sid = _infer_sid(f, nid)
                sblk = sources_map.setdefault(sid, {"nodes": {}, "edges": {}})
                rec = dict(sblk["nodes"].get(nid, {"id": nid}))
                rec["id"] = nid
                if "name" in f or "canonical_name" in f:
                    rec["name"] = (_fstr(f, "name") or _fstr(f, "canonical_name")).strip()
                if "type" in f:
                    rec["type"] = _fstr(f, "type").strip()
                if "scope" in f:
                    rec["scope"] = _fstr(f, "scope").strip()
                if "aliases" in f:
                    rec["aliases"] = _split_csv_tokens(f["aliases"])
                if "surface_forms" in f:
                    rec["surface_forms"] = _split_csv_tokens(f["surface_forms"])
                ev_parsed = _parse_block_ev(f, default_sid=sid)
                if ev_parsed:
                    rec["ev"] = ev_parsed
                if "attrs" in f or "attributes" in f:
                    araw = (_fstr(f, "attrs") or _fstr(f, "attributes")).strip()
                    if araw.startswith("["):
                        rec["attrs"] = json.loads(araw)
                    else:
                        attrs_out = []
                        for ln in araw.splitlines():
                            s_ln = ln.strip().lstrip("-* ").strip()
                            if "=" not in s_ln:
                                continue
                            parts = [p.strip() for p in s_ln.split("|")]
                            k_part, v_part = parts[0].split("=", 1)
                            aobj = {"name": k_part.strip(), "value": v_part.strip()}
                            if len(parts) > 1 and parts[1]:
                                aobj["unit"] = parts[1]
                            if len(parts) > 2 and parts[2]:
                                aobj["cond"] = parts[2]
                            if len(parts) > 3 and parts[3]:
                                aobj["ev"] = [{"s": sid, "p": parts[3], "q": parts[4] if len(parts) > 4 else ""}]
                            attrs_out.append(aobj)
                        if attrs_out:
                            rec["attrs"] = attrs_out
                sblk["nodes"][nid] = rec
            elif kind == "edge":
                eid = bid or _fstr(f, "edge_id").strip() or _fstr(f, "id").strip()
                sid = _infer_sid(f, eid)
                sblk = sources_map.setdefault(sid, {"nodes": {}, "edges": {}})
                rec = dict(sblk["edges"].get(eid, {"id": eid}))
                rec["id"] = eid
                for dst_k, srcs in (("s", ("s", "subject")), ("p", ("p", "predicate")), ("o", ("o", "object")), ("cond", ("cond", "conditions")), ("claim", ("claim", "claim_type")), ("strength", ("strength", "evidence_strength")), ("predicate_label", ("predicate_label",)), ("origin", ("origin",)), ("modality", ("modality",))):
                    for sk in srcs:
                        if sk in f and _fstr(f, sk).strip() != "":
                            rec[dst_k] = _fstr(f, sk).strip()
                ev_parsed = _parse_block_ev(f, default_sid=sid)
                if ev_parsed:
                    rec["ev"] = ev_parsed
                sblk["edges"][eid] = rec
            elif kind == "align":
                aid = bid or _fstr(f, "alignment_id").strip() or f"a-{len(align_map) + 1:03d}"
                rec = dict(align_map.get(aid, {"alignment_id": aid}))
                rec["alignment_id"] = aid
                for dst_k, srcs in (("primary_node_id", ("primary", "primary_node_id")), ("secondary_node_id", ("secondary", "secondary_node_id")), ("decision", ("decision",)), ("rationale", ("rationale",))):
                    for sk in srcs:
                        if sk in f and _fstr(f, sk).strip() != "":
                            rec[dst_k] = _fstr(f, sk).strip()
                if "allow_instance_merge" in f:
                    rec["allow_instance_merge"] = _fstr(f, "allow_instance_merge").strip().lower() in ("true", "yes", "1")
                if "homonym_risk" in f:
                    rec["homonym_risk"] = _fstr(f, "homonym_risk").strip().lower() in ("true", "yes", "1")
                align_map[aid] = rec
            elif kind == "conflict":
                cid = bid or _fstr(f, "conflict_id").strip() or f"x-{len(conf_map) + 1:03d}"
                rec = dict(conf_map.get(cid, {"id": cid}))
                rec["id"] = cid
                for sk in ("kind", "description", "resolution"):
                    if sk in f and _fstr(f, sk).strip():
                        rec[sk] = _fstr(f, sk).strip()
                if "nodes" in f or "related_node_ids" in f:
                    rec["nodes"] = _split_csv_tokens(f.get("nodes") or f.get("related_node_ids"))
                if "edges" in f or "related_edge_ids" in f:
                    rec["edges"] = _split_csv_tokens(f.get("edges") or f.get("related_edge_ids"))
                if "sources" in f or "source_ids" in f:
                    rec["sources"] = _split_csv_tokens(f.get("sources") or f.get("source_ids"))
                ev_p = _parse_block_ev(f)
                if ev_p:
                    rec["ev"] = ev_p
                conf_map[cid] = rec
            elif kind == "uncertainty":
                uid = bid or _fstr(f, "uncertainty_id").strip() or f"u-{len(unc_map) + 1:03d}"
                rec = dict(unc_map.get(uid, {"id": uid}))
                rec["id"] = uid
                for sk in ("kind", "description"):
                    if sk in f and _fstr(f, sk).strip():
                        rec[sk] = _fstr(f, sk).strip()
                if "nodes" in f or "related_node_ids" in f:
                    rec["nodes"] = _split_csv_tokens(f.get("nodes") or f.get("related_node_ids"))
                if "edges" in f or "related_edge_ids" in f:
                    rec["edges"] = _split_csv_tokens(f.get("edges") or f.get("related_edge_ids"))
                if "sources" in f or "source_ids" in f:
                    rec["sources"] = _split_csv_tokens(f.get("sources") or f.get("source_ids"))
                ev_p = _parse_block_ev(f)
                if ev_p:
                    rec["ev"] = ev_p
                unc_map[uid] = rec
            elif kind == "query":
                qid = bid or _fstr(f, "query_id").strip() or f"q-{len(q_map) + 1:03d}"
                rec = dict(q_map.get(qid, {"query_id": qid}))
                rec["query_id"] = qid
                for sk in ("type", "question", "node", "name", "subject", "source", "object", "target", "from", "to", "predicate", "relation", "source_id", "claim_type", "evidence_strength", "min_strength", "type_filter", "scope", "kind"):
                    if sk in f and _fstr(f, sk).strip() != "":
                        rec[sk] = _fstr(f, sk).strip()
                if "nodes" in f:
                    rec["nodes"] = _split_csv_tokens(f["nodes"])
                if "predicates" in f:
                    rec["predicates"] = _split_csv_tokens(f["predicates"])
                if "max_depth" in f and _fstr(f, "max_depth").strip().isdigit():
                    rec["max_depth"] = int(_fstr(f, "max_depth").strip())
                if "directed" in f:
                    rec["directed"] = _fstr(f, "directed").strip().lower() in ("true", "yes", "1")
                q_map[qid] = rec

    spec["sources"] = {sid: {"nodes": list(v["nodes"].values()), "edges": list(v["edges"].values())} for sid, v in sources_map.items()}
    spec["alignments"] = list(align_map.values())
    spec["conflicts"] = list(conf_map.values())
    spec["uncertainties"] = list(unc_map.values())
    spec["queries"] = list(q_map.values())
    return spec


def _load_answers_file(answers_path):
    if not answers_path or not Path(answers_path).is_file():
        return {}
    raw = Path(answers_path).read_text(encoding="utf-8-sig").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    out = {}
    for line in raw.splitlines():
        m = _KG_BLOCK_KV_RE.match(line.strip())
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def cmd_build(args):
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case = load_json(args.case) if args.case.is_file() else {}
    index = load_json(args.index)

    block_files = []
    for grp in (getattr(args, "blocks", None) or []):
        if isinstance(grp, list):
            block_files.extend(Path(x) for x in grp)
        else:
            block_files.append(Path(grp))

    if not getattr(args, "spec", None) and not block_files:
        print(json.dumps({"status": "failed", "error": "Provide --blocks <file.txt ...> and/or --spec <kg-spec.json>"}, ensure_ascii=False), file=sys.stderr)
        return 2

    spec = load_json(args.spec) if getattr(args, "spec", None) else {}
    if block_files:
        spec = load_spec_from_blocks(block_files, base_spec=spec or None, index=index)
    hints = load_json(args.hints) if args.hints and Path(args.hints).is_file() else (
        load_json(work_dir / "extraction-hints.json") if (work_dir / "extraction-hints.json").is_file() else None
    )
    para_map = {}
    for para in index.get("paragraphs", []):
        para_map.setdefault((para.get("source_id"), para.get("paragraph_id")), []).append(para)

    answer_override = None
    if getattr(args, "answer_file", None) and Path(args.answer_file).is_file():
        answer_override = Path(args.answer_file).read_text(encoding="utf-8-sig").strip()
    elif not str(spec.get("answer") or "").strip():
        default_ans = work_dir / "answer.md"
        if default_ans.is_file():
            answer_override = default_ans.read_text(encoding="utf-8-sig").strip()

    case_id = spec.get("case_id") or (case.get("case_id", case.get("id")) if isinstance(case, dict) else None)
    topic = spec.get("topic") or (case.get("title") if isinstance(case, dict) else None) or "Scientific literature knowledge graph"

    sources_spec = spec.get("sources") or {}
    if not isinstance(sources_spec, dict) or not sources_spec:
        print(json.dumps({"status": "failed", "error": "kg-spec.json requires non-empty 'sources' mapping {source_id: {nodes, edges}}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    # 1. Expand, hydrate, snap quotes, and validate each per-source fragment
    fragments = {}
    prep_reports = {}
    quote_failures = []
    fragment_errors = {}

    for sid, block in sources_spec.items():
        try:
            raw_frag = _expand_source_fragment(sid, block, case_id, topic)
            frag, prep = prepare_fragment.prepare_fragment(
                raw_frag,
                index,
                source_ids=[sid],
                case_id=case_id,
                topic=topic,
                auto_relocate=True,
                sync_index_issues=True,
            )
        except Exception as exc:
            report = {
                "status": "needs_fix",
                "stage": "per_source_preparation",
                "source_id": sid,
                "error": str(exc),
            }
            write_json_atomic(work_dir / "build-report.json", report)
            first_valid = next((f for k_sid, f in fragments.items() if k_sid not in fragment_errors and f.get("nodes")), None)
            _write_progressive_partial(case, output_dir, first_valid, f"Per-source preparation error ({sid}): {exc}", index)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1
        fragments[sid] = frag
        prep_reports[sid] = prep
        write_json_atomic(work_dir / f"graph-{re.sub(r'[^A-Za-z0-9._-]+', '_', sid)}.json", frag)
        if prep["unresolved_quotes"]:
            quote_failures.extend(prep["unresolved_quotes"])
        errs, warns, _ = validate_graph.validate(frag, index, None, None, case_id, True)
        if errs:
            fragment_errors[sid] = errs

    if quote_failures or fragment_errors:
        report = {
            "status": "needs_fix",
            "stage": "per_source_validation",
            "unresolved_quotes": quote_failures,
            "fragment_errors": fragment_errors,
            "snapped_quotes": {sid: r["snapped_quotes"] for sid, r in prep_reports.items() if r["snapped_quotes"]},
            "relocated_paragraphs": {sid: r["relocated_paragraphs"] for sid, r in prep_reports.items() if r["relocated_paragraphs"]},
        }
        write_json_atomic(work_dir / "build-report.json", report)
        first_valid = next((f for sid, f in fragments.items() if sid not in fragment_errors and f.get("nodes")), None)
        _write_progressive_partial(case, output_dir, first_valid, "Per-source validation errors pending fix.", index)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # 2. Sequential N-paper incremental merge (or incremental update onto --base-graph)
    raw_alignments = list(spec.get("alignments") or [])
    strict_alignments = bool(getattr(args, "strict_alignments", False))
    candidate_docs = []
    undecided_all = []
    deferred_all = []
    merge_safety_downgrades = []
    auto_deferred_uncertainties = []
    seen_undecided_pairs = set()
    global_id_remap = {}

    ordered_sids = list(sources_spec.keys())
    if args.base_graph and Path(args.base_graph).is_file():
        current = load_json(args.base_graph)
        incoming_sids = ordered_sids
    else:
        current = fragments[ordered_sids[0]]
        incoming_sids = ordered_sids[1:]

    unmerged_frags = []
    decision_norm_map = {
        "merge": "merged",
        "merged": "merged",
        "keep_distinct": "kept_distinct",
        "kept_distinct": "kept_distinct",
        "distinct": "kept_distinct",
        "separate": "kept_distinct",
        "unresolved": "candidate_unresolved",
        "defer": "candidate_unresolved",
        "candidate_unresolved": "candidate_unresolved",
    }
    for step_idx, next_sid in enumerate(incoming_sids, 1):
        incoming = fragments[next_sid]
        cand_doc = suggest_alignments.suggest(current, incoming, hints=hints)
        candidate_docs.append(cand_doc)
        write_json_atomic(work_dir / f"alignment-candidates-step{step_idx}.json", cand_doc)
        (work_dir / f"alignment-review-step{step_idx}.md").write_text(
            suggest_alignments.render_review_markdown(cand_doc), encoding="utf-8", newline="\n"
        )

        # Also inspect against any prior fragments that could not yet be merged so all N-paper candidates surface in 1 pass
        extra_cands = []
        for prev_frag in unmerged_frags:
            extra_doc = suggest_alignments.suggest(prev_frag, incoming, hints=hints)
            extra_cands.extend(extra_doc.get("candidates", []))

        cur_nodes = {n["node_id"]: n for n in current.get("nodes", [])}
        inc_nodes = {n["node_id"]: n for n in incoming.get("nodes", [])}

        # Filter and normalize decisions relevant to (current, incoming)
        step_decisions = []
        decided_pairs = set()
        for raw_d in raw_alignments:
            p_id = raw_d.get("primary_node_id") or raw_d.get("primary")
            s_id = raw_d.get("secondary_node_id") or raw_d.get("secondary")
            p_id = global_id_remap.get(p_id, p_id)
            if p_id in cur_nodes and s_id in inc_nodes:
                pass
            elif s_id in cur_nodes and p_id in inc_nodes:
                p_id, s_id = s_id, p_id
            else:
                if (p_id, s_id) not in decided_pairs and (s_id, p_id) not in decided_pairs:
                    # Also accept decisions targeting unmerged prior fragments during single-pass check
                    decided_pairs.add((p_id, s_id))
                continue

            raw_action = str(raw_d.get("decision") or "").strip().lower()
            action = decision_norm_map.get(raw_action, raw_d.get("decision") or "candidate_unresolved")
            rationale = str(raw_d.get("rationale") or "").strip()
            allow_inst = raw_d.get("allow_instance_merge") is True

            # Safety guard: prevent type/scope/study_instance ValueError crashes during merge
            p_node = cur_nodes[p_id]
            s_node = inc_nodes[s_id]
            if action == "merged":
                if p_node.get("type") == "Researcher" and s_node.get("type") == "Researcher" and p_node.get("scope") == s_node.get("scope") == "study_instance":
                    allow_inst = True
                elif p_node.get("type") != s_node.get("type") or p_node.get("scope") != s_node.get("scope") or (
                    p_node.get("scope") == "study_instance" and not allow_inst
                ):
                    reason = (
                        f"Auto-downgraded 'merged' to 'kept_distinct' to protect distinct type/scope/study_instance "
                        f"({p_node.get('type')}/{p_node.get('scope')} vs {s_node.get('type')}/{s_node.get('scope')})."
                    )
                    action = "kept_distinct"
                    rationale = f"{rationale} [{reason}]".strip() if rationale else reason
                    merge_safety_downgrades.append(
                        {"step": step_idx, "primary_node_id": p_id, "secondary_node_id": s_id, "reason": reason}
                    )

            if not rationale:
                rationale = f"Explicit decision '{action}' comparing {p_node.get('canonical_name')} and {s_node.get('canonical_name')}."

            ev = _expand_evidence(raw_d.get("evidence") or raw_d.get("ev"), None, "direct")
            if ev:
                _snap_ev_quotes(ev, para_map)
            if len(ev) < 2:
                ev = []
                if cur_nodes[p_id].get("evidence"):
                    ev.append(copy.deepcopy(cur_nodes[p_id]["evidence"][0]))
                if inc_nodes[s_id].get("evidence"):
                    ev.append(copy.deepcopy(inc_nodes[s_id]["evidence"][0]))
            dec_obj = {
                "primary_node_id": p_id,
                "secondary_node_id": s_id,
                "decision": action,
                "rationale": rationale,
                "evidence": ev,
            }
            if allow_inst:
                dec_obj["allow_instance_merge"] = True
            for opt in ("alignment_id", "match_signals", "homonym_risk"):
                if opt in raw_d:
                    dec_obj[opt] = raw_d[opt]
            step_decisions.append(dec_obj)
            decided_pairs.add((p_id, s_id))

        missing_cands = [
            c for c in (cand_doc.get("candidates", []) + extra_cands)
            if (c["primary_node_id"], c["secondary_node_id"]) not in decided_pairs
            and (c["secondary_node_id"], c["primary_node_id"]) not in decided_pairs
        ]
        if strict_alignments and (missing_cands or undecided_all):
            for c in missing_cands:
                pair_k = (c["primary_node_id"], c["secondary_node_id"])
                if pair_k in seen_undecided_pairs:
                    continue
                seen_undecided_pairs.add(pair_k)
                undecided_all.append(
                    {
                        "step": step_idx,
                        "primary_node_id": c["primary_node_id"],
                        "primary_name": c["primary_name"],
                        "primary_type": c["primary_type"],
                        "primary_scope": c["primary_scope"],
                        "secondary_node_id": c["secondary_node_id"],
                        "secondary_name": c["secondary_name"],
                        "secondary_type": c["secondary_type"],
                        "secondary_scope": c["secondary_scope"],
                        "homonym_risk": c["homonym_risk"],
                        "match_reasons": c["match_reasons"],
                        "primary_quote": (c["primary_evidence"][0]["quote"] if c.get("primary_evidence") else ""),
                        "secondary_quote": (c["secondary_evidence"][0]["quote"] if c.get("secondary_evidence") else ""),
                    }
                )
            unmerged_frags.append(incoming)
            continue

        # Default v5.0 non-blocking mode: conservatively record any unreviewed candidates as candidate_unresolved + unresolved_identity
        if missing_cands:
            for c in missing_cands:
                pid_c = c["primary_node_id"]
                sid_c = c["secondary_node_id"]
                if (pid_c, sid_c) in decided_pairs or (sid_c, pid_c) in decided_pairs:
                    continue
                if pid_c not in cur_nodes or sid_c not in inc_nodes:
                    continue
                ev_pair = []
                if cur_nodes[pid_c].get("evidence"):
                    ev_pair.append(copy.deepcopy(cur_nodes[pid_c]["evidence"][0]))
                if inc_nodes[sid_c].get("evidence"):
                    ev_pair.append(copy.deepcopy(inc_nodes[sid_c]["evidence"][0]))
                if len({e.get("source_id") for e in ev_pair}) < 2:
                    continue
                reasons_str = ", ".join(c.get("match_reasons") or []) or "heuristic candidate"
                rat = (
                    f"Auto-deferred unreviewed cross-paper candidate ({reasons_str}"
                    f"{'; HOMONYM RISK' if c.get('homonym_risk') else ''}) as conservative candidate_unresolved."
                )
                step_decisions.append(
                    {
                        "primary_node_id": pid_c,
                        "secondary_node_id": sid_c,
                        "decision": "candidate_unresolved",
                        "auto_deferred": True,
                        "homonym_risk": bool(c.get("homonym_risk")),
                        "match_signals": list(c.get("match_reasons") or []),
                        "rationale": rat,
                        "evidence": ev_pair,
                    }
                )
                decided_pairs.add((pid_c, sid_c))
                deferred_all.append(
                    {
                        "step": step_idx,
                        "primary_node_id": pid_c,
                        "primary_name": c["primary_name"],
                        "secondary_node_id": sid_c,
                        "secondary_name": c["secondary_name"],
                        "homonym_risk": bool(c.get("homonym_risk")),
                        "match_reasons": list(c.get("match_reasons") or []),
                    }
                )
                auto_deferred_uncertainties.append(
                    {
                        "id": f"u-defer-{len(auto_deferred_uncertainties) + 1:03d}",
                        "kind": "unresolved_identity",
                        "nodes": [pid_c, sid_c],
                        "ev": ev_pair,
                        "description": f"Identity between {pid_c} ({c['primary_name']}) and {sid_c} ({c['secondary_name']}) conservatively deferred as candidate_unresolved ({reasons_str}).",
                    }
                )

        for d in step_decisions:
            if d["decision"] == "merged":
                global_id_remap[d["secondary_node_id"]] = d["primary_node_id"]

        try:
            current = merge_graphs.merge_graphs(current, incoming, {"decisions": step_decisions, "conflicts": []})
        except Exception as exc:
            report = {
                "status": "needs_fix",
                "stage": "cross_paper_merge",
                "step": step_idx,
                "source_id": next_sid,
                "error": str(exc),
            }
            write_json_atomic(work_dir / "build-report.json", report)
            _write_progressive_partial(case, output_dir, current, f"Cross-paper merge error at step {step_idx} ({next_sid}): {exc}", index)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1

    if strict_alignments and undecided_all:
        write_json_atomic(work_dir / "undecided-candidates.json", {"undecided_candidates": undecided_all})
        report = {
            "status": "needs_alignment_review",
            "stage": "cross_paper_alignment",
            "message": f"{len(undecided_all)} alignment candidate pair(s) need explicit 'merged', 'kept_distinct', or 'candidate_unresolved' decisions in kg-spec.json['alignments'].",
            "undecided_candidates": undecided_all,
        }
        write_json_atomic(work_dir / "build-report.json", report)
        _write_progressive_partial(case, output_dir, current, report["message"], index)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # 3. Attach top-level conflicts & uncertainties + index-level missing/parse failures
    node_lookup = {n["node_id"]: n for n in current.get("nodes", [])}
    edge_lookup = {e["edge_id"]: e for e in current.get("edges", [])}
    existing_cids = {c["conflict_id"] for c in current.get("conflicts", [])}
    for i, raw_c in enumerate(spec.get("conflicts") or [], 1):
        c_obj = _expand_conflict(raw_c, i, node_lookup, edge_lookup, global_id_remap)
        _snap_ev_quotes(c_obj.get("evidence"), para_map)
        while c_obj["conflict_id"] in existing_cids:
            c_obj["conflict_id"] = f"{c_obj['conflict_id']}-{i}"
        existing_cids.add(c_obj["conflict_id"])
        current["conflicts"].append(c_obj)
        current["change_log"].append(
            {
                "change_id": f"c-conf-{len(current['change_log']) + 1:03d}",
                "operation": "conflict_retained",
                "target_ids": c_obj["related_node_ids"] + c_obj["related_edge_ids"],
                "source_id": None,
                "details": c_obj["description"] or "Conflict retained",
            }
        )

    existing_uids = {u["uncertainty_id"] for u in current.get("uncertainties", [])}
    all_raw_uncertainties = list(spec.get("uncertainties") or []) + auto_deferred_uncertainties
    for i, raw_u in enumerate(all_raw_uncertainties, 1):
        u_obj = _expand_uncertainty(raw_u, i, global_id_remap)
        _snap_ev_quotes(u_obj.get("evidence"), para_map)
        while u_obj["uncertainty_id"] in existing_uids:
            u_obj["uncertainty_id"] = f"{u_obj['uncertainty_id']}-{i}"
        existing_uids.add(u_obj["uncertainty_id"])
        current["uncertainties"].append(u_obj)

    # Auto-record missing_materials / parse_failures from material-index.json if not already documented
    for mm in index.get("missing_materials") or []:
        if not any(u.get("kind") == "missing_material" and (mm.get("source_id") or "") in u.get("description", "") for u in current["uncertainties"]):
            uid = f"u-miss-{len(current['uncertainties']) + 1:03d}"
            current["uncertainties"].append(
                {
                    "uncertainty_id": uid,
                    "kind": "missing_material",
                    "description": mm.get("reason", "Missing material referenced by corpus manifest."),
                    "source_ids": [mm["source_id"]] if mm.get("source_id") else [],
                    "paragraph_ids": [],
                    "related_node_ids": [],
                    "related_edge_ids": [],
                    "evidence": [],
                }
            )
    for pf in index.get("parse_failures") or []:
        if not any(u.get("kind") == "parse_failure" and (pf.get("path") or "") in u.get("description", "") for u in current["uncertainties"]):
            uid = f"u-parse-{len(current['uncertainties']) + 1:03d}"
            current["uncertainties"].append(
                {
                    "uncertainty_id": uid,
                    "kind": "parse_failure",
                    "description": f"Failed to parse {pf.get('path')}: {pf.get('reason')}. {pf.get('manual_takeover_hint', '')}".strip(),
                    "source_ids": [pf["source_id"]] if pf.get("source_id") else [],
                    "paragraph_ids": [],
                    "related_node_ids": [],
                    "related_edge_ids": [],
                    "evidence": [],
                }
            )

    graph_path = output_dir / "knowledge-graph.json"
    write_json_atomic(graph_path, current)

    # 4. Run quality & discrepancy audit
    audit = audit_graph.audit_graph(current)
    write_json_atomic(work_dir / "graph-audit.json", audit)
    (work_dir / "graph-audit.md").write_text(audit_graph.render_audit_markdown(audit), encoding="utf-8", newline="\n")

    # 5. Execute deterministic queries (auto-remapping retired IDs + self-healing canonical names -> node_id!)
    allow_incomplete = bool(index.get("missing_materials") or index.get("parse_failures") or len(current["sources"]) < len(index.get("sources", [])))
    raw_queries = copy.deepcopy(spec.get("queries") or [])
    node_map = {n["node_id"]: n for n in current["nodes"]}
    edge_map = {e["edge_id"]: e for e in current["edges"]}
    label_to_node_ids = {}
    for nid, nobj in node_map.items():
        for lbl in [nobj.get("canonical_name")] + list(nobj.get("aliases") or []):
            nl = str(lbl or "").strip().casefold()
            if nl:
                label_to_node_ids.setdefault(nl, [])
                if nid not in label_to_node_ids[nl]:
                    label_to_node_ids[nl].append(nid)

    def _heal_node_ref(val):
        if not isinstance(val, str):
            return val
        remapped = global_id_remap.get(val, val)
        if remapped in node_map:
            return remapped
        cands = label_to_node_ids.get(remapped.strip().casefold(), [])
        return cands[0] if len(cands) == 1 else remapped

    for q in raw_queries:
        if q.get("type") == "find_entity" and not q.get("name") and q.get("node"):
            q["name"] = q["node"]
        for field in ("node", "subject", "object", "from", "to"):
            if isinstance(q.get(field), str):
                q[field] = _heal_node_ref(q[field])
        if isinstance(q.get("nodes"), list):
            q["nodes"] = [_heal_node_ref(x) for x in q["nodes"]]
    final_queries, auto_added_qids = _auto_augment_queries(raw_queries, current)

    q_results = [
        query_graph.execute_query(q, node_map, edge_map, current["alignments"], current["conflicts"], current["uncertainties"])
        for q in final_queries
    ]

    # Post-execution cross-source compare rescue: if user's compare was single_source_only, rescue automatically
    has_valid_cross_compare = any(
        r.get("type") == "compare"
        and r.get("status") == "answered"
        and (r.get("comparison") or {}).get("comparison_status") == "cross_source"
        for r in q_results
    )
    if len(current["sources"]) > 1 and not allow_incomplete and not has_valid_cross_compare:
        rescue_q = _rescue_cross_source_compare_query(current, final_queries)
        if rescue_q is not None:
            final_queries.append(rescue_q)
            auto_added_qids.append(rescue_q["query_id"])
            q_results.append(
                query_graph.execute_query(
                    rescue_q, node_map, edge_map, current["alignments"], current["conflicts"], current["uncertainties"]
                )
            )

    plan_doc = {"queries": final_queries}
    plan_path = output_dir / "query-plan.json"
    write_json_atomic(plan_path, plan_doc)

    q_payload = {
        "case_id": current.get("case_id"),
        "graph_sha256": query_graph.graph_hash(current),
        "query_count": len(q_results),
        "queries": q_results,
        "invalid_query_count": sum(item["status"] == "invalid_query" for item in q_results),
    }
    q_res_path = output_dir / "query-results.json"
    q_md_path = output_dir / "query-results.md"
    write_json_atomic(q_res_path, q_payload)
    q_md_path.write_text(query_graph.markdown_report(q_payload), encoding="utf-8", newline="\n")

    # 6. Export GraphML, Markdown dashboard, SVG, interactive HTML, CSV tables, and optional PNG
    positions, edges_sorted, width, height = export_graph.layout(current)
    (output_dir / "knowledge-graph.graphml").write_text(export_graph.graphml(current), encoding="utf-8", newline="\n")
    (output_dir / "knowledge-graph.md").write_text(export_graph.markdown(current), encoding="utf-8", newline="\n")
    svg_content = export_graph.svg(current, positions, edges_sorted, width, height)
    (output_dir / "knowledge-graph.svg").write_text(svg_content, encoding="utf-8", newline="\n")
    (output_dir / "knowledge-graph.html").write_text(
        export_graph.interactive_html(current, query_payload=q_payload, audit=audit, positions=positions, width=width, height=height),
        encoding="utf-8",
        newline="\n",
    )
    export_graph.export_csv_tables(current, output_dir, "knowledge-graph")
    png_renderer = None
    png_warning = None
    try:
        png_renderer = export_graph.render_preview(
            output_dir / "knowledge-graph.png", svg_content, current, positions, edges_sorted, width, height
        )
    except Exception as exc:
        png_warning = f"PNG preview unavailable: {exc}"

    # Copy material-index.json to output_dir for reviewer auditability
    dst_idx = output_dir / "material-index.json"
    if Path(args.index).resolve() != dst_idx.resolve():
        shutil.copy2(args.index, dst_idx)

    # 7. Validate final graph + candidates + query replay
    g_errors, g_warnings, g_checks = validate_graph.validate(
        current, index, q_payload, plan_doc, case_id, allow_incomplete, candidate_docs or None
    )
    g_val_report = {
        "valid": not g_errors,
        "mode": "partial" if allow_incomplete else "complete",
        "graph_sha256": query_graph.graph_hash(current),
        "query_results_sha256": query_graph.graph_hash(q_payload),
        "errors": g_errors,
        "warnings": g_warnings,
        "checks": g_checks,
    }
    g_val_path = output_dir / "validation.json"
    write_json_atomic(g_val_path, g_val_report)

    # Emit standalone executive Markdown report before result.json artifact discovery
    final_answer = answer_override or spec.get("answer")
    exec_report_md = export_graph.executive_report_markdown(
        current, query_payload=q_payload, audit=audit, validation=g_val_report, answer_text=final_answer
    )
    (output_dir / "knowledge-graph-report.md").write_text(exec_report_md, encoding="utf-8", newline="\n")

    # 8. Assemble result.json strictly honoring output_contract & run validate_result
    draft_for_result = dict(spec.get("extra_contract_fields") or {})
    if getattr(args, "answers", None):
        for ak, av in _load_answers_file(args.answers).items():
            if ak not in draft_for_result or draft_for_result[ak] in ("", "UNFILLED", None, [], {}):
                draft_for_result[ak] = av
    if final_answer:
        draft_for_result["answer"] = final_answer
        draft_for_result.setdefault("summary", final_answer)
        draft_for_result.setdefault("final_answer", final_answer)
    if spec.get("status"):
        draft_for_result["status"] = spec["status"]

    result_obj = assemble_result.assemble_result(
        case,
        current,
        q_payload,
        g_val_report,
        output_dir,
        draft=draft_for_result,
        index=index,
        audit=audit,
        report_md=exec_report_md,
    )
    result_path = output_dir / "result.json"
    write_json_atomic(result_path, result_obj)

    r_errors, r_warnings, r_checks = validate_result.validate_result(
        case, result_obj, current, q_payload, g_val_report, output_dir
    )
    r_val_report = {
        "valid": not r_errors,
        "graph_sha256": query_graph.graph_hash(current),
        "errors": r_errors,
        "warnings": r_warnings,
        "checks": r_checks,
    }
    r_val_path = output_dir / "result-validation.json"
    write_json_atomic(r_val_path, r_val_report)

    all_valid = g_val_report["valid"] and r_val_report["valid"]
    build_report = {
        "status": "success" if all_valid else "validation_failed",
        "valid": all_valid,
        "result_status": result_obj.get("status", result_obj.get("run_status")),
        "counts": {
            "sources": len(current["sources"]),
            "nodes": len(current["nodes"]),
            "edges": len(current["edges"]),
            "alignments": len(current["alignments"]),
            "conflicts": len(current["conflicts"]),
            "uncertainties": len(current["uncertainties"]),
            "queries": len(q_results),
        },
        "preview_renderer": png_renderer,
        "png_warning": png_warning,
        "auto_added_queries": auto_added_qids,
        "deferred_alignment_candidates": deferred_all,
        "merge_safety_downgrades": merge_safety_downgrades,
        "quality_metrics": audit.get("quality_metrics", {}),
        "audit_summary": audit["summary"],
        "graph_errors": g_errors,
        "graph_warnings": g_warnings,
        "result_errors": r_errors,
        "result_warnings": r_warnings,
        "outputs": {
            "result": str(result_path),
            "graph": str(graph_path),
            "html": str(output_dir / "knowledge-graph.html"),
            "report_md": str(output_dir / "knowledge-graph-report.md"),
            "nodes_csv": str(output_dir / "knowledge-graph-nodes.csv"),
            "edges_csv": str(output_dir / "knowledge-graph-edges.csv"),
            "queries": str(q_res_path),
            "validation": str(g_val_path),
            "result_validation": str(r_val_path),
            "audit_md": str(work_dir / "graph-audit.md"),
        },
    }
    write_json_atomic(work_dir / "build-report.json", build_report)
    print(json.dumps(build_report, ensure_ascii=False, indent=2))
    return 0 if all_valid else 1


def cmd_verify(args):
    output_dir = args.output.expanduser().resolve()
    case = load_json(args.case) if args.case.is_file() else {}
    index = load_json(args.index)
    graph = load_json(output_dir / "knowledge-graph.json")
    q_payload = load_json(output_dir / "query-results.json")
    plan_path = output_dir / "query-plan.json"
    plan_doc = load_json(plan_path) if plan_path.is_file() else None
    result_obj = load_json(output_dir / "result.json")

    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else graph.get("case_id")
    allow_incomplete = bool(index.get("missing_materials") or index.get("parse_failures"))
    g_errors, g_warnings, g_checks = validate_graph.validate(graph, index, q_payload, plan_doc, case_id, allow_incomplete)
    g_val = {
        "valid": not g_errors,
        "mode": "partial" if allow_incomplete else "complete",
        "graph_sha256": query_graph.graph_hash(graph),
        "query_results_sha256": query_graph.graph_hash(q_payload),
        "errors": g_errors,
        "warnings": g_warnings,
        "checks": g_checks,
    }
    r_errors, r_warnings, r_checks = validate_result.validate_result(case, result_obj, graph, q_payload, g_val, output_dir)
    audit = audit_graph.audit_graph(graph)
    out = {
        "valid": (not g_errors) and (not r_errors),
        "graph_errors": g_errors,
        "graph_warnings": g_warnings,
        "result_errors": r_errors,
        "result_warnings": r_warnings,
        "audit_summary": audit["summary"],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["valid"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Index materials, auto-extract seeds, write case-brief.md & early checkpoint")
    p_init.add_argument("--case", default="/input/case.json", type=Path)
    p_init.add_argument("--input", default="/input", type=Path)
    p_init.add_argument("--work", default="/app/work", type=Path)
    p_init.add_argument("--output", default="/app/output", type=Path)
    p_init.add_argument("--material", action="append", type=Path, default=[])

    p_build = sub.add_parser("build", help="Compile --blocks and/or --spec -> merge, audit, query, export, validate & assemble result.json")
    p_build.add_argument("--spec", default=None, type=Path, help="Optional path to kg-spec.json")
    p_build.add_argument("--blocks", action="append", nargs="+", default=[], help="Zero-escape === block DSL file(s); repeatable and multi-file with idempotent ID override")
    p_build.add_argument("--answers", default=None, type=Path, help="Optional JSON or KV answers file to populate UNFILLED dynamic output_contract fields")
    p_build.add_argument("--case", default="/input/case.json", type=Path)
    p_build.add_argument("--index", default="/app/work/material-index.json", type=Path)
    p_build.add_argument("--hints", type=Path)
    p_build.add_argument("--base-graph", type=Path, help="Optional existing knowledge-graph.json for incremental update")
    p_build.add_argument("--answer-file", type=Path, help="Optional Markdown/text file containing the full point-by-point scientific answer")
    p_build.add_argument("--strict-alignments", action="store_true", help="Block build with exit code 1 if any alignment candidate is omitted")
    p_build.add_argument("--work", default="/app/work", type=Path)
    p_build.add_argument("--output", default="/app/output", type=Path)

    p_ver = sub.add_parser("verify", help="Verify finalized graph, query replay, audit, and result.json")
    p_ver.add_argument("--case", default="/input/case.json", type=Path)
    p_ver.add_argument("--index", default="/app/output/material-index.json", type=Path)
    p_ver.add_argument("--output", default="/app/output", type=Path)

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    if args.command == "build":
        return cmd_build(args)
    if args.command == "verify":
        return cmd_verify(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
