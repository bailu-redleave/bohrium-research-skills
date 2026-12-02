#!/usr/bin/env python3
"""Export an evidence graph as GraphML, readable Markdown dashboard, SVG, and optional PNG."""

import argparse
import contextlib
import csv
import hashlib
import html
import json
import math
import random
import re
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
            import pymupdf
        with pymupdf.open(stream=svg_content.encode("utf-8"), filetype="svg") as document:
            document[0].get_pixmap(alpha=False).save(str(path))
        return "pymupdf_svg"
    except Exception as svg_error:
        try:
            render_png(path, graph, positions, edges, width, height)
            return "matplotlib"
        except Exception as plot_error:
            raise RuntimeError(f"PyMuPDF: {svg_error}. Matplotlib: {plot_error}") from plot_error


def export_csv_tables(graph, output_dir, basename="knowledge-graph"):
    """Write node and edge provenance tables as UTF-8 CSV files."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    nodes_path = output_dir / f"{basename}-nodes.csv"
    edges_path = output_dir / f"{basename}-edges.csv"

    node_cols = [
        "node_id", "type", "canonical_name", "scope", "source_ids",
        "aliases", "attributes_summary", "evidence_locators", "evidence_quotes",
    ]
    with nodes_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=node_cols)
        writer.writeheader()
        for n in graph.get("nodes", []):
            attrs = []
            for a in n.get("attributes") or []:
                unit = f" {a['unit']}" if a.get("unit") else ""
                attrs.append(f"{a.get('name')}={a.get('value')}{unit} [{a.get('source_id')}; {a.get('conditions')}]")
            locs = [f"{ev.get('source_id')}/{ev.get('paragraph_id')}" for ev in (n.get("evidence") or [])]
            quotes = [str(ev.get("quote") or "") for ev in (n.get("evidence") or [])]
            writer.writerow(
                {
                    "node_id": n.get("node_id", ""),
                    "type": n.get("type", ""),
                    "canonical_name": n.get("canonical_name", ""),
                    "scope": n.get("scope", ""),
                    "source_ids": "; ".join(n.get("source_ids") or []),
                    "aliases": "; ".join(n.get("aliases") or []),
                    "attributes_summary": " | ".join(attrs),
                    "evidence_locators": "; ".join(locs),
                    "evidence_quotes": " | ".join(quotes),
                }
            )

    edge_cols = [
        "edge_id", "subject", "predicate", "object", "conditions",
        "claim_type", "evidence_strength", "source_ids", "evidence_locators", "evidence_quotes",
    ]
    with edges_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=edge_cols)
        writer.writeheader()
        for e in graph.get("edges", []):
            pred = e.get("predicate_label") if e.get("predicate") == "other" else e.get("predicate", "")
            locs = [f"{ev.get('source_id')}/{ev.get('paragraph_id')}" for ev in (e.get("evidence") or [])]
            quotes = [str(ev.get("quote") or "") for ev in (e.get("evidence") or [])]
            writer.writerow(
                {
                    "edge_id": e.get("edge_id", ""),
                    "subject": e.get("subject", ""),
                    "predicate": pred,
                    "object": e.get("object", ""),
                    "conditions": e.get("conditions", ""),
                    "claim_type": e.get("claim_type", ""),
                    "evidence_strength": e.get("evidence_strength", ""),
                    "source_ids": "; ".join(e.get("source_ids") or []),
                    "evidence_locators": "; ".join(locs),
                    "evidence_quotes": " | ".join(quotes),
                }
            )
    return {"nodes_csv": nodes_path, "edges_csv": edges_path}


def interactive_html(graph, query_payload=None, audit=None, positions=None, width=1600, height=1040):
    """Build a self-contained offline interactive HTML knowledge-graph & provenance explorer."""
    if positions is None:
        positions, _, width, height = layout(graph)
    payload = {
        "graph": graph,
        "positions": positions,
        "width": width,
        "height": height,
        "colors": COLORS,
        "queries": (query_payload or {}).get("queries") or [],
        "quality_metrics": (audit or {}).get("quality_metrics") or {},
    }
    embedded_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    title_text = html.escape(f"{graph.get('topic') or 'Literature Evidence Graph'} ({graph.get('case_id') or ''})")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_text}</title>
<style>
  :root {{
    --bg: #0f172a; --panel: #111827; --card: #1e293b; --border: #334155;
    --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8; --gold: #f59e0b; --danger: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column; overflow: hidden; }}
  header {{ padding: 10px 16px; background: var(--panel); border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }}
  header h1 {{ margin: 0; font-size: 15px; font-weight: 600; }}
  .pills {{ display: flex; flex-wrap: wrap; gap: 6px; font-size: 12px; }}
  .pill {{ background: var(--card); border: 1px solid var(--border); padding: 3px 8px; border-radius: 999px; color: var(--muted); }}
  .pill strong {{ color: var(--text); }}
  .toolbar {{ padding: 8px 16px; background: var(--panel); border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; }}
  .toolbar input, .toolbar select, .toolbar button {{ background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 5px 8px; font-size: 12px; }}
  .toolbar label {{ display: flex; align-items: center; gap: 4px; color: var(--muted); cursor: pointer; }}
  .toolbar button {{ cursor: pointer; }}
  .toolbar button:hover {{ border-color: var(--accent); }}
  .main {{ flex: 1; display: grid; grid-template-columns: 1fr 390px; min-height: 0; }}
  .canvas-wrap {{ position: relative; background: radial-gradient(circle at top, #172033, #0b1120); overflow: hidden; cursor: grab; }}
  .canvas-wrap:active {{ cursor: grabbing; }}
  svg {{ width: 100%; height: 100%; display: block; }}
  .inspector {{ background: var(--panel); border-left: 1px solid var(--border); overflow-y: auto; padding: 14px; font-size: 13px; line-height: 1.5; }}
  .inspector h2 {{ margin: 0 0 8px 0; font-size: 14px; color: var(--accent); }}
  .badge {{ display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 11px; margin-right: 4px; background: #1e293b; border: 1px solid var(--border); }}
  .quote-box {{ background: var(--card); border-left: 3px solid var(--accent); padding: 8px 10px; margin: 6px 0; border-radius: 4px; font-size: 12px; }}
  .conflict-box {{ background: #2c1418; border-left: 3px solid var(--danger); padding: 8px 10px; margin: 6px 0; border-radius: 4px; font-size: 12px; }}
  .query-chip {{ display: inline-block; margin: 3px 4px 3px 0; padding: 3px 8px; border-radius: 6px; border: 1px solid var(--border); background: var(--card); color: var(--text); font-size: 11px; cursor: pointer; }}
  .query-chip.active {{ border-color: var(--accent); background: #0c4a6e; }}
  .node-g {{ cursor: pointer; }}
  .edge-g {{ cursor: pointer; }}
  .dimmed {{ opacity: 0.14; }}
  @media (max-width: 900px) {{ .main {{ grid-template-columns: 1fr; grid-template-rows: 1fr 280px; }} .inspector {{ border-left: none; border-top: 1px solid var(--border); }} }}
</style>
</head>
<body>
<header>
  <h1>{title_text}</h1>
  <div class="pills" id="stats-pills"></div>
</header>
<div class="toolbar">
  <input id="search-box" type="search" placeholder="Search entity, alias, quote, condition..." style="min-width:220px">
  <select id="type-filter"><option value="">All Types</option></select>
  <select id="source-filter"><option value="">All Sources</option></select>
  <select id="claim-filter"><option value="">All Claims</option></select>
  <label><input type="checkbox" id="merged-only"> Cross-Paper Merged</label>
  <label><input type="checkbox" id="conflict-only"> Conflicts Only</label>
  <label><input type="checkbox" id="edge-labels" checked> Edge Labels</label>
  <button id="reset-btn" type="button">Reset View</button>
</div>
<div class="main">
  <div class="canvas-wrap" id="canvas-wrap">
    <svg id="kg-svg" viewBox="0 0 {width} {height}">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8"/>
        </marker>
      </defs>
      <g id="viewport"></g>
    </svg>
  </div>
  <aside class="inspector" id="inspector">
    <h2>Provenance Inspector</h2>
    <p style="color:var(--muted)">Click any node or directed edge to inspect aliases, attributes, conditions, claim type, and verbatim source quotes. Use query pills below to highlight verified subgraphs.</p>
    <div id="query-list"></div>
    <div id="detail-body"></div>
  </aside>
</div>
<script id="kg-data" type="application/json">{embedded_json}</script>
<script>
(function() {{
  const DATA = JSON.parse(document.getElementById("kg-data").textContent);
  const G = DATA.graph || {{}};
  const POS = DATA.positions || {{}};
  const nodes = G.nodes || [];
  const edges = G.edges || [];
  const conflicts = G.conflicts || [];
  const alignments = G.alignments || [];
  const queries = DATA.queries || [];
  const qm = DATA.quality_metrics || {{}};

  const conflictNodes = new Set();
  const conflictEdges = new Set();
  conflicts.forEach(c => {{
    (c.related_node_ids || []).forEach(id => conflictNodes.add(id));
    (c.related_edge_ids || []).forEach(id => conflictEdges.add(id));
  }});

  const pills = document.getElementById("stats-pills");
  [
    ["Sources", (G.sources || []).length],
    ["Nodes", nodes.length],
    ["Edges", edges.length],
    ["Alignments", alignments.length],
    ["Conflicts", conflicts.length],
    ["Grounding", qm.entity_grounding_rate != null ? Math.round(qm.entity_grounding_rate * 100) + "%" : "—"]
  ].forEach(([k, v]) => {{
    const span = document.createElement("span");
    span.className = "pill";
    span.innerHTML = k + ": <strong>" + v + "</strong>";
    pills.appendChild(span);
  }});

  const typeSel = document.getElementById("type-filter");
  [...new Set(nodes.map(n => n.type))].sort().forEach(t => {{
    const opt = document.createElement("option"); opt.value = t; opt.textContent = t; typeSel.appendChild(opt);
  }});
  const srcSel = document.getElementById("source-filter");
  (G.sources || []).forEach(s => {{
    const opt = document.createElement("option"); opt.value = s.source_id; opt.textContent = s.source_id; srcSel.appendChild(opt);
  }});
  const claimSel = document.getElementById("claim-filter");
  [...new Set(edges.map(e => e.claim_type))].sort().forEach(c => {{
    const opt = document.createElement("option"); opt.value = c; opt.textContent = c; claimSel.appendChild(opt);
  }});

  let activeQuery = null;
  const qWrap = document.getElementById("query-list");
  if (queries.length) {{
    const h = document.createElement("div");
    h.style.marginBottom = "10px";
    h.innerHTML = "<strong style='font-size:12px;color:var(--muted)'>Highlight Executed Query Subgraph:</strong><br>";
    queries.forEach(q => {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "query-chip";
      btn.textContent = q.query_id + " (" + q.type + ")";
      btn.title = q.question || "";
      btn.onclick = () => {{
        activeQuery = (activeQuery && activeQuery.query_id === q.query_id) ? null : q;
        document.querySelectorAll(".query-chip").forEach(el => el.classList.remove("active"));
        if (activeQuery) btn.classList.add("active");
        renderGraph();
        if (activeQuery) showQuery(activeQuery);
      }};
      h.appendChild(btn);
    }});
    qWrap.appendChild(h);
  }}

  function esc(s) {{
    return String(s == null ? "" : s).replace(/[&<>"]/g, ch => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[ch]);
  }}

  function renderEvidence(evs) {{
    if (!evs || !evs.length) return "<p style='color:var(--muted)'>No evidence attached.</p>";
    return evs.map(ev => `<div class="quote-box"><strong>${{esc(ev.source_id)}} / ${{esc(ev.paragraph_id)}}</strong> <span class="badge">${{esc(ev.strength || "direct")}}</span><br>“${{esc(ev.quote)}}”</div>`).join("");
  }}

  function showQuery(q) {{
    document.getElementById("detail-body").innerHTML =
      `<h3>Query: ${{esc(q.query_id)}}</h3>` +
      `<p><strong>${{esc(q.question)}}</strong></p>` +
      `<p><span class="badge">${{esc(q.type)}}</span><span class="badge">${{esc(q.status)}}</span></p>` +
      `<p>${{esc(q.answer_summary || "")}}</p>` +
      `<h4>Evidence (${{(q.evidence || []).length}})</h4>` + renderEvidence(q.evidence || []);
  }}

  function showNode(n) {{
    const attrs = (n.attributes || []).map(a =>
      `<li><strong>${{esc(a.name)}}</strong> = ${{esc(a.value)}} ${{esc(a.unit || "")}} <span class="badge">${{esc(a.source_id)}}</span><br><span style="color:var(--muted)">cond: ${{esc(a.conditions)}}</span></li>`
    ).join("");
    const relC = conflicts.filter(c => (c.related_node_ids || []).includes(n.node_id));
    const cHtml = relC.map(c => `<div class="conflict-box"><strong>${{esc(c.conflict_id)}}</strong> (${{esc(c.kind)}} / ${{esc(c.resolution)}}): ${{esc(c.description)}}</div>`).join("");
    document.getElementById("detail-body").innerHTML =
      `<h3>${{esc(n.canonical_name)}}</h3>` +
      `<p><span class="badge">${{esc(n.node_id)}}</span><span class="badge">${{esc(n.type)}}</span><span class="badge">${{esc(n.scope)}}</span></p>` +
      `<p><strong>Sources:</strong> ${{esc((n.source_ids || []).join(", "))}}</p>` +
      (n.aliases && n.aliases.length ? `<p><strong>Aliases:</strong> ${{esc(n.aliases.join(", "))}}</p>` : "") +
      (attrs ? `<h4>Attributes</h4><ul>${{attrs}}</ul>` : "") +
      (cHtml ? `<h4>Linked Conflicts</h4>${{cHtml}}` : "") +
      `<h4>Verbatim Evidence</h4>` + renderEvidence(n.evidence || []);
  }}

  function showEdge(e) {{
    const pred = e.predicate === "other" ? (e.predicate_label || "other") : e.predicate;
    const relC = conflicts.filter(c => (c.related_edge_ids || []).includes(e.edge_id));
    const cHtml = relC.map(c => `<div class="conflict-box"><strong>${{esc(c.conflict_id)}}</strong>: ${{esc(c.description)}}</div>`).join("");
    document.getElementById("detail-body").innerHTML =
      `<h3>${{esc(e.subject)}} —${{esc(pred)}}→ ${{esc(e.object)}}</h3>` +
      `<p><span class="badge">${{esc(e.edge_id)}}</span><span class="badge">${{esc(e.claim_type)}}</span><span class="badge">${{esc(e.evidence_strength)}}</span></p>` +
      `<p><strong>Conditions:</strong> ${{esc(e.conditions)}}</p>` +
      `<p><strong>Sources:</strong> ${{esc((e.source_ids || []).join(", "))}}</p>` +
      (cHtml ? `<h4>Linked Conflicts</h4>${{cHtml}}` : "") +
      `<h4>Verbatim Evidence</h4>` + renderEvidence(e.evidence || []);
  }}

  const vp = document.getElementById("viewport");
  const svgNS = "http://www.w3.org/2000/svg";
  function svgEl(tag, attrs) {{
    const el = document.createElementNS(svgNS, tag);
    Object.entries(attrs || {{}}).forEach(([k, v]) => el.setAttribute(k, v));
    return el;
  }}

  function renderGraph() {{
    vp.innerHTML = "";
    const q = (document.getElementById("search-box").value || "").trim().toLowerCase();
    const tf = typeSel.value;
    const sf = srcSel.value;
    const cf = claimSel.value;
    const mergedOnly = document.getElementById("merged-only").checked;
    const conflictOnly = document.getElementById("conflict-only").checked;
    const showLabels = document.getElementById("edge-labels").checked;
    const subNodes = activeQuery && activeQuery.subgraph ? new Set(activeQuery.subgraph.node_ids || []) : null;
    const subEdges = activeQuery && activeQuery.subgraph ? new Set(activeQuery.subgraph.edge_ids || []) : null;

    const visibleNodes = new Set();
    nodes.forEach(n => {{
      let ok = true;
      if (tf && n.type !== tf) ok = false;
      if (sf && !(n.source_ids || []).includes(sf)) ok = false;
      if (mergedOnly && (n.source_ids || []).length < 2) ok = false;
      if (conflictOnly && !conflictNodes.has(n.node_id)) ok = false;
      if (subNodes && !subNodes.has(n.node_id)) ok = false;
      if (q) {{
        const hay = [n.node_id, n.canonical_name, ...(n.aliases || []), ...(n.evidence || []).map(x => x.quote || "")].join(" ").toLowerCase();
        if (!hay.includes(q)) ok = false;
      }}
      if (ok) visibleNodes.add(n.node_id);
    }});

    edges.forEach(e => {{
      const p1 = POS[e.subject], p2 = POS[e.object];
      if (!p1 || !p2) return;
      let ok = visibleNodes.has(e.subject) && visibleNodes.has(e.object);
      if (sf && !(e.source_ids || []).includes(sf)) ok = false;
      if (cf && e.claim_type !== cf) ok = false;
      if (conflictOnly && !conflictEdges.has(e.edge_id)) ok = false;
      if (subEdges && !subEdges.has(e.edge_id)) ok = false;
      const g = svgEl("g", {{ class: "edge-g" + (ok ? "" : " dimmed") }});
      const color = e.predicate === "contradicts" ? "#ef4444" : e.predicate === "outperforms" ? "#10b981" : e.claim_type === "cited_report" ? "#94a3b8" : "#60a5fa";
      const dash = e.evidence_strength === "secondary" ? "6,4" : e.evidence_strength === "tentative" ? "2,4" : "";
      const lineAttrs = {{ x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: color, "stroke-width": 2, "marker-end": "url(#arrow)" }};
      if (dash) lineAttrs["stroke-dasharray"] = dash;
      g.appendChild(svgEl("line", lineAttrs));
      if (showLabels) {{
        const pred = e.predicate === "other" ? (e.predicate_label || "other") : e.predicate;
        const t = svgEl("text", {{ x: (p1[0] + p2[0]) / 2, y: (p1[1] + p2[1]) / 2 - 5, fill: "#cbd5e1", "font-size": 10, "text-anchor": "middle" }});
        t.textContent = pred;
        g.appendChild(t);
      }}
      g.onclick = () => showEdge(e);
      vp.appendChild(g);
    }});

    nodes.forEach(n => {{
      const pos = POS[n.node_id];
      if (!pos) return;
      const ok = visibleNodes.has(n.node_id);
      const g = svgEl("g", {{ class: "node-g" + (ok ? "" : " dimmed") }});
      if ((n.source_ids || []).length >= 2) {{
        g.appendChild(svgEl("circle", {{ cx: pos[0], cy: pos[1], r: 32, fill: "none", stroke: "#f59e0b", "stroke-width": 3 }}));
      }}
      g.appendChild(svgEl("circle", {{ cx: pos[0], cy: pos[1], r: 27, fill: DATA.colors[n.type] || "#475569", stroke: conflictNodes.has(n.node_id) ? "#ef4444" : "#f8fafc", "stroke-width": 2 }}));
      const lbl = svgEl("text", {{ x: pos[0], y: pos[1] + 4, fill: "#ffffff", "font-size": 10, "font-weight": 600, "text-anchor": "middle" }});
      lbl.textContent = (n.canonical_name || "").slice(0, 16);
      g.appendChild(lbl);
      const sub = svgEl("text", {{ x: pos[0], y: pos[1] + 44, fill: "#94a3b8", "font-size": 10, "text-anchor": "middle" }});
      sub.textContent = n.node_id + " (" + n.type + ")";
      g.appendChild(sub);
      g.onclick = () => showNode(n);
      vp.appendChild(g);
    }});
  }}

  ["search-box", "type-filter", "source-filter", "claim-filter", "merged-only", "conflict-only", "edge-labels"].forEach(id => {{
    document.getElementById(id).addEventListener("input", renderGraph);
    document.getElementById(id).addEventListener("change", renderGraph);
  }});

  let tx = 0, ty = 0, scale = 1, dragging = false, sx = 0, sy = 0;
  function applyTransform() {{ vp.setAttribute("transform", `translate(${{tx}},${{ty}}) scale(${{scale}})`); }}
  const wrap = document.getElementById("canvas-wrap");
  wrap.addEventListener("mousedown", ev => {{ if (ev.target.closest(".node-g,.edge-g")) return; dragging = true; sx = ev.clientX - tx; sy = ev.clientY - ty; }});
  window.addEventListener("mousemove", ev => {{ if (!dragging) return; tx = ev.clientX - sx; ty = ev.clientY - sy; applyTransform(); }});
  window.addEventListener("mouseup", () => {{ dragging = false; }});
  wrap.addEventListener("wheel", ev => {{
    ev.preventDefault();
    const factor = ev.deltaY < 0 ? 1.12 : 0.89;
    scale = Math.max(0.25, Math.min(4.0, scale * factor));
    applyTransform();
  }}, {{ passive: false }});
  document.getElementById("reset-btn").onclick = () => {{
    tx = 0; ty = 0; scale = 1; activeQuery = null;
    document.querySelectorAll(".query-chip").forEach(el => el.classList.remove("active"));
    applyTransform(); renderGraph();
  }};

  renderGraph();
}})();
</script>
</body>
</html>
"""


