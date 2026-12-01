#!/usr/bin/env python3
"""Export an evidence graph as GraphML, readable Markdown dashboard, SVG, and optional PNG."""

import argparse
import contextlib
import html
import json
import math
import random
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

COLORS = {
    "Researcher": "#8e44ad",
    "Paper": "#34495e",
    "Material": "#16a085",
    "Method": "#2471a3",
    "Task": "#d68910",
    "Metric": "#b03a2e",
    "Result": "#c0392b",
    "Sample": "#117864",
    "Dataset": "#7d3c98",
    "Condition": "#af601a",
    "Concept": "#5d6d7e",
    "Other": "#7f8c8d",
}


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def layout(graph, width=1600, height=1040):
    nodes = sorted(graph.get("nodes", []), key=lambda item: item["node_id"])
    edges = sorted(graph.get("edges", []), key=lambda item: item["edge_id"])
    count = len(nodes)
    connected_ids = {endpoint for edge in edges for endpoint in (edge["subject"], edge["object"])}
    isolated_ids = {node["node_id"] for node in nodes} - connected_ids
    if not count:
        return {}, [], width, height
    if count > 20:
        width = max(width, 1600 + (count - 20) * 26)
    height = max(height, 195 * math.ceil(count / 8), 740)
    rng = random.Random(20260301)
    positions = {}
    radius = min(width, height) * 0.32
    for index, node in enumerate(nodes):
        angle = 2 * math.pi * index / max(count, 1)
        positions[node["node_id"]] = [
            width / 2 + radius * math.cos(angle) + rng.uniform(-15, 15),
            height / 2 + radius * math.sin(angle) + rng.uniform(-15, 15),
        ]
    if count == 1:
        positions[nodes[0]["node_id"]] = [width / 2, height / 2]
        return positions, edges, width, height
    area = width * height
    spring = math.sqrt(area / count) * 0.55
    for iteration in range(90):
        displacement = {node_id: [0.0, 0.0] for node_id in positions}
        for i, first in enumerate(nodes):
            a = first["node_id"]
            for second in nodes[i + 1:]:
                b = second["node_id"]
                if a in isolated_ids or b in isolated_ids:
                    continue
                dx = positions[a][0] - positions[b][0]
                dy = positions[a][1] - positions[b][1]
                distance = max(math.hypot(dx, dy), 0.1)
                force = spring * spring / distance
                fx, fy = dx / distance * force, dy / distance * force
                displacement[a][0] += fx
                displacement[a][1] += fy
                displacement[b][0] -= fx
                displacement[b][1] -= fy
        for edge in edges:
            a, b = edge["subject"], edge["object"]
            if a not in positions or b not in positions:
                continue
            dx = positions[a][0] - positions[b][0]
            dy = positions[a][1] - positions[b][1]
            distance = max(math.hypot(dx, dy), 0.1)
            force = distance * distance / spring
            fx, fy = dx / distance * force, dy / distance * force
            displacement[a][0] -= fx
            displacement[a][1] -= fy
            displacement[b][0] += fx
            displacement[b][1] += fy
        cooling = 32 * (1 - iteration / 100)
        for node_id, delta in displacement.items():
            if node_id in isolated_ids:
                continue
            delta[0] += (width / 2 - positions[node_id][0]) * 0.02
            delta[1] += (height / 2 - positions[node_id][1]) * 0.02
            length = max(math.hypot(delta[0], delta[1]), 0.1)
            positions[node_id][0] += delta[0] / length * min(length, cooling)
            positions[node_id][1] += delta[1] / length * min(length, cooling)
    layout_ids = sorted(connected_ids & set(positions)) or sorted(positions)
    min_x = min(positions[node_id][0] for node_id in layout_ids)
    max_x = max(positions[node_id][0] for node_id in layout_ids)
    min_y = min(positions[node_id][1] for node_id in layout_ids)
    max_y = max(positions[node_id][1] for node_id in layout_ids)
    scale = min((width - 240) / max(max_x - min_x, 1), (height - 380) / max(max_y - min_y, 1), 2.0)
    left = (width - (max_x - min_x) * scale) / 2
    for node_id in layout_ids:
        positions[node_id][0] = left + (positions[node_id][0] - min_x) * scale
        positions[node_id][1] = 135 + (positions[node_id][1] - min_y) * scale
    # Minimum-distance anti-overlap pass so larger (30-60 node) graphs stay legible
    min_sep = 118.0
    for _ in range(25):
        moved = False
        for i, a in enumerate(layout_ids):
            for b in layout_ids[i + 1:]:
                dx = positions[a][0] - positions[b][0]
                dy = positions[a][1] - positions[b][1]
                dist = math.hypot(dx, dy)
                if dist < min_sep:
                    moved = True
                    if dist < 0.1:
                        dx, dy, dist = 1.0, 0.5, math.hypot(1.0, 0.5)
                    push = (min_sep - dist) * 0.52
                    ux, uy = dx / dist * push, dy / dist * push
                    positions[a][0] = min(max(positions[a][0] + ux, 75), width - 75)
                    positions[a][1] = min(max(positions[a][1] + uy, 130), height - 90)
                    positions[b][0] = min(max(positions[b][0] - ux, 75), width - 75)
                    positions[b][1] = min(max(positions[b][1] - uy, 130), height - 90)
        if not moved:
            break
    if isolated_ids:
        ordered_isolated = sorted(isolated_ids)
        base_y = max((positions[node_id][1] for node_id in layout_ids), default=115) + 150
        columns = min(len(ordered_isolated), 6)
        rows = math.ceil(len(ordered_isolated) / columns)
        for index, node_id in enumerate(ordered_isolated):
            row, column = divmod(index, columns)
            row_count = min(columns, len(ordered_isolated) - row * columns)
            positions[node_id] = [width * (column + 1) / (row_count + 1), base_y + row * 140]
        height = max(height, base_y + (rows - 1) * 140 + 110)
    return positions, edges, width, height


