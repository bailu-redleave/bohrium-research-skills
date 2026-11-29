#!/usr/bin/env python3
"""Export an evidence graph as GraphML, Markdown, SVG and optionally PNG."""

import argparse
import html
import json
import math
import random
import sys
import textwrap
from collections import defaultdict
from pathlib import Path

COLORS = {
    "Researcher": "#8e44ad", "Paper": "#34495e", "Material": "#16a085",
    "Method": "#2471a3", "Task": "#d68910", "Metric": "#b03a2e",
    "Result": "#c0392b", "Sample": "#117864", "Dataset": "#7d3c98",
    "Condition": "#af601a", "Concept": "#5d6d7e", "Other": "#7f8c8d",
}


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def layout(graph, width=1600, height=1000):
    nodes = sorted(graph.get("nodes", []), key=lambda item: item["node_id"])
    edges = sorted(graph.get("edges", []), key=lambda item: item["edge_id"])
    count = len(nodes)
    connected_ids = {endpoint for edge in edges for endpoint in (edge["subject"], edge["object"])}
    isolated_ids = {node["node_id"] for node in nodes} - connected_ids
    if not count:
        return {}, [], width, height
    height = max(height, 180 * math.ceil(count / 8), 650)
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
            # Weak central gravity keeps disconnected non-isolated components together.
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
    scale = min((width - 220) / max(max_x - min_x, 1), (height - 320) / max(max_y - min_y, 1), 2.0)
    left = (width - (max_x - min_x) * scale) / 2
    for node_id in layout_ids:
        positions[node_id][0] = left + (positions[node_id][0] - min_x) * scale
        positions[node_id][1] = 90 + (positions[node_id][1] - min_y) * scale
    if isolated_ids:
        ordered_isolated = sorted(isolated_ids)
        base_y = max((positions[node_id][1] for node_id in layout_ids), default=80) + 150
        columns = min(len(ordered_isolated), 6)
        rows = math.ceil(len(ordered_isolated) / columns)
        for index, node_id in enumerate(ordered_isolated):
            row, column = divmod(index, columns)
            row_count = min(columns, len(ordered_isolated) - row * columns)
            positions[node_id] = [width * (column + 1) / (row_count + 1), base_y + row * 140]
        height = max(height, base_y + (rows - 1) * 140 + 100)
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
        ("graph_topic", "topic"), ("graph_sources", "sources"),
        ("graph_alignments", "alignments"), ("graph_conflicts", "conflicts"),
        ("graph_uncertainties", "uncertainties"), ("graph_changes", "change_log"),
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
    return str(value).replace("|", "\\|").replace("\n", " ")


def evidence_cell(items):
    return "<br>".join(
        f"{md_cell(item['source_id'])}/{md_cell(item['paragraph_id'])}: “{md_cell(item['quote'])}”" for item in items
    )


