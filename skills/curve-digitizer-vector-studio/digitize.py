#!/usr/bin/env python3
"""Standalone Scientific Curve/Bar Image Digitizer & Editable Vector SVG Redrawer (v1.2.0).

Required runtime CLI:
    python3 digitize.py <image_path> <meta.json> <output_dir>

100% self-contained single-file script (ZERO local module imports; works from any directory).
Uses Python 3.9+ stdlib + optional PIL/Pillow & numpy (preinstalled in scientific containers).
Emits into <output_dir>:
  - data.csv   (strict fixed header: series,x,y)
  - figure.svg (100% editable pure-vector SVG: real <text> + <path>/<rect>; ZERO <image> raster)
  - result.json (structured metadata, calibration diagnostics, and honest visual-estimation boundary)
  - verify_digitize.py (standalone verifier checking CSV header, editable text, vector primitives, no raster)
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import colorsys
import csv
import hashlib
import importlib
import json
import math
import pathlib
import re
from typing import Any
from xml.sax.saxutils import escape as xml_escape

ENGINE_VERSION = "1.2.0"

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "red": (214, 39, 40), "crimson": (220, 20, 60), "darkred": (139, 0, 0), "tab:red": (214, 39, 40), "r": (214, 39, 40),
    "blue": (31, 119, 180), "royalblue": (65, 105, 225), "darkblue": (0, 0, 139), "tab:blue": (31, 119, 180), "b": (31, 119, 180),
    "steelblue": (70, 130, 180), "dodgerblue": (30, 144, 255), "skyblue": (135, 206, 235), "navy": (0, 51, 102),
    "green": (44, 160, 44), "darkgreen": (0, 100, 0), "forestgreen": (34, 139, 34), "tab:green": (44, 160, 44), "g": (44, 160, 44),
    "orange": (255, 127, 14), "darkorange": (255, 140, 0), "tab:orange": (255, 127, 14),
    "purple": (148, 103, 189), "violet": (148, 103, 189), "tab:purple": (148, 103, 189),
    "cyan": (23, 190, 207), "tab:cyan": (23, 190, 207), "teal": (0, 128, 128), "c": (23, 190, 207),
    "magenta": (227, 119, 194), "pink": (227, 119, 194), "tab:pink": (227, 119, 194), "m": (227, 119, 194),
    "brown": (140, 86, 75), "tab:brown": (140, 86, 75), "olive": (188, 189, 34), "tab:olive": (188, 189, 34),
    "black": (25, 25, 25), "k": (25, 25, 25), "gray": (127, 127, 127), "grey": (127, 127, 127), "tab:gray": (127, 127, 127),
    "gold": (218, 165, 32), "yellow": (230, 190, 20), "y": (230, 190, 20),
    # Chinese color names
    "红": (214, 39, 40), "红色": (214, 39, 40), "深红": (150, 20, 25), "朱红": (213, 94, 0), "暗红": (150, 20, 25),
    "蓝": (31, 119, 180), "蓝色": (31, 119, 180), "深蓝": (0, 51, 102), "浅蓝": (86, 180, 233), "天蓝": (86, 180, 233), "海蓝": (31, 119, 180),
    "绿": (44, 160, 44), "绿色": (44, 160, 44), "深绿": (0, 114, 70), "青绿": (0, 158, 115), "墨绿": (0, 100, 0),
    "橙": (255, 127, 14), "橙色": (255, 127, 14), "橘": (230, 159, 0), "橘色": (230, 159, 0), "橙红": (213, 94, 0),
    "紫": (148, 103, 189), "紫色": (148, 103, 189), "品红": (204, 121, 167), "紫红": (204, 121, 167), "粉": (227, 119, 194), "粉色": (227, 119, 194),
    "青": (23, 190, 207), "青色": (23, 190, 207), "黄": (230, 190, 20), "黄色": (230, 190, 20), "金": (218, 165, 32),
    "棕": (140, 86, 75), "棕色": (140, 86, 75), "褐": (140, 86, 75), "褐色": (140, 86, 75),
    "黑": (25, 25, 25), "黑色": (25, 25, 25), "灰": (127, 127, 127), "灰色": (127, 127, 127),
}
DEFAULT_PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#17becf"]


def _try_import(mod_name: str) -> Any:
    try:
        return importlib.import_module(mod_name)
    except Exception:
        return None


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip().replace(",", "").replace("−", "-").replace("–", "-")
    if not s:
        return None
    m_pow = re.match(r"^10\^\{?(-?\d+(?:\.\d+)?)\}?$", s)
    if m_pow:
        return 10.0 ** float(m_pow.group(1))
    s_clean = s.rstrip("%")
    try:
        v = float(s_clean)
        return v if math.isfinite(v) else None
    except Exception:
        return None


def _parse_color(col: Any, idx: int = 0) -> tuple[tuple[int, int, int], str]:
    if isinstance(col, (list, tuple)) and len(col) >= 3:
        vals = [_safe_float(col[0]), _safe_float(col[1]), _safe_float(col[2])]
        if all(v is not None for v in vals):
            fvals = [float(v) for v in vals if v is not None]
            if max(fvals) <= 1.0 and any(0.0 < v < 1.0 for v in fvals):
                r, g, b = (int(round(v * 255)) for v in fvals)
            else:
                r, g, b = (int(round(v)) for v in fvals)
            r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))
            return (r, g, b), f"#{r:02x}{g:02x}{b:02x}"
    s = str(col or "").strip()
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) >= 6:
            try:
                r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                return (r, g, b), f"#{r:02x}{g:02x}{b:02x}"
            except ValueError:
                pass
    m_rgb = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s, re.I)
    if m_rgb:
        r, g, b = int(m_rgb.group(1)), int(m_rgb.group(2)), int(m_rgb.group(3))
        return (r, g, b), f"#{r:02x}{g:02x}{b:02x}"
    sl = s.lower()
    if sl in NAMED_COLORS:
        rgb = NAMED_COLORS[sl]
        return rgb, f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
    # Substring match longest keys first
    for k in sorted(NAMED_COLORS.keys(), key=len, reverse=True):
        if len(k) >= 2 and k in sl:
            rgb = NAMED_COLORS[k]
            return rgb, f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
    for k in sorted(NAMED_COLORS.keys(), key=len, reverse=True):
        if len(k) == 1 and not k.isascii() and k in sl:
            rgb = NAMED_COLORS[k]
            return rgb, f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
    hx = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
    return (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)), hx


def _parse_axis(meta: dict[str, Any], axis: str) -> dict[str, Any]:
    axes_block = meta.get("axes") if isinstance(meta.get("axes"), dict) else {}
    sub = (
        meta.get(f"{axis}_axis")
        or meta.get(f"{axis}Axis")
        or meta.get(axis)
        or axes_block.get(axis)
        or axes_block.get(f"{axis}_axis")
        or {}
    )
    if not isinstance(sub, dict):
        sub = {}

    raw_ticks = (
        sub.get("ticks")
        or sub.get("tick_values")
        or sub.get("labels")
        or sub.get("categories")
        or meta.get(f"{axis}_ticks")
        or meta.get(f"{axis}Ticks")
        or meta.get(f"{axis}ticks")
        or meta.get("categories" if axis == "x" else "__none__")
        or []
    )
    t_nums: list[float] = []
    t_labels: list[str] = []
    if isinstance(raw_ticks, list):
        for t in raw_ticks:
            if isinstance(t, dict):
                t = t.get("value", t.get("val", t.get("label")))
            t_labels.append(str(t))
            fv = _safe_float(t)
            if fv is not None:
                t_nums.append(fv)

    is_categorical = (len(t_labels) >= 2 and len(t_nums) == 0)
    rng = (
        sub.get("range")
        or sub.get("lim")
        or sub.get("limits")
        or meta.get(f"{axis}_range")
        or meta.get(f"{axis}Range")
        or meta.get(f"{axis}lim")
    )
    r0 = _safe_float(rng[0]) if isinstance(rng, (list, tuple)) and len(rng) >= 2 else None
    r1 = _safe_float(rng[1]) if isinstance(rng, (list, tuple)) and len(rng) >= 2 else None

    cands_min = [
        _safe_float(sub.get("min")),
        _safe_float(meta.get(f"{axis}_min")),
        _safe_float(meta.get(f"{axis}Min")),
        r0,
        min(t_nums) if t_nums else None,
        0.0,
    ]
    cands_max = [
        _safe_float(sub.get("max")),
        _safe_float(meta.get(f"{axis}_max")),
        _safe_float(meta.get(f"{axis}Max")),
        r1,
        max(t_nums) if t_nums else None,
        float(len(t_labels) - 1) if is_categorical else 1.0,
    ]
    vmin = next((v for v in cands_min if v is not None), 0.0)
    vmax = next((v for v in cands_max if v is not None), 1.0)
    if vmax <= vmin:
        vmax = vmin + 1.0

    scale_raw = str(
        sub.get("scale")
        or sub.get("type")
        or sub.get("axis_type")
        or meta.get(f"{axis}_scale")
        or meta.get(f"{axis}Scale")
        or meta.get(f"{axis}_type")
        or "linear"
    ).lower()
    if "log" in scale_raw or "对数" in scale_raw:
        scale = "log"
    elif any(w in scale_raw for w in ("ratio", "height", "proportion", "normalized", "fraction", "relative", "比例", "高度")):
        scale = "ratio"
    elif is_categorical or "cat" in scale_raw or "类别" in scale_raw:
        scale = "categorical"
    else:
        scale = "linear"

    label = str(
        sub.get("label")
        or sub.get("name")
        or sub.get("title")
        or meta.get(f"{axis}_label")
        or meta.get(f"{axis}Label")
        or meta.get(f"{axis}label")
        or axis.upper()
    )
    return {
        "min": vmin,
        "max": vmax,
        "scale": scale,
        "label": label,
        "ticks": t_nums,
        "tick_labels": t_labels,
        "is_categorical": is_categorical,
    }


def _detect_plot_box(img_arr: Any, w: int, h: int, meta: dict[str, Any]) -> tuple[int, int, int, int]:
    """Detect pixel-exact (x0, y0, x1, y1) plot frame for both 2-spine L-shaped and 4-spine charts."""
    pb = meta.get("plot_box") or meta.get("axis_box") or meta.get("bbox") or meta.get("plot_bbox")
    if isinstance(pb, (list, tuple)) and len(pb) == 4:
        return int(pb[0]), int(pb[1]), int(pb[2]), int(pb[3])
    if isinstance(pb, dict) and all(k in pb for k in ("x0", "y0", "x1", "y1")):
        return int(pb["x0"]), int(pb["y0"]), int(pb["x1"]), int(pb["y1"])

    np = _try_import("numpy")
    if np is not None and img_arr is not None:
        rgb = img_arr[:, :, :3]
        gray = rgb.mean(axis=2)
        sat = rgb.max(axis=2) - rgb.min(axis=2)
        dark = (gray < 145) & (sat < 35)

        left_zone = dark[:, int(w * 0.03):int(w * 0.40)]
        col_sums = left_zone.sum(axis=0)
        best_l = int(np.argmax(col_sums)) if col_sums.size else 0
        has_left = bool(col_sums.size and col_sums[best_l] > h * 0.25)
        x0_s = int(w * 0.03) + best_l if has_left else int(w * 0.12)

        bot_zone = dark[int(h * 0.60):int(h * 0.98), :]
        row_sums = bot_zone.sum(axis=1)
        best_b = int(np.argmax(row_sums)) if row_sums.size else 0
        has_bot = bool(row_sums.size and row_sums[best_b] > w * 0.25)
        y1_s = int(h * 0.60) + best_b if has_bot else int(h * 0.85)

        y0_s = int(h * 0.08)
        if has_left:
            ys = np.where(dark[:, max(0, x0_s - 1):min(w, x0_s + 2)].any(axis=1))[0]
            ys_ab = ys[ys <= y1_s + 3]
            if ys_ab.size > 10:
                y0_s = int(ys_ab[0])

        x1_s = int(w * 0.94)
        if has_bot:
            xs = np.where(dark[max(0, y1_s - 1):min(h, y1_s + 2), :].any(axis=0))[0]
            xs_rt = xs[xs >= x0_s - 3]
            if xs_rt.size > 10:
                x1_s = int(xs_rt[-1])

        right_zone = dark[:, int(w * 0.65):int(w * 0.99)]
        rc = right_zone.sum(axis=0)
        if rc.size and rc.max() > h * 0.35:
            x1_s = int(w * 0.65) + int(np.argmax(rc))
        top_zone = dark[int(h * 0.02):int(h * 0.30), :]
        tr = top_zone.sum(axis=1)
        if tr.size and tr.max() > w * 0.35:
            y0_s = int(h * 0.02) + int(np.argmax(tr))

        x0, y0, x1, y1 = x0_s + 2, y0_s + 2, x1_s - 2, y1_s - 2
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


def _normalize_series(meta: dict[str, Any]) -> list[dict[str, Any]]:
    raw = (
        meta.get("series")
        or meta.get("seriesList")
        or meta.get("dataSeries")
        or meta.get("curves")
        or meta.get("lines")
        or meta.get("bars")
        or meta.get("datasets")
        or meta.get("legend")
        or []
    )
    if isinstance(raw, dict):
        raw = [{"name": k, **(v if isinstance(v, dict) else {"color": v})} for k, v in raw.items()]
    if not isinstance(raw, list) or not raw:
        raw = [{"name": "Series_1", "color": "#1f77b4", "type": meta.get("chart_type") or meta.get("chartType") or "line"}]
    out = []
    for idx, sr in enumerate(raw):
        if isinstance(sr, str):
            sr = {"name": sr}
        if not isinstance(sr, dict):
            continue
        name = str(sr.get("name") or sr.get("label") or sr.get("id") or sr.get("series") or f"Series_{idx + 1}")
        stype = str(
            sr.get("type") or sr.get("kind") or sr.get("chart_type") or sr.get("chartType")
            or meta.get("chart_type") or meta.get("chartType") or meta.get("plot_type") or meta.get("type") or "line"
        ).lower()
        rgb, hx = _parse_color(sr.get("color") or sr.get("hex") or sr.get("rgb"), idx)
        out.append({
            "name": name,
            "type": stype,
            "rgb": rgb,
            "hex": hx,
            "color_tolerance": float(_safe_float(sr.get("color_tolerance")) or 100.0),
            "sample_points": sr.get("sample_points", []),
        })
    return out or [{"name": "Series_1", "type": "line", "rgb": (31, 119, 180), "hex": "#1f77b4", "color_tolerance": 100.0, "sample_points": []}]


def _color_distance_map(roi: Any, rgb: tuple[int, int, int], np: Any) -> Any:
    target = np.array(rgb, dtype=np.float32)
    rgb_dist = np.sqrt(((roi - target) ** 2).sum(axis=2))
    h_t, s_t, _ = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    if s_t > 0.25:
        r, g, b = roi[:, :, 0] / 255.0, roi[:, :, 1] / 255.0, roi[:, :, 2] / 255.0
        mx = np.maximum(np.maximum(r, g), b)
        mn = np.minimum(np.minimum(r, g), b)
        df = np.maximum(mx - mn, 1e-6)
        hue = np.where(mx == r, ((g - b) / df) % 6.0, np.where(mx == g, (b - r) / df + 2.0, (r - g) / df + 4.0)) / 6.0
        dh = np.minimum(np.abs(hue - h_t), 1.0 - np.abs(hue - h_t))
        return rgb_dist + 210.0 * dh
    return rgb_dist


def _extract_series_from_image(
    img_path: pathlib.Path,
    meta: dict[str, Any],
    x_ax: dict[str, Any],
    y_ax: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    series_defs = _normalize_series(meta)
    pil_img_mod = _try_import("PIL.Image")
    np = _try_import("numpy")
    extracted: list[dict[str, Any]] = []
    cal_info: dict[str, Any] = {"backend": "fallback_no_pil", "plot_box": None}

    if pil_img_mod is not None and np is not None and img_path.is_file():
        im = pil_img_mod.open(str(img_path)).convert("RGB")
        arr = np.asarray(im, dtype=np.float32)
        h, w = arr.shape[0], arr.shape[1]
        x0, y0, x1, y1 = _detect_plot_box(arr, w, h, meta)
        roi = arr[y0:y1, x0:x1, :]
        rh, rw = roi.shape[0], roi.shape[1]

        sat = roi.max(axis=2) - roi.min(axis=2)
        not_white = (roi[:, :, 0] < 238) | (roi[:, :, 1] < 238) | (roi[:, :, 2] < 238)
        not_grid = (sat > 15) | (roi.mean(axis=2) < 115)
        fg_mask = not_white & not_grid

        dists = np.stack([_color_distance_map(roi, sd["rgb"], np) for sd in series_defs], axis=0)
        nearest_idx = np.argmin(dists, axis=0)
        nearest_dist = np.min(dists, axis=0)

        cal_info = {
            "backend": "pillow_numpy_hsv_nearest_v120",
            "image_size": [w, h],
            "plot_box": [x0, y0, x1, y1],
        }

        for i, sd in enumerate(series_defs):
            tol = sd["color_tolerance"]
            mask = (nearest_idx == i) & (nearest_dist <= tol) & fg_mask
            if int(mask.sum()) < 15:
                mask = (nearest_idx == i) & (nearest_dist <= 190.0) & fg_mask
            if int(mask.sum()) < 10 and len(series_defs) == 1:
                mask = fg_mask

            pts: list[tuple[Any, float]] = []
            stype = sd["type"]
            is_bar = any(k in stype for k in ("bar", "柱", "棒", "col", "hist"))
            if is_bar:
                col_has = mask.sum(axis=0) > max(3, int(rh * 0.02))
                c = 0
                bar_idx = 0
                while c < rw:
                    if col_has[c]:
                        c_start = c
                        while c + 1 < rw and col_has[c + 1]:
                            c += 1
                        if (c - c_start + 1) >= 2:
                            cx = 0.5 * (c_start + c)
                            ys = np.where(mask[:, c_start:c + 1])[0]
                            if ys.size > 0:
                                top_y = float(np.percentile(ys, 2))
                                y_val = round(_pix_to_val(y0 + top_y, y0, y1, y_ax, invert=True), 6)
                                if x_ax["is_categorical"] and bar_idx < len(x_ax["tick_labels"]):
                                    x_val: Any = x_ax["tick_labels"][bar_idx]
                                else:
                                    x_val = round(_pix_to_val(x0 + cx, x0, x1, x_ax, invert=False), 6)
                                pts.append((x_val, y_val))
                                bar_idx += 1
                    c += 1
            else:
                n_samples = min(rw, 80)
                step = max(1, rw // max(1, n_samples))
                for cx in range(0, rw, step):
                    win = mask[:, max(0, cx - 1):min(rw, cx + 2)]
                    ys = np.where(win)[0]
                    if ys.size > 0:
                        cy = float(np.median(ys))
                        pts.append((
                            round(_pix_to_val(x0 + cx, x0, x1, x_ax, invert=False), 6),
                            round(_pix_to_val(y0 + cy, y0, y1, y_ax, invert=True), 6),
                        ))
            extracted.append({"name": sd["name"], "type": stype, "color": sd["hex"], "points": pts})
        return extracted, cal_info

    for sd in series_defs:
        pts = [(p[0], float(p[1])) for p in sd["sample_points"] if isinstance(p, (list, tuple)) and len(p) >= 2]
        extracted.append({"name": sd["name"], "type": sd["type"], "color": sd["hex"], "points": pts})
    return extracted, cal_info


def _render_vector_svg(
    svg_path: pathlib.Path,
    title: str,
    x_ax: dict[str, Any],
    y_ax: dict[str, Any],
    series_data: list[dict[str, Any]],
) -> None:
    """Emit 100% editable pure-vector SVG (real <text> + <path>/<rect>, ZERO <image> raster)."""
    W, H = 860, 560
    ml, mr, mt, mb = 95, 45, 55, 85
    pw, ph = W - ml - mr, H - mt - mb
    x0, x1, y0, y1 = ml, ml + pw, mt, mt + ph

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
        '  <g id="axes">',
        f'    <rect x="{x0}" y="{y0}" width="{pw}" height="{ph}" fill="none" stroke="#222222" stroke-width="1.5"/>',
    ]

    if x_ax["is_categorical"]:
        cats = x_ax["tick_labels"]
        for ci, clab in enumerate(cats):
            sx = x0 + (ci + 0.5) * pw / max(1, len(cats))
            lines.append(f'    <line x1="{sx:.1f}" y1="{y1}" x2="{sx:.1f}" y2="{y1 + 6}" stroke="#222222" stroke-width="1.2"/>')
            lines.append(f'    <text x="{sx:.1f}" y="{y1 + 22}" text-anchor="middle" font-size="12" fill="#222222">{xml_escape(clab)}</text>')
    else:
        xt = x_ax["ticks"] or [x_ax["min"] + i * (x_ax["max"] - x_ax["min"]) / 4.0 for i in range(5)]
        for tv in xt:
            sx = _val_to_svg(tv, x0, x1, x_ax, invert=False)
            lines.append(f'    <line x1="{sx:.1f}" y1="{y1}" x2="{sx:.1f}" y2="{y1 + 6}" stroke="#222222" stroke-width="1.2"/>')
            lines.append(f'    <text x="{sx:.1f}" y="{y1 + 22}" text-anchor="middle" font-size="12" fill="#222222">{tv:g}</text>')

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

    lines.append('  <g id="data-series">')
    n_ser = max(1, len(series_data))
    for idx, sr in enumerate(series_data):
        pts = sr["points"]
        col = sr["color"]
        if not pts:
            continue
        is_bar = any(k in sr["type"] for k in ("bar", "柱", "棒", "col", "hist"))
        if is_bar:
            bw = max(8.0, min(36.0, pw / max(4, len(pts) * n_ser * 1.8)))
            for pi, (xv, yv) in enumerate(pts):
                if x_ax["is_categorical"]:
                    cats = x_ax["tick_labels"]
                    ci = cats.index(str(xv)) if str(xv) in cats else pi
                    base_x = x0 + (ci + 0.5) * pw / max(1, len(cats))
                    sx = base_x + (idx - (n_ser - 1) / 2.0) * (bw + 2.0)
                else:
                    sx = _val_to_svg(float(xv), x0, x1, x_ax, invert=False)
                sy = _val_to_svg(float(yv), y0, y1, y_ax, invert=True)
                bh = max(1.0, y1 - sy)
                lines.append(f'    <rect x="{sx - bw / 2:.1f}" y="{sy:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" fill-opacity="0.82" stroke="#111111" stroke-width="0.8"/>')
        else:
            coords = []
            for pi, (xv, yv) in enumerate(pts):
                xf = _safe_float(xv)
                sx = _val_to_svg(xf, x0, x1, x_ax, invert=False) if xf is not None else (x0 + (pi + 0.5) * pw / max(1, len(pts)))
                sy = _val_to_svg(float(yv), y0, y1, y_ax, invert=True)
                coords.append(f"{sx:.2f},{sy:.2f}")
            if coords:
                lines.append(f'    <path id="series-{idx + 1}" d="M {" L ".join(coords)}" fill="none" stroke="{col}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
    lines.append('  </g>')

    lines.append('  <g id="legend">')
    lx, ly = x1 - 185, y0 + 16
    lh = 22 * max(1, len(series_data)) + 10
    lines.append(f'    <rect x="{lx - 10}" y="{ly - 14}" width="188" height="{lh}" rx="4" fill="#ffffff" fill-opacity="0.92" stroke="#cccccc" stroke-width="1"/>')
    for idx, sr in enumerate(series_data):
        yy = ly + idx * 22
        lines.append(f'    <line x1="{lx}" y1="{yy}" x2="{lx + 24}" y2="{yy}" stroke="{sr["color"]}" stroke-width="3"/>')
        lines.append(f'    <text x="{lx + 32}" y="{yy + 4}" font-size="12" fill="#111111">{xml_escape(sr["name"])}</text>')
    lines.append('  </g>')
    lines.append('</svg>\n')
    svg_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="S05 Scientific Curve/Bar Digitizer & Pure-Vector SVG Redrawer (v1.2.0)")
    ap.add_argument("image", help="Path to source curve/bar PNG or JPG image")
    ap.add_argument("meta", help="Path to meta.json describing axes and series")
    ap.add_argument("output_dir", help="Output directory for data.csv, figure.svg, and result.json")
    ap.add_argument("--case", default="", help="Optional /input/case.json path")
    ap.add_argument("--strict", action="store_true", help="Fail if any series extracts 0 points")
    args = ap.parse_args()

    img_path = pathlib.Path(args.image)
    meta_path = pathlib.Path(args.meta)
    out_dir = pathlib.Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict):
        meta = {}
    x_ax = _parse_axis(meta, "x")
    y_ax = _parse_axis(meta, "y")
    title = str(meta.get("title") or meta.get("figure_title") or meta.get("caption") or "Digitized Scientific Curve")

    series_data, cal_info = _extract_series_from_image(img_path, meta, x_ax, y_ax)

    csv_path = out_dir / "data.csv"
    total_pts = 0
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["series", "x", "y"])
        for sr in series_data:
            for xv, yv in sr["points"]:
                w.writerow([sr["name"], xv, yv])
                total_pts += 1

    svg_path = out_dir / "figure.svg"
    _render_vector_svg(svg_path, title, x_ax, y_ax, series_data)

    verifier_code = (
        "#!/usr/bin/env python3\n"
        "import csv, pathlib, sys\n"
        "d = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent)\n"
        "rows = list(csv.reader((d / 'data.csv').read_text(encoding='utf-8').splitlines()))\n"
        "assert rows and rows[0] == ['series', 'x', 'y'], f'bad header: {rows[:1]}'\n"
        "svg = (d / 'figure.svg').read_text(encoding='utf-8')\n"
        "assert '<image' not in svg.lower() and 'data:image/' not in svg.lower(), 'raster embedded!'\n"
        "assert '<text' in svg and ('<path' in svg or '<rect' in svg), 'missing editable text/vector primitives'\n"
        "print(f'VERIFY PASS: csv_rows={len(rows)-1} svg_bytes={len(svg)}')\n"
    )
    (out_dir / "verify_digitize.py").write_text(verifier_code, encoding="utf-8", newline="\n")

    empty_series = [s["name"] for s in series_data if not s["points"]]
    case_id = str(meta.get("case_id") or "S05")
    if args.case and pathlib.Path(args.case).is_file():
        try:
            co = json.loads(pathlib.Path(args.case).read_text(encoding="utf-8"))
            if isinstance(co, dict) and co.get("case_id"):
                case_id = str(co["case_id"])
        except Exception:
            pass

    res = {
        "case_id": case_id,
        "engine_version": ENGINE_VERSION,
        "status": "completed" if not empty_series else "partial",
        "source_image": {"path": str(img_path), "sha256": _sha256_file(img_path) if img_path.is_file() else ""},
        "calibration": {"x_axis": x_ax, "y_axis": y_ax, **cal_info},
        "series_summary": [{"name": s["name"], "type": s["type"], "color": s["color"], "point_count": len(s["points"])} for s in series_data],
        "outputs": {"data_csv": str(csv_path), "figure_svg": str(svg_path), "script": "digitize.py", "total_points": total_pts},
        "visual_estimation_boundary": "Recovered values are visual pixel estimates from the source raster image, not original experimental logs.",
        "uncertainties": ([f"Zero points matched for series: {empty_series}"] if empty_series else []),
    }
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"[digitize v{ENGINE_VERSION}] total_points={total_pts} series={[(s['name'], len(s['points'])) for s in series_data]} box={cal_info.get('plot_box')}")
    if args.strict and empty_series:
        print(f"[digitize] STRICT FAIL: empty series {empty_series}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
