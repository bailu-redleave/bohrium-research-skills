#!/usr/bin/env python3
"""Execute reproducible queries and return complete supporting evidence."""

import argparse
import hashlib
import json
import sys
import unicodedata
from collections import deque
from pathlib import Path

BASE_FIELDS = {"query_id", "question", "type"}


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split()).casefold()


def graph_hash(graph):
    raw = json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def object_unique(items):
    output = []
    seen = set()
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key not in seen:
            seen.add(key)
            output.append(item)
    return output


def compact_node(node):
    return {
        "node_id": node.get("node_id"),
        "canonical_name": node.get("canonical_name"),
        "type": node.get("type"),
        "source_ids": node.get("source_ids", []),
    }


def shortest_paths(adjacency, start, end, max_depth, max_paths):
    """Visit each node once per search and reconstruct only requested shortest paths."""
    distance = {start: 0}
    predecessors = {}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        depth = distance[current] + 1
        if depth > max_depth or (end in distance and depth > distance[end]):
            break
        for neighbor, edge_id in adjacency.get(current, []):
            if neighbor not in distance:
                distance[neighbor] = depth
                predecessors[neighbor] = []
                queue.append(neighbor)
            if distance[neighbor] == depth:
                predecessors[neighbor].append((current, edge_id))

    def reconstruct(node, nodes, edges):
        if node == start:
            yield list(reversed(nodes)), list(reversed(edges))
            return
        for previous, edge in predecessors.get(node, []):
            yield from reconstruct(previous, nodes + [previous], edges + [edge])

    paths = []
    for path in reconstruct(end, [end], []):
        paths.append(path)
        if len(paths) == max_paths:
            break
    return paths


