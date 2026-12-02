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
            "## Next Step: Write `/app/work/kg-spec.json` and Run `kg_engine.py build`",
            "",
            "Compact spec keys accepted: `sources.<sid>.nodes` (`id`, `type`, `name`, `scope`, `aliases`, `attrs`, `ev:[{p,q}]`), "
            "`sources.<sid>.edges` (`id`, `s`, `p`, `o`, `cond`, `claim`, `strength`, `ev:[{p,q}]`), "
            "`alignments` (`primary`, `secondary`, `decision`, `rationale`; dual-source quotes auto-bound if omitted), "
            "`conflicts`, `uncertainties`, `queries` (≥3 incl. cross-paper `compare`), `answer`, `extra_contract_fields`.",
            "",
        ]
    )
    return "\n".join(lines)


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
        node_obj = {
            "node_id": nid,
            "type": raw_n.get("type", "Concept"),
            "canonical_name": raw_n.get("canonical_name") or raw_n.get("name") or "",
            "scope": raw_n.get("scope", "concept"),
            "aliases": list(raw_n.get("aliases") or []),
            "source_ids": list(raw_n.get("source_ids") or [sid]),
            "attributes": attrs,
            "evidence": ev,
        }
        for opt in ("surface_forms", "attribution", "definition_note"):
            if raw_n.get(opt) is not None:
                node_obj[opt] = raw_n[opt]
        nodes.append(node_obj)

    edges = []
    for raw_e in src_block.get("edges") or []:
        eid = raw_e.get("edge_id") or raw_e.get("id")
        claim = raw_e.get("claim_type") or raw_e.get("claim") or "author_result"
        strength = raw_e.get("evidence_strength") or raw_e.get("strength")
        if not strength:
            strength = "secondary" if claim == "cited_report" else "tentative" if claim == "author_hypothesis" else "direct"
        ev = _expand_evidence(raw_e.get("evidence") or raw_e.get("ev"), sid, strength)
        edge_obj = {
            "edge_id": eid,
            "subject": raw_e.get("subject") or raw_e.get("s"),
            "predicate": raw_e.get("predicate") or raw_e.get("p"),
            "object": raw_e.get("object") or raw_e.get("o"),
            "conditions": raw_e.get("conditions") or raw_e.get("cond") or "所供正文未报告",
            "claim_type": claim,
            "evidence_strength": strength,
            "source_ids": list(raw_e.get("source_ids") or [sid]),
            "evidence": ev,
        }
        if raw_e.get("predicate_label"):
            edge_obj["predicate_label"] = raw_e["predicate_label"]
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


