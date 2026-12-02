#!/usr/bin/env python3
"""Deterministically assemble /app/output/result.json strictly honoring output_contract.

Eliminates manual embedding errors for large graphs/queries, auto-discovers real output
artifacts, preserves exact case_id type, honors custom contract field names and
additionalProperties=false, and automatically switches status to 'partial' when
missing materials or parse failures exist.
"""

import argparse
import copy
import json
import os
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from validate_result import contract_fields, DEFAULT_FIELDS


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(tmp), str(path))


def _additional_properties_allowed(contract):
    if not isinstance(contract, dict):
        return True
    for wk in ("schema", "result_schema", "json_schema", "output_schema"):
        if isinstance(contract.get(wk), dict):
            return _additional_properties_allowed(contract[wk])
    return contract.get("additionalProperties", True) is not False


def _artifact_type(rel_path):
    suffix = Path(rel_path).suffix.lower()
    return {
        ".json": "json",
        ".graphml": "graphml",
        ".md": "markdown",
        ".svg": "svg",
        ".png": "png",
        ".csv": "csv",
    }.get(suffix, suffix.lstrip(".") or "file")


def discover_artifacts(output_dir, exclude_names=None):
    exclude = set(exclude_names or ())
    output_dir = Path(output_dir).resolve()
    artifacts = []
    if not output_dir.is_dir():
        return artifacts
    for p in sorted(output_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.name.endswith(".tmp") or p.name in exclude:
            continue
        if p.stat().st_size == 0:
            continue
        rel = p.relative_to(output_dir).as_posix()
        artifacts.append(rel)
    return artifacts


def collect_graph_evidence(graph):
    seen = set()
    items = []
    def add_items(ev_list):
        for ev in ev_list or []:
            if not isinstance(ev, dict):
                continue
            key = json.dumps(ev, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if key not in seen:
                seen.add(key)
                items.append(copy.deepcopy(ev))
    for edge in graph.get("edges", []):
        add_items(edge.get("evidence"))
    for node in graph.get("nodes", []):
        for attr in node.get("attributes") or []:
            add_items(attr.get("evidence"))
        add_items(node.get("evidence"))
    return items


def default_answer_text(graph, query_payload, status):
    sources = [s.get("source_id") for s in graph.get("sources", [])]
    q_list = query_payload.get("queries") or []
    answered = sum(1 for q in q_list if q.get("status") == "answered")
    unreported = sum(1 for q in q_list if q.get("status") == "not_reported_in_supplied_corpus")
    lines = [
        f"Topic: {graph.get('topic')}. Sources ({len(sources)}): {', '.join(sources)}. "
        f"Graph: {len(graph.get('nodes', []))} nodes, {len(graph.get('edges', []))} edges, "
        f"{len(graph.get('alignments', []))} alignments, {len(graph.get('conflicts', []))} conflicts, "
        f"{len(graph.get('uncertainties', []))} uncertainties. Run status: {status}.",
        f"Executed {len(q_list)} deterministic queries ({answered} answered, {unreported} not reported):",
    ]
    for q in q_list[:8]:
        lines.append(f"- [{q.get('query_id')}] {q.get('question')}: {q.get('answer_summary', q.get('status'))}")
    return "\n".join(lines)


def assemble_result(
    case,
    graph,
    query_payload,
    graph_validation,
    output_dir,
    draft=None,
    index=None,
    result_filename="result.json",
    audit=None,
    report_md=None,
):
    draft = copy.deepcopy(draft) if isinstance(draft, dict) else {}
    contract = case.get("output_contract") if isinstance(case, dict) else None
    fields = contract_fields(contract) if contract else dict(DEFAULT_FIELDS)
    addl_allowed = _additional_properties_allowed(contract)

    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else graph.get("case_id")
    if case_id is None:
        case_id = graph.get("case_id")

    # Determine honest run status
    has_material_gap = bool(
        (index and (index.get("missing_materials") or index.get("parse_failures")))
        or any(u.get("kind") in ("missing_material", "parse_failure") for u in graph.get("uncertainties", []))
        or graph_validation.get("mode") == "partial"
    )
    if draft.get("status") or draft.get("run_status"):
        status = draft.get("status") or draft.get("run_status")
    elif not graph_validation.get("valid"):
        status = "partial" if graph.get("nodes") else "failed"
    elif has_material_gap:
        status = "partial"
    else:
        status = "success"

    # Respect status enum if contract defines one
    for skey in ("status", "run_status"):
        spec = fields.get(skey)
        if isinstance(spec, dict) and isinstance(spec.get("enum"), list) and spec["enum"]:
            if status not in spec["enum"]:
                if has_material_gap and "partial" in spec["enum"]:
                    status = "partial"
                else:
                    status = spec["enum"][0]

    artifacts = discover_artifacts(output_dir, exclude_names={result_filename, "result-validation.json"})
    answer_text = (
        draft.get("answer")
        or draft.get("summary")
        or draft.get("final_answer")
        or default_answer_text(graph, query_payload, status)
    )
    uncertainties = copy.deepcopy(graph.get("uncertainties", []))
    if isinstance(draft.get("uncertainties"), list):
        existing_ids = {u.get("uncertainty_id") for u in uncertainties if isinstance(u, dict)}
        for extra in draft["uncertainties"]:
            if isinstance(extra, dict) and extra.get("uncertainty_id") in existing_ids:
                continue
            uncertainties.append(extra)

    all_evidence = collect_graph_evidence(graph)
    status_reason = (
        f"Run status '{status}' based on {len(graph.get('sources', []))} indexed source(s), "
        f"{len(graph.get('nodes', []))} node(s), {len(graph.get('edges', []))} edge(s), "
        f"{len(uncertainties)} uncertainty record(s), and validation.valid={graph_validation.get('valid')}."
    )
    canonical_values = {
        "case_id": case_id,
        "topic": graph.get("topic", ""),
        "status": status,
        "run_status": status,
        "status_reason": status_reason,
        "answer": answer_text,
        "summary": answer_text,
        "final_answer": answer_text,
        "sources": copy.deepcopy(graph.get("sources", [])),
        "papers": copy.deepcopy(graph.get("sources", [])),
        "documents": copy.deepcopy(graph.get("sources", [])),
        "graph": copy.deepcopy(graph),
        "knowledge_graph": copy.deepcopy(graph),
        "knowledgeGraph": copy.deepcopy(graph),
        "reading_result": copy.deepcopy(graph),
        "extraction_result": copy.deepcopy(graph),
        "kg": copy.deepcopy(graph),
        "nodes": copy.deepcopy(graph.get("nodes", [])),
        "entities": copy.deepcopy(graph.get("nodes", [])),
        "edges": copy.deepcopy(graph.get("edges", [])),
        "relations": copy.deepcopy(graph.get("edges", [])),
        "relationships": copy.deepcopy(graph.get("edges", [])),
        "triples": copy.deepcopy(graph.get("edges", [])),
        "alignments": copy.deepcopy(graph.get("alignments", [])),
        "entity_alignments": copy.deepcopy(graph.get("alignments", [])),
        "merged_entities": copy.deepcopy(graph.get("alignments", [])),
        "conflicts": copy.deepcopy(graph.get("conflicts", [])),
        "contradictions": copy.deepcopy(graph.get("conflicts", [])),
        "discrepancies": copy.deepcopy(graph.get("conflicts", [])),
        "evidence": all_evidence,
        "supporting_evidence": all_evidence,
        "citations": all_evidence,
        "provenance": all_evidence,
        "evidence_list": all_evidence,
        "evidence_and_boundaries": {
            "evidence": all_evidence,
            "uncertainties": uncertainties,
            "conflicts": copy.deepcopy(graph.get("conflicts", [])),
        },
        "queries": copy.deepcopy(query_payload.get("queries", [])),
        "query_results": copy.deepcopy(query_payload.get("queries", [])),
        "query_answers": copy.deepcopy(query_payload.get("queries", [])),
        "qa_results": copy.deepcopy(query_payload.get("queries", [])),
        "answers": copy.deepcopy(query_payload.get("queries", [])),
        "uncertainties": uncertainties,
        "limitations": uncertainties,
        "boundaries": uncertainties,
        "unreported": uncertainties,
        "change_records": copy.deepcopy(graph.get("change_log", [])),
        "change_log": copy.deepcopy(graph.get("change_log", [])),
        "provenance_audit": copy.deepcopy(audit) if audit is not None else {},
        "quality_audit": copy.deepcopy(audit) if audit is not None else {},
        "audit": copy.deepcopy(audit) if audit is not None else {},
        "comparison_matrix": copy.deepcopy((audit or {}).get("comparison_matrix", [])),
        "report": report_md or answer_text,
        "report_markdown": report_md or answer_text,
        "artifacts": artifacts,
        "outputs": artifacts,
        "validation": copy.deepcopy(graph_validation),
    }

    result = {}
    if "case_id" in fields or addl_allowed:
        result["case_id"] = case_id

    for name, spec in fields.items():
        if name == "case_id":
            result["case_id"] = case_id
            continue
        expected_type = spec.get("type") if isinstance(spec, dict) else None
        if name in draft and name not in ("graph", "knowledge_graph", "knowledgeGraph", "queries", "query_results", "validation", "artifacts"):
            result[name] = draft[name]
            continue
        if name in ("queries", "query_results") and expected_type == "object":
            result[name] = copy.deepcopy(query_payload)
            continue
        if name in ("artifacts", "outputs"):
            if expected_type == "object":
                result[name] = {"files": artifacts}
                continue
            items_spec = spec.get("items") if isinstance(spec, dict) else None
            if isinstance(items_spec, dict) and items_spec.get("type") == "object":
                result[name] = [{"path": rel, "type": _artifact_type(rel)} for rel in artifacts]
                continue
        if name in canonical_values:
            result[name] = canonical_values[name]
        elif name in draft:
            result[name] = draft[name]
        else:
            # Fill safe type-compatible default
            if expected_type == "array":
                result[name] = []
            elif expected_type == "object":
                result[name] = {}
            elif expected_type == "string":
                result[name] = ""
            elif expected_type == "boolean":
                result[name] = False
            elif expected_type in ("integer", "number"):
                result[name] = 0
            else:
                result[name] = None

    # Carry extra draft keys only when additionalProperties is allowed
    if addl_allowed:
        for k, v in draft.items():
            if k not in result:
                result[k] = v
        # Ensure conflicts/alignments are visible at top level if using default schema
        if not contract:
            result.setdefault("conflicts", copy.deepcopy(graph.get("conflicts", [])))
            result.setdefault("alignments", copy.deepcopy(graph.get("alignments", [])))

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--graph", default="/app/output/knowledge-graph.json")
    parser.add_argument("--query-results", default="/app/output/query-results.json")
    parser.add_argument("--graph-validation", default="/app/output/validation.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--draft", help="Optional answer-draft.json with synthesized answer and custom contract fields")
    parser.add_argument("--index", help="Optional material-index.json (to copy into output-dir and detect missing/parse failures)")
    parser.add_argument("--copy-index", action="store_true", help="Copy --index into output-dir/material-index.json before scanning artifacts")
    parser.add_argument("--output", default="/app/output/result.json")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    index_data = None
    if args.index and Path(args.index).is_file():
        index_data = load_json(args.index)
        if args.copy_index:
            dst = output_dir / "material-index.json"
            if Path(args.index).resolve() != dst.resolve():
                shutil.copy2(args.index, dst)

    case = load_json(args.case) if Path(args.case).is_file() else {}
    graph = load_json(args.graph)
    query_payload = load_json(args.query_results)
    graph_validation = load_json(args.graph_validation)
    draft = load_json(args.draft) if args.draft and Path(args.draft).is_file() else None

    out_path = Path(args.output)
    result = assemble_result(
        case,
        graph,
        query_payload,
        graph_validation,
        output_dir,
        draft=draft,
        index=index_data,
        result_filename=out_path.name,
    )
    write_json_atomic(out_path, result)
    used_custom_answer = bool(isinstance(draft, dict) and (draft.get("answer") or draft.get("summary") or draft.get("final_answer")))
    print(
        json.dumps(
            {
                "status": "assembled",
                "output": str(out_path.resolve()),
                "result_status": result.get("status", result.get("run_status")),
                "used_custom_answer": used_custom_answer,
                "warning": None if used_custom_answer else "No custom answer in --draft; used deterministic fallback summary. Provide answer-draft.json to directly answer all task questions.",
                "fields": sorted(result.keys()),
                "artifact_count": len(result.get("artifacts", result.get("outputs", [])))
                if isinstance(result.get("artifacts", result.get("outputs", [])), list)
                else 0,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
