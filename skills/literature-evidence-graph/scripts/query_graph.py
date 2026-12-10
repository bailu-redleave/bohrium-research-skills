#!/usr/bin/env python3
"""Execute reproducible queries and return complete subgraph, evidence, and boundary context."""

import argparse
import hashlib
import json
import sys
import unicodedata
from collections import Counter, deque
from pathlib import Path

sys.dont_write_bytecode = True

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
        "scope": node.get("scope"),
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


def _predicate_matches(edge, predicate, predicates):
    pred_val = edge.get("predicate")
    pred_lbl = edge.get("predicate_label")
    if predicate is not None:
        return pred_val == predicate or (pred_val == "other" and pred_lbl == predicate)
    if predicates is not None:
        return pred_val in predicates or (pred_val == "other" and pred_lbl in predicates)
    return True


def _summarize_match_snippet(match):
    if match.get("record_type"):
        rec = match.get("record") or {}
        rid = rec.get("conflict_id") or rec.get("uncertainty_id") or rec.get("alignment_id") or ""
        desc = rec.get("description") or rec.get("rationale") or ""
        return f"[{match['record_type']}:{rid}] {desc[:90]}"
    if match.get("attribute"):
        attr = match["attribute"]
        unit = f" {attr['unit']}" if attr.get("unit") else ""
        ev0 = (attr.get("evidence") or [{}])[0]
        loc = f"{ev0.get('source_id', attr.get('source_id', '?'))}/{ev0.get('paragraph_id', '?')}"
        return f"{attr.get('name')}={attr.get('value')}{unit} (cond: {attr.get('conditions')}; [{loc}])"
    edges = match.get("edges") or []
    nodes = match.get("nodes") or []
    n_by_id = {n["node_id"]: n.get("canonical_name", n["node_id"]) for n in nodes if isinstance(n, dict)}
    if edges:
        if len(edges) > 1:
            chain = " -> ".join(
                f"{n_by_id.get(e['subject'], e['subject'])} --{e.get('predicate_label') if e.get('predicate') == 'other' else e.get('predicate')}--> {n_by_id.get(e['object'], e['object'])}"
                for e in edges[:3]
            )
            locs = ",".join(
                f"{(e.get('evidence') or [{}])[0].get('source_id', '?')}/{(e.get('evidence') or [{}])[0].get('paragraph_id', '?')}"
                for e in edges[:3]
            )
            return f"{chain} [{locs}]"
        e = edges[0]
        pred = e.get("predicate_label") if e.get("predicate") == "other" else e.get("predicate")
        ev0 = (e.get("evidence") or [{}])[0]
        loc = f"{ev0.get('source_id', '?')}/{ev0.get('paragraph_id', '?')}"
        return f"{n_by_id.get(e['subject'], e['subject'])} --{pred}--> {n_by_id.get(e['object'], e['object'])} (cond: {e.get('conditions')}; {e.get('claim_type')}; [{loc}])"
    if nodes:
        n = nodes[0]
        ev0 = (n.get("evidence") or [{}])[0]
        loc = f"{ev0.get('source_id', '?')}/{ev0.get('paragraph_id', '?')}"
        return f"{n.get('canonical_name')} ({n.get('type')}, {n.get('scope')}; [{loc}])"
    return ""


