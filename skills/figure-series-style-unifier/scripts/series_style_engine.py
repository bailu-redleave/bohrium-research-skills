#!/usr/bin/env python3
"""Scientific Figure Series Asset & Style Unification Engine (v2.3.0) for G01 (challenge-c6011c12).

Python 3.9+ dual-track core supporting BOTH:
  (A) Direct SVG series harmonization (`init` -> `build`): profiles every SVG's palette/fonts/slots/
      labels, auto-populates `terms.csv` mappings, binds shared SVG, PNG and JPEG assets with ID isolation &
      SHA-256 tracking, normalizes hex/#rgb/rgb() colors/fonts/strokes/terms, verifies zero numeric/
      unit/symbol/geometry drift, renders PNG previews (marker-aware backend cascade), and generates
      a side-by-side visual `series_contact_sheet.png` + cross-panel `consistency_audit`; AND
  (B) Platform image-generation model series unification: discovers `environment/resources.yaml`,
      audits delivered raster series (blank/size/region ink/arrow direction checks), generates a
      series contact sheet, and packages reusable `unified-style-config.json` & `assets-mapping.json`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import html as _html
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from artwork_checks import _mask_artwork, _references, _isolate_icon, _route_signature, ReviewNeeded
from series_delivery import _series_tables
from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    read_json_strict,
    sha256_file,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "2.3.0"
HEX_RE = re.compile(r"#[0-9A-Fa-f]{3,6}\b")
RGB_RE = re.compile(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", re.I)

CSS_NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "yellow": "#ffff00", "cyan": "#00ffff", "magenta": "#ff00ff",
    "orange": "#ffa500", "purple": "#800080", "gray": "#808080", "grey": "#808080",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
    "silver": "#c0c0c0", "navy": "#000080", "teal": "#008080", "maroon": "#800000",
    "olive": "#808000", "brown": "#a52a2a", "pink": "#ffc0cb", "gold": "#ffd700",
    "coral": "#ff7f50", "tomato": "#ff6347", "crimson": "#dc143c", "steelblue": "#4682b4",
    "cornflowerblue": "#6495ed", "royalblue": "#4169e1", "skyblue": "#87ceeb",
    "forestgreen": "#228b22", "seagreen": "#2e8b57", "slategray": "#708090",
    "slategrey": "#708090", "indigo": "#4b0082", "violet": "#ee82ee",
}


def _safe_rel(p: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return p.name


def _norm_color(val: str) -> str:
    s = val.strip().lower()
    if s in CSS_NAMED_COLORS:
        return CSS_NAMED_COLORS[s]
    if re.fullmatch(r"#[0-9a-f]{3}", s):
        return f"#{s[1]*2}{s[2]*2}{s[3]*2}"
    m = RGB_RE.fullmatch(s)
    if m:
        r, g, b = (max(0, min(255, int(m.group(i)))) for i in (1, 2, 3))
        return f"#{r:02x}{g:02x}{b:02x}"
    return s


def _extract_palette_hexes(obj: Any) -> set[str]:
    """Recursively collect all normalized hex colors from style_tokens / style.json."""
    out: set[str] = set()
    if isinstance(obj, str):
        for m in HEX_RE.findall(obj):
            out.add(_norm_color(m))
        for m in RGB_RE.finditer(obj):
            out.add(_norm_color(m.group(0)))
        if obj.strip().lower() in CSS_NAMED_COLORS:
            out.add(CSS_NAMED_COLORS[obj.strip().lower()])
    elif isinstance(obj, dict):
        for v in obj.values():
            out.update(_extract_palette_hexes(v))
    elif isinstance(obj, list):
        for v in obj:
            out.update(_extract_palette_hexes(v))
    return out


def _parse_num(raw: str | None, default: float = 0.0) -> float:
    if raw is None:
        return default
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)", str(raw))
    return float(m.group(1)) if m else default


def _svg_element_bbox(el: ET.Element) -> list[float] | None:
    """Estimate [x, y, w, h] for an SVG shape or composite <g> from child geometry."""
    xs: list[float] = []
    ys: list[float] = []

    def _collect(node: ET.Element) -> None:
        t = node.tag.split("}")[-1]
        if t in ("rect", "image"):
            x, y = _parse_num(node.get("x")), _parse_num(node.get("y"))
            w, h = _parse_num(node.get("width")), _parse_num(node.get("height"))
            if w > 0 and h > 0:
                xs.extend((x, x + w)); ys.extend((y, y + h))
        elif t == "circle":
            cx, cy, r = _parse_num(node.get("cx")), _parse_num(node.get("cy")), _parse_num(node.get("r"))
            if r > 0:
                xs.extend((cx - r, cx + r)); ys.extend((cy - r, cy + r))
        elif t == "ellipse":
            cx, cy = _parse_num(node.get("cx")), _parse_num(node.get("cy"))
            rx, ry = _parse_num(node.get("rx")), _parse_num(node.get("ry"))
            if rx > 0 and ry > 0:
                xs.extend((cx - rx, cx + rx)); ys.extend((cy - ry, cy + ry))
        elif t == "line":
            xs.extend((_parse_num(node.get("x1")), _parse_num(node.get("x2"))))
            ys.extend((_parse_num(node.get("y1")), _parse_num(node.get("y2"))))
        elif t in ("polygon", "polyline"):
            nums = [float(n) for n in re.findall(r"[-+]?\d+(?:\.\d+)?", node.get("points") or "")]
            xs.extend(nums[0::2]); ys.extend(nums[1::2])
        elif t == "path":
            # Parse absolute M/L/C/Q/S/T coordinate pairs when present
            d = node.get("d") or ""
            toks = re.findall(r"[A-Za-z]|[-+]?\d+(?:\.\d+)?", d)
            cx = cy = 0.0
            i, cmd = 0, ""
            while i < len(toks):
                if toks[i].isalpha():
                    cmd = toks[i]; i += 1
                    continue
                if cmd in ("M", "L", "T") and i + 1 < len(toks):
                    cx, cy = float(toks[i]), float(toks[i + 1]); xs.append(cx); ys.append(cy); i += 2
                elif cmd in ("m", "l", "t") and i + 1 < len(toks):
                    cx += float(toks[i]); cy += float(toks[i + 1]); xs.append(cx); ys.append(cy); i += 2
                elif cmd == "H":
                    cx = float(toks[i]); xs.append(cx); ys.append(cy); i += 1
                elif cmd == "h":
                    cx += float(toks[i]); xs.append(cx); ys.append(cy); i += 1
                elif cmd == "V":
                    cy = float(toks[i]); xs.append(cx); ys.append(cy); i += 1
                elif cmd == "v":
                    cy += float(toks[i]); xs.append(cx); ys.append(cy); i += 1
                elif cmd in ("C", "S", "Q") and i + 1 < len(toks):
                    x_v, y_v = float(toks[i]), float(toks[i + 1]); xs.append(x_v); ys.append(y_v); cx, cy = x_v, y_v; i += 2
                else:
                    i += 1
        elif t == "g":
            for ch in node:
                if ch.tag.split("}")[-1] != "text":
                    _collect(ch)

    _collect(el)
    if not xs or not ys:
        return None
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)]


def _profile_raster(path: pathlib.Path) -> dict[str, Any]:
    """Profile raster dimensions, aspect ratio, border background hex, and dominant palette colors."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
    except ImportError:
        return {"available": False}
    try:
        with Image.open(path) as raw:
            raw.load()
            rgba = raw.convert("RGBA")
            rgb = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
        w, h = rgb.size
        pts = [
            rgb.getpixel((0, 0)), rgb.getpixel((max(0, w - 1), 0)),
            rgb.getpixel((0, max(0, h - 1))), rgb.getpixel((max(0, w - 1), max(0, h - 1))),
            rgb.getpixel((w // 2, 0)), rgb.getpixel((w // 2, max(0, h - 1))),
        ]
        br = sorted(p[0] for p in pts)[len(pts) // 2]
        bg = sorted(p[1] for p in pts)[len(pts) // 2]
        bb = sorted(p[2] for p in pts)[len(pts) // 2]
        border_hex = f"#{br:02x}{bg:02x}{bb:02x}"
        small = rgb.resize((96, max(16, int(round(96 * h / float(max(1, w)))))), resample=getattr(Image, "Resampling", Image).BOX)
        quant = small.quantize(colors=10).convert("RGB")
        raw_cols = quant.getcolors(maxcolors=256) or []
        raw_cols.sort(key=lambda t: t[0], reverse=True)
        dom = []
        for cnt, (r, g, b) in raw_cols:
            hx = f"#{r:02x}{g:02x}{b:02x}"
            if hx not in dom:
                dom.append(hx)
        return {
            "size": [w, h],
            "aspect_ratio": round(w / float(max(1, h)), 4),
            "border_bg_hex": border_hex,
            "border_bg_rgb": [br, bg, bb],
            "dominant_colors": dom[:8],
        }
    except Exception as exc:
        return {"error": str(exc)}


def _raster_series_consistency(paths: list[pathlib.Path]) -> dict[str, Any]:
    """Quantify cross-panel consistency across raster outputs (aspect ratio, background, palette similarity)."""
    if not paths:
        return {}
    profiles = {p.name: _profile_raster(p) for p in paths}
    valid = {k: v for k, v in profiles.items() if "size" in v}
    if not valid:
        return {"panels": profiles}
    ratios = [v["aspect_ratio"] for v in valid.values()]
    ar_spread = round(max(ratios) - min(ratios), 4) if len(ratios) > 1 else 0.0
    bgs = [v["border_bg_rgb"] for v in valid.values()]
    max_bg_delta = 0
    for i in range(len(bgs)):
        for j in range(i + 1, len(bgs)):
            d = max(abs(bgs[i][c] - bgs[j][c]) for c in range(3))
            if d > max_bg_delta:
                max_bg_delta = d
    # Quantized coarse RGB color-histogram cosine similarity (excluding near-white background)
    sim_min = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        import math
        vecs: list[list[float]] = []
        for name in valid:
            p = next(x for x in paths if x.name == name)
            with Image.open(p) as raw:
                rgba = raw.convert("RGBA")
                rgb = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB").resize((64, 64))
            bins = [0.0] * 64
            data = rgb.get_flattened_data() if hasattr(rgb, "get_flattened_data") else rgb.getdata()
            for r, g, b in data:
                if r > 240 and g > 240 and b > 240:
                    continue
                idx = ((r >> 6) << 4) | ((g >> 6) << 2) | (b >> 6)
                bins[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in bins))
            if norm > 0:
                vecs.append([v / norm for v in bins])
        if len(vecs) >= 2:
            sims = [sum(a * b for a, b in zip(vecs[i], vecs[j])) for i in range(len(vecs)) for j in range(i + 1, len(vecs))]
            sim_min = round(min(sims), 4)
    except Exception:
        pass
    return {
        "panel_count": len(valid),
        "dimensions_by_panel": {k: v["size"] for k, v in valid.items()},
        "aspect_ratio_spread": ar_spread,
        "border_bg_hex_by_panel": {k: v["border_bg_hex"] for k, v in valid.items()},
        "max_bg_rgb_delta": max_bg_delta,
        "min_palette_cosine_similarity": sim_min,
        "dominant_colors_by_panel": {k: v["dominant_colors"][:5] for k, v in valid.items()},
    }


def _compare_reference(anchor: str, source: pathlib.Path, out: pathlib.Path,
                       panels: list[pathlib.Path], warnings: list[str], approved=()) -> dict[str, Any]:
    """A shared bias can evade output-to-output comparisons. Inspect chromatic ink only."""
    if not anchor:
        return {}
    report: dict[str, Any] = {"reference": anchor, "panels": {}, "status": "unverified"}
    try:
        from PIL import Image
        def colors(file):
            with Image.open(file) as src:
                im = src.convert("RGBA")
                im.thumbnail((192, 192), resample=Image.Resampling.NEAREST if hasattr(Image, "Resampling") else 0)
                bg = _profile_raster(file).get("border_bg_rgb", [255] * 3)
                counts = im.getcolors(maxcolors=192 * 192) or []
                return [(n, rgb[:3]) for n, rgb in sorted(counts, reverse=True)
                        if rgb[3] >= 192 and max(rgb[:3]) - min(rgb[:3]) > 24
                        and max(abs(a-b) for a, b in zip(rgb, bg)) > 18]
        ref = local_file(source, anchor)
        base = colors(ref)
        mass = sum(v for v, _ in base)
        palette = [c for n, c in base[:16] if n >= .005 * mass]
        report.update(reference_sha256=sha256_file(ref), foreground_rgb=palette)
        if not palette:
            warnings.append("reference_no_reliable_foreground")
            return report
        allowed = [tuple(bytes.fromhex(c[1:])) for c in approved if re.fullmatch(r"#[0-9a-fA-F]{6}",c)]
        for panel in panels:
            rel = panel.resolve().relative_to(out.resolve()).as_posix()
            bins = colors(panel)
            full = sum(n for n, _ in bins)
            off = sum(n for n, c in bins if all(max(abs(a-b) for a, b in zip(c, p)) > 32 for p in palette))
            unknown = sum(n for n,c in bins if all(max(abs(a-b) for a,b in zip(c,p))>32 for p in palette+allowed))
            state = "unverified" if full < 12 else ("review" if unknown > .12 * full else
                                                   "authorized_palette" if off > .12 * full else "consistent")
            report["panels"][rel] = {"state": state, "sampled_ink": full,
                                     "off_fraction": round(off / full, 4) if full else None}
            report["panels"][rel]["outside_both_fraction"] = round(unknown/full,4) if full else None
            if state in {"review","unverified"}:
                warnings.append(f"reference_palette_{state}:{rel}")
        if report["panels"]:
            report["status"] = "checked"
    except (OSError, ValueError, ImportError, TypeError) as exc:
        warnings.append("reference_unavailable:" + type(exc).__name__)
    return report


def _probe_environment(input_dir: pathlib.Path) -> dict[str, Any]:
    res_yaml_path = None
    res_yaml_preview = ""
    for cand in (
        input_dir / "environment" / "resources.yaml",
        pathlib.Path("/app/environment/resources.yaml"),
        pathlib.Path("/environment/resources.yaml"),
        pathlib.Path("environment/resources.yaml"),
    ):
        if cand.is_file():
            res_yaml_path = str(cand)
            txt = cand.read_text(encoding="utf-8", errors="replace")
            safe_lines = [
                ln for ln in txt.splitlines()
                if not re.search(r"(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S{8,}", ln, re.I)
            ]
            res_yaml_preview = "\n".join(safe_lines)[:1800]
            break
    pkgs = {m: importlib.util.find_spec(m) is not None for m in ("PIL", "cairosvg", "pymupdf", "fitz")}
    bins = {b: shutil.which(b) is not None for b in ("rsvg-convert", "inkscape")}
    return {"resources_yaml_path": res_yaml_path, "resources_yaml_preview": res_yaml_preview, "packages": pkgs, "cli_tools": bins}


def _profile_svg(path: pathlib.Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        root = ET.fromstring(raw)
    except Exception as exc:
        return {"parse_error": str(exc)}
    colors: set[str] = set()
    fonts: set[str] = set()
    font_sizes: set[str] = set()
    stroke_widths: set[str] = set()
    border_radii: set[str] = set()
    slots: list[dict[str, Any]] = []
    texts: list[str] = []
    has_markers = False
    _WRAPPER_IDS = {"layer", "layer1", "root", "canvas", "background", "bg", "backdrop", "grid", "axes", "axis", "legend", "frame", "border", "title", "header", "footer", "defs", "clip", "main", "content", "diagram", "figure", "panel"}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "style":
            for mk, mv in re.findall(r"(?:[;{])\s*(fill|stroke|color|stop-color|font-family|font-size|stroke-width)\s*:\s*([^;}]+)",el.text or "",re.I):
                mv = re.sub(r"\s*!important\s*$", "", mv, flags=re.I).strip()
                mkl = mk.lower()
                if mkl=="font-family":
                    fonts.add(mv.strip("\"'"))
                elif mkl=="font-size":
                    font_sizes.add(mv)
                elif mkl=="stroke-width":
                    stroke_widths.add(mv)
                elif not mv.lower().startswith(("none","transparent","currentcolor","url(")):
                    colors.add(_norm_color(mv))
        if tag in ("marker", "pattern", "mask"):
            has_markers = True
        if tag == "rect":
            rx_v = (el.get("rx") or el.get("ry") or "").strip()
            if rx_v:
                border_radii.add(rx_v)
        if tag == "text":
            t = "".join(el.itertext()).strip()
            if t:
                texts.append(t)
        el_id = el.get("id")
        if el_id:
            if tag in ("rect", "image") and len(el) == 0 and el.get("width") and el.get("height"):
                slots.append({"id": el_id, "tag": tag, "x": el.get("x", "0"), "y": el.get("y", "0"), "w": el.get("width"), "h": el.get("height")})
            elif tag in ("circle", "ellipse"):
                bb = _svg_element_bbox(el)
                if bb:
                    slots.append({"id": el_id, "tag": tag, "slot_box": bb})
            elif tag == "g":
                idl = el_id.lower()
                is_icon_kw = any(k in idl for k in ("icon", "asset", "slot", "glyph", "tube", "incub", "reader", "equip", "symbol", "device", "flask", "sensor", "node", "obj", "item", "stage", "sample", "plate", "meter"))
                is_wrapper = idl in _WRAPPER_IDS or any(idl.startswith(w + "_") or idl.startswith(w + "-") for w in ("layer", "bg", "background", "grid", "axes", "legend"))
                if is_icon_kw or not is_wrapper:
                    has_txt = any(ch.tag.split("}")[-1] == "text" for ch in el.iter())
                    bb = _svg_element_bbox(el)
                    if bb and not has_txt:
                        slots.append({"id": el_id, "tag": "g", "allow_group_replace": True, "slot_box": bb})
        for k, v in el.attrib.items():
            kl = k.split("}")[-1]
            if kl in ("fill", "stroke", "stop-color", "color") and v.strip().lower() not in ("none", "transparent", "currentcolor") and not v.strip().startswith("url("):
                colors.add(_norm_color(v))
            elif kl == "font-family" and v.strip():
                fonts.add(v.strip())
            elif kl == "font-size" and v.strip():
                font_sizes.add(v.strip())
            elif kl == "stroke-width" and v.strip():
                stroke_widths.add(v.strip())
            elif kl == "style":
                for mk, mv in re.findall(r"(fill|stroke|font-family|font-size|stroke-width)\s*:\s*([^;]+)", v):
                    if mk == "font-family":
                        fonts.add(mv.strip())
                    elif mk == "font-size":
                        font_sizes.add(mv.strip())
                    elif mk == "stroke-width":
                        stroke_widths.add(mv.strip())
                    elif mv.strip().lower() not in ("none", "transparent") and not mv.strip().startswith("url("):
                        colors.add(_norm_color(mv))
    return {
        "viewBox": root.get("viewBox"),
        "width": root.get("width"),
        "height": root.get("height"),
        "colors": sorted(colors)[:30],
        "fonts": sorted(fonts)[:12],
        "font_sizes": sorted(font_sizes)[:16],
        "stroke_widths": sorted(stroke_widths)[:12],
        "border_radii": sorted(border_radii)[:12],
        "slots": slots[:36],
        "text_count": len(texts),
        "texts_sample": texts[:20],
        "has_markers_or_masks": has_markers,
    }


def _extract_term_map(rows: list[dict[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    if not rows:
        return out
    headers = [h for h in rows[0].keys() if h]
    keys = {h.strip().lower(): h for h in headers}
    if "canonical_term" in keys and "deprecated_variants" in keys:
        choices: dict[str, set[str]] = {}
        for row in rows:
            canonical = (row.get(keys["canonical_term"]) or "").strip()
            for variant in (row.get(keys["deprecated_variants"]) or "").split("|"):
                if canonical and variant.strip():
                    choices.setdefault(variant.strip(), set()).add(canonical)
        return {k: next(iter(v)) for k, v in choices.items() if len(v) == 1 and k not in v}
    src_keys = ("old", "source", "variant", "from", "before", "raw", "nonstandard", "original")
    tgt_keys = ("new", "target", "canonical", "to", "after", "standard", "preferred", "replacement")
    sk = next((h for h in headers if h.strip().lower() in src_keys), headers[0] if len(headers) >= 2 else None)
    tk = next((h for h in headers if h.strip().lower() in tgt_keys and h != sk), headers[1] if len(headers) >= 2 else None)
    if not (sk and tk):
        return out
    for r in rows:
        a, b = str(r.get(sk) or "").strip(), str(r.get(tk) or "").strip()
        if a and b and a != b:
            out[a] = b
    return out


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_p = pathlib.Path(args.case)
    case_obj = read_json_strict(case_p) if case_p.is_file() else {}
    cid = str(case_obj.get("case_id", "G01_CASE"))

    # Preserve the last proof in work. Initialization starts an unfinished delivery.
    previous = output_dir / "series-manifest.json"
    if previous.is_file():
        old = work_dir / ("prior-series-" + sha256_file(previous)[:16] + ".json")
        if not old.exists():
            shutil.copyfile(previous, old)
        write_json_lf(previous, dict(case_id=cid, complete=False, outputs={}, state="awaiting_build"))

    svgs, rasters, configs = [], [], []
    svg_profiles: dict[str, Any] = {}
    raster_profiles: dict[str, Any] = {}
    style_obj: dict[str, Any] = {}
    assets_map: dict[str, Any] = {}
    terms_rows: list[dict[str, str]] = []
    inventory: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in {"case.json", "sample-case.json", "task.md"}:
            continue
        rel = _safe_rel(p, input_dir)
        ext = p.suffix.lower()
        sha = sha256_file(p)
        inventory.append({"source_rel": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha})
        if ext == ".svg":
            svgs.append(rel)
            svg_profiles[rel] = _profile_svg(p)
        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            rasters.append(rel)
            raster_profiles[rel] = _profile_raster(p)
        elif ext == ".json":
            configs.append(rel)
            try:
                d = read_json_strict(p)
                if "style" in p.name.lower() and isinstance(d, dict):
                    style_obj = d
                elif "asset" in p.name.lower() and isinstance(d, dict):
                    assets_map = d
            except Exception:
                pass
        elif ext == ".csv" and "term" in p.name.lower():
            with p.open("r", encoding="utf-8-sig", newline="") as fh:
                terms_rows = list(csv.DictReader(fh))

    env_info = _probe_environment(input_dir)
    term_map = _extract_term_map(terms_rows)
    typography = style_obj.get("typography")
    if isinstance(typography, dict) and typography.get("font_family"):
        style_obj.setdefault("font_family", typography["font_family"])
    geometry_obj = style_obj.get("geometry")
    if isinstance(geometry_obj, dict):
        if geometry_obj.get("stroke_width_px") is not None:
            style_obj.setdefault("stroke_width", str(geometry_obj["stroke_width_px"]))
        if geometry_obj.get("rect_border_radius_px") is not None:
            style_obj.setdefault("border_radius", geometry_obj["rect_border_radius_px"])
    asset_files = {pathlib.Path(v).name for v in (case_obj.get("assets") or [])
                   if isinstance(v, str) and v.lower().endswith(".svg")}
    def _collect_asset_refs(obj: Any) -> None:
        if isinstance(obj, str) and obj.lower().endswith((".svg", ".png", ".jpg", ".jpeg")):
            asset_files.add(pathlib.Path(obj).name)
        elif isinstance(obj, dict):
            for val in obj.values():
                _collect_asset_refs(val)
        elif isinstance(obj, list):
            for val in obj:
                _collect_asset_refs(val)
    _collect_asset_refs(assets_map)
    assets_resolved: dict[str, str] = {}
    all_inputs_by_name: dict[str, list[str]] = {}
    for item in inventory:
        all_inputs_by_name.setdefault(pathlib.Path(item["source_rel"]).name, []).append(item["source_rel"])
    for af in sorted(asset_files):
        matches = all_inputs_by_name.get(af, [])
        if len(matches) == 1:
            assets_resolved[af] = matches[0]
        elif matches:
            assets_resolved[af] = matches[0]

    main_svgs = [s for s in svgs if "series" in pathlib.Path(s).stem.lower() and pathlib.Path(s).name not in asset_files]
    if not main_svgs:
        main_svgs = [s for s in svgs if pathlib.Path(s).name not in asset_files]

    target_palette = _extract_palette_hexes(style_obj)
    off_palette_by_svg: dict[str, list[str]] = {}
    if target_palette:
        neutrals = {"#ffffff", "#000000", "#fefefe", "#fafafa"}
        for srel in main_svgs:
            cols = svg_profiles.get(srel, {}).get("colors", [])
            off = [c for c in cols if c.startswith("#") and c not in target_palette and c not in neutrals]
            if off:
                off_palette_by_svg[srel] = off

    cross_panel_drift = {
        "fonts_by_panel": {s: svg_profiles.get(s, {}).get("fonts", []) for s in main_svgs},
        "font_sizes_by_panel": {s: svg_profiles.get(s, {}).get("font_sizes", []) for s in main_svgs},
        "stroke_widths_by_panel": {s: svg_profiles.get(s, {}).get("stroke_widths", []) for s in main_svgs},
        "border_radii_by_panel": {s: svg_profiles.get(s, {}).get("border_radii", []) for s in main_svgs},
        "off_palette_by_panel": off_palette_by_svg,
    }

    idx = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "svg_files": svgs,
        "main_svgs_detected": main_svgs,
        "raster_files": rasters,
        "raster_profiles": raster_profiles,
        "config_files": configs,
        "svg_profiles": svg_profiles,
        "style_detected": style_obj,
        "target_palette_hexes": sorted(target_palette),
        "off_palette_by_svg": off_palette_by_svg,
        "cross_panel_drift": cross_panel_drift,
        "assets_map_detected": assets_map,
        "assets_resolved": assets_resolved,
        "terms_count": len(terms_rows),
        "term_map_detected": term_map,
        "environment": env_info,
        "inventory": inventory,
    }
    write_json_lf(work_dir / "material-index.json", idx)

    digest = [
        f"# G01 系列图素材与风格统一清单 — `{cid}`",
        "",
        f"- **推荐主轨**: `{'Track A (SVG 矢量统一)' if main_svgs else 'Track B (位图/生图模型统一)'}` | **主 SVG**: `{main_svgs}` | **位图**: `{rasters}` | **术语映射**: `{len(term_map)}` | **可用素材**: `{assets_resolved}`",
        f"- **运行环境**: `resources.yaml={env_info['resources_yaml_path'] or 'not_found'}` | packages=`{env_info['packages']}` | cli=`{env_info['cli_tools']}`",
        "",
    ]
    if env_info["resources_yaml_preview"]:
        digest += ["## 0. 运行环境资源 (`environment/resources.yaml`)", "```yaml", env_info["resources_yaml_preview"], "```", ""]
    digest += [
        "## 1. `case.json` 契约",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:3500],
        "```",
        "",
        "## 2. 风格、素材与术语配置",
        "```json",
        json.dumps({"style": style_obj, "target_palette_hexes": sorted(target_palette), "assets_map": assets_map, "assets_resolved": assets_resolved, "term_map": term_map}, ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
    ]
    if svgs:
        digest.append("## 3. 各 SVG 面板自动画像与跨图风格偏差")
        for srel in svgs[:16]:
            pr = svg_profiles.get(srel, {})
            off_c = off_palette_by_svg.get(srel, [])
            digest.append(
                f"- `{srel}`: viewBox=`{pr.get('viewBox')}` | fonts=`{pr.get('fonts')}` | font_sizes=`{pr.get('font_sizes')}` | "
                f"strokes=`{pr.get('stroke_widths')}` | radii=`{pr.get('border_radii')}` | "
                f"colors=`{pr.get('colors')}` | off_palette=`{off_c}` | slots=`{pr.get('slots', [])}` | texts={pr.get('texts_sample', [])[:8]}"
            )
        digest.append("")
    if rasters:
        digest.append("## 4. 输入位图尺寸与主色板画像（供 Track B 锚定风格锁）")
        for rrel in rasters[:16]:
            rp = raster_profiles.get(rrel, {})
            digest.append(
                f"- `{rrel}`: size=`{rp.get('size')}` | aspect=`{rp.get('aspect_ratio')}` | "
                f"border_bg=`{rp.get('border_bg_hex')}` | dominant=`{rp.get('dominant_colors', [])[:6]}`"
            )
        digest.append("")
    task_p = input_dir / "task.md"
    if task_p.is_file():
        digest += ["## 5. `task.md` 指令", task_p.read_text(encoding="utf-8", errors="replace")[:3500]]
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "style_tokens": style_obj or {
            "font_family": "DejaVu Sans, Arial, sans-serif",
            "primary_color": "#0072B2",
            "secondary_color": "#D55E00",
            "accent_color": "#009E73",
            "stroke_width": "2.0",
            "background": "#FFFFFF",
        },
        "color_remapping": {},
        "term_replacements": term_map,
        "assets_map": assets_map or {},
        "asset_bindings": {},
        "protected_by_file": {},
        "target_svgs": main_svgs,
        "delivered_figures": [],
        "image_requests": [],
        "preserved_scientific_items": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "series-spec.starter.json", starter)
    pal_list = sorted(target_palette) or ["#0072B2", "#D55E00", "#009E73"]
    ref_dim = ""
    ref_bg = "#FFFFFF"
    if rasters and raster_profiles.get(rasters[0]):
        rp0 = raster_profiles[rasters[0]]
        ref_dim = f"{rp0.get('size')} (aspect={rp0.get('aspect_ratio')})"
        ref_bg = str(rp0.get("border_bg_hex") or "#FFFFFF")
    prompt_pack = [
        f"# G01 Anchor-Locked Series Generation & Addition Prompt Pack — `{cid}`",
        "",
        "Use this locked specification whenever generating Panel 2..N or adding/replacing a figure with an AI image model:",
        f"- **Locked Palette Hexes**: `{', '.join(pal_list)}`",
        f"- **Locked Background Hex**: `{ref_bg}`" + (f" | **Reference Size/Aspect**: `{ref_dim}`" if ref_dim else ""),
        f"- **Canonical Font Family**: `{starter['style_tokens'].get('font_family', 'DejaVu Sans, Arial, sans-serif')}`",
        f"- **Designated Reusable Assets (`assets_map`)**: `{json.dumps(assets_map or {}, ensure_ascii=False)[:1200]}`",
        f"- **Mandatory Term Canon (`term_map`, {len(term_map)} entries)**: `{json.dumps(dict(list(term_map.items())[:25]), ensure_ascii=False)}`",
        "",
        "## Reusable Image-Model Prompt Skeleton",
        "```text",
        "STYLE ANCHOR: Match the exact visual style, line weight, flat/shaded rendering texture, typography, white/solid background (" + ref_bg + "), and color palette (" + ", ".join(pal_list[:6]) + ") of the attached Anchor Figure.",
        "REUSABLE OBJECT ASSETS: Reuse the exact icons/object appearances from the attached asset references without redesigning shapes, colors, or counts.",
        "SCIENTIFIC FIDELITY: Preserve every stage order, arrow direction, object count, numeric value, unit case (mW!=MW, mg!=Mg), and label verbatim.",
        "FORBIDDEN DRIFT: Do not alter background tint, aspect ratio, arrow polarity, or introduce off-palette accent colors.",
        "```",
        "",
    ]
    write_text_lf(work_dir / "series-prompt-pack.md", "\n".join(prompt_pack))
    write_early_checkpoint(
        output_dir / "result.json",
        work_dir,
        adapt_result_to_contract({"case_id": cid, "status": "partial"}, case_obj),
    )
    print(f"INIT OK: case_id={cid} svgs={len(svgs)} (main={len(main_svgs)}) rasters={len(rasters)} terms={len(term_map)} engine=v{ENGINE_VERSION}")
    if env_info["resources_yaml_path"]:
        print(f"  resources.yaml: {env_info['resources_yaml_path']}")
    return 0


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for figure-series-style-unifier v{ENGINE_VERSION} (G01).\"\"\"
import argparse, hashlib, json, pathlib, sys

def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the delivery and optionally compare its recorded source files.")
    parser.add_argument("output", nargs="?", type=pathlib.Path, default=pathlib.Path("."))
    parser.add_argument("--input-dir", type=pathlib.Path)
    args = parser.parse_args()
    out = args.output
    errs, checks = [], dict()
    for req in ("result.json", "unified-style-config.json", "assets-mapping.json"):
        if not (out / req).is_file():
            errs.append(f"missing:{{req}}")
    manifest = out / "series-manifest.json"
    if not manifest.is_file():
        errs.append("missing series-manifest.json")
    else:
        proof = json.loads(manifest.read_text(encoding="utf-8"))
        if not proof.get("complete"):
            errs.append("incomplete delivery")
        if args.input_dir is not None:
            root = args.input_dir.resolve()
            if not proof.get("inputs"):
                errs.append("no recorded inputs to compare")
            for name, value in proof.get("inputs", dict()).items():
                item = (root/name).resolve()
                if not item.is_relative_to(root) or not item.is_file() or hashlib.sha256(item.read_bytes()).hexdigest() != value:
                    errs.append("source changed: " + name)
        for folder in proof.get("requested_directories", []):
            actual = {{p.relative_to(out).as_posix() for p in (out/folder).rglob("*") if p.is_file()}}
            if actual.difference(proof.get("outputs", dict())):
                errs.append("unlisted files in directory: " + folder)
        for name, value in proof.get("outputs", dict()).items():
            item = out / name
            if not item.is_file() or hashlib.sha256(item.read_bytes()).hexdigest() != value:
                errs.append("different file: " + name)
    if (out / "assets-mapping.json").is_file():
        checks = json.loads((out / "assets-mapping.json").read_text(encoding="utf-8")).get("output_sha256", dict())
        if not checks:
            errs.append("empty delivery manifest")
        for rel, h in checks.items():
            f = out / rel
            if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != h:
                errs.append("changed:" + rel)
    if (out / "validation.json").is_file() and not json.loads((out / "validation.json").read_text(encoding="utf-8")).get("passed"):
        errs.append("build failed")
    figs = [name for name in checks if pathlib.Path(name).suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".pdf", ".tif", ".tiff", ".webp")]
    if not figs:
        errs.append("no_rendered_series_figures_in_output")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print(f"VERIFY PASS: {{len(figs)}} unified figure(s) + reusable style & asset configs verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def harmonize(raw: str, style: dict[str, Any], colors: dict[str, str], terms: dict[str, str]) -> str:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(raw)
    palette = {_norm_color(k): v for k, v in colors.items()}
    family = style["font_family"]
    size_map = {}
    sizes = style.get("font_size_map")
    if isinstance(sizes, dict):
        for key, value in sizes.items():
            size = str(value).strip()
            if re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)(?:px|pt|em|%)?", size) and _parse_num(size) > 0:
                size_map[str(key).strip().removesuffix("px")] = size

    target_sw = style.get("stroke_width")
    if target_sw is None and isinstance(style.get("geometry"), dict):
        target_sw = style["geometry"].get("stroke_width_px")

    def token(key: str, val: str) -> str:
        if re.search(r"\s*!important\s*$", val, re.I):
            return token(key, re.sub(r"\s*!important\s*$", "", val, flags=re.I)) + " !important"
        if key == "font-family":
            return family
        if key == "font-size":
            return size_map.get(val.strip().removesuffix("px"), val)
        if key in {"fill", "stroke", "stop-color", "color"}:
            return palette.get(_norm_color(val), val)
        if key == "stroke-width" and target_sw is not None and str(target_sw).strip() and re.fullmatch(r"\+?(?:\d+(?:\.\d*)?|\.\d+)(?:px|pt|mm|cm)?", val) and _parse_num(val) > 0:
            return str(target_sw)
        return val

    def css(s: str) -> str:
        return re.sub(
            r"(?<![\w-])(fill|stroke|stop-color|color|font-family|font-size|stroke-width)\s*:\s*([^;}]+)",
            lambda m: m[1] + ":" + token(m[1].lower(), m[2].strip()),
            s, flags=re.I,
        )

    lookup = sorted((re.escape(k) for k in terms if k), key=len, reverse=True)

    def rewrite(label):
        if not lookup:
            return
        slots = []
        def visit(node, group):
            if node.text:
                slots.append((node, "text", node.text, group))
            for child in node:
                tag = child.tag.split("}")[-1]
                if tag in ("tspan", "textPath"):
                    plain = tag == "tspan" and not set(child.attrib).difference({"id"})
                    visit(child, group if plain else child)
                if child.tail:
                    slots.append((child, "tail", child.tail, group))
        visit(label, label)
        text = "".join(s[2] for s in slots)
        pat = "|".join(
            (r"(?<![A-Za-z0-9_])" if k[0].isascii() and k[0].isalnum() else "")
            + k
            + (r"(?![A-Za-z0-9_])" if k[-1].isascii() and k[-1].isalnum() else "")
            for k in lookup
        )
        # Right-to-left updates keep original offsets valid even when corrections change length.
        positions, pos = [], 0
        for _, _, value, _ in slots:
            positions.append(pos)
            pos += len(value)
        from bisect import bisect_right
        for m in reversed(list(re.finditer(pat, text))):
            if re.search(r"\d\s*$", text[:m.start()]) and re.fullmatch(r"[a-zA-Zμµ°%]{1,4}", m[0]):
                continue
            a, b = (bisect_right(positions, n)-1 for n in (m.start(), m.end()-1))
            if any(slots[i][3] is not slots[a][3] for i in range(a+1,b+1)):
                continue
            for i in range(a, b+1):
                node, field, _, _ = slots[i]
                value = getattr(node, field)
                left = value[:m.start()-positions[i]] + terms[m[0]] if i == a else ""
                right = value[m.end()-positions[i]:] if i == b else ""
                setattr(node, field, left + right)

    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "style" and el.text:
            el.text = css(el.text)
        if tag == "text":
            rewrite(el)
            el.set("font-family", family)
        for key, val in list(el.attrib.items()):
            el.set(key, css(val) if key == "style" else token(key, val))
    return ET.tostring(root, encoding="unicode")


def render(svg: str, png: pathlib.Path) -> str:
    """Marker-aware SVG -> PNG renderer with graceful backend cascade."""
    if re.search(r'(?:href\s*=\s*["\x27](?!#|data:)|@import|url\(\s*["\x27]?(?:https?:|file:))', svg, re.I):
        raise ValueError("inline referenced assets first")
    has_markers = bool(re.search(r"<(?:[\w-]+:)?(?:marker|pattern|mask|style|clipPath|image)\b", svg, re.I))

    has_gradients = bool(re.search(r"<(?:[a-zA-Z_]+:)?(?:linearGradient|radialGradient)\b",svg,re.I))
    if has_gradients or has_markers:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                import resvg_py
                data = resvg_py.svg_to_bytes(svg_string=svg,zoom=2)
            if data:
                png.write_bytes(data)
                return "resvg_py"
        except (ImportError,RuntimeError,OSError,TypeError,ValueError):
            pass
    if has_markers or has_gradients:
        rsvg = shutil.which("rsvg-convert")
        if rsvg:
            with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tf:
                tf.write(svg.encode("utf-8"))
                tmp_svg = pathlib.Path(tf.name)
            try:
                p = subprocess.run([rsvg, "-z", "2", "-o", str(png), str(tmp_svg)], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                if p.returncode == 0 and png.is_file() and png.stat().st_size > 0:
                    return "rsvg-convert"
            finally:
                tmp_svg.unlink(missing_ok=True)

    try:
        with contextlib.redirect_stdout(sys.stderr):
            import cairosvg
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png), scale=2)
        return "cairosvg"
    except (ImportError, OSError):
        pass

    with contextlib.redirect_stdout(sys.stderr):
        try:
            import pymupdf as pdf
        except ImportError:
            import fitz as pdf
    with pdf.open(stream=svg.encode("utf-8"), filetype="svg") as doc:
        doc[0].get_pixmap(matrix=pdf.Matrix(2, 2), alpha=True).save(str(png))
    return "pymupdf"


def local_file(root: pathlib.Path, name: str) -> pathlib.Path:
    f = (root / name).resolve()
    if not f.is_relative_to(root.resolve()) or not f.is_file():
        raise ValueError("missing or external file: " + str(name))
    return f


def safe_svg(raw: str) -> ET.Element:
    if re.search(r"<!ENTITY|<!DOCTYPE|@import", raw, re.I):
        raise ValueError("use self-contained SVG")
    root = ET.fromstring(raw)
    for uri in re.findall(r"url\(\s*([^)]*?)\s*\)", raw, flags=re.I):
        if not uri.strip(" '\"").startswith("#"):
            raise ReviewNeeded("Inline external paints and filters before use")
    if root.tag.split("}")[-1] != "svg":
        raise ValueError("SVG root missing")
    for el in root.iter():
        if el.tag.split("}")[-1] in {"script", "foreignObject"}:
            raise ValueError("unsupported active SVG")
        for k, v in el.attrib.items():
            if k.split("}")[-1].lower().startswith("on"):
                raise ValueError("event attributes not supported")
            if k.endswith("href") and not v.startswith(("#", "data:image/png;base64,", "data:image/jpeg;base64,")):
                raise ValueError("inline referenced assets first")
    return root


def _read_icon(asset: pathlib.Path) -> ET.Element:
    """Represent a supplied raster as one proportional SVG image, preserving its file bytes."""
    fmt = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}.get(asset.suffix.lower())
    if not fmt:
        return safe_svg(asset.read_text(encoding="utf-8-sig"))
    import base64, io
    try:
        from PIL import Image
    except ImportError as exc:
        raise ReviewNeeded("Install Pillow to inspect static PNG or JPEG assets") from exc
    original = asset.read_bytes()
    with Image.open(io.BytesIO(original)) as im:
        if im.format != fmt or getattr(im, "n_frames", 1) != 1:
            raise ReviewNeeded("Use one still PNG or JPEG with its matching extension")
        if im.getexif().get(274, 1) != 1 or im.mode == "CMYK":
            raise ReviewNeeded("Confirm image orientation and RGB appearance before binding")
        im.load()
        if im.convert("RGBA").getchannel("A").getextrema()[1] == 0:
            raise ReviewNeeded("The selected image has no visible pixels")
        width, height = map(str, im.size)
    ns = "{http://www.w3.org/2000/svg}"
    root = ET.Element(ns+"svg", viewBox=f"0 0 {width} {height}")
    item = ET.SubElement(root, ns+"image", width=width, height=height, preserveAspectRatio="xMidYMid meet")
    item.set("{http://www.w3.org/1999/xlink}href", "data:image/"+fmt.lower()+";base64,"+
             base64.b64encode(original).decode("ascii"))
    return root


def _resolve_input_asset(root: pathlib.Path, name: str, context_dir: pathlib.Path | None = None) -> tuple[pathlib.Path, str]:
    try:
        p = local_file(root, name)
        return p, _safe_rel(p, root)
    except ValueError:
        pass
    if (
        context_dir is not None
        and isinstance(name, str)
        and name.strip()
        and "\x00" not in name
        and ":" not in name
        and not pathlib.Path(name).is_absolute()
        and ".." not in pathlib.PurePosixPath(name.replace("\\", "/")).parts
    ):
        cand = (context_dir / name).resolve()
        if cand.is_relative_to(root.resolve()) and cand.is_file():
            return cand, _safe_rel(cand, root)
    raise ValueError("missing or external file: " + str(name))


def bind(raw: str, bindings: list[dict[str, Any]], root: pathlib.Path, context_dir: pathlib.Path | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Replace designated icon slots (rect/image, or explicit allow_group_replace g with slot_box)."""
    if re.search(r"<!ENTITY|<!DOCTYPE", raw, re.I):
        raise ValueError("invalid declaration")
    doc = ET.fromstring(raw)
    target_ids = {entry["target_id"] for entry in bindings}
    if len(target_ids) != len(bindings):
        raise ReviewNeeded("Use only one binding per target")
    for item in doc.iter():
        if item.tag.split("}")[-1] == "image" and item.get("id") in target_ids:
            for attr in list(item.attrib):
                if attr.endswith("href"):
                    item.attrib.pop(attr)
    doc = safe_svg(ET.tostring(doc, encoding="unicode"))
    facts: list[dict[str, Any]] = []
    for n, b in enumerate(bindings, 1):
        key = b["target_id"]
        nodes = [(p, c) for p in doc.iter() for c in p if c.get("id") == key]
        if len(nodes) != 1:
            raise ValueError("expected one target: " + key)
        parent, old = nodes[0]
        otag = old.tag.split("}")[-1]
        is_group_slot = otag == "g" and b.get("allow_group_replace") is True
        if is_group_slot:
            if any(ch.tag.split("}")[-1] == "text" for ch in old.iter()):
                raise ValueError("cannot replace group slot containing text labels: " + key)
            sbox = b.get("slot_box") if isinstance(b.get("slot_box"), list) and len(b["slot_box"]) == 4 else _svg_element_bbox(old)
            if not sbox:
                raise ValueError("group slot requires slot_box or measurable child geometry: " + key)
            x, y, w, h = (float(v) for v in sbox)
            slot_rec = [str(v) for v in sbox]
        elif otag in ("circle", "ellipse"):
            sbox = b.get("slot_box") if isinstance(b.get("slot_box"), list) and len(b["slot_box"]) == 4 else _svg_element_bbox(old)
            if not sbox:
                raise ValueError("shape slot has no dimensions: " + key)
            x, y, w, h = (float(v) for v in sbox)
            slot_rec = [str(v) for v in sbox]
        else:
            if otag not in ("rect", "image") or len(old):
                raise ValueError("bind a dedicated image/rect slot only")
            if any(k not in old.attrib for k in ("width", "height")):
                raise ValueError("asset slot has no dimensions")
            x, y, w, h = (float(old.get(k, "0").strip().removesuffix("px")) for k in ("x", "y", "width", "height"))
            slot_rec = [old.get(k, "0") for k in ("x", "y", "width", "height")]

        asset, asset_rel = _resolve_input_asset(root, b["asset"], context_dir=context_dir)
        icon = _read_icon(asset)
        if not icon.get("viewBox"):
            xy = [float(icon.get(k, "0").removesuffix("px")) for k in ("width", "height")]
            if min(xy) <= 0:
                raise ValueError("need asset viewBox")
            icon.set("viewBox", "0 0 %s %s" % tuple(xy))
        scope, prefix = _isolate_icon(icon, doc, n)
        left, top, vw, vh = map(float, icon.get("viewBox").replace(",", " ").split())
        if min(w, h, vw, vh) <= 0:
            raise ValueError("invalid viewport dimensions")
        scale = min(w / vw, h / vh)
        dx = x + (w - vw * scale) / 2 - scale * left
        dy = y + (h - vh * scale) / 2 - scale * top
        ns = doc.tag[:-3]
        wrapper = ET.Element(ns + "g", {"id": key, "data-fit": "xMidYMid meet"})
        for k in ("transform", "clip-path", "opacity"):
            if k in old.attrib:
                wrapper.set(k, old.get(k))
        inner = ET.SubElement(wrapper, ns + "g", {"transform": f"matrix({scale:.10g} 0 0 {scale:.10g} {dx:.10g} {dy:.10g})"})
        icon.tag = ns + "g"
        for k in ("x", "y", "width", "height", "viewBox", "version", "preserveAspectRatio"):
            icon.attrib.pop(k, None)
        inner.append(icon)
        wrapper.tail = old.tail
        pos = list(parent).index(old)
        parent.remove(old)
        parent.insert(pos, wrapper)
        facts.append(dict(target_id=key, asset=asset_rel, sha256=sha256_file(asset), stage=b.get("stage"), slot=slot_rec, prefix=prefix, uniform_scale=scale,
                          placed_bounds=[x + (w - vw * scale)/2, y + (h - vh * scale)/2, vw * scale, vh * scale], scope=scope))
    all_ids = [e.get("id") for e in doc.iter() if e.get("id")]
    if len(all_ids) != len(set(all_ids)):
        raise ValueError("duplicate SVG id")
    _references(doc)
    result = ET.tostring(doc, encoding="unicode")
    if bindings and _mask_artwork(raw, target_ids) != _mask_artwork(result, target_ids):
        raise ReviewNeeded("Check unintended edits outside the selected icon slots")
    return result, facts


def panel_raster(path: pathlib.Path, rules: dict[str, Any]) -> dict[str, Any]:
    """Inspect raster panels for non-blankness, region ink presence, and isolated straight arrow direction."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Missing rendering dependency: " + str(exc.name)) from exc
    with Image.open(path) as im:
        im.load()
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, "white")
        rgb = Image.alpha_composite(bg, rgba).convert("RGB")
    if all(a == b for a, b in rgb.getextrema()):
        raise ValueError("blank image")
    facts: dict[str, Any] = dict(size=list(rgb.size), arrows=[], regions=[])
    if rules.get("size", facts["size"]) != facts["size"]:
        raise ValueError("size mismatch")

    def region(box: list[int]):
        l, t, r, b = box
        if not (0 <= l < r <= rgb.width and 0 <= t < b <= rgb.height):
            raise ValueError("out of bounds region")
        return rgb.crop(box).convert("L")

    for item in rules.get("regions", []):
        tile = region(item["box"])
        share = sum(tile.histogram()[: int(item.get("threshold", 135))]) / (tile.width * tile.height)
        if share < item.get("min_ink", 0.01):
            raise ValueError("insufficient visible ink: " + item["name"])
        facts["regions"].append(dict(name=item["name"], box=item["box"], ink_fraction=share))
    for a in rules.get("arrows", []):
        im_r = region(a["box"])
        if a["direction"] in ("up", "down"):
            im_r = im_r.transpose(Image.Transpose.TRANSPOSE)
        mask = im_r.point(lambda x: 255 if x < a.get("threshold", 100) else 0)
        box = mask.getbbox()
        if box is None:
            raise ValueError("missing arrow")
        mask = mask.crop(box)
        counts = [mask.crop((x, 0, x + 1, mask.height)).histogram()[255] for x in range(mask.width)]
        k = len(counts) // 3
        if k < 3 or not all(counts):
            raise ValueError("disconnected or short arrow")
        lo, hi = max(counts[:k]), max(counts[-k:])
        if max(lo, hi) < 1.6 * min(lo, hi):
            raise ValueError("ambiguous arrowhead")
        direction = (("up", "down") if a["direction"] in ("up", "down") else ("left", "right"))[hi > lo]
        if direction != a["direction"]:
            raise ValueError("arrow direction mismatch at " + str(a["box"]))
        facts["arrows"].append(dict(box=a["box"], direction=direction, peaks=[lo, hi]))
    return facts


def _foreground_swatches(im, profile):
    """Sample frequent foreground colours, excluding near-background and near-identical colours."""
    bg = profile.get("border_bg_rgb") or (255, 255, 255)
    counts = im.convert("RGB").getcolors(maxcolors=im.width * im.height) or []

    def distance(a, b):
        return sum((u - v) ** 2 for u, v in zip(a, b))

    ranked = sorted(
        ((count, rgb) for count, rgb in counts if distance(rgb, bg) > 68**2 and count >= 2),
        key=lambda v: (-(v[0] ** 0.7) * (distance(v[1], bg) ** 0.42), v[1]),
    )
    colors = []
    for _, rgb in ranked:
        if all(distance(rgb, c) > 54**2 for c in colors):
            colors.append(rgb)
        if len(colors) == 3:
            break
    return ["#%02x%02x%02x" % tuple(c) for c in colors]


def render_contact_sheet(raster_paths: list[pathlib.Path], dest: pathlib.Path) -> dict[str, Any] | None:
    """Create a side-by-side contact sheet of all unified series figures for rapid cross-panel visual audit."""
    if not raster_paths:
        return None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    thumbs = []
    resamp = getattr(Image, "Resampling", Image).LANCZOS
    max_w, max_h = 520, 400
    foreground = []
    for p in raster_paths:
        try:
            with Image.open(p) as raw:
                orig_w, orig_h = raw.size
                rgba = raw.convert("RGBA")
                white = Image.new("RGBA", rgba.size, "white")
                rgb = Image.alpha_composite(white, rgba).convert("RGB")
                rgb.thumbnail((max_w, max_h), resample=resamp)
                prof_p = _profile_raster(p)
                swatches = _foreground_swatches(rgb, prof_p)
                bg_hex = str(prof_p.get("border_bg_hex") or "#ffffff")
                foreground.append(dict(file=p.name, swatches=swatches, border_bg_hex=bg_hex))
                thumbs.append((f"{p.name} ({orig_w}x{orig_h}) bg={bg_hex}", rgb, swatches))
        except Exception:
            continue
    if not thumbs:
        return None
    cols = min(3, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    pad, hdr = 12, 26
    cw = max(im.width for _, im, _ in thumbs)
    ch = max(im.height for _, im, _ in thumbs)
    sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows * (ch + hdr + pad) + pad), (245, 247, 250))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for i, (name, im, swatches) in enumerate(thumbs):
        r, c = divmod(i, cols)
        x = pad + c * (cw + pad)
        y = pad + r * (ch + hdr + pad)
        draw.text((x, y + 5), f"{i + 1}. {name}", fill=(15, 23, 42), font=font)
        sx = x + cw - 14
        for hx in reversed(swatches[:3]):
            if sx > x + 160:
                draw.rectangle([sx, y + 4, sx + 12, y + 18], fill=hx, outline=(71, 85, 105), width=1)
                sx -= 16
        sheet.paste(im, (x, y + hdr))
        draw.rectangle([x, y + hdr, x + im.width - 1, y + hdr + im.height - 1], outline=(148, 163, 184), width=1)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return {"contact_sheet": dest.name, "panels": len(thumbs), "size": list(sheet.size), "foreground":foreground}


def panel_check(before: str, after: str, required: list[str], approved=None) -> dict[str, Any]:
    def inspect(xml_str: str):
        doc = safe_svg(xml_str)
        words = ["".join(el.itertext()) for el in doc.iter() if el.tag.split("}")[-1] == "text"]
        routes = [
            (
                el.tag,
                tuple(
                    el.get(k)
                    for k in (
                        "id", "d", "points", "x1", "y1", "x2", "y2", "x", "y",
                        "width", "height", "cx", "cy", "rx", "ry", "r",
                        "marker-end", "marker-start", "transform", "viewBox", "clip-path",
                    )
                ),
            )
            for el in doc.iter()
            if el.tag.split("}")[-1] not in ("title", "desc", "metadata", "style")
        ]
        return words, routes, doc.get("viewBox")

    left, right = safe_svg(before), safe_svg(after)
    refs = _references(right)
    if _route_signature(left) != _route_signature(right):
        raise ReviewNeeded("Review arrow direction, text baselines, visibility and references")
    src, lines, view = inspect(before)
    dst, routes, frame = inspect(after)
    if lines != routes or view != frame or len(src) != len(dst):
        raise ValueError("geometry or label count changed")
    for token in required:
        if not any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(str(token)) + r"(?![A-Za-z0-9_])", v) for v in dst):
            raise ValueError("lost panel text: " + str(token))
    pattern = r"[-+−]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?%?"
    for x, y in zip(src, dst):
        if re.findall(pattern, x) != re.findall(pattern, y):
            raise ValueError("numeric label drift: " + x + " -> " + y)
        # An authorized formula acronym or a variable on the left of '=' is not a physical unit.
        for token, canonical in (approved or {}).items():
            if not isinstance(canonical,str) or canonical not in y:continue
            if re.fullmatch(r"[A-Za-z]+\d+[A-Za-z]+",token) and re.findall(pattern,token)==re.findall(pattern,canonical):
                x=re.sub(r"(?<![\w])"+re.escape(token)+r"(?![\w])",lambda _:canonical,x)
            elif re.fullmatch(r"[A-Za-z]",token) and len(canonical)>2:
                x=re.sub(r"(?<![\w])"+re.escape(token)+r"(?=\s*=)",lambda _:canonical,x)
        units = r"(?<=\d)\s*([μµa-zA-Z°%℃]+(?:/[μµa-zA-Z]+)?)"
        if re.findall(units, x.replace("µ", "μ")) != re.findall(units, y.replace("µ", "μ")):
            raise ValueError("unit or suffix drift")

        def notation(label: str):
            value = label.replace("µ", "μ").replace("−", "-")
            marks = re.findall(r"<=|>=|[<>](?=\s*[-+.0-9])|[≤≥≈±→←⇌↔⇄↑↓]|[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉]+", value)
            tokens = re.findall(
                r"(?<![a-zA-Zμ])(?:[afpnumkMGTμ]?(?:mol|g|m|L|l|s|V|W|A|Pa|Hz|J|N|M|K|Ω)|min|hr|h|°C|℃|%|‰|ppm|ppb)(?![a-zA-Zμ])",
                value,
            )
            return marks, tokens

        if notation(x) != notation(y):
            raise ValueError("scientific symbol or unit changed: " + x + " -> " + y)
    edits = [dict(text_index=i, before=a, after=b) for i, (a,b) in enumerate(zip(src,dst),1) if a!=b]
    return dict(text_nodes=len(src), path_and_line_count=len(lines), viewBox=view, labels=dst,
                label_edits=edits, references=refs)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_p = pathlib.Path(args.case)
    case_obj = read_json_strict(case_p) if case_p.is_file() else {}
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    cid = str(case_obj.get("case_id", spec.get("case_id", "G01_CASE")))

    errors: list[str] = []
    warnings: list[str] = []

    st = spec.get("style_tokens") if isinstance(spec.get("style_tokens"), dict) else {}
    if not st or not st.get("font_family"):
        errors.append("style_tokens must define canonical font_family and visual tokens for reuse.")

    color_map = spec.get("color_remapping") if isinstance(spec.get("color_remapping"), dict) else {}
    term_map = spec.get("term_replacements") if isinstance(spec.get("term_replacements"), dict) else {}
    target_svgs = spec.get("target_svgs") if isinstance(spec.get("target_svgs"), list) else []
    delivered = list(spec.get("delivered_figures") or [])

    import series_delivery as delivery
    idx_path=work_dir/"material-index.json"
    source_terms=read_json_strict(idx_path).get("term_map_detected",{}) if idx_path.is_file() else {}
    approved={k:v for k,v in term_map.items() if source_terms.get(k)==v}
    lock_log,fixes={},[]
    processed_svgs: list[str] = []
    panels: dict[str, Any] = {}
    bindings = spec.get("asset_bindings", {})
    render_backends: dict[str, str] = {}
    for rel in target_svgs:
        try:
            sp = local_file(input_dir, rel)
            raw_svg = sp.read_text(encoding="utf-8-sig")
            selected = bindings.get(rel, [])
            affected = [item.get("target_id") for item in selected]
            if len(affected)!=len(set(affected)):
                errors.append("repeated asset slot: "+rel)
                continue
            raw_svg, facts = bind(raw_svg, selected, input_dir, context_dir=sp.parent)
            raw_svg, corners = delivery.align(raw_svg,st,spec)
            out_svg = harmonize(raw_svg, st, color_map, term_map)
            out_svg, edge = delivery.fit(out_svg) if spec.get("fit_text_edges") else (out_svg,[])
            # Edge correction is opt-in. Reconstruct only its audited top-level text attributes.
            compare = ET.fromstring(raw_svg)
            if edge:
                corrected = ET.fromstring(out_svg)
                for entry in edge:
                    index = entry["index"]
                    if compare[index].tag.split("}")[-1] != "text":
                        raise ReviewNeeded("Unexpected edge-correction target")
                    for attr in ("dy","text-anchor"):
                        if attr in corrected[index].attrib:
                            compare[index].set(attr, corrected[index].get(attr))
            audit = panel_check(ET.tostring(compare, encoding="unicode"), out_svg,
                                spec.get("protected_by_file", {}).get(rel, []),approved)
            prior=["".join(k.itertext()) for k in ET.fromstring(raw_svg).iter() if k.tag.split("}")[-1]=="text"]
            fixes.extend(dict(panel=rel,before=a,after=b) for a,b in zip(prior,audit["labels"]) if a!=b)
            lock_log[rel]=dict(geometry_preserved=True,rect_corners=corners,edge_label_review=edge,
                               comparison="after authorized slot and corner edits",bound_slots=facts)
            panels[rel] = {**audit, "assets": facts, "source_sha256": sha256_file(sp)}
        except Exception as exc:
            errors.append(f"invalid_svg:{rel}:{exc}")
            continue
        out_name = pathlib.Path(rel).name
        if out_name.casefold() in {name.casefold() for name in processed_svgs}:
            errors.append("duplicate_output_basename:" + out_name)
            continue
        write_text_lf(output_dir / out_name, out_svg)
        if spec.get("png_previews", True):
            png = (output_dir / out_name).with_suffix(".png")
            try:
                render_backends[png.name] = render(out_svg, png)
                if render_backends[png.name]=="pymupdf" and re.search(r"<(?:[\w-]+:)?(?:linearGradient|radialGradient|marker|pattern|mask|style|clipPath)\b",out_svg,re.I):
                    warnings.append("Verify CSS, markers and gradient colors in "+png.name+" with resvg-py, CairoSVG or rsvg-convert")
                if png.name not in delivered:
                    delivered.append(png.name)
            except Exception as exc:
                errors.append(f"preview_failed:{rel}:{exc}")
        processed_svgs.append(out_name)
        if out_name not in delivered:
            delivered.append(out_name)

    if "panel_plan" in spec:
        import new_panel
        source = spec["panel_plan"]
        try:
            plan_file = local_file(input_dir, source)
            payload = read_json_strict(plan_file)
            plan = payload["new_panel"] if isinstance(payload,dict) and "new_panel" in payload else payload
            proof, problems = new_panel.compose(plan, st, input_dir, output_dir,
                [*target_svgs, *delivered, "series_contact_sheet.png"], sys.modules[__name__])
            errors.extend(problems)
            if proof:
                proof.update(source=source,source_sha256=sha256_file(plan_file))
                panels[proof["file"]] = proof
                lock_log[proof["file"]] = dict(created_from_plan=True, bound_slots=proof["assets"],
                    edges=proof["edges"], source_sha256=proof["source_sha256"])
                render_backends[proof["preview"]] = proof["backend"]
                processed_svgs.append(proof["file"])
                delivered.extend([proof["file"],proof["preview"]])
            write_json_lf(work_dir/"panel-readback.json",{"plan":source,"issues":problems,"observed":proof})
        except (KeyError, TypeError, ValueError, OSError, RuntimeError, ImportError, AttributeError, ET.ParseError, OverflowError) as exc:
            reason="Review the requested panel and its supplied assets: "+type(exc).__name__
            errors.append(reason)
            write_json_lf(work_dir/"panel-readback.json",{"plan":source,"issues":[reason],"observed":None})

    for rel in set(bindings) - set(target_svgs):
        errors.append("unused binding: " + rel)
    for rel in set(spec.get("protected_by_file", {})) - set(target_svgs):
        errors.append("unchecked panel: " + rel)
    digests: dict[str, str] = {}
    checks = spec.get("raster_checks", {})
    if set(checks) - set(delivered):
        errors.append("raster check without matching figure")
    if len({str(f).casefold() for f in delivered}) != len(delivered):
        errors.append("duplicate deliverable")

    raster_for_sheet: list[pathlib.Path] = []
    for df in delivered:
        try:
            f = local_file(output_dir, df)
            if f.suffix.lower() == ".svg":
                _references(safe_svg(f.read_text(encoding="utf-8-sig")))
            elif f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif"}:
                panels[df] = panel_raster(f, checks.get(df, {}))
                raster_for_sheet.append(f)
            elif f.suffix.lower() == ".pdf":
                with contextlib.redirect_stdout(sys.stderr):
                    try:
                        import pymupdf as pdf
                    except ImportError:
                        import fitz as pdf
                with pdf.open(f) as doc:
                    if not len(doc) or not all(pg.get_contents() for pg in doc):
                        raise ValueError("empty PDF")
            else:
                raise ValueError("not an artwork")
            digests[df] = sha256_file(f)
        except Exception as exc:
            errors.append(f"invalid_figure:{df}:{exc}")
        if not (output_dir / df).is_file():
            errors.append(f"declared_delivered_figure_missing: `{df}`")
    if not delivered:
        errors.append("No unified series figures delivered under /app/output/.")

    # Cross-panel consistency audit across ALL delivered SVGs (including newly authored/replaced panels) + rasters
    all_delivered_svgs = [df for df in digests if df.lower().endswith(".svg")]
    # Auto-render PNG previews for newly authored/replaced delivered SVGs so they appear on the contact sheet
    if spec.get("png_previews", True):
        for sname in all_delivered_svgs:
            if sname not in processed_svgs:
                png = (output_dir / sname).with_suffix(".png")
                key = png.relative_to(output_dir).as_posix()
                if not png.is_file():
                    try:
                        render_backends[key] = render((output_dir / sname).read_text(encoding="utf-8-sig"), png)
                        digests[key] = sha256_file(png)
                        delivered.append(key)
                        raster_for_sheet.append(png)
                    except (ValueError, RuntimeError, ImportError, OSError, ET.ParseError) as exc:
                        warnings.append(f"Review preview of {sname}: {exc}")

    svg_fonts_after: dict[str, list[str]] = {}
    svg_colors_after: dict[str, list[str]] = {}
    off_font_panels: list[str] = []
    off_palette_after: dict[str, list[str]] = {}
    remaining_terms: dict[str, list[str]] = {}
    text_clip_warnings: dict[str, list[dict[str, Any]]] = {}
    allowed_palette = _extract_palette_hexes(st) | {_norm_color(v) for v in color_map.values() if isinstance(v, str)} | {"#ffffff", "#000000"}
    canon_font = str(st.get("font_family") or "").strip()
    for sname in all_delivered_svgs:
        sf = output_dir / sname
        prof = _profile_svg(sf)
        fnts = prof.get("fonts", [])
        cols = prof.get("colors", [])
        svg_fonts_after[sname] = fnts
        svg_colors_after[sname] = cols
        if canon_font and any(f != canon_font for f in fnts):
            off_font_panels.append(sname)
        if len(allowed_palette) > 2:
            off_c = [c for c in cols if c.startswith("#") and c not in allowed_palette]
            if off_c:
                off_palette_after[sname] = off_c
        try:
            root_c = ET.fromstring(sf.read_text(encoding="utf-8-sig"))
            vb_raw = root_c.get("viewBox") or ""
            vb_parts = [float(v) for v in vb_raw.replace(",", " ").split()]
            if len(vb_parts) == 4 and vb_parts[2] > 0:
                vx0, _, vw, _ = vb_parts
                clips_here = []
                for el in root_c.iter():
                    if el.tag.split("}")[-1] != "text" or el.get("transform"):
                        continue
                    txt_c = "".join(el.itertext()).strip()
                    if not txt_c or el.get("x") is None:
                        continue
                    tx = _parse_num(el.get("x"))
                    fs_c = _parse_num(el.get("font-size"), 12.0)
                    if fs_c <= 0:
                        fs_c = 12.0
                    est_w = fs_c * sum(1.0 if ord(ch) > 255 else 0.58 for ch in txt_c)
                    anc = (el.get("text-anchor") or "start").strip().lower()
                    x_left = tx - est_w / 2.0 if anc == "middle" else (tx - est_w if anc == "end" else tx)
                    x_right = x_left + est_w
                    if x_right > vx0 + vw + 2.0 or x_left < vx0 - 2.0:
                        clips_here.append({"text": txt_c[:40], "x": tx, "est_right": round(x_right, 1), "viewbox_right": round(vx0 + vw, 1)})
                if clips_here:
                    text_clip_warnings[sname] = clips_here
        except Exception:
            pass
        if term_map:
            raw_txt = " ".join(prof.get("texts_sample", []))
            try:
                root_s = ET.fromstring(sf.read_text(encoding="utf-8-sig"))
                raw_txt = "\n".join("".join(el.itertext()) for el in root_s.iter() if el.tag.split("}")[-1] == "text")
            except Exception:
                pass
            leaked = [
                k for k in term_map
                if k and any(not (re.search(r"\d[^\S\r\n]*$", raw_txt[:hit.start()]) and
                                  re.fullmatch(r"[a-zA-Zμµ°%]{1,4}", k)) for hit in re.finditer(
                    (r"(?<![A-Za-z0-9_])" if k[0].isascii() and k[0].isalnum() else "")
                    + re.escape(k)
                    + (r"(?![A-Za-z0-9_])" if k[-1].isascii() and k[-1].isalnum() else ""),
                    raw_txt,
                ))
            ]
            if leaked:
                remaining_terms[sname] = leaked

    if off_font_panels:
        warnings.append(f"off_font_panels_detected: {off_font_panels} (expected `{canon_font}`)")
    if off_palette_after:
        warnings.append(f"off_palette_colors_remaining: {off_palette_after}")
    if remaining_terms:
        warnings.append(f"non_canonical_terms_remaining: {remaining_terms}")
    if text_clip_warnings:
        warnings.append(f"svg_text_boundary_clip_risk: {list(text_clip_warnings)}")

    raster_consistency = _raster_series_consistency(raster_for_sheet)
    if raster_consistency.get("aspect_ratio_spread", 0.0) > 0.12:
        warnings.append(f"raster_aspect_ratio_drift: spread={raster_consistency['aspect_ratio_spread']} across {raster_consistency.get('dimensions_by_panel')}")
    if raster_consistency.get("max_bg_rgb_delta", 0) > 20:
        warnings.append(f"raster_background_drift: max_bg_rgb_delta={raster_consistency['max_bg_rgb_delta']} ({raster_consistency.get('border_bg_hex_by_panel')})")

    ref = spec.get("reference_raster") or case_obj.get("reference_raster")
    consistency_audit = {
        "reference_check": _compare_reference(ref, input_dir, output_dir, raster_for_sheet, warnings,
              _extract_palette_hexes(read_json_strict(idx_path).get("style_detected",{}).get("palette",{})) if idx_path.is_file() else ()),
        "canonical_font_family": canon_font,
        "uniform_font_family": len(off_font_panels) == 0,
        "off_font_panels": off_font_panels,
        "svg_fonts_by_panel": svg_fonts_after,
        "svg_colors_by_panel": svg_colors_after,
        "off_palette_colors_by_panel": off_palette_after,
        "remaining_source_terms": remaining_terms,
        "text_clip_warnings": text_clip_warnings,
        "raster_series_consistency": raster_consistency,
        "render_backends": render_backends,
    }
    contact_meta = render_contact_sheet(raster_for_sheet, work_dir / "series_contact_sheet.png")
    if raster_for_sheet and (contact_meta or {}).get("panels") != len(raster_for_sheet):
        warnings.append("Contact sheet is incomplete. Inspect all files in panel-audit.csv.")
    _series_tables(output_dir, panels, [f for f in delivered if f in digests],
        svg_fonts_after, svg_colors_after, off_palette_after, remaining_terms,
        {k:v.get("edge_label_review",[]) for k,v in lock_log.items()}, render_backends, target_svgs)

    labels = []
    for name in all_delivered_svgs:
        if name not in digests:
            continue
        doc = ET.parse(output_dir / name).getroot()
        labels.extend("".join(el.itertext()) for el in doc.iter() if el.tag.split("}")[-1] == "text")
    for item in spec.get("preserved_scientific_items", []) or []:
        value = str(item).strip()
        if not value:
            continue
        if all_delivered_svgs:
            if not any(value in t for t in labels):
                errors.append(f"preserved_scientific_item_lost: {value}")
        else:
            warnings.append(f"Inspect raster label manually: {value}")

    requests = []
    if spec.get("image_requests"):
        requests, issues, notices = delivery.request_review(
            spec["image_requests"], st, ref, input_dir, digests, render_backends,
            write_json_lf, work_dir, sha256_file, output=output_dir)
        errors.extend(issues)
        warnings.extend(notices)
    style_cfg_payload = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "style_tokens": st,
        "raster_checks": checks,
        "color_remapping": color_map,
        "term_replacements": term_map,
        "consistency_audit": consistency_audit,
        "reuse_recipe": {
            "description": "Apply identical style_tokens, color_remapping, term_replacements, and asset_bindings to any newly added or replaced figure.",
            "cli_command": "python3 /skills/weekly-skill/scripts/series_style_engine.py build --spec /app/work/series-spec.json --case /input/case.json --input /input --work /app/work --output /app/output",
        },
    }
    assets_map_payload = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "assets_map": spec.get("assets_map", {}),
        "asset_bindings": bindings,
        "image_requests": requests,
        "panels": panels,
        "contact_sheet": contact_meta,
        "output_sha256": digests,
    }
    write_json_lf(output_dir / "unified-style-config.json", style_cfg_payload)
    write_json_lf(output_dir / "assets-mapping.json", assets_map_payload)
    write_text_lf(output_dir / "verify_series_style.py", _render_verify_script())

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": "completed" if not errors else "partial",
        "delivered_figures": list(digests),
        "style_config": "unified-style-config.json",
        "assets_mapping": "assets-mapping.json",
        "uncertainty": warnings,
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            if k not in base_result:
                base_result[k] = v
    contract = case_obj.get("output_contract", {})
    contract = {**(contract if isinstance(contract, dict) else {}), **extract_contract_schema(case_obj)}
    # Only current writes and inspected, explicitly supplied artwork establish delivery.
    owned = set(digests) | {"result.json", "validation.json", "unified-style-config.json",
            "assets-mapping.json", "panel-audit.csv", "label-changes.csv", "verify_series_style.py"}
    required, pending, unclaimed = [], [], []
    deferred = {"series-manifest.json", "validation.json"}
    entries = contract.get("required_files", [])
    if not isinstance(entries, list):
        errors.append("required_files must be a list")
        entries = []
    for entry in entries:
        if isinstance(entry, dict) and entry.get("required") is False:
            continue
        raw = entry.get("path") if isinstance(entry, dict) else entry
        key = delivery.relative_output(output_dir, raw)
        if not key:
            errors.append("invalid required path: " + str(raw))
            if isinstance(raw, str):
                deferred.add(raw)  # Already rejected. Do not attempt a filesystem lookup.
            continue
        rel = key + ("/" if raw.endswith(("/", "\\")) else "")
        if rel not in required:
            required.append(rel)
        if key in deferred:
            deferred.add(raw)
    try:
        fields = delivery.bundle(output_dir, required, spec, list(digests), lock_log, st, ref, fixes, write_text_lf, owned)
        requested = set(contract.get("required_fields") or []) | set(contract.get("properties") or {})
        base_result.update({k:v for k,v in fields.items() if k in requested})
        if "series_contact_sheet.png" in required and contact_meta:
            shutil.copyfile(work_dir/"series_contact_sheet.png", output_dir/"series_contact_sheet.png")
            owned.add("series_contact_sheet.png")
    except OSError as exc:
        errors.append("review requested attachments: " + str(exc))
    for k, v in contract.items():
        if not isinstance(v, dict) or v.get("type") != "path":
            continue
        rel = delivery.relative_output(output_dir, v.get("value") or base_result.get(k))
        if rel and rel.lower().endswith(".json") and rel.casefold() not in {s.casefold() for s in owned | deferred}:
            data = None
            if any(tok in k.lower() for tok in ("style", "config", "theme", "token")):
                data = style_cfg_payload
            elif any(tok in k.lower() for tok in ("asset", "map", "icon")):
                data = assets_map_payload
            if data is not None:
                try:
                    write_json_lf(output_dir/rel, data)
                    owned.add(rel)
                except OSError as exc:
                    errors.append("review requested alias: " + str(exc))
        if rel in owned or rel == "series-manifest.json":
            base_result[k] = rel
        elif v.get("required", True):
            errors.append("missing contract path: " + k)
    requested_dirs = []
    for rel in required:
        if rel in owned or rel == "series-manifest.json":
            continue
        prefix = rel.rstrip("/") + "/"
        if any(name.startswith(prefix) for name in owned):
            requested_dirs.append(prefix)
            unclaimed.extend(f.relative_to(output_dir).as_posix() for f in (output_dir/rel).rglob("*")
                             if f.is_file() and f.relative_to(output_dir).as_posix() not in owned)
        else:
            pending.append(rel)
    if entries:
        base_result["required_files"] = [rel for rel in required if rel not in pending]
    if pending:
        errors.append("missing requested deliverables: " + ", ".join(pending))
    if unclaimed:
        errors.append("review extra files in requested directory: " + ", ".join(sorted(set(unclaimed))))
    write_json_lf(work_dir / "delivery-gaps.json", {"missing": pending, "unclaimed": sorted(set(unclaimed)),
                  "reference": ref, "assets": spec.get("assets_map", {}), "style": st})
    if errors:
        base_result["status"] = "partial"
        base_result["uncertainty"] = errors + warnings

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    check = validate_harness_contract(output_dir / "result.json", case_p if case_p.is_file() else None, work_dir, pending_files=tuple(deferred))
    if check["errors"]:
        errors.extend(check["errors"])
        base_result["status"] = "partial"
        base_result["uncertainty"] = errors + warnings
        write_json_lf(output_dir / "result.json", adapt_result_to_contract(base_result, case_obj))
    write_json_lf(
        output_dir / "validation.json",
        {"case_id": cid, "engine_version": ENGINE_VERSION, "passed": len(errors) == 0, "status": "PASS" if not errors else "FAIL", "errors": errors, "warnings": warnings},
    )
    outputs = {k:sha256_file(output_dir/k) for k in sorted(owned) if (output_dir/k).is_file()}
    generated = set(processed_svgs) | set(render_backends)
    inputs = {}
    if case_p.is_file() and case_p.resolve().is_relative_to(input_dir.resolve()):
        inputs[case_p.resolve().relative_to(input_dir.resolve()).as_posix()] = sha256_file(case_p)
    if ref:
        try:
            ref_p = local_file(input_dir, str(ref))
            inputs[_safe_rel(ref_p, input_dir)] = sha256_file(ref_p)
        except ValueError:
            pass
    for req_rec in requests:
        for asset_rec in req_rec.get("assets", []) if isinstance(req_rec, dict) else []:
            if isinstance(asset_rec, dict) and asset_rec.get("file") and asset_rec.get("sha256"):
                inputs[asset_rec["file"]] = asset_rec["sha256"]
    for name, audit in panels.items():
        if audit.get("source_sha256"):
            inputs[audit.get("source", name)] = audit["source_sha256"]
            inputs.update({a["asset"]:a["sha256"] for a in audit.get("assets", []) if "asset" in a and "sha256" in a})
    write_json_lf(output_dir / "series-manifest.json", dict(complete=not errors, outputs=outputs, inputs=inputs,
                  requested_directories=sorted(set(requested_dirs)),
                  generated_figures=sorted(set(digests) & generated), declared_figures=sorted(set(digests) - generated),
                  case_id=cid, verification="output hashes plus recorded inputs when --input-dir is supplied", model_review=[q["status"] for q in requests]))
    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} delivered_figures={len(delivered)} contact_sheet={(contact_meta or {}).get('contact_sheet', 'none')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific Figure Series Asset & Style Unification Engine v2.3.0 (G01).")
    sub = parser.add_subparsers(dest="command", required=True)
    p_i = sub.add_parser("init", help="Inventory series SVGs/rasters, SVG palettes/slots, style.json, assets_map.json, terms.csv, and resources.yaml.")
    p_i.add_argument("--case", required=True)
    p_i.add_argument("--input", required=True)
    p_i.add_argument("--work", required=True)
    p_i.add_argument("--output", required=True)
    p_b = sub.add_parser("build", help="Unify series styles/assets/terms, verify scientific preservation, and emit reusable configs + contact sheet.")
    p_b.add_argument("--spec", required=True)
    p_b.add_argument("--case", required=True)
    p_b.add_argument("--input", required=True)
    p_b.add_argument("--work", required=True)
    p_b.add_argument("--output", required=True)
    p_b.add_argument("--strict", action="store_true", help="Exit non-zero if any audit error is present")
    args = parser.parse_args(argv)
    return cmd_init(args) if args.command == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
