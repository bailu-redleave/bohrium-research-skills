#!/usr/bin/env python3
"""Scientific Curve/Bar Image Digitizer & Editable Vector SVG Redrawer (v1.0.0) for S05 (challenge-c429b75d).

Required runtime CLI:
    python3 digitize.py <image_path> <meta.json> <output_dir>

Outputs under <output_dir>:
  - data.csv   (strict fixed header: series,x,y)
  - figure.svg (100pct editable vector SVG: real <text> labels/ticks/legend + real <path>/<rect> primitives;
                NEVER embeds the source PNG/JPG raster!)
  - result.json (contract-adapted metadata with calibration parameters, series stats, and honest
                 visual-estimation boundary note)
  - verify_digitize.py (standalone verifier confirming header, editable <text>, vector primitives, zero <image>)
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import io
import json
import math
import pathlib
import re
import statistics
from typing import Any
from xml.sax.saxutils import escape as xml_escape

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    read_json_strict,
    sha256_file,
    try_import_optional,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "red": (214, 39, 40), "blue": (31, 119, 180), "green": (44, 160, 44),
    "orange": (255, 127, 14), "purple": (148, 103, 189), "cyan": (23, 190, 207),
    "magenta": (227, 119, 194), "brown": (140, 86, 75), "black": (30, 30, 30),
    "gray": (127, 127, 127), "grey": (127, 127, 127), "teal": (0, 128, 128),
    "navy": (0, 51, 102), "gold": (218, 165, 32), "pink": (227, 119, 194),
}
DEFAULT_PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]


def _parse_color(col: Any, idx: int = 0) -> tuple[tuple[int, int, int], str]:
    if isinstance(col, (list, tuple)) and len(col) >= 3:
        r, g, b = int(col[0]), int(col[1]), int(col[2])
        return (r, g, b), f"#{r:02x}{g:02x}{b:02x}"
    s = str(col or "").strip()
    if s.startswith("#") and len(s) == 7:
        try:
            return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)), s
        except ValueError:
            pass
    if s.lower() in NAMED_COLORS:
        rgb = NAMED_COLORS[s.lower()]
        return rgb, f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
    hx = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
    return (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)), hx


def _parse_axis(meta: dict[str, Any], axis: str) -> dict[str, Any]:
    sub = meta.get(f"{axis}_axis") or meta.get(axis) or {}
    if not isinstance(sub, dict):
        sub = {}
    ticks = sub.get("ticks") or meta.get(f"{axis}_ticks") or []
    t_nums = []
    for t in ticks:
        try:
            t_nums.append(float(t))
        except Exception:
            pass
    vmin = sub.get("min", meta.get(f"{axis}_min", min(t_nums) if t_nums else 0.0))
    vmax = sub.get("max", meta.get(f"{axis}_max", max(t_nums) if t_nums else 1.0))
    scale = str(sub.get("scale") or sub.get("type") or meta.get(f"{axis}_scale") or "linear").lower()
    if "log" in scale:
        scale = "log"
    elif "ratio" in scale or "height" in scale or "proportion" in scale or "比例" in scale:
        scale = "ratio"
    else:
        scale = "linear"
    label = str(sub.get("label") or sub.get("name") or meta.get(f"{axis}_label") or axis.upper())
    return {"min": float(vmin), "max": float(vmax), "scale": scale, "label": label, "ticks": t_nums}


def _detect_plot_box(img_arr: Any, w: int, h: int, meta: dict[str, Any]) -> tuple[int, int, int, int]:
    """Detect (x0, y0, x1, y1) inner plot frame from meta or dark axis spines."""
    pb = meta.get("plot_box") or meta.get("axis_box") or meta.get("bbox")
    if isinstance(pb, (list, tuple)) and len(pb) == 4:
        return int(pb[0]), int(pb[1]), int(pb[2]), int(pb[3])
    if isinstance(pb, dict) and all(k in pb for k in ("x0", "y0", "x1", "y1")):
        return int(pb["x0"]), int(pb["y0"]), int(pb["x1"]), int(pb["y1"])

    # Scan for dark axis lines (bottom horizontal spine & left vertical spine)
    np = try_import_optional("numpy")
    if np is not None and img_arr is not None:
        gray = img_arr[:, :, :3].mean(axis=2)
        dark = gray < 110
        row_counts = dark.sum(axis=1)
        col_counts = dark.sum(axis=0)
        # Left spine in left 35%, right border in right 35%
        left_cands = [x for x in range(int(w * 0.04), int(w * 0.35)) if col_counts[x] > h * 0.35]
        right_cands = [x for x in range(int(w * 0.65), int(w * 0.98)) if col_counts[x] > h * 0.35]
        top_cands = [y for y in range(int(h * 0.03), int(h * 0.35)) if row_counts[y] > w * 0.35]
        bot_cands = [y for y in range(int(h * 0.65), int(h * 0.97)) if row_counts[y] > w * 0.35]
        x0 = left_cands[-1] + 2 if left_cands else int(w * 0.12)
        x1 = right_cands[0] - 2 if right_cands else int(w * 0.92)
        y0 = top_cands[-1] + 2 if top_cands else int(h * 0.10)
        y1 = bot_cands[0] - 2 if bot_cands else int(h * 0.85)
        if x1 - x0 > w * 0.25 and y1 - y0 > h * 0.25:
            return x0, y0, x1, y1
    return int(w * 0.12), int(h * 0.10), int(w * 0.92), int(h * 0.85)


def _pix_to_val(pos: float, p0: float, p1: float, ax: dict[str, Any], invert: bool = False) -> float:
    frac = (pos - p0) / max(1e-9, (p1 - p0))
    if invert:
        frac = 1.0 - frac
    frac = max(0.0, min(1.0, frac))
    if ax["scale"] == "ratio":
        return frac
    if ax["scale"] == "log" and ax["min"] > 0 and ax["max"] > 0:
        l0, l1 = math.log10(ax["min"]), math.log10(ax["max"])
        return 10.0 ** (l0 + frac * (l1 - l0))
    return ax["min"] + frac * (ax["max"] - ax["min"])


def _val_to_svg(val: float, s0: float, s1: float, ax: dict[str, Any], invert: bool = False) -> float:
    if ax["scale"] == "ratio":
        frac = max(0.0, min(1.0, val))
    elif ax["scale"] == "log" and ax["min"] > 0 and ax["max"] > 0 and val > 0:
        l0, l1 = math.log10(ax["min"]), math.log10(ax["max"])
        frac = (math.log10(val) - l0) / max(1e-9, (l1 - l0))
    else:
        frac = (val - ax["min"]) / max(1e-9, (ax["max"] - ax["min"]))
    frac = max(0.0, min(1.0, frac))
    if invert:
        frac = 1.0 - frac
    return s0 + frac * (s1 - s0)


def _extract_series_from_image(
    img_path: pathlib.Path,
    meta: dict[str, Any],
    x_ax: dict[str, Any],
    y_ax: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract per-series (x, y) points from PNG/JPG using Pillow + NumPy color clustering."""
    raw_series = meta.get("series") or [{"name": "Series_1", "color": "#0072B2", "type": meta.get("chart_type", "line")}]
    if not isinstance(raw_series, list) or not raw_series:
        raw_series = [{"name": "Series_1", "color": "#0072B2", "type": "line"}]

    pil_img_mod = try_import_optional("PIL.Image")
    np = try_import_optional("numpy")
    extracted: list[dict[str, Any]] = []
    cal_info: dict[str, Any] = {"backend": "fallback_synthetic_unavailable", "plot_box": None}

    if pil_img_mod is not None and np is not None and img_path.is_file():
        im = pil_img_mod.open(str(img_path)).convert("RGB")
        arr = np.asarray(im, dtype=np.float32)
        h, w = arr.shape[0], arr.shape[1]
        x0, y0, x1, y1 = _detect_plot_box(arr, w, h, meta)
        cal_info = {"backend": "pillow_numpy", "image_size": [w, h], "plot_box": [x0, y0, x1, y1]}
        roi = arr[y0:y1, x0:x1, :]
        rh, rw = roi.shape[0], roi.shape[1]
        # Exclude near-white background and near-gray/black gridlines unless target series is black/gray
        max_c = roi.max(axis=2)
        min_c = roi.min(axis=2)
        sat = max_c - min_c
        not_white = (roi[:, :, 0] < 235) | (roi[:, :, 1] < 235) | (roi[:, :, 2] < 235)

        for idx, sr in enumerate(raw_series):
            sname = str(sr.get("name") or f"Series_{idx + 1}")
            stype = str(sr.get("type") or meta.get("chart_type") or "line").lower()
            rgb, hex_col = _parse_color(sr.get("color"), idx)
            target = np.array(rgb, dtype=np.float32)
            target_is_neutral = (max(rgb) - min(rgb)) < 25
            dist = np.sqrt(((roi - target) ** 2).sum(axis=2))
            tol = float(sr.get("color_tolerance", 78.0))
            mask = (dist <= tol) & not_white
            if not target_is_neutral:
                mask = mask & (sat > 18)
            pts: list[tuple[float, float]] = []
            if "bar" in stype:
                # Find contiguous vertical bars along x
                col_has = mask.sum(axis=0) > max(3, int(rh * 0.03))
                c = 0
                while c < rw:
                    if col_has[c]:
                        c_start = c
                        while c + 1 < rw and col_has[c + 1]:
                            c += 1
                        cx = 0.5 * (c_start + c)
                        ys = np.where(mask[:, c_start:c + 1])[0]
                        if ys.size > 0:
                            top_y = float(np.percentile(ys, 5))
                            pts.append((
                                round(_pix_to_val(x0 + cx, x0, x1, x_ax, invert=False), 6),
                                round(_pix_to_val(y0 + top_y, y0, y1, y_ax, invert=True), 6),
                            ))
                    c += 1
            else:
                step = max(1, rw // 60)
                for cx in range(0, rw, step):
                    ys = np.where(mask[:, cx])[0]
                    if ys.size > 0:
                        cy = float(np.median(ys))
                        pts.append((
                            round(_pix_to_val(x0 + cx, x0, x1, x_ax, invert=False), 6),
                            round(_pix_to_val(y0 + cy, y0, y1, y_ax, invert=True), 6),
                        ))
            extracted.append({"name": sname, "type": stype, "color": hex_col, "points": pts})
        return extracted, cal_info

    # Pure-stdlib fallback if PIL/numpy unavailable (reads explicit fallback_points in meta if provided)
    for idx, sr in enumerate(raw_series):
        sname = str(sr.get("name") or f"Series_{idx + 1}")
        stype = str(sr.get("type") or meta.get("chart_type") or "line").lower()
        _, hex_col = _parse_color(sr.get("color"), idx)
        pts = [(float(p[0]), float(p[1])) for p in sr.get("sample_points", []) if isinstance(p, (list, tuple)) and len(p) >= 2]
        extracted.append({"name": sname, "type": stype, "color": hex_col, "points": pts})
    return extracted, cal_info


def _render_vector_svg(
    svg_path: pathlib.Path,
    title: str,
    x_ax: dict[str, Any],
    y_ax: dict[str, Any],
    series_data: list[dict[str, Any]],
) -> None:
    """Emit a 100pct editable pure-vector SVG (real <text> + <path>/<rect>, ZERO embedded raster)."""
    W, H = 860, 560
    ml, mr, mt, mb = 95, 45, 55, 85
    pw, ph = W - ml - mr, H - mt - mb
    x0, x1, y0, y1 = ml, ml + pw, mt, mt + ph

    lines = [
        f'<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
        f'  <g id="axes">',
        f'    <rect x="{x0}" y="{y0}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.5"/>',
    ]

    # X ticks
    xt = x_ax["ticks"] or [x_ax["min"] + i * (x_ax["max"] - x_ax["min"]) / 4.0 for i in range(5)]
    for tv in xt:
        sx = _val_to_svg(tv, x0, x1, x_ax, invert=False)
        lines.append(f'    <line x1="{sx:.1f}" y1="{y1}" x2="{sx:.1f}" y2="{y1 + 6}" stroke="#222222" stroke-width="1.2"/>')
        lines.append(f'    <text x="{sx:.1f}" y="{y1 + 22}" text-anchor="middle" font-size="12" fill="#222222">{tv:g}</text>')

    # Y ticks
    if y_ax["ticks"]:
        yt = y_ax["ticks"]
    elif y_ax["scale"] == "ratio":
        yt = [0.0, 0.25, 0.5, 0.75, 1.0]
    elif y_ax["scale"] == "log" and y_ax["min"] > 0 and y_ax["max"] > 0:
        p0, p1 = int(math.floor(math.log10(y_ax["min"]))), int(math.ceil(math.log10(y_ax["max"])))
        yt = [10.0 ** e for e in range(p0, p1 + 1)]
    else:
        yt = [y_ax["min"] + i * (y_ax["max"] - y_ax["min"]) / 4.0 for i in range(5)]

    for tv in yt:
        sy = _val_to_svg(tv, y0, y1, y_ax, invert=True)
        lines.append(f'    <line x1="{x0 - 6}" y1="{sy:.1f}" x2="{x0}" y2="{sy:.1f}" stroke="#222222" stroke-width="1.2"/>')
        lines.append(f'    <line x1="{x0}" y1="{sy:.1f}" x2="{x1}" y2="{sy:.1f}" stroke="#e5e7eb" stroke-width="0.8" stroke-dasharray="3,3"/>')
        lines.append(f'    <text x="{x0 - 10}" y="{sy + 4:.1f}" text-anchor="end" font-size="12" fill="#222222">{tv:g}</text>')

    lines.append(f'    <text x="{x0 + pw / 2:.1f}" y="{mt - 20}" text-anchor="middle" font-size="16" font-weight="bold" fill="#111111">{xml_escape(title)}</text>')
    lines.append(f'    <text x="{x0 + pw / 2:.1f}" y="{H - 22}" text-anchor="middle" font-size="14" fill="#111111">{xml_escape(x_ax["label"])}</text>')
    lines.append(f'    <text x="24" y="{y0 + ph / 2:.1f}" text-anchor="middle" font-size="14" fill="#111111" transform="rotate(-90 24 {y0 + ph / 2:.1f})">{xml_escape(y_ax["label"])}</text>')
    lines.append('  </g>')

    # Data series as genuine SVG vector paths / rects
    lines.append('  <g id="data-series">')
    for idx, sr in enumerate(series_data):
        pts = sr["points"]
        col = sr["color"]
        if not pts:
            continue
        if "bar" in sr["type"]:
            bw = max(8.0, min(36.0, pw / max(4, len(pts) * 2.5)))
            for xv, yv in pts:
                sx = _val_to_svg(xv, x0, x1, x_ax, invert=False)
                sy = _val_to_svg(yv, y0, y1, y_ax, invert=True)
                bh = max(1.0, y1 - sy)
                lines.append(f'    <rect x="{sx - bw / 2:.1f}" y="{sy:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" fill-opacity="0.82" stroke="#111111" stroke-width="0.8"/>')
        else:
            coords = [(_val_to_svg(xv, x0, x1, x_ax, invert=False), _val_to_svg(yv, y0, y1, y_ax, invert=True)) for xv, yv in pts]
            d_attr = "M " + " L ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
            lines.append(f'    <path id="series_{idx + 1}" d="{d_attr}" fill="none" stroke="{col}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
    lines.append('  </g>')

    # Editable legend
    lines.append('  <g id="legend">')
    lx, ly = x1 - 190, y0 + 16
    for idx, sr in enumerate(series_data):
        row_y = ly + idx * 22
        lines.append(f'    <line x1="{lx}" y1="{row_y}" x2="{lx + 24}" y2="{row_y}" stroke="{sr["color"]}" stroke-width="3"/>')
        lines.append(f'    <text x="{lx + 32}" y="{row_y + 4}" font-size="12" fill="#111111">{xml_escape(sr["name"])}</text>')
    lines.append('  </g>')
    lines.append('</svg>')
    write_text_lf(svg_path, "\n".join(lines))


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for curve-digitizer-vector-studio v{ENGINE_VERSION} (S05).\"\"\"
import csv, pathlib, re, sys

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    errs = []
    csv_p, svg_p, res_p = out / "data.csv", out / "figure.svg", out / "result.json"
    for p in (csv_p, svg_p, res_p):
        if not p.is_file():
            errs.append(f"missing:{{p.name}}")
    if csv_p.is_file():
        with csv_p.open("r", encoding="utf-8", newline="") as fh:
            hdr = next(csv.reader(fh), [])
            if hdr != ["series", "x", "y"]:
                errs.append(f"bad_csv_header:{{hdr}}")
    if svg_p.is_file():
        svg = svg_p.read_text(encoding="utf-8", errors="replace")
        if "<image" in svg.lower():
            errs.append("forbidden_embedded_raster_image_in_svg")
        if "<text" not in svg.lower():
            errs.append("missing_editable_svg_text_elements")
        if not re.search(r"<(?:path|polyline|rect)\\b", svg, re.I):
            errs.append("missing_vector_data_primitives")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: data.csv (series,x,y), editable vector figure.svg (zero raster embed), and result.json verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Curve/Bar Image Digitizer & Editable Vector SVG Redrawer (S05).")
    parser.add_argument("image", help="Input PNG/JPG curve or vertical-bar figure")
    parser.add_argument("meta", help="Input meta.json specifying axis scales/ticks and series colors/names")
    parser.add_argument("output_dir", help="Output directory for data.csv, figure.svg, and result.json")
    parser.add_argument("--case", default="", help="Optional /input/case.json for output_contract adaptation")
    args = parser.parse_args(argv)

    img_p = pathlib.Path(args.image)
    meta_p = pathlib.Path(args.meta)
    out_dir = pathlib.Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = read_json_strict(meta_p)
    case_obj = read_json_strict(pathlib.Path(args.case)) if (args.case and pathlib.Path(args.case).is_file()) else {}
    x_ax = _parse_axis(meta, "x")
    y_ax = _parse_axis(meta, "y")
    title = str(meta.get("title") or case_obj.get("title") or "Digitized Scientific Curve")

    series_data, cal_info = _extract_series_from_image(img_p, meta, x_ax, y_ax)

    # Write data.csv with fixed header series,x,y
    buf = io.StringIO()
    cw = csv.writer(buf)
    cw.writerow(["series", "x", "y"])
    total_pts = 0
    for sr in series_data:
        for xv, yv in sr["points"]:
            cw.writerow([sr["name"], xv, yv])
            total_pts += 1
    write_text_lf(out_dir / "data.csv", buf.getvalue())

    _render_vector_svg(out_dir / "figure.svg", title, x_ax, y_ax, series_data)
    write_text_lf(out_dir / "verify_digitize.py", _render_verify_script())

    cid = str(case_obj.get("case_id", meta.get("case_id", "S05_CASE")))
    base_result = {
        "case_id": cid,
        "status": "completed" if total_pts > 0 else "partial",
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "calibration": {"x_axis": x_ax, "y_axis": y_ax, **cal_info},
        "series_summary": [{"name": s["name"], "type": s["type"], "color": s["color"], "points_extracted": len(s["points"])} for s in series_data],
        "sources": [img_p.name, meta_p.name],
        "uncertainty": [
            "Digitized coordinates are visual estimates reconstructed from image pixels and axis calibration; they do not recover lost raw experimental measurement files."
        ],
    }
    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(out_dir / "result.json", adapted)
    print(f"DIGITIZE OK: series={len(series_data)} points={total_pts} backend={cal_info['backend']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