def _build_answer_summary(result):
    status = result["status"]
    qtype = result["type"]
    if status == "invalid_query":
        return f"Invalid query: {result.get('error', 'unknown error')}."
    if status == "ambiguous":
        cands = ", ".join(f"{c['node_id']} ({c['canonical_name']})" for c in result.get("candidates", []))
        return f"Ambiguous entity reference; specify an explicit node_id among: {cands}."
    if status == "not_reported_in_supplied_corpus":
        scope_srcs = ", ".join((result.get("search_scope") or {}).get("source_ids") or []) or "none"
        return f"Not reported in the supplied corpus / not in this graph (searched sources: {scope_srcs})."

    matches = result.get("matches") or []
    src_str = ", ".join(result.get("source_ids") or []) or "none"
    conflict_n = len(result.get("related_conflicts") or [])
    unc_n = len(result.get("related_uncertainties") or [])
    caveat = ""
    if conflict_n or unc_n:
        caveat = f" Related flags: {conflict_n} conflict(s), {unc_n} uncertainty record(s)."
    snippets = [s for s in (_summarize_match_snippet(m) for m in matches[:4]) if s]
    detail_str = (" Highlights: " + "; ".join(snippets) + ".") if snippets else ""

    if qtype == "compare":
        comp = result.get("comparison") or {}
        return (
            f"Comparison status '{comp.get('comparison_status')}' across {comp.get('source_count', 0)} source(s) "
            f"[{src_str}] with {len(matches)} statement match(es); statements remain source-scoped.{detail_str}{caveat}"
        )
    if qtype == "path":
        lengths = [len(m.get("edge_ids", [])) for m in matches]
        return f"Found {len(matches)} shortest path(s) (hop count: {min(lengths) if lengths else 0}) across source(s) [{src_str}].{detail_str}{caveat}"
    if qtype == "conflicts_and_uncertainties":
        return f"Returned {len(matches)} conflict/uncertainty/unresolved-alignment record(s) across source(s) [{src_str}].{detail_str}"
    if qtype == "subgraph":
        sg = result.get("subgraph") or {}
        return f"Extracted evidence subgraph with {sg.get('node_count', 0)} node(s) and {sg.get('edge_count', 0)} edge(s) from [{src_str}].{caveat}"
    return f"Found {len(matches)} grounded match(es) supported by {len(result.get('evidence', []))} quote(s) from [{src_str}].{detail_str}{caveat}"


