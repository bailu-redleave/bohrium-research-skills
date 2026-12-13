#!/usr/bin/env python3
"""Deterministic Layered Scientific Relation Diagram Renderer (v2.0.0) for G02 (challenge-1233bebf).

Reads /input/relations.json (nodes + directed source->target edges), computes topological layers
(Kahn/longest-path with cycle tolerance), renders crisp non-overlapping vertical (TB) or horizontal
(LR) pure-vector SVG with real <marker> arrowheads strictly pointing source -> target, and
rasterizes to high-DPI figure.png via cairosvg / rsvg-convert / Pillow fallback.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import importlib
import json
import math
import pathlib
import shutil
import subprocess
import textwrap
from collections import defaultdict, deque
from typing import Any
from xml.sax.saxutils import escape as xml_escape


def _try_import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except Exception:
        return None


def extract_graph(rel_obj: Any) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    nodes: list[dict[str, str]] = []
    edges: list[dict[str, str]] = []
    if not isinstance(rel_obj, dict):
        return nodes, edges
    raw_nodes = rel_obj.get("nodes") or rel_obj.get("entities") or rel_obj.get("components") or []
    for i, n in enumerate(raw_nodes):
        if isinstance(n, str):
            nodes.append({"id": n, "label": n, "group": ""})
        elif isinstance(n, dict):
            nid = str(n.get("id") or n.get("name") or f"N{i+1}")
            nodes.append({
                "id": nid,
                "label": str(n.get("label") or n.get("text") or n.get("name") or nid),
                "group": str(n.get("group") or n.get("stage") or n.get("layer") or ""),
            })
    raw_edges = rel_obj.get("edges") or rel_obj.get("relations") or rel_obj.get("arrows") or rel_obj.get("links") or []
    for e in raw_edges:
        if isinstance(e, dict):
            s = str(e.get("source") or e.get("from") or e.get("start") or e.get("src") or "").strip()
            t = str(e.get("target") or e.get("to") or e.get("end") or e.get("dst") or "").strip()
            lbl = str(e.get("label") or e.get("relation") or e.get("type") or "").strip()
            if s and t:
                edges.append({"source": s, "target": t, "label": lbl})
    seen_ids = {n["id"] for n in nodes}
    for e in edges:
        for k in (e["source"], e["target"]):
            if k not in seen_ids:
                seen_ids.add(k)
                nodes.append({"id": k, "label": k, "group": ""})
    return nodes, edges


def assign_layers(nodes: list[dict[str, str]], edges: list[dict[str, str]]) -> dict[str, int]:
    ids = [n["id"] for n in nodes]
    adj: dict[str, list[str]] = defaultdict(list)
    indeg: dict[str, int] = {nid: 0 for nid in ids}
    for e in edges:
        if e["source"] != e["target"]:
            adj[e["source"]].append(e["target"])
            indeg[e["target"]] = indeg.get(e["target"], 0) + 1
    rank: dict[str, int] = {nid: 0 for nid in ids}
    q = deque([nid for nid in ids if indeg.get(nid, 0) == 0])
    visited = set()
    while q:
        u = q.popleft()
        visited.add(u)
        for v in adj.get(u, []):
            rank[v] = max(rank.get(v, 0), rank[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    # Any nodes inside cycles get sequential ranks after visited nodes
    max_r = max(rank.values(), default=0)
    for nid in ids:
        if nid not in visited:
            rank[nid] = max_r
    return rank


def render_diagram(
    rel_obj: dict[str, Any],
    out_svg: pathlib.Path,
    out_png: pathlib.Path | None = None,
    orientation: str = "vertical",
    title: str = "",
) -> dict[str, Any]:
    nodes, edges = extract_graph(rel_obj)
    if not nodes:
        raise ValueError("relations.json contains 0 nodes")
    ranks = assign_layers(nodes, edges)
    layers: dict[int, list[dict[str, str]]] = defaultdict(list)
    for n in nodes:
        layers[ranks[n["id"]]].append(n)

    palette = ["#E8F1FA", "#EAF7F0", "#FEF3E2", "#F3ECFA", "#FCECEC", "#E8F6F8"]
    stroke_pal = ["#1F5FA8", "#1E7A4C", "#C27211", "#6F42C1", "#C0392B", "#147D8C"]

    is_vert = orientation.lower().startswith(("v", "t", "p"))  # vertical / top-down / portrait
    box_w, box_h = 210, 68
    gap_x, gap_y = 64, 88
    pad_x, pad_y = 70, 80 if title else 55

    ordered_ranks = sorted(layers.keys())
    max_per_layer = max(len(layers[r]) for r in ordered_ranks)
    n_layers = len(ordered_ranks)

    if is_vert:
        W = max(720, pad_x * 2 + max_per_layer * box_w + max(0, max_per_layer - 1) * gap_x)
        H = max(560, pad_y * 2 + n_layers * box_h + max(0, n_layers - 1) * gap_y)
    else:
        W = max(840, pad_x * 2 + n_layers * box_w + max(0, n_layers - 1) * gap_x)
        H = max(520, pad_y * 2 + max_per_layer * box_h + max(0, max_per_layer - 1) * gap_y)

    pos: dict[str, tuple[float, float]] = {}
    for li, r in enumerate(ordered_ranks):
        row_nodes = layers[r]
        k = len(row_nodes)
        if is_vert:
            total_w = k * box_w + (k - 1) * gap_x
            start_x = (W - total_w) / 2.0
            cy = pad_y + li * (box_h + gap_y) + box_h / 2.0
            for j, nd in enumerate(row_nodes):
                cx = start_x + j * (box_w + gap_x) + box_w / 2.0
                pos[nd["id"]] = (cx, cy)
        else:
            total_h = k * box_h + (k - 1) * gap_y
            start_y = (H - total_h) / 2.0
            cx = pad_x + li * (box_w + gap_x) + box_w / 2.0
            for j, nd in enumerate(row_nodes):
                cy = start_y + j * (box_h + gap_y) + box_h / 2.0
                pos[nd["id"]] = (cx, cy)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}" font-family="Noto Sans CJK SC, DejaVu Sans, Arial, sans-serif">',
        '  <defs>',
        '    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">',
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#222222"/>',
        '    </marker>',
        '  </defs>',
        f'  <rect x="0" y="0" width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
    ]
    if title:
        lines.append(f'  <text x="{W/2:.1f}" y="38" text-anchor="middle" font-size="18" font-weight="bold" fill="#111111">{xml_escape(title)}</text>')

    # Draw directed edges FIRST so node boxes sit cleanly on top
    lines.append('  <g id="edges">')
    for ei, e in enumerate(edges):
        sx, sy = pos[e["source"]]
        tx, ty = pos[e["target"]]
        rs, rt = ranks[e["source"]], ranks[e["target"]]
        if is_vert:
            if ty > sy:
                x1, y1 = sx, sy + box_h / 2.0
                x2, y2 = tx, ty - box_h / 2.0 - 4.0
            elif ty < sy:
                x1, y1 = sx, sy - box_h / 2.0
                x2, y2 = tx, ty + box_h / 2.0 + 4.0
            else:
                sgn = 1.0 if tx >= sx else -1.0
                x1, y1 = sx + sgn * box_w / 2.0, sy
                x2, y2 = tx - sgn * (box_w / 2.0 + 4.0), ty
            # Smooth cubic bezier or curved bypass for skip-layer edges
            if abs(rt - rs) > 1 and abs(tx - sx) < 10:
                ctrl_x = sx + box_w * 0.72 * (1 if ei % 2 == 0 else -1)
                d_attr = f"M {x1:.1f},{y1:.1f} C {ctrl_x:.1f},{y1:.1f} {ctrl_x:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
                lx, ly = ctrl_x * 0.75 + x1 * 0.25, (y1 + y2) / 2.0
            else:
                mid_y = (y1 + y2) / 2.0
                d_attr = f"M {x1:.1f},{y1:.1f} C {x1:.1f},{mid_y:.1f} {x2:.1f},{mid_y:.1f} {x2:.1f},{y2:.1f}"
                lx, ly = (x1 + x2) / 2.0, mid_y
        else:
            if tx > sx:
                x1, y1 = sx + box_w / 2.0, sy
                x2, y2 = tx - box_w / 2.0 - 4.0, ty
            elif tx < sx:
                x1, y1 = sx - box_w / 2.0, sy
                x2, y2 = tx + box_w / 2.0 + 4.0, ty
            else:
                sgn = 1.0 if ty >= sy else -1.0
                x1, y1 = sx, sy + sgn * box_h / 2.0
                x2, y2 = tx, ty - sgn * (box_h / 2.0 + 4.0)
            mid_x = (x1 + x2) / 2.0
            d_attr = f"M {x1:.1f},{y1:.1f} C {mid_x:.1f},{y1:.1f} {mid_x:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = mid_x, (y1 + y2) / 2.0 - 6.0

        lines.append(f'    <path id="edge-{ei+1}" data-source="{xml_escape(e["source"])}" data-target="{xml_escape(e["target"])}" d="{d_attr}" fill="none" stroke="#222222" stroke-width="2.2" marker-end="url(#arrow)"/>')
        if e["label"]:
            lbl = e["label"][:32]
            tw = max(44, len(lbl) * 8 + 12)
            lines.append(f'    <rect x="{lx - tw/2:.1f}" y="{ly - 11:.1f}" width="{tw:.1f}" height="20" rx="4" fill="#ffffff" fill-opacity="0.92" stroke="#d0d7de" stroke-width="0.8"/>')
            lines.append(f'    <text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="middle" font-size="11" fill="#333333">{xml_escape(lbl)}</text>')
    lines.append('  </g>')

    # Draw node boxes
    lines.append('  <g id="nodes">')
    for nd in nodes:
        cx, cy = pos[nd["id"]]
        rk = ranks[nd["id"]]
        fill = palette[rk % len(palette)]
        stroke = stroke_pal[rk % len(stroke_pal)]
        lines.append(f'    <rect id="node-{xml_escape(nd["id"])}" x="{cx - box_w/2:.1f}" y="{cy - box_h/2:.1f}" width="{box_w}" height="{box_h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>')
        wrapped = textwrap.wrap(nd["label"], width=22)[:3] or [nd["id"]]
        y_start = cy - (len(wrapped) - 1) * 9.0 + 5.0
        for wi, wln in enumerate(wrapped):
            lines.append(f'    <text x="{cx:.1f}" y="{y_start + wi * 18:.1f}" text-anchor="middle" font-size="13" font-weight="600" fill="#111111">{xml_escape(wln)}</text>')
    lines.append('  </g>')
    lines.append('</svg>\n')

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    png_backend = "none"
    if out_png is not None:
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cairosvg = _try_import("cairosvg")
        rsvg = shutil.which("rsvg-convert")
        if cairosvg is not None:
            cairosvg.svg2png(url=str(out_svg), write_to=str(out_png), scale=2.0)
            png_backend = "cairosvg"
        elif rsvg:
            subprocess.run([rsvg, "-z", "2", "-o", str(out_png), str(out_svg)], check=True)
            png_backend = "rsvg-convert"
        else:
            # Pure Pillow fallback rendering exact boxes + directional arrowheads
            pil_img = _try_import("PIL.Image")
            pil_draw = _try_import("PIL.ImageDraw")
            if pil_img is not None and pil_draw is not None:
                im = pil_img.new("RGB", (int(W), int(H)), (255, 255, 255))
                dr = pil_draw.Draw(im)
                for e in edges:
                    sx, sy = pos[e["source"]]
                    tx, ty = pos[e["target"]]
                    if is_vert:
                        p1 = (sx, sy + box_h / 2.0 if ty >= sy else sy - box_h / 2.0)
                        p2 = (tx, ty - box_h / 2.0 if ty >= sy else ty + box_h / 2.0)
                    else:
                        p1 = (sx + box_w / 2.0 if tx >= sx else sx - box_w / 2.0, sy)
                        p2 = (tx - box_w / 2.0 if tx >= sx else tx + box_w / 2.0, ty)
                    dr.line([p1, p2], fill=(34, 34, 34), width=3)
                    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
                    ah = 11.0
                    a1 = (p2[0] - ah * math.cos(ang - 0.45), p2[1] - ah * math.sin(ang - 0.45))
                    a2 = (p2[0] - ah * math.cos(ang + 0.45), p2[1] - ah * math.sin(ang + 0.45))
                    dr.polygon([p2, a1, a2], fill=(34, 34, 34))
                for nd in nodes:
                    cx, cy = pos[nd["id"]]
                    dr.rounded_rectangle([cx - box_w / 2, cy - box_h / 2, cx + box_w / 2, cy + box_h / 2], radius=10, fill=(232, 241, 250), outline=(31, 95, 168), width=3)
                    dr.text((cx - box_w / 2 + 12, cy - 8), nd["label"][:26], fill=(17, 17, 17))
                im.save(out_png)
                png_backend = "pillow_fallback"
    return {"svg": str(out_svg), "png": str(out_png) if out_png else "", "png_backend": png_backend, "nodes": len(nodes), "edges": len(edges), "orientation": orientation}


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic layered diagram SVG+PNG renderer from relations.json")
    ap.add_argument("--relations", required=True)
    ap.add_argument("--out-svg", required=True)
    ap.add_argument("--out-png", default="")
    ap.add_argument("--orientation", default="vertical", choices=["vertical", "horizontal"])
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    rel = json.loads(pathlib.Path(args.relations).read_text(encoding="utf-8"))
    info = render_diagram(rel, pathlib.Path(args.out_svg), pathlib.Path(args.out_png) if args.out_png else None, args.orientation, args.title)
    print(f"[render_diagram] OK nodes={info['nodes']} edges={info['edges']} orient={info['orientation']} png_backend={info['png_backend']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
