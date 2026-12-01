#!/usr/bin/env python3
"""Deterministic scientific quality and cross-paper discrepancy auditor.

Scans a graph for:
1. Cross-paper opposing predicates (increases/decreases, supports/contradicts, reverse outperforms)
2. Cross-paper parallel edges with differing conditions or claim types
3. Cross-paper differing attribute values/units on merged nodes
4. Entity-in-quote lexical grounding gaps (possible commonsense hallucinations)
5. Direct/author_result claims quoting third-party citations or speculative hedges
6. Isolated nodes and core scientific entity/relation coverage
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

CORE_ENTITY_TYPES = ("Researcher", "Material", "Method", "Task", "Metric", "Result")
OPPOSING_PREDICATES = {
    frozenset(("increases", "decreases")),
    frozenset(("supports", "contradicts")),
}
CITATION_RE = re.compile(
    r"(?:\bet\s+al\.|\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]|\(\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*(?:19|20)\d{2}[a-z]?\s*\)|"
    r"\b(?:previously reported|prior work|earlier studies|literature reports?|according to|Ref\.)\b|"
    r"(?:前人研究|已有报道|文献报道))",
    re.IGNORECASE,
)
SPECULATION_RE = re.compile(
    r"\b(?:hypothesiz\w*|speculat\w*|may\s+be|might\s+be|could\s+be|plausib\w*|future work|remains?\s+unclear)\b|"
    r"(?:推测|假设|尚不清楚|有待进一步)",
    re.IGNORECASE,
)


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def norm_alnum(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return " ".join(text.split())


def entity_grounded_in_quotes(node, source_map=None):
    """Return True if any canonical name, alias, surface form, or content token appears in evidence quotes or source metadata (for Paper/Researcher)."""
    parts = [norm_alnum(ev.get("quote", "")) for ev in (node.get("evidence") or [])]
    if source_map and node.get("type") in ("Paper", "Researcher"):
        for sid in node.get("source_ids") or []:
            src = source_map.get(sid) or {}
            if src.get("title"):
                parts.append(norm_alnum(src["title"]))
            for author in src.get("authors") or []:
                parts.append(norm_alnum(author))
    quotes_norm = " ".join(p for p in parts if p)
    if not quotes_norm:
        return False
    quotes_compact = quotes_norm.replace(" ", "")
    candidates = [node.get("canonical_name", "")] + list(node.get("aliases", [])) + list(node.get("surface_forms", []))
    for cand in candidates:
        nc = norm_alnum(cand)
        if not nc:
            continue
        if nc in quotes_norm or (len(nc.replace(" ", "")) >= 3 and nc.replace(" ", "") in quotes_compact):
            return True
        tokens = [t for t in nc.split() if len(t) >= 3]
        if tokens and sum(1 for t in tokens if t in quotes_norm) / len(tokens) >= 0.5:
            return True
    return False


def audit_graph(graph):
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    conflicts = graph.get("conflicts", [])
    node_map = {n["node_id"]: n for n in nodes}

    recorded_conflict_edges = {
        eid for c in conflicts for eid in (c.get("related_edge_ids") or [])
    }
    recorded_conflict_nodes = {
        nid for c in conflicts for nid in (c.get("related_node_ids") or [])
    }

    # 1. Cross-paper opposing & parallel edges
    pair_edges = defaultdict(list)
    undirected_outperforms = defaultdict(list)
    for edge in edges:
        pair_edges[(edge["subject"], edge["object"])].append(edge)
        if edge.get("predicate") == "outperforms":
            undirected_outperforms[tuple(sorted((edge["subject"], edge["object"])))].append(edge)

    opposing_relation_alerts = []
    parallel_condition_diffs = []
    for (subj, obj), group in sorted(pair_edges.items()):
        if len(group) < 2:
            continue
        for i, e1 in enumerate(group):
            for e2 in group[i + 1:]:
                s1, s2 = set(e1.get("source_ids", [])), set(e2.get("source_ids", []))
                if s1 == s2:
                    continue
                preds = frozenset((e1.get("predicate"), e2.get("predicate")))
                if preds in OPPOSING_PREDICATES:
                    opposing_relation_alerts.append(
                        {
                            "kind": "opposing_predicates",
                            "subject": subj,
                            "object": obj,
                            "edge_ids": [e1["edge_id"], e2["edge_id"]],
                            "predicates": [e1["predicate"], e2["predicate"]],
                            "sources": [e1.get("source_ids", []), e2.get("source_ids", [])],
                            "conditions": [e1.get("conditions"), e2.get("conditions")],
                            "already_in_conflicts": bool({e1["edge_id"], e2["edge_id"]} & recorded_conflict_edges),
                        }
                    )
                elif e1.get("predicate") == e2.get("predicate") and e1.get("conditions") != e2.get("conditions"):
                    parallel_condition_diffs.append(
                        {
                            "kind": "cross_paper_condition_difference",
                            "subject": subj,
                            "predicate": e1["predicate"],
                            "object": obj,
                            "edge_ids": [e1["edge_id"], e2["edge_id"]],
                            "sources": [e1.get("source_ids", []), e2.get("source_ids", [])],
                            "conditions": [e1.get("conditions"), e2.get("conditions")],
                        }
                    )

    for pair, group in sorted(undirected_outperforms.items()):
        if len(group) < 2:
            continue
        directions = {(e["subject"], e["object"]) for e in group}
        if len(directions) > 1:
            eids = [e["edge_id"] for e in group]
            opposing_relation_alerts.append(
                {
                    "kind": "reversed_outperforms",
                    "nodes": list(pair),
                    "edge_ids": eids,
                    "directions": [f"{e['subject']}->{e['object']} ({','.join(e.get('source_ids', []))})" for e in group],
                    "conditions": [e.get("conditions") for e in group],
                    "already_in_conflicts": bool(set(eids) & recorded_conflict_edges),
                }
            )

    # 2. Cross-paper attribute discrepancies on merged nodes
    attribute_discrepancies = []
    for node in nodes:
        if len(node.get("source_ids", [])) < 2:
            continue
        by_name = defaultdict(list)
        for attr in node.get("attributes") or []:
            by_name[norm_alnum(attr.get("name", ""))].append(attr)
        for aname, attrs in sorted(by_name.items()):
            src_set = {a.get("source_id") for a in attrs}
            val_set = {(str(a.get("value")), str(a.get("unit") or "")) for a in attrs}
            if len(src_set) >= 2 and len(val_set) >= 2:
                attribute_discrepancies.append(
                    {
                        "node_id": node["node_id"],
                        "canonical_name": node.get("canonical_name"),
                        "attribute_name": attrs[0].get("name"),
                        "values": [
                            {
                                "source_id": a.get("source_id"),
                                "value": a.get("value"),
                                "unit": a.get("unit"),
                                "conditions": a.get("conditions"),
                            }
                            for a in attrs
                        ],
                        "already_in_conflicts": node["node_id"] in recorded_conflict_nodes,
                    }
                )

    # 3. Entity lexical grounding audit
    source_map = {s["source_id"]: s for s in graph.get("sources", []) if isinstance(s, dict) and s.get("source_id")}
    ungrounded_nodes = []
    for node in nodes:
        if not entity_grounded_in_quotes(node, source_map):
            ungrounded_nodes.append(
                {
                    "node_id": node["node_id"],
                    "canonical_name": node.get("canonical_name"),
                    "type": node.get("type"),
                    "note": "Neither canonical_name nor aliases/surface_forms appear lexically in the node's own quotes; verify this entity is not inferred from external knowledge.",
                }
            )

    # 4. Citation / speculation marked as author_result + direct
    attribution_alerts = []
    for edge in edges:
        if edge.get("claim_type") == "author_result" and edge.get("evidence_strength") == "direct":
            quotes = " ".join(ev.get("quote", "") for ev in (edge.get("evidence") or []))
            cite_hits = [m.group(0) for m in CITATION_RE.finditer(quotes)]
            spec_hits = [m.group(0) for m in SPECULATION_RE.finditer(quotes)]
            if cite_hits or spec_hits:
                attribution_alerts.append(
                    {
                        "edge_id": edge["edge_id"],
                        "triple": f"{edge['subject']} --{edge['predicate']}--> {edge['object']}",
                        "citation_cues": sorted(set(cite_hits)),
                        "speculation_cues": sorted(set(spec_hits)),
                        "note": "Marked author_result/direct despite citation or speculation cues; verify claim_type and evidence_strength.",
                    }
                )

    # 5. Isolated nodes & coverage
    connected = {e["subject"] for e in edges} | {e["object"] for e in edges}
    isolated_nodes = [
        {"node_id": n["node_id"], "canonical_name": n.get("canonical_name"), "type": n.get("type")}
        for n in nodes
        if n["node_id"] not in connected
    ]
    type_counts = dict(sorted(Counter(n.get("type") for n in nodes).items()))
    predicate_counts = dict(sorted(Counter(e.get("predicate") for e in edges).items()))
    claim_counts = dict(sorted(Counter(e.get("claim_type") for e in edges).items()))
    missing_core_types = [t for t in CORE_ENTITY_TYPES if type_counts.get(t, 0) == 0]

    return {
        "case_id": graph.get("case_id"),
        "summary": {
            "sources": len(graph.get("sources", [])),
            "nodes": len(nodes),
            "edges": len(edges),
            "alignments": len(graph.get("alignments", [])),
            "conflicts": len(conflicts),
            "uncertainties": len(graph.get("uncertainties", [])),
            "opposing_relation_alerts": len(opposing_relation_alerts),
            "parallel_condition_diffs": len(parallel_condition_diffs),
            "attribute_discrepancies": len(attribute_discrepancies),
            "ungrounded_nodes": len(ungrounded_nodes),
            "attribution_alerts": len(attribution_alerts),
            "isolated_nodes": len(isolated_nodes),
        },
        "coverage": {
            "entity_types": type_counts,
            "missing_core_entity_types": missing_core_types,
            "predicates": predicate_counts,
            "claim_types": claim_counts,
        },
        "opposing_relation_alerts": opposing_relation_alerts,
        "parallel_condition_diffs": parallel_condition_diffs,
        "attribute_discrepancies": attribute_discrepancies,
        "ungrounded_nodes": ungrounded_nodes,
        "attribution_alerts": attribution_alerts,
        "isolated_nodes": isolated_nodes,
    }


def render_audit_markdown(audit):
    s = audit["summary"]
    lines = [
        f"# Graph Quality & Discrepancy Audit: {audit.get('case_id')}",
        "",
        "## Overview",
        "",
        f"- Sources: **{s['sources']}** | Nodes: **{s['nodes']}** | Edges: **{s['edges']}** | Alignments: **{s['alignments']}** | Conflicts: **{s['conflicts']}** | Uncertainties: **{s['uncertainties']}**",
        f"- Entity type distribution: `{json.dumps(audit['coverage']['entity_types'], ensure_ascii=False)}`",
        f"- Claim type distribution: `{json.dumps(audit['coverage']['claim_types'], ensure_ascii=False)}`",
        "",
    ]
    if audit["opposing_relation_alerts"]:
        lines.extend(["## Opposing Relation Alerts (Check for Conflicts)", ""])
        for item in audit["opposing_relation_alerts"]:
            lines.append(f"- `{json.dumps(item, ensure_ascii=False)}`")
        lines.append("")
    if audit["attribute_discrepancies"]:
        lines.extend(["## Cross-Paper Attribute Discrepancies", ""])
        for item in audit["attribute_discrepancies"]:
            lines.append(f"- `{item['node_id']}` ({item['canonical_name']}) `{item['attribute_name']}`: `{json.dumps(item['values'], ensure_ascii=False)}`")
        lines.append("")
    if audit["parallel_condition_diffs"]:
        lines.extend(["## Cross-Paper Condition Differences (Parallel Edges Retained)", ""])
        for item in audit["parallel_condition_diffs"]:
            lines.append(f"- `{item['edge_ids']}` `{item['subject']} --{item['predicate']}--> {item['object']}`: conditions `{item['conditions']}`")
        lines.append("")
    if audit["attribution_alerts"]:
        lines.extend(["## Attribution / Speculation Review Alerts", ""])
        for item in audit["attribution_alerts"]:
            lines.append(f"- `{item['edge_id']}` ({item['triple']}): citations={item['citation_cues']}, speculation={item['speculation_cues']}")
        lines.append("")
    if audit["ungrounded_nodes"]:
        lines.extend(["## Lexical Grounding Alerts", ""])
        for item in audit["ungrounded_nodes"]:
            lines.append(f"- `{item['node_id']}` **{item['canonical_name']}** ({item['type']}): {item['note']}")
        lines.append("")
    if audit["isolated_nodes"]:
        lines.extend(["## Isolated Nodes (No Incident Edges)", ""])
        for item in audit["isolated_nodes"]:
            lines.append(f"- `{item['node_id']}` **{item['canonical_name']}** ({item['type']})")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--markdown")
    args = parser.parse_args()

    audit = audit_graph(load_json(args.graph))
    dump_json(args.output, audit)
    if args.markdown:
        md_path = Path(args.markdown)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_audit_markdown(audit), encoding="utf-8", newline="\n")
    print(json.dumps(audit["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