def graphml(graph):
    def xml_attr(value):
        return '"' + html.escape(str(value), quote=True) + '"'

    def evidence_text(items):
        return json.dumps(items, ensure_ascii=False)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '  <key id="name" for="node" attr.name="canonical_name" attr.type="string"/>',
        '  <key id="type" for="node" attr.name="type" attr.type="string"/>',
        '  <key id="scope" for="node" attr.name="scope" attr.type="string"/>',
        '  <key id="node_sources" for="node" attr.name="source_ids" attr.type="string"/>',
        '  <key id="node_aliases" for="node" attr.name="aliases" attr.type="string"/>',
        '  <key id="node_attributes" for="node" attr.name="attributes" attr.type="string"/>',
        '  <key id="node_evidence" for="node" attr.name="evidence" attr.type="string"/>',
        '  <key id="predicate" for="edge" attr.name="predicate" attr.type="string"/>',
        '  <key id="conditions" for="edge" attr.name="conditions" attr.type="string"/>',
        '  <key id="claim" for="edge" attr.name="claim_type" attr.type="string"/>',
        '  <key id="edge_sources" for="edge" attr.name="source_ids" attr.type="string"/>',
        '  <key id="edge_strength" for="edge" attr.name="evidence_strength" attr.type="string"/>',
        '  <key id="edge_evidence" for="edge" attr.name="evidence" attr.type="string"/>',
        '  <key id="graph_topic" for="graph" attr.name="topic" attr.type="string"/>',
        '  <key id="graph_sources" for="graph" attr.name="sources" attr.type="string"/>',
        '  <key id="graph_alignments" for="graph" attr.name="alignments" attr.type="string"/>',
        '  <key id="graph_conflicts" for="graph" attr.name="conflicts" attr.type="string"/>',
        '  <key id="graph_uncertainties" for="graph" attr.name="uncertainties" attr.type="string"/>',
        '  <key id="graph_changes" for="graph" attr.name="change_log" attr.type="string"/>',
        f'  <graph id={xml_attr(graph.get("case_id", "case"))} edgedefault="directed">',
    ]
    for key, graph_key in (
        ("graph_topic", "topic"),
        ("graph_sources", "sources"),
        ("graph_alignments", "alignments"),
        ("graph_conflicts", "conflicts"),
        ("graph_uncertainties", "uncertainties"),
        ("graph_changes", "change_log"),
    ):
        value = graph.get(graph_key, [])
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines.append(f'    <data key="{key}">{html.escape(text)}</data>')
    for node in graph.get("nodes", []):
        lines.extend(
            [
                f'    <node id={xml_attr(node["node_id"])}>',
                f'      <data key="name">{html.escape(node["canonical_name"])}</data>',
                f'      <data key="type">{html.escape(node["type"])}</data>',
                f'      <data key="scope">{html.escape(node["scope"])}</data>',
                f'      <data key="node_sources">{html.escape(json.dumps(node.get("source_ids", []), ensure_ascii=False))}</data>',
                f'      <data key="node_aliases">{html.escape(json.dumps(node.get("aliases", []), ensure_ascii=False))}</data>',
                f'      <data key="node_attributes">{html.escape(json.dumps(node.get("attributes", []), ensure_ascii=False))}</data>',
                f'      <data key="node_evidence">{html.escape(evidence_text(node.get("evidence", [])))}</data>',
                "    </node>",
            ]
        )
    for edge in graph.get("edges", []):
        predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge.get("predicate")
        lines.extend(
            [
                f'    <edge id={xml_attr(edge["edge_id"])} source={xml_attr(edge["subject"])} target={xml_attr(edge["object"])}>',
                f'      <data key="predicate">{html.escape(str(predicate))}</data>',
                f'      <data key="conditions">{html.escape(edge["conditions"])}</data>',
                f'      <data key="claim">{html.escape(edge["claim_type"])}</data>',
                f'      <data key="edge_sources">{html.escape(json.dumps(edge.get("source_ids", []), ensure_ascii=False))}</data>',
                f'      <data key="edge_strength">{html.escape(edge["evidence_strength"])}</data>',
                f'      <data key="edge_evidence">{html.escape(evidence_text(edge.get("evidence", [])))}</data>',
                "    </edge>",
            ]
        )
    lines.extend(["  </graph>", "</graphml>", ""])
    return "\n".join(lines)