def executive_report_markdown(graph, query_payload=None, audit=None, validation=None, answer_text=None):
    """Build a standalone, publication-grade Markdown executive evidence report."""
    graph_sha = hashlib.sha256(
        json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    lines = [
        f"# Literature Evidence Knowledge Graph Report: {graph.get('topic', '')}",
        "",
        f"- **Case ID**: `{graph.get('case_id', '')}`",
        f"- **Graph SHA-256**: `{graph_sha}`",
    ]
    if validation:
        lines.append(
            f"- **Validation Status**: `valid={validation.get('valid')}` (`mode={validation.get('mode', 'complete')}`, "
            f"errors={len(validation.get('errors') or [])}, warnings={len(validation.get('warnings') or [])})"
        )
    qm = (audit or {}).get("quality_metrics") or {}
    if qm:
        lines.append(
            f"- **Provenance Scorecard**: Grounding={qm.get('entity_grounding_rate', 1.0):.1%} | "
            f"Attribution Purity={qm.get('attribution_purity_rate', 1.0):.1%} | "
            f"Core Types={qm.get('core_types_present', 0)}/6 ({qm.get('core_type_coverage_rate', 0.0):.1%}) | "
            f"Cross-Paper Aligned={qm.get('cross_paper_aligned_nodes', 0)} | "
            f"Conflict Capture={qm.get('conflict_capture_rate', 1.0):.1%}"
        )
    lines.append("")

    if answer_text and str(answer_text).strip():
        lines.extend(["## 1. Executive Scientific Answer", "", str(answer_text).strip(), ""])

    lines.extend(["## 2. Source Registry & Graph Inventory", "", "| source_id | DOI | Title | Paragraphs |", "|---|---|---|---:|"])
    for s in graph.get("sources", []):
        lines.append(
            f"| `{s.get('source_id', '')}` | {s.get('doi') or 'none'} | {md_cell(s.get('title', ''))} | {s.get('paragraph_count', 0)} |"
        )
    lines.append("")

    matrix = (audit or {}).get("comparison_matrix") or []
    if matrix:
        lines.extend(["## 3. Cross-Paper Comparison Matrix", "", "| Node | Type | Scope | Sources | Per-Source Findings (Attributes & Relations) | Conflicts |", "|---|---|---|---|---|---|"])
        for row in matrix:
            per_src_parts = []
            for sid, info in (row.get("by_source") or {}).items():
                bits = []
                for a in info.get("attributes") or []:
                    u = f" {a['unit']}" if a.get("unit") else ""
                    bits.append(f"{a['name']}={a['value']}{u} ({a['conditions']}; [{a['locator']}])")
                for r in info.get("relations") or []:
                    arrow = f"--{r['predicate']}--> {r['other_name']}" if r["direction"] == "out" else f"<--{r['predicate']}-- {r['other_name']}"
                    bits.append(f"{arrow} [{r['locator']}]")
                per_src_parts.append(f"**{sid}**: " + ("; ".join(bits) if bits else "referenced"))
            c_txt = ", ".join(f"{c['conflict_id']} ({c['kind']})" for c in (row.get("conflict_flags") or [])) or "—"
            lines.append(
                f"| `{row['node_id']}` **{md_cell(row['canonical_name'])}** | {row['type']} | {row['scope']} | "
                f"{md_cell(', '.join(row['source_ids']))} | {md_cell('<br>'.join(per_src_parts))} | {md_cell(c_txt)} |"
            )
        lines.append("")

    if graph.get("alignments"):
        lines.extend(["## 4. Entity Alignments & Homonym Boundaries", "", "| Alignment ID | Decision | Members | Rationale | Evidence |", "|---|---|---|---|---|"])
        for a in graph["alignments"]:
            lines.append(
                f"| `{a.get('alignment_id')}` | `{a.get('decision')}` | {md_cell(', '.join(a.get('member_node_ids') or []))} | "
                f"{md_cell(a.get('rationale', ''))} | {evidence_cell(a.get('evidence') or [])} |"
            )
        lines.append("")

    if graph.get("conflicts") or graph.get("uncertainties"):
        lines.extend(["## 5. Conflicts & Unreported Boundaries", ""])
        for c in graph.get("conflicts", []):
            lines.append(f"- **Conflict `{c.get('conflict_id')}`** ({c.get('kind')}; `{c.get('resolution')}`): {c.get('description', '')}")
        for u in graph.get("uncertainties", []):
            lines.append(f"- **Uncertainty `{u.get('uncertainty_id')}`** (`{u.get('kind')}`): {u.get('description', '')}")
        lines.append("")

    queries = (query_payload or {}).get("queries") or []
    if queries:
        lines.extend(["## 6. Executed Queries & Evidence Proof Trace", ""])
        for q in queries:
            lines.append(f"### `{q.get('query_id')}` ({q.get('type')} — **{q.get('status')}**)")
            lines.append(f"- **Question**: {q.get('question', '')}")
            lines.append(f"- **Answer Summary**: {q.get('answer_summary', '')}")
            evs = q.get("evidence") or []
            if evs:
                lines.append("- **Evidence**: " + " ; ".join(f"`{ev.get('source_id')}/{ev.get('paragraph_id')}` “{ev.get('quote')}”" for ev in evs[:5]))
            lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--basename", default="knowledge-graph")
    parser.add_argument("--queries", help="Optional query-results.json to embed in HTML explorer and executive report")
    parser.add_argument("--audit", help="Optional graph-audit.json to embed scorecard and comparison matrix")
    parser.add_argument("--validation", help="Optional validation.json for verification certificate")
    parser.add_argument("--answer-file", help="Optional Markdown answer file for executive report")
    parser.add_argument("--require-png", action="store_true")
    args = parser.parse_args()
    if not args.basename or Path(args.basename).name != args.basename or args.basename in (".", ".."):
        parser.error("--basename must be a plain file stem")
    graph = load_json(args.graph)
    query_payload = load_json(args.queries) if args.queries and Path(args.queries).is_file() else None
    audit = load_json(args.audit) if args.audit and Path(args.audit).is_file() else None
    validation = load_json(args.validation) if args.validation and Path(args.validation).is_file() else None
    answer_text = Path(args.answer_file).read_text(encoding="utf-8-sig") if args.answer_file and Path(args.answer_file).is_file() else None

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    positions, edges, width, height = layout(graph)
    paths = {
        "graphml": output_dir / f"{args.basename}.graphml",
        "markdown": output_dir / f"{args.basename}.md",
        "svg": output_dir / f"{args.basename}.svg",
        "html": output_dir / f"{args.basename}.html",
        "report": output_dir / f"{args.basename}-report.md",
        "png": output_dir / f"{args.basename}.png",
    }
    if Path(args.graph).resolve() in {path.resolve() for path in paths.values()}:
        parser.error("exports must not overwrite the source graph")
    paths["graphml"].write_text(graphml(graph), encoding="utf-8", newline="\n")
    paths["markdown"].write_text(markdown(graph), encoding="utf-8", newline="\n")
    svg_content = svg(graph, positions, edges, width, height)
    paths["svg"].write_text(svg_content, encoding="utf-8", newline="\n")
    paths["html"].write_text(interactive_html(graph, query_payload=query_payload, audit=audit, positions=positions, width=width, height=height), encoding="utf-8", newline="\n")
    csv_paths = export_csv_tables(graph, output_dir, args.basename)
    paths.update(csv_paths)
    paths["report"].write_text(
        executive_report_markdown(graph, query_payload=query_payload, audit=audit, validation=validation, answer_text=answer_text),
        encoding="utf-8",
        newline="\n",
    )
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
