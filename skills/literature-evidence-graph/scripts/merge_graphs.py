#!/usr/bin/env python3
"""Incrementally merge a new paper graph into an existing graph using explicit alignment decisions.

Supports 2-paper and N-paper chained incremental updates. Primary/existing node and
edge IDs are never renumbered. Cross-source study instances are protected from merging
unless an explicit boolean override with identity evidence is supplied.
"""

import argparse
import copy
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def ordered_unique(values):
    result = []
    seen = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def object_unique(items):
    result = []
    seen = set()
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key not in seen:
            seen.add(key)
            result.append(copy.deepcopy(item))
    return result


def normalized_doi(source):
    doi = source.get("doi")
    if not doi:
        return None
    value = str(doi).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value.rstrip("/") or None


def merge_graphs(primary, secondary, decision_doc):
    errors = []
    if primary.get("case_id") != secondary.get("case_id"):
        errors.append("Both graph fragments must have the same case_id")
    primary_sources = {item["source_id"]: item for item in primary.get("sources", [])}
    secondary_sources = {item["source_id"]: item for item in secondary.get("sources", [])}
    if not primary_sources or len(secondary_sources) != 1:
        errors.append("Incremental merge requires a nonempty primary graph and exactly one secondary paper source")
    overlap = set(primary_sources) & set(secondary_sources)
    if overlap:
        errors.append(f"Source IDs overlap: {sorted(overlap)}")
    primary_dois = {normalized_doi(item): item["source_id"] for item in primary_sources.values() if normalized_doi(item)}
    for source in secondary_sources.values():
        doi = normalized_doi(source)
        if doi and doi in primary_dois:
            errors.append(
                f"Sources {primary_dois[doi]} and {source['source_id']} have the same DOI; they are not independent papers"
            )
    if errors:
        raise ValueError("; ".join(errors))
    secondary_source_id = next(iter(secondary_sources))

    output = copy.deepcopy(primary)
    output.setdefault("sources", []).extend(copy.deepcopy(secondary.get("sources", [])))
    output.setdefault("nodes", [])
    output.setdefault("edges", [])
    output.setdefault("alignments", [])
    output.setdefault("conflicts", [])
    output.setdefault("uncertainties", [])
    output.setdefault("change_log", [])

    primary_nodes = {item["node_id"]: item for item in primary.get("nodes", [])}
    secondary_nodes = {item["node_id"]: item for item in secondary.get("nodes", [])}
    if not primary_nodes or not secondary_nodes:
        raise ValueError("Both graph fragments must contain nodes")
    used_node_ids = set(primary_nodes)
    used_edge_ids = {item["edge_id"] for item in output["edges"]}
    used_alignment_ids = {item["alignment_id"] for item in output["alignments"]}
    used_conflict_ids = {item["conflict_id"] for item in output["conflicts"]}
    used_uncertainty_ids = {item["uncertainty_id"] for item in output["uncertainties"]}
    used_change_ids = {item["change_id"] for item in output["change_log"]}
    counters = {"alignment": 1, "conflict": 1, "uncertainty": 1, "change": 1}

    def fresh_id(prefix, used, counter_key):
        while True:
            candidate = f"{prefix}{counters[counter_key]:03d}"
            counters[counter_key] += 1
            if candidate not in used:
                used.add(candidate)
                return candidate

    def add_change(operation, target_ids, details, source_id=None):
        change_id = fresh_id("c", used_change_ids, "change")
        output["change_log"].append(
            {
                "change_id": change_id,
                "operation": operation,
                "target_ids": target_ids,
                "source_id": source_id,
                "details": details,
            }
        )

    node_map = {}
    decisions = decision_doc.get("decisions") or []
    if not isinstance(decisions, list):
        raise ValueError("decisions must be an array")
    seen_decision_pairs = set()
    merged_secondary_targets = {}

    # Merges are executed first so every secondary edge can be remapped.
    for position, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            raise ValueError(f"decisions[{position}] must be an object")
        secondary_id = decision.get("secondary_node_id")
        primary_id = decision.get("primary_node_id")
        action = decision.get("decision")
        if action == "REVIEW_REQUIRED":
            raise ValueError(
                f"Unreviewed placeholder decision 'REVIEW_REQUIRED' for {primary_id} / {secondary_id}; "
                "replace with merged, kept_distinct, or candidate_unresolved after reading both passages"
            )
        if secondary_id not in secondary_nodes:
            raise ValueError(f"Unknown secondary node in decision: {secondary_id}")
        if primary_id not in primary_nodes:
            raise ValueError(f"Unknown primary node in decision: {primary_id}")
        pair = (secondary_id, primary_id)
        if pair in seen_decision_pairs:
            raise ValueError(f"Only one decision is allowed for alignment pair {secondary_id} / {primary_id}")
        seen_decision_pairs.add(pair)
        if action == "merged":
            if secondary_id in merged_secondary_targets:
                raise ValueError(
                    f"Secondary node {secondary_id} has multiple merged targets; only one canonical target is allowed"
                )
            merged_secondary_targets[secondary_id] = primary_id
        if action not in ("merged", "kept_distinct", "candidate_unresolved"):
            raise ValueError(f"Invalid alignment decision: {action}")
        if not str(decision.get("rationale") or "").strip():
            raise ValueError(f"Missing rationale for {primary_id} / {secondary_id}")
        evidence = decision.get("evidence") or []
        evidence_sources = {item.get("source_id") for item in evidence if isinstance(item, dict)}
        if len(evidence) < 2 or len(evidence_sources) < 2:
            raise ValueError(f"Cross-paper decision {primary_id} / {secondary_id} requires evidence from both sources")
        source_ids = ordered_unique(
            list(primary_nodes[primary_id].get("source_ids", []))
            + list(secondary_nodes[secondary_id].get("source_ids", []))
        )
        if not evidence_sources & set(primary_nodes[primary_id].get("source_ids", [])):
            raise ValueError(f"Decision for {primary_id} lacks primary-source evidence")
        if not evidence_sources & set(secondary_nodes[secondary_id].get("source_ids", [])):
            raise ValueError(f"Decision for {secondary_id} lacks secondary-source evidence")

        if action == "merged":
            first = primary_nodes[primary_id]
            second = secondary_nodes[secondary_id]
            if first.get("type") != second.get("type"):
                raise ValueError(f"Cannot merge nodes of different types: {primary_id} / {secondary_id}")
            if first.get("scope") != second.get("scope"):
                raise ValueError(f"Cannot merge concept with study_instance: {primary_id} / {secondary_id}")
            if first.get("scope") == "study_instance" and decision.get("allow_instance_merge") is not True:
                raise ValueError(
                    f"Cross-source study instances are protected from merging: {primary_id} / {secondary_id}; "
                    "use kept_distinct unless explicit identity evidence justifies allow_instance_merge"
                )
            node_map[secondary_id] = primary_id
            target = next(item for item in output["nodes"] if item["node_id"] == primary_id)
            target["aliases"] = ordered_unique(
                list(target.get("aliases", []))
                + list(second.get("aliases", []))
                + [second.get("canonical_name")]
            )
            target["aliases"] = [item for item in target["aliases"] if item and item != target.get("canonical_name")]
            if target.get("surface_forms") or second.get("surface_forms"):
                target["surface_forms"] = ordered_unique(
                    list(target.get("surface_forms", [])) + list(second.get("surface_forms", []))
                )
            if target.get("attribution") and second.get("attribution"):
                if target["attribution"] != second["attribution"]:
                    target["attribution"] = "mixed"
            elif second.get("attribution") and not target.get("attribution"):
                target["attribution"] = second["attribution"]
            target["source_ids"] = source_ids
            target["evidence"] = object_unique(list(target.get("evidence", [])) + list(second.get("evidence", [])))
            target["attributes"] = object_unique(list(target.get("attributes", [])) + list(second.get("attributes", [])))
            alignment_id = decision.get("alignment_id")
            if alignment_id:
                if alignment_id in used_alignment_ids:
                    raise ValueError(f"Duplicate alignment_id: {alignment_id}")
                used_alignment_ids.add(alignment_id)
            else:
                alignment_id = fresh_id("a", used_alignment_ids, "alignment")
            alignment_record = {
                "alignment_id": alignment_id,
                "decision": "merged",
                "canonical_node_id": primary_id,
                "member_node_ids": [primary_id, secondary_id],
                "candidate_node_ids": [primary_id, secondary_id],
                "rationale": decision["rationale"],
                "evidence": copy.deepcopy(evidence),
            }
            if decision.get("match_signals"):
                alignment_record["match_signals"] = list(decision["match_signals"])
            if "homonym_risk" in decision:
                alignment_record["homonym_risk"] = bool(decision["homonym_risk"])
            output["alignments"].append(alignment_record)
            add_change("merged", [primary_id, secondary_id], decision["rationale"], secondary_source_id)

    # Allocate stable secondary IDs for nodes that remain distinct.
    for secondary_id in secondary_nodes:
        if secondary_id in node_map:
            continue
        candidate = secondary_id
        if candidate in used_node_ids:
            base = f"secondary__{secondary_id}"
            candidate = base
            suffix = 2
            while candidate in used_node_ids:
                candidate = f"{base}__{suffix}"
                suffix += 1
        node_map[secondary_id] = candidate
        used_node_ids.add(candidate)
        new_node = copy.deepcopy(secondary_nodes[secondary_id])
        new_node["node_id"] = candidate
        output["nodes"].append(new_node)
        add_change("added", [candidate], "Added from the incoming paper without identity merging", secondary_source_id)

    # Non-merge decisions are logged only after final IDs are known.
    for decision in decisions:
        action = decision["decision"]
        if action == "merged":
            continue
        primary_id = decision["primary_node_id"]
        secondary_id = decision["secondary_node_id"]
        final_secondary_id = node_map[secondary_id]
        alignment_id = decision.get("alignment_id")
        if alignment_id:
            if alignment_id in used_alignment_ids:
                raise ValueError(f"Duplicate alignment_id: {alignment_id}")
            used_alignment_ids.add(alignment_id)
        else:
            alignment_id = fresh_id("a", used_alignment_ids, "alignment")
        alignment_record = {
            "alignment_id": alignment_id,
            "decision": action,
            "canonical_node_id": None,
            "member_node_ids": [primary_id, final_secondary_id],
            "candidate_node_ids": [primary_id, secondary_id],
            "rationale": decision["rationale"],
            "evidence": copy.deepcopy(decision["evidence"]),
        }
        if decision.get("match_signals"):
            alignment_record["match_signals"] = list(decision["match_signals"])
        if "homonym_risk" in decision:
            alignment_record["homonym_risk"] = bool(decision["homonym_risk"])
        output["alignments"].append(alignment_record)
        change_operation = "unresolved" if action == "candidate_unresolved" else "kept_distinct"
        add_change(change_operation, [primary_id, final_secondary_id], f"{action}: {decision['rationale']}", secondary_source_id)
        if action == "candidate_unresolved":
            uncertainty_id = fresh_id("u", used_uncertainty_ids, "uncertainty")
            output["uncertainties"].append(
                {
                    "uncertainty_id": uncertainty_id,
                    "kind": "unresolved_identity",
                    "description": decision["rationale"],
                    "source_ids": ordered_unique(
                        list(primary_nodes[primary_id].get("source_ids", []))
                        + list(secondary_nodes[secondary_id].get("source_ids", []))
                    ),
                    "paragraph_ids": ordered_unique([item["paragraph_id"] for item in decision["evidence"]]),
                    "related_node_ids": [primary_id, final_secondary_id],
                    "related_edge_ids": [],
                    "evidence": copy.deepcopy(decision["evidence"]),
                }
            )

    edge_map = {}
    for old_edge in secondary.get("edges", []):
        edge = copy.deepcopy(old_edge)
        old_id = edge["edge_id"]
        candidate = old_id
        if candidate in used_edge_ids:
            base = f"secondary__{old_id}"
            candidate = base
            suffix = 2
            while candidate in used_edge_ids:
                candidate = f"{base}__{suffix}"
                suffix += 1
        used_edge_ids.add(candidate)
        edge_map[old_id] = candidate
        edge["edge_id"] = candidate
        if edge.get("subject") not in node_map or edge.get("object") not in node_map:
            raise ValueError(f"Secondary edge {old_id} has an unknown endpoint")
        edge["subject"] = node_map[edge["subject"]]
        edge["object"] = node_map[edge["object"]]
        # Do not collapse parallel edges across papers: their conditions,
        # samples and study-specific objects must remain independently visible.
        output["edges"].append(edge)
        add_change("added", [candidate], "Added incoming-paper relation without cross-paper edge collapsing", secondary_source_id)

    def remap_ids(values, mapping):
        return ordered_unique([mapping.get(value, value) for value in (values or [])])

    for conflict in secondary.get("conflicts", []):
        item = copy.deepcopy(conflict)
        old_id = item["conflict_id"]
        if old_id in used_conflict_ids:
            item["conflict_id"] = fresh_id("x", used_conflict_ids, "conflict")
        used_conflict_ids.add(item["conflict_id"])
        item["related_node_ids"] = remap_ids(item.get("related_node_ids"), node_map)
        item["related_edge_ids"] = remap_ids(item.get("related_edge_ids"), edge_map)
        output["conflicts"].append(item)
    for conflict in decision_doc.get("conflicts") or []:
        item = copy.deepcopy(conflict)
        if not item.get("conflict_id"):
            item["conflict_id"] = fresh_id("x", used_conflict_ids, "conflict")
        else:
            if item["conflict_id"] in used_conflict_ids:
                raise ValueError(f"Duplicate conflict_id: {item['conflict_id']}")
            used_conflict_ids.add(item["conflict_id"])
        item["related_node_ids"] = remap_ids(item.get("related_node_ids"), node_map)
        item["related_edge_ids"] = remap_ids(item.get("related_edge_ids"), edge_map)
        output["conflicts"].append(item)
        add_change("conflict_retained", item["related_node_ids"] + item["related_edge_ids"], item.get("description", "Conflict retained"), secondary_source_id)

    for uncertainty in secondary.get("uncertainties", []):
        item = copy.deepcopy(uncertainty)
        if item["uncertainty_id"] in used_uncertainty_ids:
            item["uncertainty_id"] = fresh_id("u", used_uncertainty_ids, "uncertainty")
        used_uncertainty_ids.add(item["uncertainty_id"])
        item["related_node_ids"] = remap_ids(item.get("related_node_ids"), node_map)
        item["related_edge_ids"] = remap_ids(item.get("related_edge_ids"), edge_map)
        output["uncertainties"].append(item)

    # Preserve secondary fragment alignment history without resurrecting nodes.
    for alignment in secondary.get("alignments", []):
        item = copy.deepcopy(alignment)
        if item["alignment_id"] in used_alignment_ids:
            item["alignment_id"] = fresh_id("a", used_alignment_ids, "alignment")
        used_alignment_ids.add(item["alignment_id"])
        item["member_node_ids"] = remap_ids(item.get("member_node_ids"), node_map)
        if item.get("canonical_node_id"):
            item["canonical_node_id"] = node_map.get(item["canonical_node_id"], item["canonical_node_id"])
        output["alignments"].append(item)

    output["metadata"] = copy.deepcopy(primary.get("metadata", {}))
    step_summary = {
        "added_source_ids": sorted(secondary_sources),
        "added_nodes": len(secondary_nodes) - sum(1 for d in decisions if d["decision"] == "merged"),
        "merged_nodes": sum(1 for d in decisions if d["decision"] == "merged"),
        "kept_distinct_or_unresolved": sum(1 for d in decisions if d["decision"] != "merged"),
        "added_edges": len(secondary.get("edges", [])),
        "primary_node_ids_renumbered": 0,
        "primary_edge_ids_renumbered": 0,
    }
    output["metadata"]["incremental_update"] = step_summary
    history = list(output["metadata"].get("incremental_updates") or [])
    history.append(step_summary)
    output["metadata"]["incremental_updates"] = history
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", required=True)
    parser.add_argument("--secondary", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--audit-output", help="Optional post-merge graph-audit.json output path")
    parser.add_argument("--audit-md", help="Optional post-merge graph-audit.md output path")
    args = parser.parse_args()
    if Path(args.output).resolve() in {Path(path).resolve() for path in (args.primary, args.secondary, args.decisions)}:
        parser.error("--output must be distinct from graph fragments and alignment decisions")
    try:
        graph = merge_graphs(
            load_json(args.primary), load_json(args.secondary), load_json(args.decisions)
        )
        dump_json(args.output, graph)
        audit_summary = None
        if args.audit_output or args.audit_md:
            from audit_graph import audit_graph, render_audit_markdown
            audit = audit_graph(graph)
            if args.audit_output:
                dump_json(args.audit_output, audit)
            if args.audit_md:
                md_path = Path(args.audit_md)
                md_path.parent.mkdir(parents=True, exist_ok=True)
                md_path.write_text(render_audit_markdown(audit), encoding="utf-8", newline="\n")
            audit_summary = audit["summary"]
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    out = {
        "status": "success",
        "output": str(Path(args.output).resolve()),
        **graph["metadata"]["incremental_update"],
    }
    if audit_summary is not None:
        out["audit_summary"] = audit_summary
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