def md_cell(value):
    if isinstance(value, list):
        return ", ".join(str(v) for v in value).replace("|", "\\|").replace("\n", " ")
    return str(value).replace("|", "\\|").replace("\n", " ")


def evidence_cell(items):
    return "<br>".join(
        f"`{md_cell(item['source_id'])}/{md_cell(item['paragraph_id'])}` ({item.get('strength', '')}): “{md_cell(item['quote'])}”"
        for item in items
    )


def attributes_cell(items):
    if not items:
        return "—"
    parts = []
    for attr in items:
        unit = f" {attr['unit']}" if attr.get("unit") else ""
        parts.append(f"{attr['name']}={attr['value']}{unit} [{attr['source_id']}; {attr['conditions']}]")
    return "<br>".join(md_cell(p) for p in parts)


def markdown(graph):
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    type_counts = Counter(n.get("type") for n in nodes)
    claim_counts = Counter(e.get("claim_type") for e in edges)
    merged_count = sum(1 for n in nodes if len(n.get("source_ids", [])) >= 2)

    lines = [
        f"# Literature Evidence Graph: {graph['case_id']}",
        "",
        f"**Topic**: {graph['topic']}",
        "",
        "## Overview",
        "",
        f"- **Sources**: {len(graph.get('sources', []))} | **Nodes**: {len(nodes)} ({merged_count} cross-paper aligned) | **Edges**: {len(edges)}",
        f"- **Alignments**: {len(graph.get('alignments', []))} | **Conflicts**: {len(graph.get('conflicts', []))} | **Uncertainties**: {len(graph.get('uncertainties', []))} | **Change Records**: {len(graph.get('change_log', []))}",
        f"- **Entity Types**: {', '.join(f'{k}: {v}' for k, v in sorted(type_counts.items())) or 'none'}",
        f"- **Claim Types**: {', '.join(f'{k}: {v}' for k, v in sorted(claim_counts.items())) or 'none'}",
        "",
        "## Sources",
        "",
        "| source_id | DOI | Title | Authors | Format | Material | Paragraphs |",
        "|---|---|---|---|---|---|---:|",
    ]
    for source in graph.get("sources", []):
        lines.append(
            f"| `{md_cell(source['source_id'])}` | {md_cell(source.get('doi') or 'not supplied')} | "
            f"{md_cell(source.get('title'))} | {md_cell('; '.join(source.get('authors', [])))} | "
            f"{md_cell(source.get('format') or 'json')} | {md_cell(source.get('material_path'))} | {source.get('paragraph_count', '')} |"
        )

    if 0 < len(nodes) <= 45 and edges:
        lines.extend(["", "## Graph Diagram", "", "```mermaid", "flowchart LR"])
        for node in nodes:
            safe_id = "".join(ch if ch.isalnum() else "_" for ch in node["node_id"])
            lbl = node["canonical_name"].replace('"', "'")
            src_tag = f" [{len(node.get('source_ids', []))} src]" if len(node.get("source_ids", [])) >= 2 else ""
            lines.append(f'  {safe_id}["{lbl} ({node["type"]}){src_tag}"]')
        for edge in edges:
            s_id = "".join(ch if ch.isalnum() else "_" for ch in edge["subject"])
            o_id = "".join(ch if ch.isalnum() else "_" for ch in edge["object"])
            pred = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
            srcs = ",".join(edge.get("source_ids", []))
            arrow = "-.->" if edge.get("evidence_strength") in ("secondary", "tentative") else "-->"
            lines.append(f'  {s_id} {arrow}|"{pred} [{srcs}]"| {o_id}')
        lines.extend(["```"])

    lines.extend(
        [
            "",
            "## Nodes",
            "",
            "| ID | Type | Scope | Canonical Name | Aliases | Attributes | Sources | Evidence |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for node in nodes:
        lines.append(
            f"| `{md_cell(node['node_id'])}` | {node['type']} | {node['scope']} | **{md_cell(node['canonical_name'])}** | "
            f"{md_cell('; '.join(node.get('aliases', []))) or '—'} | {attributes_cell(node.get('attributes', []))} | "
            f"{md_cell(', '.join(node.get('source_ids', [])))} | {evidence_cell(node.get('evidence', []))} |"
        )
    lines.extend(
        [
            "",
            "## Relations",
            "",
            "| ID | Subject | Predicate | Object | Conditions | Claim / Strength | Sources | Evidence |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    node_map = {item["node_id"]: item for item in nodes}
    for edge in edges:
        predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        subj_name = node_map.get(edge["subject"], {}).get("canonical_name", edge["subject"])
        obj_name = node_map.get(edge["object"], {}).get("canonical_name", edge["object"])
        lines.append(
            f"| `{md_cell(edge['edge_id'])}` | {md_cell(subj_name)} | `{md_cell(predicate)}` | "
            f"{md_cell(obj_name)} | {md_cell(edge['conditions'])} | "
            f"`{edge['claim_type']}` / `{edge['evidence_strength']}` | {md_cell(', '.join(edge.get('source_ids', [])))} | {evidence_cell(edge.get('evidence', []))} |"
        )
    for title, key, fields in (
        ("Alignment Decisions", "alignments", ("alignment_id", "decision", "member_node_ids", "rationale", "evidence")),
        ("Conflicts", "conflicts", ("conflict_id", "kind", "description", "resolution", "evidence")),
        ("Uncertainties", "uncertainties", ("uncertainty_id", "kind", "description", "provenance", "evidence")),
        ("Incremental Change Log", "change_log", ("change_id", "operation", "target_ids", "details")),
    ):
        lines.extend(["", f"## {title}", ""])
        if not graph.get(key):
            lines.append("None recorded.")
            continue
        lines.append("| " + " | ".join(fields) + " |")
        lines.append("|" + "---|" * len(fields))
        for item in graph[key]:
            cells = []
            for field in fields:
                if field == "evidence":
                    cells.append(evidence_cell(item.get("evidence", [])) or "No paragraph evidence; see description")
                elif field == "provenance":
                    cells.append(
                        md_cell(f"sources={', '.join(item.get('source_ids', []))}; paragraphs={', '.join(item.get('paragraph_ids', []))}")
                    )
                else:
                    cells.append(md_cell(item.get(field, "")))
            lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def _edge_style(edge):
    pred = edge.get("predicate")
    strength = edge.get("evidence_strength")
    color = "#5d6d7e"
    if pred == "contradicts":
        color = "#c0392b"
    elif pred in ("outperforms", "supports"):
        color = "#1e8449"
    elif strength == "secondary":
        color = "#7d3c98"
    elif strength == "tentative":
        color = "#b9770e"
    dash = ""
    if strength == "secondary":
        dash = ' stroke-dasharray="7,4"'
    elif strength == "tentative":
        dash = ' stroke-dasharray="3,4"'
    return color, dash


def svg(graph, positions, edges, width, height):
    present_types = sorted({n.get("type", "Other") for n in graph.get("nodes", [])})
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="30" y="34" font-family="Arial, sans-serif" font-size="22" font-weight="bold" fill="#1c2833">Evidence Graph: {html.escape(graph["case_id"])}</text>',
        f'<text x="30" y="54" font-family="Arial, sans-serif" font-size="12" fill="#566573">Topic: {html.escape(str(graph.get("topic", ""))[:110])} | Sources: {len(graph.get("sources", []))} | Nodes: {len(graph.get("nodes", []))} | Edges: {len(edges)}</text>',
    ]
    # Compact two-line legend strip at top (never collides even with all 12 node types)
    lx_cur = 30
    for ntype in present_types[:12]:
        col = COLORS.get(ntype, COLORS["Other"])
        lines.append(f'<circle cx="{lx_cur + 6}" cy="74" r="6" fill="{col}"/>')
        lines.append(f'<text x="{lx_cur + 16}" y="78" font-family="Arial, sans-serif" font-size="11" fill="#2c3e50">{html.escape(ntype)}</text>')
        lx_cur += 16 + len(ntype) * 7 + 16
    lines.append(
        '<text x="30" y="98" font-family="Arial, sans-serif" font-size="11" fill="#566573">'
        'Gold ring = cross-paper merged | Purple = cited | Amber = tentative | Red = contradicts | Green = outperforms/supports</text>'
    )

    parallel = defaultdict(list)
    for edge in edges:
        parallel[tuple(sorted((edge["subject"], edge["object"])))].append(edge["edge_id"])
    edge_lanes = {
        edge_id: (index, len(group))
        for group in parallel.values()
        for index, edge_id in enumerate(group)
    }
    for edge in edges:
        if edge["subject"] not in positions or edge["object"] not in positions:
            continue
        x1, y1 = positions[edge["subject"]]
        x2, y2 = positions[edge["object"]]
        distance = max(math.hypot(x2 - x1, y2 - y1), 1)
        sx, sy = x1 + (x2 - x1) / distance * 44, y1 + (y2 - y1) / distance * 44
        tx, ty = x2 - (x2 - x1) / distance * 50, y2 - (y2 - y1) / distance * 50
        label = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        pair = tuple(sorted((edge["subject"], edge["object"])))
        lane, lane_count = edge_lanes[edge["edge_id"]]
        if lane_count > 1:
            sources = ", ".join(edge.get("source_ids", []))
            label = f"{label} [{sources or edge['edge_id']}]"
        if edge.get("evidence_strength") == "secondary":
            label = f"{label} (cited)"
        elif edge.get("evidence_strength") == "tentative":
            label = f"{label} (tentative)"
        spread = (lane - (lane_count - 1) / 2) * 64
        if edge["subject"] != pair[0]:
            spread = -spread
        cx = (sx + tx) / 2 - (y2 - y1) * spread / distance
        cy = (sy + ty) / 2 + (x2 - x1) * spread / distance
        curve = f"M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {tx:.1f} {ty:.1f}"
        # Stagger label position along quadratic Bezier when multiple parallel lanes exist
        t_pos = 0.5 if lane_count == 1 else (0.36 + 0.28 * (lane / max(lane_count - 1, 1)))
        one_minus = 1.0 - t_pos
        lx = one_minus * one_minus * sx + 2 * one_minus * t_pos * cx + t_pos * t_pos * tx
        ly = one_minus * one_minus * sy + 2 * one_minus * t_pos * cy + t_pos * t_pos * ty
        if edge["subject"] == edge["object"]:
            radius = 40 + lane * 17
            sx, sy, tx, ty = x1 - 20, y1 - 32, x1 + 30, y1 - 36
            cx, cy = x1 + radius, y1 - 35 - radius
            curve = f"M {sx:.1f} {sy:.1f} C {x1 - radius:.1f} {cy:.1f} {cx:.1f} {cy:.1f} {tx:.1f} {ty:.1f}"
            lx, ly = x1, y1 - 35 - radius * 0.75
        length = max(math.hypot(tx - cx, ty - cy), 1)
        dx, dy = (tx - cx) / length, (ty - cy) / length
        arrow = f"{tx:.1f},{ty:.1f} {tx - 8 * dx - 4 * dy:.1f},{ty - 8 * dy + 4 * dx:.1f} {tx - 8 * dx + 4 * dy:.1f},{ty - 8 * dy - 4 * dx:.1f}"
        stroke_col, dash_attr = _edge_style(edge)
        tooltip = edge["edge_id"] + " | " + ", ".join(edge.get("source_ids", [])) + " | " + edge.get("conditions", "")
        lines.append(
            f'<path d="{curve}" fill="none" stroke="{stroke_col}" stroke-width="1.8"{dash_attr}><title>{html.escape(tooltip)}</title></path>'
        )
        lines.append(f'<polygon points="{arrow}" fill="{stroke_col}"/>')
        box_w = max(len(label) * 6.0 + 10, 36)
        lines.append(
            f'<rect x="{lx - box_w / 2:.1f}" y="{ly - 14:.1f}" width="{box_w:.1f}" height="14" rx="3" fill="#ffffff" fill-opacity="0.9"/>'
        )
        lines.append(
            f'<text x="{lx:.1f}" y="{ly - 4:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="{stroke_col}">{html.escape(label)}</text>'
        )

    for node in sorted(graph.get("nodes", []), key=lambda item: item["node_id"]):
        node_id = node["node_id"]
        x, y = positions[node_id]
        color = COLORS.get(node["type"], COLORS["Other"])
        src_count = len(node.get("source_ids", []))
        tooltip = f"{node_id}; type: {node['type']}; scope: {node['scope']}; sources: {', '.join(node.get('source_ids', []))}; evidence: {len(node.get('evidence', []))}"
        lines.append(f"<g><title>{html.escape(tooltip)}</title>")
        if src_count >= 2:
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="43" fill="none" stroke="#f39c12" stroke-width="3"/>')
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="38" fill="{color}" fill-opacity="0.93" stroke="#ffffff" stroke-width="2"/>')
        label_lines = textwrap.wrap(node["canonical_name"], width=16)[:3]
        for index, label in enumerate(label_lines):
            offset = (index - (len(label_lines) - 1) / 2) * 12
            lines.append(
                f'<text x="{x:.1f}" y="{y + offset + 3:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#ffffff">{html.escape(label)}</text>'
            )
        id_tag = f"{node_id} [{src_count}src]" if src_count >= 2 else node_id
        lines.append(
            f'<text x="{x:.1f}" y="{y + 55:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="9" fill="#2c3e50">{html.escape(id_tag)}</text></g>'
        )
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def render_png(path, graph, positions, edges, width, height):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch

    fig, ax = plt.subplots(figsize=(width / 100, height / 100), dpi=160)
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")

    parallel = defaultdict(list)
    for edge in edges:
        parallel[tuple(sorted((edge["subject"], edge["object"])))].append(edge["edge_id"])
    edge_lanes = {
        edge_id: (index, len(group))
        for group in parallel.values()
        for index, edge_id in enumerate(group)
    }

    for edge in edges:
        if edge["subject"] not in positions or edge["object"] not in positions:
            continue
        start = positions[edge["subject"]]
        end = positions[edge["object"]]
        lane, lane_count = edge_lanes[edge["edge_id"]]
        rad = (lane - (lane_count - 1) / 2) * 0.18 if lane_count > 1 else 0.0
        stroke_col, _ = _edge_style(edge)
        ls = "--" if edge.get("evidence_strength") == "secondary" else ":" if edge.get("evidence_strength") == "tentative" else "-"
        arrow = FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=12,
            shrinkA=38,
            shrinkB=42,
            linewidth=1.2,
            linestyle=ls,
            color=stroke_col,
            connectionstyle=f"arc3,rad={rad}",
        )
        ax.add_patch(arrow)
        predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        if lane_count > 1:
            predicate = f"{predicate} [{','.join(edge.get('source_ids', []))}]"
        mx = (start[0] + end[0]) / 2 + rad * (end[1] - start[1]) * 0.35
        my = (start[1] + end[1]) / 2 - rad * (end[0] - start[0]) * 0.35
        ax.text(mx, my, predicate, fontsize=5.5, color=stroke_col, ha="center")

    for node in graph.get("nodes", []):
        x, y = positions[node["node_id"]]
        src_count = len(node.get("source_ids", []))
        if src_count >= 2:
            ax.scatter([x], [y], s=4400, facecolors="none", edgecolors="#f39c12", linewidths=2.2, zorder=2)
        ax.scatter(
            [x],
            [y],
            s=3600,
            c=[COLORS.get(node["type"], COLORS["Other"])],
            edgecolors="white",
            linewidths=1.5,
            zorder=3,
        )
        ax.text(
            x,
            y,
            "\n".join(textwrap.wrap(node["canonical_name"], 16)[:3]),
            color="white",
            fontsize=6,
            ha="center",
            va="center",
            zorder=4,
        )
        tag = f"{node['node_id']} [{src_count}src]" if src_count >= 2 else node["node_id"]
        ax.text(x, y + 54, tag, color="#2c3e50", fontsize=5.5, ha="center", zorder=4)
    ax.set_title(f"Evidence Graph: {graph['case_id']} (Gold ring = cross-paper merged)", fontsize=13, loc="left")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_preview(path, svg_content, graph, positions, edges, width, height):
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf
            except ImportError:
                import fitz as pymupdf
        with pymupdf.open(stream=svg_content.encode("utf-8"), filetype="svg") as document:
            document[0].get_pixmap(alpha=False).save(str(path))
        return "pymupdf_svg"
    except Exception as svg_error:
        try:
            render_png(path, graph, positions, edges, width, height)
            return "matplotlib"
        except Exception as plot_error:
            raise RuntimeError(f"PyMuPDF: {svg_error}. Matplotlib: {plot_error}") from plot_error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--basename", default="knowledge-graph")
    parser.add_argument("--require-png", action="store_true")
    args = parser.parse_args()
    if not args.basename or Path(args.basename).name != args.basename or args.basename in (".", ".."):
        parser.error("--basename must be a plain file stem")
    graph = load_json(args.graph)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    positions, edges, width, height = layout(graph)
    paths = {
        "graphml": output_dir / f"{args.basename}.graphml",
        "markdown": output_dir / f"{args.basename}.md",
        "svg": output_dir / f"{args.basename}.svg",
        "png": output_dir / f"{args.basename}.png",
    }
    if Path(args.graph).resolve() in {path.resolve() for path in paths.values()}:
        parser.error("exports must not overwrite the source graph")
    paths["graphml"].write_text(graphml(graph), encoding="utf-8", newline="\n")
    paths["markdown"].write_text(markdown(graph), encoding="utf-8", newline="\n")
    svg_content = svg(graph, positions, edges, width, height)
    paths["svg"].write_text(svg_content, encoding="utf-8", newline="\n")
    warning = None
    renderer = None
    try:
        renderer = render_preview(paths["png"], svg_content, graph, positions, edges, width, height)
    except Exception as exc:
        warning = f"PNG preview was not generated: {exc}"
        paths.pop("png")
        if args.require_png:
            print(json.dumps({"status": "failed", "error": warning}, ensure_ascii=False), file=sys.stderr)
            return 2
    print(
        json.dumps(
            {
                "status": "success",
                "artifacts": {key: str(value.resolve()) for key, value in paths.items()},
                "preview_renderer": renderer,
                "warning": warning,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