def cmd_build(args):
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = load_json(args.spec)
    case = load_json(args.case) if args.case.is_file() else {}
    index = load_json(args.index)
    hints = load_json(args.hints) if args.hints and Path(args.hints).is_file() else (
        load_json(work_dir / "extraction-hints.json") if (work_dir / "extraction-hints.json").is_file() else None
    )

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
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # 2. Sequential N-paper incremental merge (or incremental update onto --base-graph)
    raw_alignments = list(spec.get("alignments") or [])
    candidate_docs = []
    undecided_all = []
    global_id_remap = {}

    ordered_sids = list(sources_spec.keys())
    if args.base_graph and Path(args.base_graph).is_file():
        current = load_json(args.base_graph)
        incoming_sids = ordered_sids
    else:
        current = fragments[ordered_sids[0]]
        incoming_sids = ordered_sids[1:]

    for step_idx, next_sid in enumerate(incoming_sids, 1):
        incoming = fragments[next_sid]
        cand_doc = suggest_alignments.suggest(current, incoming, hints=hints)
        candidate_docs.append(cand_doc)
        write_json_atomic(work_dir / f"alignment-candidates-step{step_idx}.json", cand_doc)
        (work_dir / f"alignment-review-step{step_idx}.md").write_text(
            suggest_alignments.render_review_markdown(cand_doc), encoding="utf-8", newline="\n"
        )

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
                continue

            ev = _expand_evidence(raw_d.get("evidence") or raw_d.get("ev"), None, "direct")
            if len(ev) < 2:
                # Auto-bind verified verbatim quotes directly from the two nodes!
                ev = []
                if cur_nodes[p_id].get("evidence"):
                    ev.append(copy.deepcopy(cur_nodes[p_id]["evidence"][0]))
                if inc_nodes[s_id].get("evidence"):
                    ev.append(copy.deepcopy(inc_nodes[s_id]["evidence"][0]))
            dec_obj = {
                "primary_node_id": p_id,
                "secondary_node_id": s_id,
                "decision": raw_d.get("decision"),
                "rationale": raw_d.get("rationale") or "",
                "evidence": ev,
            }
            for opt in ("alignment_id", "allow_instance_merge", "match_signals", "homonym_risk"):
                if opt in raw_d:
                    dec_obj[opt] = raw_d[opt]
            step_decisions.append(dec_obj)
            decided_pairs.add((p_id, s_id))

        # Check for undecided alignment candidates
        missing_cands = [
            c for c in cand_doc.get("candidates", [])
            if (c["primary_node_id"], c["secondary_node_id"]) not in decided_pairs
        ]
        if missing_cands:
            undecided_all.extend(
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
                for c in missing_cands
            )
            continue

        # Track secondary->primary merges for remapping conflicts/uncertainties/subsequent steps
        for d in step_decisions:
            if d["decision"] == "merged":
                global_id_remap[d["secondary_node_id"]] = d["primary_node_id"]

        current = merge_graphs.merge_graphs(current, incoming, {"decisions": step_decisions, "conflicts": []})

    if undecided_all:
        write_json_atomic(work_dir / "undecided-candidates.json", {"undecided_candidates": undecided_all})
        report = {
            "status": "needs_alignment_review",
            "stage": "cross_paper_alignment",
            "message": f"{len(undecided_all)} alignment candidate pair(s) need explicit 'merged', 'kept_distinct', or 'candidate_unresolved' decisions in kg-spec.json['alignments'].",
            "undecided_candidates": undecided_all,
        }
        write_json_atomic(work_dir / "build-report.json", report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # 3. Attach top-level conflicts & uncertainties + index-level missing/parse failures
    node_lookup = {n["node_id"]: n for n in current.get("nodes", [])}
    edge_lookup = {e["edge_id"]: e for e in current.get("edges", [])}
    existing_cids = {c["conflict_id"] for c in current.get("conflicts", [])}
    for i, raw_c in enumerate(spec.get("conflicts") or [], 1):
        c_obj = _expand_conflict(raw_c, i, node_lookup, edge_lookup, global_id_remap)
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
    for i, raw_u in enumerate(spec.get("uncertainties") or [], 1):
        u_obj = _expand_uncertainty(raw_u, i, global_id_remap)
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

    # 5. Execute deterministic queries (auto-remapping retired merged secondary IDs in query params!)
    raw_queries = copy.deepcopy(spec.get("queries") or [])
    for q in raw_queries:
        for field in ("node", "subject", "object", "from", "to"):
            if isinstance(q.get(field), str) and q[field] in global_id_remap:
                q[field] = global_id_remap[q[field]]
        if isinstance(q.get("nodes"), list):
            q["nodes"] = [global_id_remap.get(x, x) for x in q["nodes"]]
    final_queries, auto_added_qids = _auto_augment_queries(raw_queries, current)
    plan_doc = {"queries": final_queries}
    plan_path = output_dir / "query-plan.json"
    write_json_atomic(plan_path, plan_doc)

    node_map = {n["node_id"]: n for n in current["nodes"]}
    edge_map = {e["edge_id"]: e for e in current["edges"]}
    q_results = [
        query_graph.execute_query(q, node_map, edge_map, current["alignments"], current["conflicts"], current["uncertainties"])
        for q in final_queries
    ]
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

    # 6. Export GraphML, Markdown dashboard, SVG, and optional PNG
    positions, edges_sorted, width, height = export_graph.layout(current)
    (output_dir / "knowledge-graph.graphml").write_text(export_graph.graphml(current), encoding="utf-8", newline="\n")
    (output_dir / "knowledge-graph.md").write_text(export_graph.markdown(current), encoding="utf-8", newline="\n")
    svg_content = export_graph.svg(current, positions, edges_sorted, width, height)
    (output_dir / "knowledge-graph.svg").write_text(svg_content, encoding="utf-8", newline="\n")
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
    allow_incomplete = bool(index.get("missing_materials") or index.get("parse_failures") or len(current["sources"]) < len(index.get("sources", [])))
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

    # 8. Assemble result.json strictly honoring output_contract & run validate_result
    draft_for_result = dict(spec.get("extra_contract_fields") or {})
    if spec.get("answer"):
        draft_for_result["answer"] = spec["answer"]
        draft_for_result.setdefault("summary", spec["answer"])
    if spec.get("status"):
        draft_for_result["status"] = spec["status"]

    result_obj = assemble_result.assemble_result(
        case, current, q_payload, g_val_report, output_dir, draft=draft_for_result, index=index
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
        "audit_summary": audit["summary"],
        "graph_errors": g_errors,
        "graph_warnings": g_warnings,
        "result_errors": r_errors,
        "result_warnings": r_warnings,
        "outputs": {
            "result": str(result_path),
            "graph": str(graph_path),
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

    p_build = sub.add_parser("build", help="Compile kg-spec.json -> merge, audit, query, export, validate & assemble result.json")
    p_build.add_argument("--spec", required=True, type=Path)
    p_build.add_argument("--case", default="/input/case.json", type=Path)
    p_build.add_argument("--index", default="/app/work/material-index.json", type=Path)
    p_build.add_argument("--hints", type=Path)
    p_build.add_argument("--base-graph", type=Path, help="Optional existing knowledge-graph.json for incremental update")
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