def execute_query(spec, node_map, edge_map, alignments):
    query_id = spec.get("query_id")
    result = {
        "query_id": query_id,
        "question": spec.get("question") or query_id,
        "type": spec.get("type"),
        "parameters": {key: value for key, value in spec.items() if key not in BASE_FIELDS},
        "executed": True,
        "executor": "query_graph.py",
        "status": "invalid_query",
        "matches": [],
        "candidates": [],
        "evidence": [],
        "source_ids": [],
    }
    if not query_id or not spec.get("type"):
        result["error"] = "query_id and type are required"
        return result

    source_filter = spec.get("source_id")
    def in_scope(record):
        return not source_filter or source_filter in record.get("source_ids", [])

    def resolve(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("node reference must be a nonempty string")
        if value in node_map:
            return [value] if in_scope(node_map[value]) else []
        key = norm(value)
        return sorted(
            node_id for node_id, node in node_map.items()
            if in_scope(node) and any(key == norm(label)
                                      for label in [node.get("canonical_name", ""), *node.get("aliases", [])])
        )

    def resolve_one(value):
        candidates = resolve(value)
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            result["candidates"] = [compact_node(node_map[item]) for item in candidates]
            result["status"] = "ambiguous"
            return None
        return None

    def edge_match(edge):
        return {
            "nodes": [node_map[edge["subject"]], node_map[edge["object"]]],
            "edges": [edge],
        }

    try:
        kind = spec["type"]
        if source_filter is not None and (not isinstance(source_filter, str) or not source_filter.strip()):
            raise ValueError("source_id must be a nonempty string")
        if kind == "find_entity":
            name = spec.get("name")
            if not name:
                raise ValueError("find_entity requires name")
            exact = spec.get("exact", True)
            matches = []
            for node_id, node in sorted(node_map.items()):
                if not in_scope(node):
                    continue
                labels = [node.get("canonical_name", "")] + list(node.get("aliases", []))
                matched = any(
                    (norm(name) == norm(label)) if exact else (norm(name) in norm(label))
                    for label in labels
                )
                if matched:
                    matches.append({"nodes": [node], "edges": []})
            result["matches"] = matches

        elif kind == "neighbors":
            reference = spec.get("node", spec.get("name"))
            if not reference:
                raise ValueError("neighbors requires node (ID or exact name/alias)")
            node_id = resolve_one(reference)
            if result["status"] == "ambiguous":
                return result
            if node_id is None:
                result["matches"] = []
            else:
                direction = spec.get("direction", "both")
                if direction not in ("both", "outgoing", "incoming"):
                    raise ValueError("direction must be both, outgoing or incoming")
                predicate = spec.get("predicate")
                source_id = spec.get("source_id")
                matches = []
                for edge_id, edge in sorted(edge_map.items()):
                    outgoing = edge["subject"] == node_id
                    incoming = edge["object"] == node_id
                    if direction == "outgoing" and not outgoing:
                        continue
                    if direction == "incoming" and not incoming:
                        continue
                    if direction == "both" and not (outgoing or incoming):
                        continue
                    if predicate and edge.get("predicate") != predicate:
                        continue
                    if source_id and source_id not in edge.get("source_ids", []):
                        continue
                    matches.append(edge_match(edge))
                result["matches"] = matches
                result["anchor"] = compact_node(node_map[node_id])

        elif kind == "relation":
            subject = spec.get("subject")
            obj = spec.get("object")
            predicate = spec.get("predicate")
            source_id = spec.get("source_id")
            claim_type = spec.get("claim_type")
            if not any((subject, obj, predicate, source_id, claim_type)):
                raise ValueError("relation requires at least one filter")
            subject_ids = resolve(subject) if subject else None
            object_ids = resolve(obj) if obj else None
            if subject and len(subject_ids) > 1:
                result["candidates"] = [compact_node(node_map[item]) for item in subject_ids]
                result["status"] = "ambiguous"
                return result
            if obj and len(object_ids) > 1:
                result["candidates"] = [compact_node(node_map[item]) for item in object_ids]
                result["status"] = "ambiguous"
                return result
            matches = []
            for edge_id, edge in sorted(edge_map.items()):
                if subject_ids is not None and edge["subject"] not in subject_ids:
                    continue
                if object_ids is not None and edge["object"] not in object_ids:
                    continue
                if predicate and edge.get("predicate") != predicate:
                    continue
                if source_id and source_id not in edge.get("source_ids", []):
                    continue
                if claim_type and edge.get("claim_type") != claim_type:
                    continue
                matches.append(edge_match(edge))
            result["matches"] = matches

        elif kind == "attribute":
            reference = spec.get("node", spec.get("name"))
            if not reference:
                raise ValueError("attribute requires node")
            node_id = resolve_one(reference)
            if result["status"] == "ambiguous":
                return result
            matches = []
            if node_id:
                name = spec.get("name_filter", spec.get("attribute_name"))
                for attribute in node_map[node_id].get("attributes", []):
                    if source_filter and attribute.get("source_id") != source_filter:
                        continue
                    if name and norm(attribute.get("name", "")) != norm(name):
                        continue
                    matches.append({"nodes": [node_map[node_id]], "edges": [], "attribute": attribute,
                                    "support_status": "linked" if attribute.get("evidence") else "attribute_evidence_missing"})
            result["matches"] = matches
            if node_id:
                result["anchor"] = compact_node(node_map[node_id])

        elif kind == "compare":
            references = spec.get("nodes")
            if not references:
                references = [spec.get("node", spec.get("name"))]
            references = [item for item in references if item]
            if not references:
                raise ValueError("compare requires node or nodes")
            selected = []
            missing = []
            for reference in references:
                resolved = resolve(reference)
                if len(resolved) > 1:
                    result["candidates"] = [compact_node(node_map[item]) for item in resolved]
                    result["status"] = "ambiguous"
                    return result
                if resolved:
                    selected.extend(resolved)
                else:
                    missing.append(reference)
            selected = sorted(set(selected))
            predicate = spec.get("predicate")
            matches = []
            for edge_id, edge in sorted(edge_map.items()):
                if not in_scope(edge):
                    continue
                if edge["subject"] not in selected and edge["object"] not in selected:
                    continue
                if predicate and edge.get("predicate") != predicate:
                    continue
                matches.append(edge_match(edge))
            related_alignments = [
                item for item in alignments
                if set(selected) & set(item.get("member_node_ids", []) + [item.get("canonical_node_id")])
            ]
            result["matches"] = matches
            result["selected_nodes"] = [node_map[item] for item in selected]
            result["alignments"] = related_alignments
            sources = sorted({
                item["source_id"] for match in matches for edge in match["edges"]
                for item in edge.get("evidence", []) if item.get("source_id")
                and (not source_filter or item["source_id"] == source_filter)
            })
            result["comparison"] = {
                "source_ids": sources,
                "source_count": len(sources),
                "comparison_status": "incomplete_selection" if missing else "cross_source" if len(sources) >= 2
                else "single_source_only" if sources else "no_matching_statements",
                "missing_references": missing,
                "note": "Statements remain source-scoped; no numerical averaging or semantic reconciliation was performed",
            }

        elif kind == "path":
            start_ref = spec.get("from")
            end_ref = spec.get("to")
            if not start_ref or not end_ref:
                raise ValueError("path requires from and to")
            start = resolve_one(start_ref)
            if result["status"] == "ambiguous":
                return result
            end = resolve_one(end_ref)
            if result["status"] == "ambiguous":
                return result
            if start is None or end is None:
                result["matches"] = []
            elif start == end:
                raise ValueError("path endpoints must differ")
            else:
                max_depth = int(spec.get("max_depth", 3))
                max_paths = int(spec.get("max_paths", 5))
                directed = spec.get("directed", False)
                if not isinstance(directed, bool):
                    raise ValueError("directed must be a JSON boolean")
                predicate = spec.get("predicate")
                if predicate is not None and (not isinstance(predicate, str) or not predicate.strip()):
                    raise ValueError("predicate must be a nonempty relation name")
                if max_depth < 1 or max_depth > 10 or max_paths < 1 or max_paths > 100:
                    raise ValueError("max_depth must be 1..10 and max_paths 1..100")
                adjacency = {}
                for edge_id, edge in sorted(edge_map.items()):
                    if not in_scope(edge) or (predicate is not None and edge.get("predicate") != predicate):
                        continue
                    adjacency.setdefault(edge["subject"], []).append((edge["object"], edge_id))
                    if not directed:
                        adjacency.setdefault(edge["object"], []).append((edge["subject"], edge_id))
                paths = shortest_paths(adjacency, start, end, max_depth, max_paths)
                result["matches"] = [
                    {
                        "node_ids": node_path,
                        "edge_ids": edge_path,
                        "nodes": [node_map[item] for item in node_path],
                        "edges": [edge_map[item] for item in edge_path],
                    }
                    for node_path, edge_path in paths
                ]

        else:
            raise ValueError(f"Unsupported query type: {kind}")

        if result["status"] != "ambiguous":
            result["status"] = "answered" if result["matches"] else "not_reported_in_supplied_corpus"
        if not result["matches"]:
            result["search_scope"] = {
                "source_ids": sorted({source for node in node_map.values() for source in node.get("source_ids", [])
                                      if not source_filter or source == source_filter}),
                "interpretation": "No match in the supplied graph/corpus only; this is not evidence of general absence",
            }
    except Exception as exc:
        result["status"] = "invalid_query"
        result["error"] = str(exc)
        result["matches"] = []

    evidence = []
    for match in result.get("matches", []):
        if "attribute" in match:
            evidence.extend(match["attribute"].get("evidence", []))
        else:
            for record in match.get("edges") or match.get("nodes", []):
                evidence.extend(record.get("evidence", []))
    result["evidence"] = object_unique([item for item in evidence
                                       if not source_filter or item.get("source_id") == source_filter])
    result["source_ids"] = sorted({item["source_id"] for item in result["evidence"] if item.get("source_id")})
    return result


def markdown_report(payload):
    lines = ["# Query evidence report", "", f"Graph SHA-256: `{payload['graph_sha256']}`", ""]
    for result in payload["queries"]:
        lines.extend([f"## {result['query_id']}: {result['question']}", ""])
        lines.append(f"- Type: `{result['type']}`")
        lines.append(f"- Status: **{result['status']}**")
        lines.append(f"- Parameters: `{json.dumps(result['parameters'], ensure_ascii=False, sort_keys=True)}`")
        lines.append(f"- Sources: {', '.join(result.get('source_ids') or []) or 'none matched'}")
        lines.append("")
        if result.get("error"):
            lines.extend([f"Error: {result['error']}", ""])
        if result.get("candidates"):
            lines.append("Ambiguous candidates: " + ", ".join(item["node_id"] for item in result["candidates"]))
            lines.append("")
        for index, match in enumerate(result.get("matches", []), 1):
            lines.append(f"### Match {index}")
            lines.append("")
            for edge in match.get("edges", []):
                subject = next(node for node in match["nodes"] if node["node_id"] == edge["subject"])
                obj = next(node for node in match["nodes"] if node["node_id"] == edge["object"])
                predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge.get("predicate")
                lines.append(
                    f"- `{edge['edge_id']}` **{subject['canonical_name']}** — `{predicate}` → **{obj['canonical_name']}**; "
                    f"conditions: {edge['conditions']}; claim: `{edge['claim_type']}`; evidence: `{edge['evidence_strength']}`."
                )
            if not match.get("edges"):
                for node in match.get("nodes", []):
                    lines.append(f"- `{node['node_id']}` **{node['canonical_name']}** ({node['type']}; {node['scope']})")
            if match.get("attribute"):
                lines.append(f"- Attribute: `{json.dumps(match['attribute'], ensure_ascii=False)}`")
            lines.append("")
        if result.get("comparison"):
            lines.extend(["Comparison: `" + json.dumps(result["comparison"], ensure_ascii=False) + "`", ""])
        if result.get("evidence"):
            lines.append("Supporting quotations:")
            lines.append("")
            for item in result["evidence"]:
                section = f"; {item['section']}" if item.get("section") else ""
                lines.append(
                    f"- `{item['source_id']}` / `{item['paragraph_id']}`{section}; "
                    f"{item['strength']}: “{item['quote']}”"
                )
            lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--queries", required=True, help="Query plan JSON")
    parser.add_argument("--output", required=True)
    parser.add_argument("--markdown")
    args = parser.parse_args()
    inputs = {Path(path).resolve() for path in (args.graph, args.queries)}
    outputs = [Path(path).resolve() for path in (args.output, args.markdown) if path]
    if len(outputs) != len(set(outputs)) or set(outputs) & inputs:
        parser.error("query outputs must use distinct paths outside the graph and query plan files")
    graph = load_json(args.graph)
    plan = load_json(args.queries)
    node_map = {item["node_id"]: item for item in graph.get("nodes", [])}
    edge_map = {item["edge_id"]: item for item in graph.get("edges", [])}
    specs = plan.get("queries") or []
    results = [execute_query(spec, node_map, edge_map, graph.get("alignments", [])) for spec in specs]
    payload = {
        "case_id": graph.get("case_id"),
        "graph_sha256": graph_hash(graph),
        "query_count": len(results),
        "queries": results,
        "invalid_query_count": sum(item["status"] == "invalid_query" for item in results),
    }
    dump_json(args.output, payload)
    if args.markdown:
        Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
        Path(args.markdown).write_text(markdown_report(payload), encoding="utf-8", newline="\n")
    print(json.dumps({"queries": len(results), "invalid": payload["invalid_query_count"], "graph_sha256": payload["graph_sha256"]}, ensure_ascii=False))
    return 1 if payload["invalid_query_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