def execute_query(spec, node_map, edge_map, alignments, conflicts=None, uncertainties=None):
    conflicts = conflicts or []
    uncertainties = uncertainties or []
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
        result["answer_summary"] = _build_answer_summary(result)
        return result

    source_filter = spec.get("source_id")
    claim_type_filter = spec.get("claim_type")
    strength_filter = spec.get("evidence_strength")
    min_strength_filter = spec.get("min_strength")
    type_filter = spec.get("type_filter")
    scope_filter = spec.get("scope")
    strength_rank = {"direct": 3, "strong": 3, "tentative": 2, "moderate": 2, "secondary": 1, "weak": 1, "speculative": 1}
    min_rank = strength_rank.get(str(min_strength_filter or "").strip().lower(), 0)

    def in_scope(record):
        return not source_filter or source_filter in record.get("source_ids", [])

    def edge_passes_filters(edge, predicate=None, predicates=None):
        if not in_scope(edge):
            return False
        if not _predicate_matches(edge, predicate, predicates):
            return False
        if claim_type_filter and edge.get("claim_type") != claim_type_filter:
            return False
        if strength_filter and edge.get("evidence_strength") != strength_filter:
            return False
        if min_rank and strength_rank.get(str(edge.get("evidence_strength") or "").lower(), 0) < min_rank:
            return False
        return True

    def resolve(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("node reference must be a nonempty string")
        if value in node_map:
            return [value] if in_scope(node_map[value]) else []
        key = norm(value)
        return sorted(
            node_id
            for node_id, node in node_map.items()
            if in_scope(node)
            and any(
                key == norm(label)
                for label in [
                    node.get("canonical_name", ""),
                    *node.get("aliases", []),
                    *node.get("surface_forms", []),
                ]
            )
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

    def validate_predicates(pred, preds):
        if pred is not None and (not isinstance(pred, str) or not pred.strip()):
            raise ValueError("predicate must be a nonempty relation name")
        if preds is not None:
            if not isinstance(preds, list) or not preds or not all(isinstance(p, str) and p.strip() for p in preds):
                raise ValueError("predicates must be a nonempty list of strings")

    touched_node_ids = set()
    touched_edge_ids = set()

    try:
        kind = spec["type"]
        if source_filter is not None and (not isinstance(source_filter, str) or not source_filter.strip()):
            raise ValueError("source_id must be a nonempty string")

        if kind == "find_entity":
            name = spec.get("name")
            if not name and not type_filter and not scope_filter:
                raise ValueError("find_entity requires name (or type_filter/scope)")
            exact = spec.get("exact", True)
            if not isinstance(exact, bool):
                raise ValueError("exact must be a JSON boolean")
            matches = []
            for node_id, node in sorted(node_map.items()):
                if not in_scope(node):
                    continue
                if type_filter and node.get("type") != type_filter:
                    continue
                if scope_filter and node.get("scope") != scope_filter:
                    continue
                if name:
                    labels = (
                        [node.get("canonical_name", "")]
                        + list(node.get("aliases", []))
                        + list(node.get("surface_forms", []))
                    )
                    matched = any(
                        (norm(name) == norm(label)) if exact else (norm(name) in norm(label))
                        for label in labels
                        if label
                    )
                    if not matched:
                        continue
                matches.append({"nodes": [node], "edges": []})
                touched_node_ids.add(node_id)
            result["matches"] = matches

        elif kind == "neighbors":
            reference = spec.get("node", spec.get("name"))
            if not reference:
                raise ValueError("neighbors requires node (ID or exact name/alias)")
            node_id = resolve_one(reference)
            if result["status"] == "ambiguous":
                result["answer_summary"] = _build_answer_summary(result)
                return result
            if node_id is None:
                result["matches"] = []
            else:
                touched_node_ids.add(node_id)
                direction = spec.get("direction", "both")
                if direction not in ("both", "outgoing", "incoming"):
                    raise ValueError("direction must be both, outgoing or incoming")
                predicate = spec.get("predicate")
                predicates = spec.get("predicates")
                validate_predicates(predicate, predicates)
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
                    if not edge_passes_filters(edge, predicate, predicates):
                        continue
                    matches.append(edge_match(edge))
                    touched_edge_ids.add(edge_id)
                    touched_node_ids.update((edge["subject"], edge["object"]))
                result["matches"] = matches
                result["anchor"] = compact_node(node_map[node_id])

        elif kind == "relation":
            subject = spec.get("subject")
            obj = spec.get("object")
            predicate = spec.get("predicate")
            predicates = spec.get("predicates")
            validate_predicates(predicate, predicates)
            if not any((subject, obj, predicate, predicates, source_filter, claim_type_filter, strength_filter, min_strength_filter)):
                raise ValueError("relation requires at least one filter")
            subject_ids = resolve(subject) if subject else None
            object_ids = resolve(obj) if obj else None
            if subject and len(subject_ids) > 1:
                result["candidates"] = [compact_node(node_map[item]) for item in subject_ids]
                result["status"] = "ambiguous"
                result["answer_summary"] = _build_answer_summary(result)
                return result
            if obj and len(object_ids) > 1:
                result["candidates"] = [compact_node(node_map[item]) for item in object_ids]
                result["status"] = "ambiguous"
                result["answer_summary"] = _build_answer_summary(result)
                return result
            matches = []
            for edge_id, edge in sorted(edge_map.items()):
                if subject_ids is not None and edge["subject"] not in subject_ids:
                    continue
                if object_ids is not None and edge["object"] not in object_ids:
                    continue
                if not edge_passes_filters(edge, predicate, predicates):
                    continue
                matches.append(edge_match(edge))
                touched_edge_ids.add(edge_id)
                touched_node_ids.update((edge["subject"], edge["object"]))
            result["matches"] = matches

        elif kind == "attribute":
            reference = spec.get("node", spec.get("name"))
            if not reference:
                raise ValueError("attribute requires node")
            node_id = resolve_one(reference)
            if result["status"] == "ambiguous":
                result["answer_summary"] = _build_answer_summary(result)
                return result
            matches = []
            if node_id:
                touched_node_ids.add(node_id)
                name = spec.get("name_filter", spec.get("attribute_name"))
                for attribute in node_map[node_id].get("attributes", []):
                    if source_filter and attribute.get("source_id") != source_filter:
                        continue
                    if name and norm(attribute.get("name", "")) != norm(name):
                        continue
                    matches.append(
                        {
                            "nodes": [node_map[node_id]],
                            "edges": [],
                            "attribute": attribute,
                            "support_status": "linked" if attribute.get("evidence") else "attribute_evidence_missing",
                        }
                    )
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
                    result["answer_summary"] = _build_answer_summary(result)
                    return result
                if resolved:
                    selected.extend(resolved)
                else:
                    missing.append(reference)
            selected = sorted(set(selected))
            touched_node_ids.update(selected)
            predicate = spec.get("predicate")
            predicates = spec.get("predicates")
            validate_predicates(predicate, predicates)
            matches = []
            for edge_id, edge in sorted(edge_map.items()):
                if edge["subject"] not in selected and edge["object"] not in selected:
                    continue
                if not edge_passes_filters(edge, predicate, predicates):
                    continue
                matches.append(edge_match(edge))
                touched_edge_ids.add(edge_id)
                touched_node_ids.update((edge["subject"], edge["object"]))

            # When no predicate filter restricts comparison strictly to edges, also include source-scoped attributes
            if predicate is None and predicates is None and not claim_type_filter and not strength_filter:
                for nid in selected:
                    for attr in node_map[nid].get("attributes") or []:
                        if source_filter and attr.get("source_id") != source_filter:
                            continue
                        matches.append(
                            {
                                "nodes": [node_map[nid]],
                                "edges": [],
                                "attribute": attr,
                                "support_status": "linked" if attr.get("evidence") else "attribute_evidence_missing",
                            }
                        )

            related_alignments = [
                item
                for item in alignments
                if set(selected) & set(item.get("member_node_ids", []) + [item.get("canonical_node_id")])
            ]
            result["matches"] = matches
            result["selected_nodes"] = [node_map[item] for item in selected]
            result["alignments"] = related_alignments

            by_source = {}
            stmt_sources = set()
            for match in matches:
                if "attribute" in match:
                    attr = match["attribute"]
                    asid = attr.get("source_id")
                    if asid and (not source_filter or asid == source_filter):
                        stmt_sources.add(asid)
                        by_source.setdefault(asid, {"edge_ids": [], "attributes": [], "evidence": []})
                        by_source[asid]["attributes"].append(attr)
                        by_source[asid]["evidence"].extend(attr.get("evidence") or [])
                else:
                    for edge in match["edges"]:
                        for ev in edge.get("evidence", []):
                            esid = ev.get("source_id")
                            if esid and (not source_filter or esid == source_filter):
                                stmt_sources.add(esid)
                                by_source.setdefault(esid, {"edge_ids": [], "attributes": [], "evidence": []})
                                if edge["edge_id"] not in by_source[esid]["edge_ids"]:
                                    by_source[esid]["edge_ids"].append(edge["edge_id"])
                                by_source[esid]["evidence"].append(ev)
            for sid_key in by_source:
                by_source[sid_key]["evidence"] = object_unique(by_source[sid_key]["evidence"])

            sources = sorted(stmt_sources)
            result["comparison"] = {
                "source_ids": sources,
                "source_count": len(sources),
                "comparison_status": (
                    "incomplete_selection"
                    if missing
                    else "cross_source"
                    if len(sources) >= 2
                    else "single_source_only"
                    if sources
                    else "no_matching_statements"
                ),
                "missing_references": missing,
                "by_source": by_source,
                "note": "Statements remain source-scoped; no numerical averaging or semantic reconciliation was performed",
            }

        elif kind == "path":
            start_ref = spec.get("from")
            end_ref = spec.get("to")
            if not start_ref or not end_ref:
                raise ValueError("path requires from and to")
            start = resolve_one(start_ref)
            if result["status"] == "ambiguous":
                result["answer_summary"] = _build_answer_summary(result)
                return result
            end = resolve_one(end_ref)
            if result["status"] == "ambiguous":
                result["answer_summary"] = _build_answer_summary(result)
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
                predicates = spec.get("predicates")
                validate_predicates(predicate, predicates)
                if max_depth < 1 or max_depth > 10 or max_paths < 1 or max_paths > 100:
                    raise ValueError("max_depth must be 1..10 and max_paths 1..100")
                adjacency = {}
                for edge_id, edge in sorted(edge_map.items()):
                    if not edge_passes_filters(edge, predicate, predicates):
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
                for node_path, edge_path in paths:
                    touched_node_ids.update(node_path)
                    touched_edge_ids.update(edge_path)

        elif kind == "subgraph":
            references = spec.get("nodes") or ([spec.get("node")] if spec.get("node") else [])
            if not references:
                raise ValueError("subgraph requires node or nodes")
            seeds = []
            for ref in references:
                resolved = resolve(ref)
                if len(resolved) > 1:
                    result["candidates"] = [compact_node(node_map[item]) for item in resolved]
                    result["status"] = "ambiguous"
                    result["answer_summary"] = _build_answer_summary(result)
                    return result
                seeds.extend(resolved)
            seeds = sorted(set(seeds))
            max_depth = int(spec.get("max_depth", 2))
            directed = spec.get("directed", False)
            if not isinstance(directed, bool):
                raise ValueError("directed must be a JSON boolean")
            if max_depth < 1 or max_depth > 4:
                raise ValueError("subgraph max_depth must be 1..4")
            predicate = spec.get("predicate")
            predicates = spec.get("predicates")
            validate_predicates(predicate, predicates)
            if not seeds:
                result["matches"] = []
            else:
                visited = {s: 0 for s in seeds}
                queue = deque(seeds)
                collected_edges = {}
                while queue:
                    curr = queue.popleft()
                    if visited[curr] >= max_depth:
                        continue
                    for eid, edge in sorted(edge_map.items()):
                        if not edge_passes_filters(edge, predicate, predicates):
                            continue
                        nxt = None
                        if edge["subject"] == curr:
                            nxt = edge["object"]
                        elif not directed and edge["object"] == curr:
                            nxt = edge["subject"]
                        if nxt is not None:
                            collected_edges[eid] = edge
                            if nxt not in visited:
                                visited[nxt] = visited[curr] + 1
                                queue.append(nxt)
                sub_nodes = sorted(visited.keys())
                sub_edges = sorted(collected_edges.keys())
                touched_node_ids.update(sub_nodes)
                touched_edge_ids.update(sub_edges)
                result["matches"] = [
                    {
                        "seed_node_ids": seeds,
                        "node_ids": sub_nodes,
                        "edge_ids": sub_edges,
                        "nodes": [node_map[nid] for nid in sub_nodes],
                        "edges": [edge_map[eid] for eid in sub_edges],
                    }
                ]

        elif kind == "conflicts_and_uncertainties":
            ref = spec.get("node")
            target_ids = None
            if ref:
                resolved = resolve(ref)
                if len(resolved) > 1:
                    result["candidates"] = [compact_node(node_map[item]) for item in resolved]
                    result["status"] = "ambiguous"
                    result["answer_summary"] = _build_answer_summary(result)
                    return result
                target_ids = set(resolved)
                touched_node_ids.update(target_ids)
            kind_filter = spec.get("kind")
            matches = []
            for item in conflicts:
                if kind_filter and item.get("kind") != kind_filter:
                    continue
                if source_filter and source_filter not in (item.get("source_ids") or []) and not any(
                    ev.get("source_id") == source_filter for ev in (item.get("evidence") or [])
                ):
                    continue
                if target_ids is not None and not (target_ids & set(item.get("related_node_ids") or [])):
                    continue
                matches.append({"record_type": "conflict", "record": item, "nodes": [], "edges": []})
                touched_node_ids.update(item.get("related_node_ids") or [])
                touched_edge_ids.update(item.get("related_edge_ids") or [])
            for item in uncertainties:
                if kind_filter and item.get("kind") != kind_filter:
                    continue
                if source_filter and source_filter not in (item.get("source_ids") or []):
                    continue
                if target_ids is not None and not (target_ids & set(item.get("related_node_ids") or [])):
                    continue
                matches.append({"record_type": "uncertainty", "record": item, "nodes": [], "edges": []})
                touched_node_ids.update(item.get("related_node_ids") or [])
                touched_edge_ids.update(item.get("related_edge_ids") or [])
            for item in alignments:
                if item.get("decision") == "merged":
                    continue
                if kind_filter and item.get("decision") != kind_filter:
                    continue
                if target_ids is not None and not (target_ids & set(item.get("member_node_ids") or [])):
                    continue
                if source_filter and not any(ev.get("source_id") == source_filter for ev in (item.get("evidence") or [])):
                    continue
                matches.append({"record_type": "alignment_boundary", "record": item, "nodes": [], "edges": []})
                touched_node_ids.update(nid for nid in (item.get("member_node_ids") or []) if nid in node_map)
            result["matches"] = matches

        elif kind == "unsupported":
            subj_ref = spec.get("subject") or spec.get("source")
            obj_ref = spec.get("object") or spec.get("target")
            pred_ref = spec.get("predicate") or spec.get("relation")
            subj_ids = set(resolve(subj_ref)) if subj_ref else None
            obj_ids = set(resolve(obj_ref)) if obj_ref else None
            matches = []
            for eid, edge in sorted(edge_map.items()):
                if not edge_passes_filters(edge, predicate=pred_ref):
                    continue
                if subj_ids is not None and edge["subject"] not in subj_ids:
                    continue
                if obj_ids is not None and edge["object"] not in obj_ids:
                    continue
                matches.append({
                    "nodes": [node_map[edge["subject"]], node_map[edge["object"]]],
                    "edges": [edge],
                })
                touched_node_ids.update((edge["subject"], edge["object"]))
                touched_edge_ids.add(eid)
            result["matches"] = matches
            if not matches:
                result["unsupported_relation"] = {
                    "subject": subj_ref,
                    "predicate": pred_ref,
                    "object": obj_ref,
                    "status": "not_in_this_graph",
                    "note": "No supporting edge found in supplied corpus; absence in this graph does not prove absence in the literature.",
                }

        else:
            raise ValueError(f"Unsupported query type: {kind}")

        if result["status"] != "ambiguous":
            result["status"] = "answered" if result["matches"] else "not_reported_in_supplied_corpus"
        if not result["matches"]:
            result["search_scope"] = {
                "source_ids": sorted(
                    {
                        source
                        for node in node_map.values()
                        for source in node.get("source_ids", [])
                        if not source_filter or source == source_filter
                    }
                ),
                "interpretation": "Not in this graph / no match in the supplied corpus only; this is not evidence of general absence",
            }
    except Exception as exc:
        result["status"] = "invalid_query"
        result["error"] = str(exc)
        result["matches"] = []

    evidence = []
    for match in result.get("matches", []):
        if "attribute" in match:
            evidence.extend(match["attribute"].get("evidence", []))
        elif "record" in match:
            evidence.extend(match["record"].get("evidence", []))
        else:
            for record in match.get("edges") or match.get("nodes", []):
                evidence.extend(record.get("evidence", []))
    result["evidence"] = object_unique(
        [item for item in evidence if not source_filter or item.get("source_id") == source_filter]
    )
    result["source_ids"] = sorted({item["source_id"] for item in result["evidence"] if item.get("source_id")})

    # Attach subgraph summary and related conflicts/uncertainties for full provenance auditability
    valid_nodes = sorted(nid for nid in touched_node_ids if nid in node_map)
    valid_edges = sorted(eid for eid in touched_edge_ids if eid in edge_map)
    result["subgraph"] = {
        "node_ids": valid_nodes,
        "edge_ids": valid_edges,
        "node_count": len(valid_nodes),
        "edge_count": len(valid_edges),
    }
    if valid_nodes or valid_edges:
        node_set, edge_set = set(valid_nodes), set(valid_edges)
        result["related_conflicts"] = [
            c
            for c in conflicts
            if (node_set & set(c.get("related_node_ids") or [])) or (edge_set & set(c.get("related_edge_ids") or []))
        ]
        result["related_uncertainties"] = [
            u
            for u in uncertainties
            if (node_set & set(u.get("related_node_ids") or [])) or (edge_set & set(u.get("related_edge_ids") or []))
        ]
    else:
        result["related_conflicts"] = []
        result["related_uncertainties"] = []

    # Explicit `undetermined` list (EXIST-D pattern): tentative/secondary edges, unresolved alignments, conflicts & uncertainties
    undetermined_items = []
    for eid in valid_edges:
        eobj = edge_map.get(eid) or {}
        if eobj.get("evidence_strength") in ("tentative", "secondary"):
            undetermined_items.append({
                "kind": f"non_direct_edge:{eobj.get('evidence_strength')}",
                "edge_id": eid,
                "claim_type": eobj.get("claim_type"),
                "detail": f"{eobj.get('subject')} --{eobj.get('predicate')}--> {eobj.get('object')} is {eobj.get('evidence_strength')} ({eobj.get('claim_type')}).",
            })
    for c in result["related_conflicts"]:
        undetermined_items.append({"kind": f"conflict:{c.get('kind')}", "conflict_id": c.get("conflict_id"), "detail": c.get("description", "")})
    for u in result["related_uncertainties"]:
        undetermined_items.append({"kind": f"uncertainty:{u.get('kind')}", "uncertainty_id": u.get("uncertainty_id"), "detail": u.get("description", "")})
    if result["status"] == "not_reported_in_supplied_corpus":
        undetermined_items.append({"kind": "not_in_this_graph", "detail": (result.get("search_scope") or {}).get("interpretation", "Not in this graph.")})
    result["undetermined"] = undetermined_items

    strength_counts = Counter(item.get("strength", "unknown") for item in result["evidence"])
    result["evidence_summary"] = {
        "total_quotes": len(result["evidence"]),
        "by_strength": dict(sorted(strength_counts.items())),
        "source_ids": result["source_ids"],
    }
    result["answer_summary"] = _build_answer_summary(result)
    return result


def markdown_report(payload):
    lines = ["# Query Evidence Report", "", f"Graph SHA-256: `{payload['graph_sha256']}`", ""]
    for result in payload["queries"]:
        lines.extend([f"## {result['query_id']}: {result['question']}", ""])
        lines.append(f"- **Type**: `{result['type']}`")
        lines.append(f"- **Status**: **{result['status']}**")
        lines.append(f"- **Summary**: {result.get('answer_summary', '')}")
        lines.append(f"- **Parameters**: `{json.dumps(result['parameters'], ensure_ascii=False, sort_keys=True)}`")
        lines.append(f"- **Supporting Sources**: {', '.join(result.get('source_ids') or []) or 'none matched'}")
        ev_sum = result.get("evidence_summary") or {}
        if ev_sum.get("total_quotes"):
            lines.append(f"- **Evidence Strength Breakdown**: `{json.dumps(ev_sum.get('by_strength', {}), ensure_ascii=False)}`")
        lines.append("")
        if result.get("error"):
            lines.extend([f"Error: {result['error']}", ""])
        if result.get("candidates"):
            lines.append("Ambiguous candidates: " + ", ".join(item["node_id"] for item in result["candidates"]))
            lines.append("")

        # Render Mermaid subgraph when edges are present
        seen_mermaid_edges = []
        mermaid_nodes = {}
        for match in result.get("matches", []):
            for node in match.get("nodes", []):
                mermaid_nodes[node["node_id"]] = node["canonical_name"]
            for edge in match.get("edges", []):
                if edge["edge_id"] not in {e["edge_id"] for e in seen_mermaid_edges}:
                    seen_mermaid_edges.append(edge)
        if seen_mermaid_edges and len(seen_mermaid_edges) <= 20:
            lines.append("```mermaid")
            lines.append("flowchart LR")
            for nid, cname in sorted(mermaid_nodes.items()):
                safe_id = "".join(ch if ch.isalnum() else "_" for ch in nid)
                safe_lbl = cname.replace('"', "'")
                lines.append(f'  {safe_id}["{safe_lbl} ({nid})"]')
            for edge in seen_mermaid_edges:
                s_id = "".join(ch if ch.isalnum() else "_" for ch in edge["subject"])
                o_id = "".join(ch if ch.isalnum() else "_" for ch in edge["object"])
                pred = edge.get("predicate_label") if edge.get("predicate") == "other" else edge.get("predicate")
                srcs = ",".join(edge.get("source_ids", []))
                lines.append(f'  {s_id} -->|"{pred} [{srcs}]"| {o_id}')
            lines.append("```")
            lines.append("")

        for index, match in enumerate(result.get("matches", []), 1):
            lines.append(f"### Match {index}")
            lines.append("")
            if match.get("record_type"):
                rec = match["record"]
                lines.append(f"- **{match['record_type']}**: `{json.dumps(rec, ensure_ascii=False)}`")
            else:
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
                    attr = match["attribute"]
                    unit = f" {attr['unit']}" if attr.get("unit") else ""
                    lines.append(
                        f"- Attribute `{attr['name']}` = **{attr['value']}{unit}** "
                        f"(source: `{attr['source_id']}`; conditions: {attr['conditions']})"
                    )
            lines.append("")

        if result.get("comparison"):
            comp = result["comparison"]
            lines.append(
                f"**Comparison Status**: `{comp.get('comparison_status')}` | Sources: `{comp.get('source_ids')}` | "
                f"Missing: `{comp.get('missing_references')}`"
            )
            lines.append("")
        if result.get("related_conflicts"):
            lines.append("**Related Conflicts**:")
            for c in result["related_conflicts"]:
                lines.append(f"- `{c['conflict_id']}` ({c['kind']}; {c['resolution']}): {c['description']}")
            lines.append("")
        if result.get("related_uncertainties"):
            lines.append("**Related Uncertainties**:")
            for u in result["related_uncertainties"]:
                lines.append(f"- `{u['uncertainty_id']}` ({u['kind']}): {u['description']}")
            lines.append("")
        if result.get("undetermined"):
            lines.append("**Undetermined / Boundary Caveats**:")
            for ui in result["undetermined"][:12]:
                lines.append(f"- `{ui['kind']}`: {ui.get('detail', '')}")
            lines.append("")
        if result.get("evidence"):
            lines.append("**Supporting Quotations**:")
            lines.append("")
            for item in result["evidence"]:
                section = f"; {item['section']}" if item.get("section") else ""
                lines.append(
                    f"- `{item['source_id']}` / `{item['paragraph_id']}`{section}; "
                    f"`{item['strength']}`: “{item['quote']}”"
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
    results = [
        execute_query(
            spec,
            node_map,
            edge_map,
            graph.get("alignments", []),
            graph.get("conflicts", []),
            graph.get("uncertainties", []),
        )
        for spec in specs
    ]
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
    print(
        json.dumps(
            {
                "queries": len(results),
                "invalid": payload["invalid_query_count"],
                "graph_sha256": payload["graph_sha256"],
            },
            ensure_ascii=False,
        )
    )
    return 1 if payload["invalid_query_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