def markdown(graph):
    lines = [
        f"# Literature evidence graph: {graph['case_id']}", "",
        f"Topic: {graph['topic']}", "",
        "## Sources", "",
        "| source_id | DOI | Title | Authors | Material | Paragraphs |", "|---|---|---|---|---|---:|",
    ]
    for source in graph.get("sources", []):
        lines.append(
            f"| {md_cell(source['source_id'])} | {md_cell(source.get('doi') or 'not supplied')} | "
            f"{md_cell(source.get('title'))} | {md_cell('; '.join(source.get('authors', [])))} | "
            f"{md_cell(source.get('material_path'))} | {source.get('paragraph_count', '')} |"
        )
    lines.extend(["", "## Nodes", "", "| ID | Type | Scope | Canonical name | Aliases | Attributes | Sources | Evidence |", "|---|---|---|---|---|---|---|---|"])
    for node in graph.get("nodes", []):
        lines.append(
            f"| {md_cell(node['node_id'])} | {node['type']} | {node['scope']} | {md_cell(node['canonical_name'])} | "
            f"{md_cell('; '.join(node.get('aliases', [])))} | {md_cell(json.dumps(node.get('attributes', []), ensure_ascii=False))} | "
            f"{md_cell(', '.join(node.get('source_ids', [])))} | {evidence_cell(node.get('evidence', []))} |"
        )
    lines.extend(["", "## Relations", "", "| ID | Subject | Predicate | Object | Conditions | Claim | Sources | Evidence |", "|---|---|---|---|---|---|---|---|"])
    node_map = {item["node_id"]: item for item in graph.get("nodes", [])}
    for edge in graph.get("edges", []):
        predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        lines.append(
            f"| {md_cell(edge['edge_id'])} | {md_cell(node_map[edge['subject']]['canonical_name'])} | {md_cell(predicate)} | "
            f"{md_cell(node_map[edge['object']]['canonical_name'])} | {md_cell(edge['conditions'])} | "
            f"{edge['claim_type']}/{edge['evidence_strength']} | {md_cell(', '.join(edge.get('source_ids', [])))} | {evidence_cell(edge.get('evidence', []))} |"
        )
    for title, key, fields in (
        ("Alignment decisions", "alignments", ("alignment_id", "decision", "member_node_ids", "rationale", "evidence")),
        ("Conflicts", "conflicts", ("conflict_id", "kind", "description", "resolution", "evidence")),
        ("Uncertainties", "uncertainties", ("uncertainty_id", "kind", "description", "provenance", "evidence")),
        ("Incremental changes", "change_log", ("change_id", "operation", "target_ids", "details")),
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
                    cells.append(md_cell(f"sources={item.get('source_ids', [])}; paragraphs={item.get('paragraph_ids', [])}"))
                else:
                    cells.append(md_cell(item.get(field, "")))
            lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def svg(graph, positions, edges, width, height):
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="30" y="36" font-family="Arial, sans-serif" font-size="22" font-weight="bold">Evidence graph: {html.escape(graph["case_id"])}</text>',
    ]
    parallel = defaultdict(list)
    for edge in edges:
        parallel[tuple(sorted((edge["subject"], edge["object"])))].append(edge["edge_id"])
    edge_lanes = {edge_id: (index, len(group)) for group in parallel.values()
                  for index, edge_id in enumerate(group)}
    for edge in edges:
        if edge["subject"] not in positions or edge["object"] not in positions:
            continue
        x1, y1 = positions[edge["subject"]]
        x2, y2 = positions[edge["object"]]
        distance = max(math.hypot(x2 - x1, y2 - y1), 1)
        sx, sy = x1 + (x2 - x1) / distance * 42, y1 + (y2 - y1) / distance * 42
        tx, ty = x2 - (x2 - x1) / distance * 48, y2 - (y2 - y1) / distance * 48
        label = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        pair = tuple(sorted((edge["subject"], edge["object"])))
        lane, lane_count = edge_lanes[edge["edge_id"]]
        if lane_count > 1:
            sources = ", ".join(edge.get("source_ids", []))
            label = f"{label} [{sources or edge['edge_id']}]"
        spread = (lane - (lane_count - 1) / 2) * 44
        if edge["subject"] != pair[0]:
            spread = -spread
        cx = (sx + tx) / 2 - (y2 - y1) * spread / distance
        cy = (sy + ty) / 2 + (x2 - x1) * spread / distance
        curve = f"M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {tx:.1f} {ty:.1f}"
        lx, ly = (sx + 2 * cx + tx) / 4, (sy + 2 * cy + ty) / 4
        if edge["subject"] == edge["object"]:
            radius = 40 + lane * 17
            sx, sy, tx, ty = x1 - 20, y1 - 32, x1 + 30, y1 - 36
            cx, cy = x1 + radius, y1 - 35 - radius
            curve = f"M {sx:.1f} {sy:.1f} C {x1-radius:.1f} {cy:.1f} {cx:.1f} {cy:.1f} {tx:.1f} {ty:.1f}"
            lx, ly = x1, y1 - 35 - radius * .75
        length = max(math.hypot(tx - cx, ty - cy), 1)
        dx, dy = (tx - cx) / length, (ty - cy) / length
        arrow = f"{tx:.1f},{ty:.1f} {tx-8*dx-4*dy:.1f},{ty-8*dy+4*dx:.1f} {tx-8*dx+4*dy:.1f},{ty-8*dy-4*dx:.1f}"
        tooltip = edge["edge_id"] + " | " + ", ".join(edge.get("source_ids", [])) + " | " + edge.get("conditions", "")
        lines.append(f'<path d="{curve}" fill="none" stroke="#95a5a6" stroke-width="1.4"><title>{html.escape(tooltip)}</title></path>')
        lines.append(f'<polygon points="{arrow}" fill="#7f8c8d"/>')
        lines.append(f'<text x="{lx:.1f}" y="{ly-4:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#616a6b">{html.escape(label)}</text>')
    for node in sorted(graph.get("nodes", []), key=lambda item: item["node_id"]):
        node_id = node["node_id"]
        x, y = positions[node_id]
        color = COLORS.get(node["type"], COLORS["Other"])
        tooltip = f"{node_id}; sources: {', '.join(node.get('source_ids', []))}; evidence records: {len(node.get('evidence', []))}"
        lines.append(f'<g><title>{html.escape(tooltip)}</title><circle cx="{x:.1f}" cy="{y:.1f}" r="38" fill="{color}" fill-opacity="0.92" stroke="#ffffff" stroke-width="2"/>')
        label_lines = textwrap.wrap(node["canonical_name"], width=18)[:3]
        for index, label in enumerate(label_lines):
            offset = (index - (len(label_lines) - 1) / 2) * 12
            lines.append(f'<text x="{x:.1f}" y="{y+offset+3:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" fill="#ffffff">{html.escape(label)}</text>')
        lines.append(f'<text x="{x:.1f}" y="{y+53:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="9" fill="#2c3e50">{html.escape(node_id)}</text></g>')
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
    for edge in edges:
        if edge["subject"] not in positions or edge["object"] not in positions:
            continue
        start = positions[edge["subject"]]
        end = positions[edge["object"]]
        arrow = FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=12, shrinkA=38, shrinkB=40, linewidth=1.0, color="#95a5a6")
        ax.add_patch(arrow)
        predicate = edge.get("predicate_label") if edge.get("predicate") == "other" else edge["predicate"]
        ax.text((start[0] + end[0]) / 2, (start[1] + end[1]) / 2, predicate, fontsize=5, color="#616a6b", ha="center")
    for node in graph.get("nodes", []):
        x, y = positions[node["node_id"]]
        ax.scatter([x], [y], s=3600, c=[COLORS.get(node["type"], COLORS["Other"])], edgecolors="white", linewidths=1.5, zorder=3)
        ax.text(x, y, "\n".join(textwrap.wrap(node["canonical_name"], 18)[:3]), color="white", fontsize=6, ha="center", va="center", zorder=4)
        ax.text(x, y + 54, node["node_id"], color="#2c3e50", fontsize=5, ha="center", zorder=4)
    ax.set_title(f"Evidence graph: {graph['case_id']}", fontsize=14, loc="left")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_preview(path, svg_content, graph, positions, edges, width, height):
    try:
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
    print(json.dumps({"status": "success", "artifacts": {key: str(value.resolve()) for key, value in paths.items()},
                      "preview_renderer": renderer, "warning": warning}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
