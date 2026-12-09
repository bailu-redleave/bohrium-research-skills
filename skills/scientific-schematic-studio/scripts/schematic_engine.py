#!/usr/bin/env python3
"""Deterministic Scientific Schematic & Editable SVG Engine (Python 3.9+ stdlib core).

Supports three source-bound publication modes in one 2-command workflow (init -> build):
  1. schematic : Layered, human-editable vector SVG for mechanisms, biological pathways,
                 experimental workflows, and structural hierarchies — with inline geometric
                 arrowheads/T-bars (zero <marker> renderer bugs), CJK+Latin text wrapping,
                 auto topological/compartment layout, obstacle-detour Bezier routing,
                 Okabe-Ito colorblind-safe palette, and auto-synchronized legend.
  2. svg_edit  : Non-destructive, source-preserving SVG editor (proper xmlns registration,
                 no ns0: prefixes) with before/after element preservation diff.
  3. chart     : Optional source-data publication chart via Matplotlib (svg.fonttype='none'
                 for editable <text>, pdf.fonttype=42, Matplotlib 3.9+ tick_labels compat).

Exports editable .svg + real rendered .pdf and 300-DPI .png via cairosvg / rsvg-convert /
inkscape / resvg / pymupdf cascade, checks blank-image ink ratio, audits activation vs
inhibition polarity against source quotes, verifies unit fidelity, legend bijection,
AABB overlap/clipping, journal line/font rules, and emits runnable reproduce.py.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from collections import Counter, defaultdict, deque
import csv
import html
import io
import json
import math
import pathlib
import re
import shutil
import struct
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (  # noqa: E402
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "4.0.0"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
JOURNAL_PRESETS: dict[str, dict[str, Any]] = {
    "nature_single": {"width_in": 3.5, "height_in": 2.8, "min_font_pt": 6.0},
    "nature_double": {"width_in": 7.2, "height_in": 4.4, "min_font_pt": 7.0},
    "science": {"width_in": 4.75, "height_in": 3.5, "min_font_pt": 6.5},
    "cell": {"width_in": 6.8, "height_in": 4.5, "min_font_pt": 7.0},
    "ieee": {"width_in": 3.5, "height_in": 2.6, "min_font_pt": 7.0},
}

# Okabe-Ito / publication colorblind-safe pastel fills + dark accessible strokes
PALETTE: list[dict[str, str]] = [
    {"name": "blue", "fill": "#DBEAFE", "stroke": "#1E40AF", "text": "#0F172A"},
    {"name": "teal", "fill": "#CCFBF1", "stroke": "#0F766E", "text": "#0F172A"},
    {"name": "amber", "fill": "#FEF3C7", "stroke": "#B45309", "text": "#0F172A"},
    {"name": "sky", "fill": "#E0F2FE", "stroke": "#0369A1", "text": "#0F172A"},
    {"name": "vermilion", "fill": "#FFEDD5", "stroke": "#C2410C", "text": "#0F172A"},
    {"name": "purple", "fill": "#F3E8FF", "stroke": "#6B21A8", "text": "#0F172A"},
    {"name": "slate", "fill": "#F1F5F9", "stroke": "#334155", "text": "#0F172A"},
    {"name": "rose", "fill": "#FFE4E6", "stroke": "#9F1239", "text": "#0F172A"},
]
COMPARTMENT_PALETTE: list[dict[str, str]] = [
    {"fill": "#F8FAFC", "stroke": "#64748B", "header": "#E2E8F0"},
    {"fill": "#EFF6FF", "stroke": "#3B82F6", "header": "#DBEAFE"},
    {"fill": "#F0FDFA", "stroke": "#14B8A6", "header": "#CCFBF1"},
    {"fill": "#FFFBEB", "stroke": "#D97706", "header": "#FEF3C7"},
    {"fill": "#FAF5FF", "stroke": "#9333EA", "header": "#F3E8FF"},
]

RELATION_STYLES: dict[str, dict[str, Any]] = {
    "activate": {"label": "Activation / Promotion", "color": "#0369A1", "width": 2.0, "dash": "", "head": "triangle", "tail": "none"},
    "promote": {"label": "Activation / Promotion", "color": "#0369A1", "width": 2.0, "dash": "", "head": "triangle", "tail": "none"},
    "induce": {"label": "Activation / Induction", "color": "#0369A1", "width": 2.0, "dash": "", "head": "triangle", "tail": "none"},
    "upstream": {"label": "Upstream -> Downstream", "color": "#1E40AF", "width": 2.0, "dash": "", "head": "triangle", "tail": "none"},
    "inhibit": {"label": "Inhibition / Blockade", "color": "#C2410C", "width": 2.2, "dash": "", "head": "tbar", "tail": "none"},
    "repress": {"label": "Repression / Inhibition", "color": "#C2410C", "width": 2.2, "dash": "", "head": "tbar", "tail": "none"},
    "suppress": {"label": "Suppression / Inhibition", "color": "#C2410C", "width": 2.2, "dash": "", "head": "tbar", "tail": "none"},
    "block": {"label": "Blockade / Inhibition", "color": "#C2410C", "width": 2.2, "dash": "", "head": "tbar", "tail": "none"},
    "catalyze": {"label": "Catalysis / Mediation", "color": "#0F766E", "width": 2.0, "dash": "6,3,2,3", "head": "diamond", "tail": "none"},
    "mediate": {"label": "Mediation", "color": "#0F766E", "width": 2.0, "dash": "6,3,2,3", "head": "diamond", "tail": "none"},
    "bind": {"label": "Binding / Interaction", "color": "#6B21A8", "width": 2.0, "dash": "", "head": "circle", "tail": "circle"},
    "interact": {"label": "Physical Interaction", "color": "#6B21A8", "width": 2.0, "dash": "", "head": "circle", "tail": "circle"},
    "transform": {"label": "Transformation / Process", "color": "#1E293B", "width": 2.4, "dash": "", "head": "chevron", "tail": "none"},
    "flow": {"label": "Process / Sequence Flow", "color": "#1E293B", "width": 2.1, "dash": "", "head": "triangle", "tail": "none"},
    "sequence": {"label": "Sequential Step", "color": "#1E293B", "width": 2.1, "dash": "", "head": "triangle", "tail": "none"},
    "bidirectional": {"label": "Bidirectional / Equilibrium", "color": "#334155", "width": 2.0, "dash": "", "head": "triangle", "tail": "triangle"},
    "feedback": {"label": "Feedback Loop", "color": "#B45309", "width": 1.9, "dash": "5,3", "head": "triangle", "tail": "none"},
    "indirect": {"label": "Indirect / Multi-step", "color": "#475569", "width": 1.8, "dash": "6,4", "head": "open_v", "tail": "none"},
    "uncertain": {"label": "Uncertain / Hypothesized", "color": "#64748B", "width": 1.7, "dash": "3,3", "head": "open_v", "tail": "none"},
}

ACTIVATE_RELS = {"activate", "promote", "induce"}
INHIBIT_RELS = {"inhibit", "repress", "suppress", "block"}
ACTIVATE_WORDS_RE = re.compile(r"\b(activat\w*|promot\w*|induc\w*|upregulat\w*|enhanc\w*|stimulat\w*|phosphorylat\w* to activate)\b|(激活|促进|诱导|上调|增强)", re.I)
INHIBIT_WORDS_RE = re.compile(r"\b(inhibit\w*|repress\w*|suppress\w*|block\w*|downregulat\w*|attenuat\w*|antagoniz\w*|degrad\w*|abrogat\w*)\b|(抑制|阻断|下调|拮抗|减弱|降解)", re.I)
UNIT_PAT = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(%|ppm|ppb|mg/m[lL]|mg/[lL]|ug/[lL]|μg/[lL]|ng/m[lL]|mol/[lL]|mM|μM|uM|nM|pM|kPa|MPa|GPa|mV|V|mA|A|nm|μm|um|mm|cm|m|kg|g|mg|μg|ng|h|hr|min|s|ms|°C|K|kDa|bp|kb)\b"
)
HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
DEFAULT_FONT_STACK = "DejaVu Sans, Liberation Sans, Arial, Noto Sans CJK SC, sans-serif"


def _ltag(elem_or_tag: Any) -> str:
    raw = elem_or_tag if isinstance(elem_or_tag, str) else getattr(elem_or_tag, "tag", "")
    s = str(raw or "")
    return s.rsplit("}", 1)[-1].lower() if "}" in s else s.lower()


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _xml_esc(s: Any) -> str:
    return html.escape(str(s or ""), quote=True)


def _norm_hex(c: str) -> str:
    c = c.strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", c):
        return f"#{c[1]*2}{c[2]*2}{c[3]*2}"
    return c


def _is_raw_red(hex_c: str) -> bool:
    hc = _norm_hex(hex_c)
    if not re.fullmatch(r"#[0-9a-f]{6}", hc):
        return False
    r, g, b = int(hc[1:3], 16), int(hc[3:5], 16), int(hc[5:7], 16)
    return r >= 180 and g <= 70 and b <= 70


def _is_raw_green(hex_c: str) -> bool:
    hc = _norm_hex(hex_c)
    if not re.fullmatch(r"#[0-9a-f]{6}", hc):
        return False
    r, g, b = int(hc[1:3], 16), int(hc[3:5], 16), int(hc[5:7], 16)
    return g >= 150 and r <= 80 and b <= 90


def _check_red_green_pair(colors: set[str]) -> bool:
    return any(_is_raw_red(c) for c in colors) and any(_is_raw_green(c) for c in colors)


def _text_visual_width(text: str, font_size: float, bold: bool = False) -> float:
    scale = 1.07 if bold else 1.0
    total = 0.0
    for ch in text:
        ea = unicodedata.east_asian_width(ch)
        if ea in ("W", "F"):
            total += font_size * 0.98
        elif ch in "ilI1.,:;|!'` ":
            total += font_size * 0.34
        elif ch in "mwMW@%":
            total += font_size * 0.80
        elif ch.isupper():
            total += font_size * 0.66
        else:
            total += font_size * 0.55
    return total * scale


def _wrap_label(text: str, max_px: float, font_size: float, bold: bool = False) -> list[str]:
    if not text:
        return [""]
    out: list[str] = []
    for raw_line in str(text).splitlines():
        s = raw_line.strip()
        if not s:
            continue
        if _text_visual_width(s, font_size, bold) <= max_px:
            out.append(s)
            continue
        # Tokenize preserving CJK individual breaks and Latin words
        tokens = re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]|[^\s\u4e00-\u9fff]+|\s+", s)
        cur = ""
        for tok in tokens:
            cand = (cur + tok) if cur else tok.lstrip()
            if _text_visual_width(cand, font_size, bold) <= max_px or not cur.strip():
                cur = cand
            else:
                out.append(cur.rstrip())
                cur = tok.lstrip()
        if cur.strip():
            out.append(cur.rstrip())
    return out or [""]


def _render_centered_text_svg(cx: float, y: float, line: str, font_size: float, fill: str, italic_terms: list[str], bold: bool = False, indent: str = "      ") -> str:
    """Emit centered SVG text safe across MuPDF/CairoSVG/Inkscape (avoids mixed-tspan cursor bug)."""
    fw = ' font-weight="bold"' if bold else ""
    terms = sorted({t for t in italic_terms if t and len(t) >= 2}, key=len, reverse=True)
    if not terms:
        return f'{indent}<text x="{cx:.1f}" y="{y:.1f}" text-anchor="middle" font-size="{font_size:.1f}"{fw} fill="{fill}">{_xml_esc(line)}</text>'
    # Whole line is an italic term (or slash/comma-separated italic terms only)
    pat = re.compile("(" + "|".join(re.escape(t) for t in terms) + ")")
    parts = [p for p in pat.split(line) if p]
    if not any(p in terms for p in parts):
        return f'{indent}<text x="{cx:.1f}" y="{y:.1f}" text-anchor="middle" font-size="{font_size:.1f}"{fw} fill="{fill}">{_xml_esc(line)}</text>'
    if all((p in terms) or re.fullmatch(r"[\s/,;:()\-+·]+", p) for p in parts):
        return f'{indent}<text x="{cx:.1f}" y="{y:.1f}" text-anchor="middle" font-size="{font_size:.1f}"{fw} font-style="italic" fill="{fill}">{_xml_esc(line)}</text>'
    # Mixed plain + italic runs: emit explicit left-anchored sibling <text> with exact measured advances
    widths = [_text_visual_width(p, font_size, bold=bold) + (1.4 if p in terms else 0.0) for p in parts]
    total_w = sum(widths)
    cur_x = cx - total_w / 2.0
    elems = []
    for p, pw in zip(parts, widths):
        if p.strip():
            fi = ' font-style="italic"' if p in terms else ""
            elems.append(f'<text x="{cur_x:.1f}" y="{y:.1f}" text-anchor="start" font-size="{font_size:.1f}"{fw}{fi} fill="{fill}">{_xml_esc(p)}</text>')
        cur_x += pw
    return indent + "".join(elems)


def _read_raster_dims(path: pathlib.Path) -> tuple[int, int] | None:
    try:
        head = path.read_bytes()[:64]
        if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
            w, h = struct.unpack(">II", head[16:24])
            return int(w), int(h)
        if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
            w, h = struct.unpack("<HH", head[6:10])
            return int(w), int(h)
    except Exception:
        pass
    pil = try_import_optional("PIL.Image")
    if pil is not None:
        try:
            with pil.open(path) as im:
                return int(im.width), int(im.height)
        except Exception:
            pass
    return None


def _parse_translate(transform: str) -> tuple[float, float, bool]:
    """Extract cumulative translate(tx, ty) and flag non-trivial rotation/matrix transforms."""
    if not transform:
        return 0.0, 0.0, False
    rotated = bool(re.search(r"\b(?:rotate|skewX|skewY|matrix)\s*\(", transform))
    tx, ty = 0.0, 0.0
    for m in re.finditer(r"translate\(\s*([-+]?[0-9.eE+-]+)(?:[\s,]+([-+]?[0-9.eE+-]+))?\s*\)", transform):
        tx += float(m.group(1))
        if m.group(2) is not None:
            ty += float(m.group(2))
    return tx, ty, rotated


def _audit_svg_text_geometry(root: ET.Element) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Universal SVG <text> AABB overlap and viewBox clipping detector (all modes)."""
    vb_parts = [float(x) for x in re.findall(r"[-+]?[0-9]*\.?[0-9]+", root.attrib.get("viewBox", ""))]
    if len(vb_parts) >= 4:
        vx, vy, vw, vh = vb_parts[0], vb_parts[1], vb_parts[2], vb_parts[3]
    else:
        wm = re.match(r"([0-9.]+)", root.attrib.get("width", ""))
        hm = re.match(r"([0-9.]+)", root.attrib.get("height", ""))
        vx, vy = 0.0, 0.0
        vw = float(wm.group(1)) if wm else 0.0
        vh = float(hm.group(1)) if hm else 0.0

    boxes: list[dict[str, Any]] = []

    def walk(el: ET.Element, ox: float, oy: float, rot: bool, parent_key: int) -> None:
        dx, dy, r_here = _parse_translate(el.attrib.get("transform", ""))
        nx, ny, nrot = ox + dx, oy + dy, rot or r_here
        lt = _ltag(el)
        if lt == "text" and not nrot:
            txt = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
            if txt:
                try:
                    x = float(re.match(r"[-+]?[0-9.]+", el.attrib.get("x", "0")).group(0)) + nx  # type: ignore[union-attr]
                    y = float(re.match(r"[-+]?[0-9.]+", el.attrib.get("y", "0")).group(0)) + ny  # type: ignore[union-attr]
                except Exception:
                    x, y = nx, ny
                style = el.attrib.get("style", "")
                fs_raw = el.attrib.get("font-size", "")
                if not fs_raw and "font-size:" in style:
                    fm = re.search(r"font-size\s*:\s*([0-9.]+)", style)
                    fs_raw = fm.group(1) if fm else ""
                mfs = re.match(r"([0-9.]+)", fs_raw.strip()) if fs_raw else None
                fs = float(mfs.group(1)) if mfs else 11.0
                bold = "bold" in (el.attrib.get("font-weight", "") + style).lower()
                anchor = (el.attrib.get("text-anchor") or "").lower()
                if not anchor and "text-anchor:" in style:
                    am = re.search(r"text-anchor\s*:\s*([a-z]+)", style)
                    anchor = am.group(1).lower() if am else "start"
                tw = _text_visual_width(txt, fs, bold=bold)
                if anchor == "middle":
                    x1, x2 = x - tw / 2.0, x + tw / 2.0
                elif anchor == "end":
                    x1, x2 = x - tw, x
                else:
                    x1, x2 = x, x + tw
                # Baseline y: ascent ~0.82*fs, descent ~0.22*fs
                y1, y2 = y - fs * 0.82, y + fs * 0.22
                boxes.append({"text": txt[:45], "x1": x1, "y1": y1, "x2": x2, "y2": y2, "y_base": y, "parent": parent_key})
        for child in list(el):
            walk(child, nx, ny, nrot, id(el))

    walk(root, 0.0, 0.0, False, id(root))

    clips: list[dict[str, Any]] = []
    if vw > 10 and vh > 10:
        for b in boxes:
            edges = []
            if b["x1"] < vx - 3.0:
                edges.append("left")
            if b["x2"] > vx + vw + 3.0:
                edges.append("right")
            if b["y1"] < vy - 3.0:
                edges.append("top")
            if b["y2"] > vy + vh + 3.0:
                edges.append("bottom")
            if edges:
                clips.append({"text": b["text"], "edges": edges})

    overlaps: list[dict[str, Any]] = []
    # Cap pairwise check for huge plots (>250 labels) to stay sub-50ms
    capped = boxes[:250]
    for i in range(len(capped)):
        a = capped[i]
        for j in range(i + 1, len(capped)):
            b = capped[j]
            ox = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"])
            oy = min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
            if ox > 4.0 and oy > 3.0:
                # Skip intentional sibling inline italic/normal segments on the same baseline
                if a["parent"] == b["parent"] and abs(a["y_base"] - b["y_base"]) <= 1.0 and ox < 6.5:
                    continue
                overlaps.append({"a": a["text"], "b": b["text"], "ox": round(ox, 1), "oy": round(oy, 1)})
                if len(overlaps) >= 12:
                    break
        if len(overlaps) >= 12:
            break
    return overlaps, clips


def _inspect_svg(path: pathlib.Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except Exception as exc:
        return {"file": path.name, "valid_xml": False, "error": str(exc)}
    vb = root.attrib.get("viewBox", "")
    w = root.attrib.get("width", "")
    h = root.attrib.get("height", "")
    layers: list[str] = []
    texts: list[str] = []
    fonts: set[str] = set()
    colors: set[str] = set()
    min_fs: float | None = None
    min_sw: float | None = None
    counts: Counter[str] = Counter()

    for el in root.iter():
        lt = _ltag(el)
        counts[lt] += 1
        eid = el.attrib.get("id", "")
        if lt == "g" and eid:
            layers.append(eid)
        if lt == "text":
            t = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
            if t:
                texts.append(t)
        style = el.attrib.get("style", "")
        for attr in ("fill", "stroke", "stop-color"):
            val = el.attrib.get(attr, "")
            for m in HEX_COLOR_RE.findall(val):
                colors.add(_norm_hex("#" + m))
        for m in HEX_COLOR_RE.findall(style):
            colors.add(_norm_hex("#" + m))
        ff = el.attrib.get("font-family") or ""
        if not ff and "font-family:" in style:
            fm = re.search(r"font-family\s*:\s*([^;]+)", style)
            ff = fm.group(1).strip() if fm else ""
        if ff:
            fonts.add(ff.split(",")[0].strip(" '\""))
        fs_raw = el.attrib.get("font-size") or ""
        if not fs_raw and "font-size:" in style:
            fm = re.search(r"font-size\s*:\s*([0-9.]+)", style)
            fs_raw = fm.group(1) if fm else ""
        if fs_raw:
            nm = re.match(r"([0-9.]+)", fs_raw.strip())
            if nm:
                fv = float(nm.group(1))
                if fv > 0:
                    min_fs = fv if min_fs is None else min(min_fs, fv)
        sw_raw = el.attrib.get("stroke-width") or ""
        if not sw_raw and "stroke-width:" in style:
            sm = re.search(r"stroke-width\s*:\s*([0-9.]+)", style)
            sw_raw = sm.group(1) if sm else ""
        if sw_raw and el.attrib.get("stroke", "none").lower() != "none":
            nm = re.match(r"([0-9.]+)", sw_raw.strip())
            if nm:
                sv = float(nm.group(1))
                if sv > 0:
                    min_sw = sv if min_sw is None else min(min_sw, sv)

    text_overlaps, text_clips = _audit_svg_text_geometry(root)
    return {
        "file": path.name,
        "valid_xml": True,
        "width": w,
        "height": h,
        "viewBox": vb,
        "layer_ids": layers[:40],
        "layer_count": len(layers),
        "text_count": len(texts),
        "texts_preview": texts[:30],
        "fonts": sorted(fonts),
        "colors": sorted(colors)[:40],
        "red_green_warning": _check_red_green_pair(colors),
        "min_font_size_px": min_fs,
        "min_stroke_width_px": min_sw,
        "text_overlaps": text_overlaps,
        "text_clips": text_clips,
        "element_counts": dict(counts.most_common(12)),
    }


def _detect_cjk_fonts() -> list[str]:
    """Probe system CJK fonts via fc-list or Matplotlib font_manager without crashing."""
    found: list[str] = []
    fc = shutil.which("fc-list")
    if fc:
        try:
            p = subprocess.run([fc, ":lang=zh", "family"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10, check=False)
            if p.returncode == 0:
                for line in p.stdout.splitlines():
                    fam = line.split(",")[0].strip()
                    if fam and fam not in found:
                        found.append(fam)
        except Exception:
            pass
    if not found:
        fm = try_import_optional("matplotlib.font_manager")
        if fm is not None:
            try:
                cands = ("Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "SimHei", "Microsoft YaHei", "Source Han Sans SC", "Droid Sans Fallback")
                avail = {f.name for f in fm.fontManager.ttflist}
                for c in cands:
                    if c in avail:
                        found.append(c)
            except Exception:
                pass
    return found[:8]


def _inspect_png_dpi(path: pathlib.Path) -> dict[str, Any]:
    """Read PNG width/height and pHYs DPI metadata via pure stdlib."""
    out: dict[str, Any] = {"valid_png": False, "width_px": None, "height_px": None, "dpi_x": None, "dpi_y": None}
    if not path.is_file():
        return out
    try:
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            return out
        out["valid_png"] = True
        pos = 8
        while pos + 8 <= len(data):
            length = struct.unpack(">I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            chunk = data[pos + 8:pos + 8 + length]
            if ctype == b"IHDR" and len(chunk) >= 8:
                out["width_px"], out["height_px"] = struct.unpack(">II", chunk[:8])
            elif ctype == b"pHYs" and len(chunk) >= 9:
                xppm, yppm, unit = struct.unpack(">IIB", chunk[:9])
                if unit == 1 and xppm > 0 and yppm > 0:
                    out["dpi_x"] = round(xppm * 0.0254, 1)
                    out["dpi_y"] = round(yppm * 0.0254, 1)
            elif ctype == b"IEND":
                break
            pos += 12 + length
    except Exception:
        pass
    return out


def _detect_renderers() -> dict[str, Any]:
    return {
        "cairosvg": try_import_optional("cairosvg") is not None,
        "pymupdf": try_import_pymupdf() is not None,
        "matplotlib": try_import_optional("matplotlib") is not None,
        "pillow": try_import_optional("PIL.Image") is not None,
        "rsvg_convert": shutil.which("rsvg-convert") is not None,
        "inkscape": shutil.which("inkscape") is not None,
        "resvg": shutil.which("resvg") is not None,
        "cjk_fonts": _detect_cjk_fonts(),
    }


def _split_paragraphs(text: str, prefix: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    cur_sec = "ROOT"
    for i, block in enumerate(re.split(r"\n\s*\n", text), start=1):
        b = block.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)", b)
        if hm:
            cur_sec = hm.group(1).strip()[:80]
        out.append({"paragraph_id": f"{prefix}:P{i:03d}", "section": cur_sec, "text": b[:4000]})
    return out


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _audit_png_and_make_quadrants(rgb: Any, qa_quad_path: pathlib.Path | None) -> dict[str, Any]:
    """Detect edge-bleed clipping on rendered PNG and optionally save a 2x2 zoomed QA sheet."""
    w, h = rgb.width, rgb.height
    out: dict[str, Any] = {"border_bleed_edges": [], "qa_quadrants_path": None}
    if w < 16 or h < 16:
        return out
    corners = [rgb.getpixel((0, 0)), rgb.getpixel((w - 1, 0)), rgb.getpixel((0, h - 1)), rgb.getpixel((w - 1, h - 1))]
    bg = tuple(sorted(c[ch] for c in corners)[1] for ch in range(3))

    def _edge_ratio(box: tuple[int, int, int, int]) -> float:
        strip = rgb.crop(box)
        px = list(strip.get_flattened_data()) if hasattr(strip, "get_flattened_data") else list(strip.getdata())
        diff = sum(1 for r, g, b in px if max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) > 30)
        return diff / max(1, len(px))

    rim = max(2, min(4, min(w, h) // 100))
    edge_ratios = {
        "top": _edge_ratio((0, 0, w, rim)),
        "bottom": _edge_ratio((0, h - rim, w, h)),
        "left": _edge_ratio((0, 0, rim, h)),
        "right": _edge_ratio((w - rim, 0, w, h)),
    }
    # Flag partial bleed (>4% and <95% so intentional full-bleed borders do not false-trigger)
    out["border_bleed_edges"] = [e for e, r in edge_ratios.items() if 0.04 < r < 0.95]

    if qa_quad_path is not None and w >= 360 and h >= 240:
        pil = try_import_optional("PIL.Image")
        pil_draw = try_import_optional("PIL.ImageDraw")
        if pil is not None:
            try:
                qa_quad_path.parent.mkdir(parents=True, exist_ok=True)
                ov_x, ov_y = int(w * 0.04), int(h * 0.04)
                mx, my = w // 2, h // 2
                quads = [
                    ("Q1 TL", (0, 0, min(w, mx + ov_x), min(h, my + ov_y))),
                    ("Q2 TR", (max(0, mx - ov_x), 0, w, min(h, my + ov_y))),
                    ("Q3 BL", (0, max(0, my - ov_y), min(w, mx + ov_x), h)),
                    ("Q4 BR", (max(0, mx - ov_x), max(0, my - ov_y), w, h)),
                ]
                cell_w = min(900, max(420, mx + ov_x))
                cell_h = max(240, int(cell_w * ((my + ov_y) / max(1, mx + ov_x))))
                pad = 16
                sheet = pil.new("RGB", (cell_w * 2 + pad * 3, cell_h * 2 + pad * 3), (248, 250, 252))
                draw = pil_draw.Draw(sheet) if pil_draw is not None else None
                for idx, (lbl, box) in enumerate(quads):
                    crop = rgb.crop(box).resize((cell_w, cell_h))
                    gx = pad + (idx % 2) * (cell_w + pad)
                    gy = pad + (idx // 2) * (cell_h + pad)
                    sheet.paste(crop, (gx, gy))
                    if draw is not None:
                        draw.rectangle([gx, gy, gx + cell_w - 1, gy + cell_h - 1], outline=(148, 163, 184), width=2)
                        draw.rectangle([gx + 4, gy + 4, gx + 58, gy + 22], fill=(220, 38, 38))
                        draw.text((gx + 10, gy + 7), lbl, fill=(255, 255, 255))
                sheet.save(qa_quad_path, format="PNG")
                out["qa_quadrants_path"] = str(qa_quad_path)
            except Exception:
                pass
    return out


def _render_svg_to_pdf_and_png(svg_path: pathlib.Path, pdf_path: pathlib.Path, png_path: pathlib.Path, dpi: int = 300, qa_quad_path: pathlib.Path | None = None) -> dict[str, Any]:
    """Export SVG -> vector PDF + high-DPI PNG using best available backend."""
    pdf_backend, png_backend = None, None
    notes: list[str] = []

    cairosvg = try_import_optional("cairosvg")
    if cairosvg is not None:
        try:
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
            if pdf_path.is_file() and pdf_path.stat().st_size > 100:
                pdf_backend = "cairosvg"
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=dpi)
            if png_path.is_file() and png_path.stat().st_size > 100:
                png_backend = "cairosvg"
        except Exception as exc:
            notes.append(f"cairosvg_err:{exc}")

    rsvg = shutil.which("rsvg-convert")
    if rsvg and (not pdf_backend or not png_backend):
        if not pdf_backend:
            p = subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=45, check=False)
            if p.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 100:
                pdf_backend = "rsvg-convert"
        if not png_backend:
            p = subprocess.run([rsvg, "-d", str(dpi), "-p", str(dpi), "-f", "png", "-o", str(png_path), str(svg_path)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=45, check=False)
            if p.returncode == 0 and png_path.is_file() and png_path.stat().st_size > 100:
                png_backend = "rsvg-convert"

    ink = shutil.which("inkscape")
    if ink and (not pdf_backend or not png_backend):
        if not pdf_backend:
            p = subprocess.run([ink, str(svg_path), f"--export-filename={pdf_path}"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
            if p.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 100:
                pdf_backend = "inkscape"
        if not png_backend:
            p = subprocess.run([ink, str(svg_path), f"--export-filename={png_path}", f"--export-dpi={dpi}"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
            if p.returncode == 0 and png_path.is_file() and png_path.stat().st_size > 100:
                png_backend = "inkscape"

    resvg = shutil.which("resvg")
    if resvg and not png_backend:
        p = subprocess.run([resvg, "--dpi", str(dpi), str(svg_path), str(png_path)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=45, check=False)
        if p.returncode == 0 and png_path.is_file() and png_path.stat().st_size > 100:
            png_backend = "resvg"

    fitz_mod = try_import_pymupdf()
    if fitz_mod is not None and (not pdf_backend or not png_backend):
        try:
            sdoc = fitz_mod.open(str(svg_path))
            try:
                pdf_bytes = sdoc.convert_to_pdf()
            finally:
                sdoc.close()
            if not pdf_backend and pdf_bytes:
                pdf_path.write_bytes(pdf_bytes)
                pdf_backend = "pymupdf"
            if not png_backend and pdf_bytes:
                pdoc = fitz_mod.open("pdf", pdf_bytes)
                try:
                    # Clamp scale so ultra-wide canvases stay crisp without OOM
                    page = pdoc[0]
                    scale = dpi / 72.0
                    if max(page.rect.width, page.rect.height) * scale > 4800:
                        scale = 4800.0 / max(1.0, max(page.rect.width, page.rect.height))
                    pix = page.get_pixmap(matrix=fitz_mod.Matrix(scale, scale), alpha=False)
                    pix.save(str(png_path))
                    png_backend = "pymupdf"
                finally:
                    pdoc.close()
        except Exception as exc:
            notes.append(f"pymupdf_err:{exc}")

    # Stamp true target_dpi pHYs metadata via Pillow & inspect non-blank ink ratio
    png_info: dict[str, Any] = {"exists": png_path.is_file(), "backend": png_backend}
    if png_path.is_file():
        pil = try_import_optional("PIL.Image")
        if pil is not None:
            try:
                with pil.open(png_path) as im:
                    rgb = im.convert("RGB")
                    # Stamp exact target DPI metadata so journal DPI audits pass cleanly
                    rgb.save(png_path, format="PNG", dpi=(dpi, dpi))
                    png_info["width_px"] = rgb.width
                    png_info["height_px"] = rgb.height
                    thumb = rgb.resize((min(320, max(1, rgb.width)), min(320, max(1, rgb.height))))
                    px = list(thumb.get_flattened_data()) if hasattr(thumb, "get_flattened_data") else list(thumb.getdata())
                    nonwhite = sum(1 for r, g, b in px if r < 248 or g < 248 or b < 248)
                    png_info["ink_ratio"] = round(nonwhite / max(1, len(px)), 4)
                    png_info["blank_warning"] = png_info["ink_ratio"] < 0.005 or png_info["ink_ratio"] > 0.96
                    qa_res = _audit_png_and_make_quadrants(rgb, qa_quad_path)
                    png_info["border_bleed_edges"] = qa_res["border_bleed_edges"]
                    png_info["qa_quadrants_path"] = qa_res["qa_quadrants_path"]
            except Exception as exc:
                notes.append(f"pil_inspect_err:{exc}")
        dpi_meta = _inspect_png_dpi(png_path)
        png_info["bytes"] = png_path.stat().st_size
        png_info["dpi_x"] = dpi_meta.get("dpi_x")
        png_info["dpi_y"] = dpi_meta.get("dpi_y")
        if png_info.get("width_px") is None and dpi_meta.get("width_px"):
            png_info["width_px"], png_info["height_px"] = dpi_meta["width_px"], dpi_meta["height_px"]

    pdf_info: dict[str, Any] = {"exists": pdf_path.is_file(), "backend": pdf_backend}
    if pdf_path.is_file():
        pdf_info["bytes"] = pdf_path.stat().st_size
        pdf_info["valid_header"] = pdf_path.read_bytes()[:5] == b"%PDF-"

    return {"pdf": pdf_info, "png": png_info, "target_dpi": dpi, "notes": notes}


# ---------------------------------------------------------------------------
# Mode 1: Layered Editable Publication Schematic SVG Builder
# ---------------------------------------------------------------------------

def _auto_tiers(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, int]:
    """Topological Kahn layering fallback when explicit `tier` is absent."""
    nids = [str(n["id"]) for n in nodes]
    explicit = {str(n["id"]): int(n["tier"]) for n in nodes if n.get("tier") is not None}
    if len(explicit) == len(nids):
        return explicit
    adj: dict[str, list[str]] = defaultdict(list)
    indeg = {nid: 0 for nid in nids}
    for e in edges:
        u, v = str(e.get("from") or ""), str(e.get("to") or "")
        if u in indeg and v in indeg and u != v:
            adj[u].append(v)
            indeg[v] += 1
    q = deque([nid for nid in nids if indeg[nid] == 0])
    tier = {nid: explicit.get(nid, 0) for nid in nids}
    visited = set()
    while q:
        u = q.popleft()
        visited.add(u)
        for v in adj[u]:
            if v not in explicit:
                tier[v] = max(tier[v], tier[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for nid in nids:
        if nid in explicit:
            tier[nid] = explicit[nid]
    return tier


def _arrow_head_svg(tip_x: float, tip_y: float, ux: float, uy: float, head_type: str, color: str, sw: float) -> str:
    """Draw exact inline geometric arrowhead / T-bar / diamond / circle (zero <marker> bugs)."""
    px, py = -uy, ux  # perpendicular unit vector
    if head_type == "triangle":
        L, W = max(9.0, sw * 4.6), max(5.2, sw * 2.5)
        bx, by = tip_x - ux * L, tip_y - uy * L
        p1 = f"{bx + px * W:.1f},{by + py * W:.1f}"
        p2 = f"{bx - px * W:.1f},{by - py * W:.1f}"
        return f'<polygon points="{tip_x:.1f},{tip_y:.1f} {p1} {p2}" fill="{color}" stroke="none"/>'
    if head_type == "chevron":
        L, W, notch = max(11.0, sw * 4.8), max(6.0, sw * 2.7), max(3.5, sw * 1.5)
        bx, by = tip_x - ux * L, tip_y - uy * L
        nx, ny = tip_x - ux * (L - notch), tip_y - uy * (L - notch)
        return (
            f'<polygon points="{tip_x:.1f},{tip_y:.1f} {bx+px*W:.1f},{by+py*W:.1f} '
            f'{nx:.1f},{ny:.1f} {bx-px*W:.1f},{by-py*W:.1f}" fill="{color}" stroke="none"/>'
        )
    if head_type == "tbar":
        half = max(7.5, sw * 3.6)
        x1, y1 = tip_x + px * half, tip_y + py * half
        x2, y2 = tip_x - px * half, tip_y - py * half
        return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{sw + 0.9:.1f}" stroke-linecap="round"/>'
    if head_type == "diamond":
        L, W = max(10.0, sw * 4.8), max(5.2, sw * 2.5)
        mx, my = tip_x - ux * (L * 0.5), tip_y - uy * (L * 0.5)
        bx, by = tip_x - ux * L, tip_y - uy * L
        return (
            f'<polygon points="{tip_x:.1f},{tip_y:.1f} {mx+px*W:.1f},{my+py*W:.1f} '
            f'{bx:.1f},{by:.1f} {mx-px*W:.1f},{my-py*W:.1f}" fill="#ffffff" stroke="{color}" stroke-width="{max(1.5, sw):.1f}"/>'
        )
    if head_type == "circle":
        r = max(4.0, sw * 1.9)
        cx, cy = tip_x - ux * r, tip_y - uy * r
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#ffffff" stroke="{color}" stroke-width="{max(1.5, sw):.1f}"/>'
    if head_type == "open_v":
        L, W = max(9.5, sw * 4.8), max(5.5, sw * 2.7)
        bx, by = tip_x - ux * L, tip_y - uy * L
        return (
            f'<polyline points="{bx+px*W:.1f},{by+py*W:.1f} {tip_x:.1f},{tip_y:.1f} {bx-px*W:.1f},{by-py*W:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="{max(1.5, sw):.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    return ""


def _rect_border_point(cx: float, cy: float, w: float, h: float, tx: float, ty: float, pad: float = 2.0) -> tuple[float, float]:
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx + w / 2.0 + pad, cy
    hw, hh = w / 2.0 + pad, h / 2.0 + pad
    sx = hw / abs(dx) if abs(dx) > 1e-6 else float("inf")
    sy = hh / abs(dy) if abs(dy) > 1e-6 else float("inf")
    s = min(sx, sy)
    return cx + dx * s, cy + dy * s


def _seg_hits_box(x1: float, y1: float, x2: float, y2: float, bx: float, by: float, bw: float, bh: float, margin: float = 6.0) -> bool:
    """Fast Liang-Barsky segment vs padded AABB intersection test."""
    xmin, xmax = bx - margin, bx + bw + margin
    ymin, ymax = by - margin, by + bh + margin
    dx, dy = x2 - x1, y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1 - xmin, xmax - x1, y1 - ymin, ymax - y1]
    u1, u2 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if abs(pi) < 1e-9:
            if qi < 0:
                return False
        else:
            t = qi / pi
            if pi < 0:
                u1 = max(u1, t)
            else:
                u2 = min(u2, t)
    return u1 <= u2


def _aabb_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], tol: float = 1.0) -> bool:
    return (a[0] + tol < b[2]) and (a[2] - tol > b[0]) and (a[1] + tol < b[3]) and (a[3] - tol > b[1])


def _node_shape_svg(shape: str, x: float, y: float, w: float, h: float, fill: str, stroke: str, sw: float) -> str:
    sh = (shape or "rounded").lower()
    if sh in ("pill", "stadium"):
        r = min(w, h) / 2.0
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" ry="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"/>'
    if sh in ("ellipse", "oval", "circle"):
        return f'<ellipse cx="{x+w/2:.1f}" cy="{y+h/2:.1f}" rx="{w/2:.1f}" ry="{h/2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"/>'
    if sh == "diamond":
        pts = f"{x+w/2:.1f},{y:.1f} {x+w:.1f},{y+h/2:.1f} {x+w/2:.1f},{y+h:.1f} {x:.1f},{y+h/2:.1f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}" stroke-linejoin="round"/>'
    if sh == "hexagon":
        ins = min(18.0, w * 0.16)
        pts = (
            f"{x+ins:.1f},{y:.1f} {x+w-ins:.1f},{y:.1f} {x+w:.1f},{y+h/2:.1f} "
            f"{x+w-ins:.1f},{y+h:.1f} {x+ins:.1f},{y+h:.1f} {x:.1f},{y+h/2:.1f}"
        )
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}" stroke-linejoin="round"/>'
    if sh == "cylinder":
        ry = min(11.0, h * 0.18)
        d = (
            f"M {x:.1f} {y+ry:.1f} "
            f"L {x:.1f} {y+h-ry:.1f} "
            f"A {w/2:.1f} {ry:.1f} 0 0 0 {x+w:.1f} {y+h-ry:.1f} "
            f"L {x+w:.1f} {y+ry:.1f} Z"
        )
        return (
            f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"/>'
            f'<ellipse cx="{x+w/2:.1f}" cy="{y+ry:.1f}" rx="{w/2:.1f}" ry="{ry:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"/>'
        )
    rx = 2.0 if sh == "rect" else 9.0
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"/>'


def build_schematic_svg(fig_spec: dict[str, Any], svg_path: pathlib.Path) -> dict[str, Any]:
    """Build a publication-grade layered editable SVG schematic & return geometry audit."""
    title = str(fig_spec.get("title") or "")
    subtitle = str(fig_spec.get("subtitle") or "")
    panel_tag = str(fig_spec.get("panel_tag") or "")
    footer_note = str(fig_spec.get("footer_note") or "")
    layout_mode = str(fig_spec.get("layout") or "row_flow").lower()
    font_family = str(fig_spec.get("font_family") or DEFAULT_FONT_STACK)
    italic_terms = [str(t) for t in (fig_spec.get("italic_terms") or []) if t]
    compartments = list(fig_spec.get("compartments") or [])
    nodes = list(fig_spec.get("nodes") or [])
    edges = list(fig_spec.get("edges") or [])
    annotations = list(fig_spec.get("annotations") or [])

    if compartments and layout_mode == "row_flow" and all(n.get("x") is None for n in nodes):
        layout_mode = "compartment_grid"

    # Assign colorblind-safe styles by node category
    cat_styles: dict[str, dict[str, str]] = {}
    custom_cat = fig_spec.get("category_styles") or {}
    pal_i = 0
    for n in nodes:
        cat = str(n.get("category") or "entity").strip()
        if cat not in cat_styles:
            if isinstance(custom_cat.get(cat), dict):
                base = PALETTE[pal_i % len(PALETTE)]
                cat_styles[cat] = {
                    "fill": str(custom_cat[cat].get("fill") or base["fill"]),
                    "stroke": str(custom_cat[cat].get("stroke") or base["stroke"]),
                    "text": str(custom_cat[cat].get("text") or "#0F172A"),
                    "label": str(custom_cat[cat].get("label") or cat),
                }
            else:
                base = PALETTE[pal_i % len(PALETTE)]
                cat_styles[cat] = {**base, "label": cat}
            pal_i += 1

    # Measure & wrap text inside each node
    fs_main = float(fig_spec.get("node_font_size") or 13.0)
    fs_sub = max(9.5, fs_main - 2.5)
    min_nw = float(fig_spec.get("min_node_width") or 146.0)
    max_nw = float(fig_spec.get("max_node_width") or 220.0)
    pad_x, pad_y = 16.0, 11.0

    geom: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n["id"])
        lbl = str(n.get("label") or nid)
        sub = str(n.get("subtitle") or n.get("badge") or "")
        shape = str(n.get("shape") or "rounded").lower()
        target_w = float(n.get("w") or max_nw)
        inner_max = max(84.0, target_w - 2 * pad_x)
        main_lines = _wrap_label(lbl, inner_max, fs_main, bold=True)
        sub_lines = _wrap_label(sub, inner_max, fs_sub, bold=False) if sub else []
        max_lw = max(
            [_text_visual_width(ln, fs_main, True) for ln in main_lines]
            + [_text_visual_width(ln, fs_sub, False) for ln in sub_lines]
            + [60.0]
        )
        w = float(n["w"]) if n.get("w") else max(min_nw, min(max_nw + 30.0, max_lw + 2 * pad_x))
        if shape in ("diamond", "hexagon", "ellipse"):
            w = max(w, max_lw + 42.0)
        line_h_m = fs_main * 1.32
        line_h_s = fs_sub * 1.28
        content_h = len(main_lines) * line_h_m + (len(sub_lines) * line_h_s + 4.0 if sub_lines else 0.0)
        h = float(n["h"]) if n.get("h") else max(52.0, content_h + 2 * pad_y)
        if shape == "diamond":
            h = max(h * 1.38, 74.0)
        elif shape == "cylinder":
            h = max(h + 14.0, 64.0)
        cat = str(n.get("category") or "entity").strip()
        st = dict(cat_styles[cat])
        if n.get("fill"):
            st["fill"] = str(n["fill"])
        if n.get("stroke"):
            st["stroke"] = str(n["stroke"])
        geom[nid] = {
            "node": n, "id": nid, "category": cat, "shape": shape, "style": st,
            "main_lines": main_lines, "sub_lines": sub_lines, "w": w, "h": h,
            "x": float(n["x"]) if n.get("x") is not None else 0.0,
            "y": float(n["y"]) if n.get("y") is not None else 0.0,
        }

    # Layout positioning
    margin_x = 46.0
    header_h = 34.0 + (28.0 if title else 0.0) + (20.0 if subtitle else 0.0)
    gap_x = float(fig_spec.get("gap_x") or 74.0)
    gap_y = float(fig_spec.get("gap_y") or 38.0)
    comp_boxes: list[dict[str, Any]] = []

    if layout_mode == "explicit" and all(n.get("x") is not None and n.get("y") is not None for n in nodes):
        pass
    elif layout_mode == "compartment_grid" and compartments:
        orient = str(fig_spec.get("compartment_orientation") or "horizontal").lower()
        comp_order = [str(c["id"]) for c in compartments]
        comp_map = {str(c["id"]): c for c in compartments}
        members: dict[str, list[str]] = defaultdict(list)
        unassigned: list[str] = []
        for n in nodes:
            cid = str(n.get("compartment") or "")
            if cid in comp_map:
                members[cid].append(str(n["id"]))
            else:
                unassigned.append(str(n["id"]))
        if unassigned:
            comp_order.append("_other")
            comp_map["_other"] = {"id": "_other", "label": "Additional / Unassigned"}
            members["_other"] = unassigned

        cpad_x, cpad_top, cpad_bot, c_gap = 28.0, 62.0, 26.0, 64.0
        tiers = _auto_tiers(nodes, edges)
        if orient == "vertical":
            cur_y = header_h + 14.0
            max_cw = 320.0
            prelim = []
            for ci, cid in enumerate(comp_order):
                mids = members[cid]
                row_w = sum(geom[m]["w"] for m in mids) + max(0, len(mids) - 1) * (gap_x * 0.72)
                row_h = max((geom[m]["h"] for m in mids), default=54.0)
                cw = row_w + 2 * cpad_x
                ch = row_h + cpad_top + cpad_bot
                max_cw = max(max_cw, cw)
                prelim.append((ci, cid, mids, ch))
            for ci, cid, mids, ch in prelim:
                cdef = comp_map[cid]
                cpal = COMPARTMENT_PALETTE[ci % len(COMPARTMENT_PALETTE)]
                comp_boxes.append({
                    "id": cid, "label": str(cdef.get("label") or cid),
                    "x": margin_x, "y": cur_y, "w": max_cw, "h": ch,
                    "fill": str(cdef.get("fill") or cpal["fill"]),
                    "stroke": str(cdef.get("stroke") or cpal["stroke"]),
                    "header": str(cdef.get("header") or cpal["header"]),
                    "dashed": bool(cdef.get("dashed", True)),
                })
                total_nw = sum(geom[m]["w"] for m in mids) + max(0, len(mids) - 1) * (gap_x * 0.72)
                sx = margin_x + (max_cw - total_nw) / 2.0
                for m in sorted(mids, key=lambda k: (tiers.get(k, 0), k)):
                    g = geom[m]
                    g["x"] = sx
                    g["y"] = cur_y + cpad_top + (ch - cpad_top - cpad_bot - g["h"]) / 2.0
                    sx += g["w"] + gap_x * 0.72
                cur_y += ch + c_gap
        else:
            # Horizontal swimlane columns (left -> right compartments; inside each, group by tier or stack vertically)
            cur_x = margin_x
            max_ch = 180.0
            col_specs = []
            for ci, cid in enumerate(comp_order):
                mids = members[cid]
                sub_tiers: dict[int, list[str]] = defaultdict(list)
                for m in mids:
                    sub_tiers[tiers.get(m, 0)].append(m)
                st_keys = sorted(sub_tiers)
                # Keep compact <= 2 internal columns unless explicit tiers differ
                if len(st_keys) > 3:
                    col_w = max((geom[m]["w"] for m in mids), default=150.0)
                    col_h = sum(geom[m]["h"] for m in mids) + max(0, len(mids) - 1) * gap_y
                    col_specs.append((ci, cid, [mids], col_w + 2 * cpad_x, col_h + cpad_top + cpad_bot))
                else:
                    cols = [sub_tiers[k] for k in st_keys] if st_keys else [[]]
                    col_widths = [max((geom[m]["w"] for m in c), default=140.0) for c in cols]
                    cw = sum(col_widths) + max(0, len(cols) - 1) * (gap_x * 0.7) + 2 * cpad_x
                    ch = max((sum(geom[m]["h"] for m in c) + max(0, len(c) - 1) * gap_y for c in cols), default=60.0) + cpad_top + cpad_bot
                    col_specs.append((ci, cid, cols, cw, ch))
                max_ch = max(max_ch, col_specs[-1][4])
            for ci, cid, cols, cw, _ in col_specs:
                cdef = comp_map[cid]
                cpal = COMPARTMENT_PALETTE[ci % len(COMPARTMENT_PALETTE)]
                comp_boxes.append({
                    "id": cid, "label": str(cdef.get("label") or cid),
                    "x": cur_x, "y": header_h + 12.0, "w": cw, "h": max_ch,
                    "fill": str(cdef.get("fill") or cpal["fill"]),
                    "stroke": str(cdef.get("stroke") or cpal["stroke"]),
                    "header": str(cdef.get("header") or cpal["header"]),
                    "dashed": bool(cdef.get("dashed", True)),
                })
                sx = cur_x + cpad_x
                inner_h = max_ch - cpad_top - cpad_bot
                for c in cols:
                    col_w = max((geom[m]["w"] for m in c), default=140.0)
                    tot_h = sum(geom[m]["h"] for m in c) + max(0, len(c) - 1) * gap_y
                    sy = header_h + 12.0 + cpad_top + (inner_h - tot_h) / 2.0
                    for m in c:
                        g = geom[m]
                        g["x"] = sx + (col_w - g["w"]) / 2.0
                        g["y"] = sy
                        sy += g["h"] + gap_y
                    sx += col_w + gap_x * 0.7
                cur_x += cw + c_gap
    elif layout_mode == "top_down":
        tiers = _auto_tiers(nodes, edges)
        by_t: dict[int, list[str]] = defaultdict(list)
        for n in nodes:
            by_t[tiers.get(str(n["id"]), 0)].append(str(n["id"]))
        row_widths = {t: sum(geom[m]["w"] for m in mids) + max(0, len(mids) - 1) * gap_x for t, mids in by_t.items()}
        max_rw = max(row_widths.values(), default=300.0)
        cur_y = header_h + 18.0
        for t in sorted(by_t):
            mids = by_t[t]
            rw = row_widths[t]
            rh = max((geom[m]["h"] for m in mids), default=54.0)
            sx = margin_x + (max_rw - rw) / 2.0
            for m in mids:
                g = geom[m]
                g["x"] = sx
                g["y"] = cur_y + (rh - g["h"]) / 2.0
                sx += g["w"] + gap_x
            cur_y += rh + max(56.0, gap_y * 1.4)
    else:
        # row_flow: left-to-right tiers
        tiers = _auto_tiers(nodes, edges)
        by_t = defaultdict(list)
        for n in nodes:
            by_t[tiers.get(str(n["id"]), 0)].append(str(n["id"]))
        col_heights = {t: sum(geom[m]["h"] for m in mids) + max(0, len(mids) - 1) * gap_y for t, mids in by_t.items()}
        max_ch = max(col_heights.values(), default=120.0)
        cur_x = margin_x
        for t in sorted(by_t):
            mids = by_t[t]
            cw = max((geom[m]["w"] for m in mids), default=150.0)
            ch = col_heights[t]
            sy = header_h + 18.0 + (max_ch - ch) / 2.0
            for m in mids:
                g = geom[m]
                g["x"] = cur_x + (cw - g["w"]) / 2.0
                g["y"] = sy
                sy += g["h"] + gap_y
            cur_x += cw + gap_x

    # Optional gentle AABB collision nudge for explicit layouts
    if fig_spec.get("auto_nudge", True) and len(nodes) > 1:
        ids_sorted = sorted(geom.keys(), key=lambda k: (geom[k]["y"], geom[k]["x"]))
        for _ in range(12):
            moved = False
            for i in range(len(ids_sorted)):
                a = geom[ids_sorted[i]]
                ba = (a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"])
                for j in range(i + 1, len(ids_sorted)):
                    b = geom[ids_sorted[j]]
                    bb = (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"])
                    if _aabb_overlap(ba, bb, tol=-6.0):
                        b["y"] = a["y"] + a["h"] + 16.0
                        moved = True
            if not moved:
                break

    # Compute content bounding box
    all_x2 = [g["x"] + g["w"] for g in geom.values()] + [c["x"] + c["w"] for c in comp_boxes] + [520.0]
    all_y2 = [g["y"] + g["h"] for g in geom.values()] + [c["y"] + c["h"] for c in comp_boxes] + [220.0]
    content_w = max(all_x2) + margin_x
    content_h = max(all_y2) + 34.0

    # Prepare auto-synchronized legend items (strict bijection to drawn entities/edges)
    used_rels: list[str] = []
    for e in edges:
        rl = str(e.get("relation") or "flow").lower()
        if rl not in used_rels:
            used_rels.append(rl)
    show_legend = bool(fig_spec.get("show_legend", True)) and (len(cat_styles) > 0 or len(used_rels) > 0)
    legend_h = 0.0
    legend_rows: list[list[dict[str, Any]]] = []
    if show_legend:
        leg_items: list[dict[str, Any]] = []
        for cat, st in cat_styles.items():
            leg_items.append({"kind": "node", "key": cat, "label": st["label"], "fill": st["fill"], "stroke": st["stroke"]})
        for rl in used_rels:
            rst = RELATION_STYLES.get(rl, RELATION_STYLES["flow"])
            leg_items.append({"kind": "edge", "key": rl, "label": rst["label"], "style": rst})
        usable_w = max(560.0, content_w - 2 * margin_x)
        cur_row: list[dict[str, Any]] = []
        cur_rw = 0.0
        for it in leg_items:
            iw = _text_visual_width(it["label"], 10.5) + 52.0
            if cur_row and cur_rw + iw > usable_w:
                legend_rows.append(cur_row)
                cur_row = [it]
                cur_rw = iw
            else:
                cur_row.append(it)
                cur_rw += iw
        if cur_row:
            legend_rows.append(cur_row)
        legend_h = 30.0 + len(legend_rows) * 24.0

    footer_h = 26.0 if footer_note else 10.0
    canvas_w = max(float(fig_spec.get("width") or 0), content_w, 680.0)
    canvas_h = max(float(fig_spec.get("height") or 0), content_h + legend_h + footer_h + 14.0, 320.0)

    # Track pair multiplicity for smooth parallel/reciprocal Bezier offsetting
    pair_edges: dict[tuple[str, str], list[int]] = defaultdict(list)
    for ei, e in enumerate(edges):
        u, v = str(e.get("from") or ""), str(e.get("to") or "")
        key = (min(u, v), max(u, v))
        pair_edges[key].append(ei)

    svg_parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" width="{canvas_w:.0f}" height="{canvas_h:.0f}" viewBox="0 0 {canvas_w:.0f} {canvas_h:.0f}" font-family="{_xml_esc(font_family)}">',
        f'  <title>{_xml_esc(title or fig_spec.get("id") or "Scientific Schematic")}</title>',
        '  <g id="layer-background">',
        f'    <rect x="0" y="0" width="{canvas_w:.0f}" height="{canvas_h:.0f}" fill="#FFFFFF"/>',
        '  </g>',
    ]

    # Header / Title & Panel Tag
    svg_parts.append('  <g id="layer-title">')
    if panel_tag:
        svg_parts.append(f'    <text x="18" y="34" font-size="22" font-weight="bold" fill="#0F172A">{_xml_esc(panel_tag)}</text>')
    if title:
        svg_parts.append(_render_centered_text_svg(canvas_w / 2.0, 34.0, title, 18.0, "#0F172A", italic_terms, bold=True, indent="    "))
    if subtitle:
        svg_parts.append(_render_centered_text_svg(canvas_w / 2.0, 54.0, subtitle, 11.5, "#475569", italic_terms, bold=False, indent="    "))
    svg_parts.append('  </g>')

    # Compartments layer
    svg_parts.append('  <g id="layer-compartments">')
    for cb in comp_boxes:
        dash = ' stroke-dasharray="6,4"' if cb["dashed"] else ""
        bx, by, bw, bh, br = cb["x"], cb["y"], cb["w"], cb["h"], 12.0
        hdr_d = f"M {bx:.1f} {by+br:.1f} Q {bx:.1f} {by:.1f} {bx+br:.1f} {by:.1f} L {bx+bw-br:.1f} {by:.1f} Q {bx+bw:.1f} {by:.1f} {bx+bw:.1f} {by+br:.1f} L {bx+bw:.1f} {by+28:.1f} L {bx:.1f} {by+28:.1f} Z"
        svg_parts.append(f'    <g class="compartment" id="comp-{_xml_esc(cb["id"])}">')
        svg_parts.append(f'      <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="12" fill="{cb["fill"]}" stroke="{cb["stroke"]}" stroke-width="1.4"{dash}/>')
        svg_parts.append(f'      <path d="{hdr_d}" fill="{cb["header"]}" stroke="{cb["stroke"]}" stroke-width="1.0"/>')
        svg_parts.append(_render_centered_text_svg(bx + bw / 2.0, by + 19.0, cb["label"], 12.0, "#1E293B", italic_terms, bold=True, indent="      "))
        svg_parts.append('    </g>')
    svg_parts.append('  </g>')

    # Edges & Edge Labels layers
    edge_svg: list[str] = ['  <g id="layer-edges">']
    elabel_svg: list[str] = ['  <g id="layer-edge-labels">']
    elabel_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    drawn_colors: set[str] = set()

    for ei, e in enumerate(edges):
        eid = str(e.get("id") or f"E{ei+1:02d}")
        u, v = str(e.get("from") or ""), str(e.get("to") or "")
        if u not in geom or v not in geom:
            continue
        gu, gv = geom[u], geom[v]
        rel = str(e.get("relation") or "flow").lower()
        rst = dict(RELATION_STYLES.get(rel, RELATION_STYLES["flow"]))
        color = str(e.get("color") or rst["color"])
        sw = float(e.get("stroke_width") or rst["width"])
        dash = str(e.get("dash") if e.get("dash") is not None else rst["dash"])
        head = str(e.get("head") or rst["head"])
        tail = str(e.get("tail") or rst["tail"])
        drawn_colors.add(_norm_hex(color))
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        src_tag = _xml_esc(str((e.get("source_ref") or {}).get("source_id") if isinstance(e.get("source_ref"), dict) else (e.get("source_ref") or "")))

        if u == v:
            # Self-loop above top edge of node
            lx1, ly1 = gu["x"] + gu["w"] * 0.30, gu["y"] - 2.0
            lx2, ly2 = gu["x"] + gu["w"] * 0.70, gu["y"] - 2.0
            cy_loop = gu["y"] - 36.0
            edge_svg.append(f'    <g class="edge" id="edge-{_xml_esc(eid)}" data-from="{_xml_esc(u)}" data-to="{_xml_esc(v)}" data-relation="{_xml_esc(rel)}" data-source="{src_tag}">')
            edge_svg.append(f'      <path d="M {lx1:.1f} {ly1:.1f} C {lx1-10:.1f} {cy_loop:.1f}, {lx2+10:.1f} {cy_loop:.1f}, {lx2:.1f} {ly2:.1f}" fill="none" stroke="{color}" stroke-width="{sw:.1f}"{dash_attr}/>')
            edge_svg.append("      " + _arrow_head_svg(lx2, ly2, 0.0, 1.0, head, color, sw))
            edge_svg.append('    </g>')
            continue

        cux, cuy = gu["x"] + gu["w"] / 2.0, gu["y"] + gu["h"] / 2.0
        cvx, cvy = gv["x"] + gv["w"] / 2.0, gv["y"] + gv["h"] / 2.0
        dx, dy = cvx - cux, cvy - cuy
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        px, py = -uy, ux

        # Parallel/reciprocal offset
        pkey = (min(u, v), max(u, v))
        group_idx = pair_edges[pkey].index(ei)
        group_n = len(pair_edges[pkey])
        curve_off = 0.0
        if group_n > 1:
            slot = group_idx - (group_n - 1) / 2.0
            sign = 1.0 if u < v else -1.0
            curve_off = slot * 40.0 * sign
        else:
            # Check intermediate node obstacle along straight chord
            sx0, sy0 = _rect_border_point(cux, cuy, gu["w"], gu["h"], cvx, cvy)
            ex0, ey0 = _rect_border_point(cvx, cvy, gv["w"], gv["h"], cux, cuy)
            hits = [
                oid for oid, og in geom.items()
                if oid not in (u, v) and _seg_hits_box(sx0, sy0, ex0, ey0, og["x"], og["y"], og["w"], og["h"], margin=8.0)
            ]
            if hits:
                curve_off = -max(56.0, min(110.0, dist * 0.24))

        if abs(curve_off) < 1.0:
            sx, sy = _rect_border_point(cux, cuy, gu["w"], gu["h"], cvx, cvy, pad=2.0)
            ex, ey = _rect_border_point(cvx, cvy, gv["w"], gv["h"], cux, cuy, pad=2.0)
            # Pull line end slightly back so filled arrowhead tip sits flush
            pull = 7.0 if head in ("triangle", "chevron") else (0.0 if head == "tbar" else 4.0)
            pull_t = 7.0 if tail in ("triangle", "chevron") else (4.0 if tail == "circle" else 0.0)
            lx1, ly1 = sx + ux * pull_t, sy + uy * pull_t
            lx2, ly2 = ex - ux * pull, ey - uy * pull
            path_d = f"M {lx1:.1f} {ly1:.1f} L {lx2:.1f} {ly2:.1f}"
            h_ux, h_uy = ux, uy
            t_ux, t_uy = -ux, -uy
            mid_x, mid_y = (sx + ex) / 2.0, (sy + ey) / 2.0 - 9.0
        else:
            ctrl_x = (cux + cvx) / 2.0 + px * curve_off
            ctrl_y = (cuy + cvy) / 2.0 + py * curve_off
            sx, sy = _rect_border_point(cux, cuy, gu["w"], gu["h"], ctrl_x, ctrl_y, pad=2.0)
            ex, ey = _rect_border_point(cvx, cvy, gv["w"], gv["h"], ctrl_x, ctrl_y, pad=2.0)
            # Tangent at end (t=1) is proportional to (ex - ctrl_x, ey - ctrl_y)
            hdx, hdy = ex - ctrl_x, ey - ctrl_y
            hl = math.hypot(hdx, hdy) or 1.0
            h_ux, h_uy = hdx / hl, hdy / hl
            tdx, tdy = sx - ctrl_x, sy - ctrl_y
            tl = math.hypot(tdx, tdy) or 1.0
            t_ux, t_uy = tdx / tl, tdy / tl
            pull = 6.5 if head in ("triangle", "chevron") else (0.0 if head == "tbar" else 3.5)
            lx2, ly2 = ex - h_ux * pull, ey - h_uy * pull
            path_d = f"M {sx:.1f} {sy:.1f} Q {ctrl_x:.1f} {ctrl_y:.1f} {lx2:.1f} {ly2:.1f}"
            # Quadratic Bezier midpoint at t=0.5
            mid_x = 0.25 * sx + 0.5 * ctrl_x + 0.25 * ex
            mid_y = 0.25 * sy + 0.5 * ctrl_y + 0.25 * ey

        edge_svg.append(f'    <g class="edge" id="edge-{_xml_esc(eid)}" data-from="{_xml_esc(u)}" data-to="{_xml_esc(v)}" data-relation="{_xml_esc(rel)}" data-source="{src_tag}">')
        edge_svg.append(f'      <path d="{path_d}" fill="none" stroke="{color}" stroke-width="{sw:.1f}" stroke-linecap="round"{dash_attr}/>')
        if head != "none":
            edge_svg.append("      " + _arrow_head_svg(ex, ey, h_ux, h_uy, head, color, sw))
        if tail != "none":
            edge_svg.append("      " + _arrow_head_svg(sx, sy, t_ux, t_uy, tail, color, sw))
        edge_svg.append('    </g>')

        elbl = str(e.get("label") or ("?" if rel == "uncertain" else "")).strip()
        if elbl:
            fs_e = 10.0
            ew = _text_visual_width(elbl, fs_e) + 10.0
            eh = 16.0
            # Gentle vertical dodge if colliding with a prior edge label
            for _ in range(4):
                cand = (mid_x - ew / 2, mid_y - eh / 2, mid_x + ew / 2, mid_y + eh / 2)
                if any(_aabb_overlap(cand, prev_b, tol=0.5) for _, prev_b in elabel_boxes):
                    mid_y -= 17.0
                else:
                    break
            elabel_boxes.append((eid, (mid_x - ew / 2, mid_y - eh / 2, mid_x + ew / 2, mid_y + eh / 2)))
            elabel_svg.append(f'    <g class="edge-label" id="elabel-{_xml_esc(eid)}">')
            elabel_svg.append(f'      <rect x="{mid_x-ew/2:.1f}" y="{mid_y-eh/2:.1f}" width="{ew:.1f}" height="{eh:.1f}" rx="4" fill="#FFFFFF" fill-opacity="0.93" stroke="{color}" stroke-width="0.6"/>')
            elabel_svg.append(f'      <text x="{mid_x:.1f}" y="{mid_y+3.5:.1f}" text-anchor="middle" font-size="{fs_e:.1f}" fill="{color}">{_xml_esc(elbl)}</text>')
            elabel_svg.append('    </g>')

    edge_svg.append('  </g>')
    elabel_svg.append('  </g>')
    svg_parts.extend(edge_svg)

    # Nodes layer (drawn above edges for crisp edges entering perimeter)
    svg_parts.append('  <g id="layer-nodes">')
    for nid, g in geom.items():
        st = g["style"]
        drawn_colors.add(_norm_hex(st["fill"]))
        drawn_colors.add(_norm_hex(st["stroke"]))
        n_obj = g["node"]
        src_tag = _xml_esc(str((n_obj.get("source_ref") or {}).get("source_id") if isinstance(n_obj.get("source_ref"), dict) else (n_obj.get("source_ref") or "")))
        sw_n = float(n_obj.get("stroke_width") or 1.8)
        svg_parts.append(f'    <g class="node" id="node-{_xml_esc(nid)}" data-category="{_xml_esc(g["category"])}" data-source="{src_tag}">')
        svg_parts.append("      " + _node_shape_svg(g["shape"], g["x"], g["y"], g["w"], g["h"], st["fill"], st["stroke"], sw_n))
        ml, sl = g["main_lines"], g["sub_lines"]
        lhm, lhs = fs_main * 1.32, fs_sub * 1.28
        tot_th = len(ml) * lhm + (len(sl) * lhs + 4.0 if sl else 0.0)
        y_off = 5.0 if g["shape"] == "cylinder" else 0.0
        ty = g["y"] + (g["h"] - tot_th) / 2.0 + fs_main * 0.88 + y_off
        cx = g["x"] + g["w"] / 2.0
        for ln in ml:
            svg_parts.append(_render_centered_text_svg(cx, ty, ln, fs_main, st["text"], italic_terms, bold=True, indent="      "))
            ty += lhm
        if sl:
            ty += 2.0
            for ln in sl:
                svg_parts.append(_render_centered_text_svg(cx, ty, ln, fs_sub, "#334155", italic_terms, bold=False, indent="      "))
                ty += lhs
        svg_parts.append('    </g>')
    svg_parts.append('  </g>')
    svg_parts.extend(elabel_svg)

    # Annotations layer
    if annotations:
        svg_parts.append('  <g id="layer-annotations">')
        for ai, ann in enumerate(annotations, start=1):
            ax = float(ann.get("x") or margin_x)
            ay = float(ann.get("y") or header_h + 10.0)
            atxt = str(ann.get("text") or "")
            svg_parts.append(f'    <text id="ann-{ai}" x="{ax:.1f}" y="{ay:.1f}" font-size="{float(ann.get("font_size") or 10.5):.1f}" fill="{_xml_esc(ann.get("color") or "#475569")}">{_xml_esc(atxt)}</text>')
        svg_parts.append('  </g>')

    # Auto-synchronized Legend layer
    if show_legend:
        ly = content_h + 4.0
        lw = canvas_w - 2 * margin_x
        svg_parts.append('  <g id="layer-legend">')
        svg_parts.append(f'    <rect x="{margin_x:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{legend_h:.1f}" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.0"/>')
        svg_parts.append(f'    <text x="{margin_x+12:.1f}" y="{ly+17:.1f}" font-size="10.5" font-weight="bold" fill="#334155">Legend</text>')
        ry = ly + 36.0
        for row in legend_rows:
            rx = margin_x + 14.0
            for it in row:
                if it["kind"] == "node":
                    svg_parts.append(f'    <rect x="{rx:.1f}" y="{ry-10:.1f}" width="18" height="13" rx="3" fill="{it["fill"]}" stroke="{it["stroke"]}" stroke-width="1.4"/>')
                    svg_parts.append(f'    <text x="{rx+24:.1f}" y="{ry:.1f}" font-size="10.5" fill="#1E293B">{_xml_esc(it["label"])}</text>')
                else:
                    rst = it["style"]
                    da = f' stroke-dasharray="{rst["dash"]}"' if rst["dash"] else ""
                    svg_parts.append(f'    <line x1="{rx:.1f}" y1="{ry-3.5:.1f}" x2="{rx+24:.1f}" y2="{ry-3.5:.1f}" stroke="{rst["color"]}" stroke-width="2.0"{da}/>')
                    svg_parts.append("    " + _arrow_head_svg(rx + 28.0, ry - 3.5, 1.0, 0.0, rst["head"], rst["color"], 1.4))
                    svg_parts.append(f'    <text x="{rx+34:.1f}" y="{ry:.1f}" font-size="10.5" fill="#1E293B">{_xml_esc(it["label"])}</text>')
                rx += _text_visual_width(it["label"], 10.5) + 52.0
            ry += 24.0
        svg_parts.append('  </g>')

    if footer_note:
        svg_parts.append('  <g id="layer-footer">')
        svg_parts.append(f'    <text x="{margin_x:.1f}" y="{canvas_h-10:.1f}" font-size="9.5" fill="#64748B">{_xml_esc(footer_note)}</text>')
        svg_parts.append('  </g>')

    svg_parts.append("</svg>")
    write_text_lf(svg_path, "\n".join(svg_parts))

    # Spatial overlap & canvas clipping audit
    n_list = list(geom.values())
    node_overlaps: list[tuple[str, str]] = []
    for i in range(len(n_list)):
        a = n_list[i]
        ba = (a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"])
        for j in range(i + 1, len(n_list)):
            b = n_list[j]
            bb = (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"])
            if _aabb_overlap(ba, bb, tol=1.0):
                node_overlaps.append((a["id"], b["id"]))
    clipped = [
        g["id"] for g in n_list
        if g["x"] < 0 or g["y"] < 0 or (g["x"] + g["w"]) > canvas_w or (g["y"] + g["h"]) > canvas_h
    ]
    elabel_node_hits = []
    for eid, eb in elabel_boxes:
        for g in n_list:
            if _aabb_overlap(eb, (g["x"], g["y"], g["x"] + g["w"], g["y"] + g["h"]), tol=2.0):
                elabel_node_hits.append((eid, g["id"]))

    return {
        "mode": "schematic",
        "layout": layout_mode,
        "canvas": {"width": round(canvas_w, 1), "height": round(canvas_h, 1)},
        "node_count": len(geom),
        "edge_count": len(edges),
        "compartment_count": len(comp_boxes),
        "legend_categories": sorted(cat_styles.keys()),
        "legend_relations": used_rels,
        "legend_synced": True,
        "node_overlaps": node_overlaps,
        "edge_label_node_overlaps": elabel_node_hits,
        "clipped_nodes": clipped,
        "red_green_warning": _check_red_green_pair(drawn_colors),
        "svg_inspect": _inspect_svg(svg_path),
    }


# ---------------------------------------------------------------------------
# Mode 2: Source-Preserving Non-Destructive SVG Editor
# ---------------------------------------------------------------------------

def apply_svg_edits(src_svg: pathlib.Path, out_svg: pathlib.Path, operations: list[dict[str, Any]]) -> dict[str, Any]:
    raw_before = src_svg.read_text(encoding="utf-8", errors="replace")
    before_info = _inspect_svg(src_svg)
    root = ET.fromstring(raw_before)
    total_before = sum(1 for _ in root.iter())
    parent_map = {child: parent for parent in root.iter() for child in parent}
    op_logs: list[dict[str, Any]] = []
    modified_ids: set[str] = set()

    for oi, op in enumerate(operations, start=1):
        kind = str(op.get("op") or "").lower()
        hits = 0
        if kind == "replace_text":
            old_t, new_t = str(op.get("old") or ""), str(op.get("new") or "")
            tid = str(op.get("id") or "")
            for el in root.iter():
                if _ltag(el) in ("text", "tspan"):
                    if tid and el.attrib.get("id") != tid:
                        continue
                    if el.text and old_t in el.text:
                        el.text = el.text.replace(old_t, new_t)
                        hits += 1
                        modified_ids.add(el.attrib.get("id") or f"el_{oi}_{hits}")
                    if el.tail and old_t in el.tail:
                        el.tail = el.tail.replace(old_t, new_t)
                        hits += 1
        elif kind == "replace_color":
            old_c = _norm_hex(str(op.get("old") or ""))
            new_c = str(op.get("new") or "")
            for el in root.iter():
                for attr in ("fill", "stroke", "stop-color"):
                    if attr in el.attrib and _norm_hex(el.attrib[attr]) == old_c:
                        el.attrib[attr] = new_c
                        hits += 1
                        modified_ids.add(el.attrib.get("id") or f"col_{oi}_{hits}")
                if "style" in el.attrib:
                    st = el.attrib["style"]
                    new_st = re.sub(re.escape(old_c), new_c, st, flags=re.I)
                    if new_st != st:
                        el.attrib["style"] = new_st
                        hits += 1
        elif kind == "set_stroke_width":
            tid = str(op.get("id") or "")
            val = str(op.get("value") or op.get("width") or "1.5")
            for el in root.iter():
                if tid and el.attrib.get("id") != tid:
                    continue
                if _ltag(el) in ("path", "line", "polyline", "polygon", "rect", "circle", "ellipse"):
                    if tid or el.attrib.get("stroke", "none").lower() != "none":
                        el.attrib["stroke-width"] = val
                        hits += 1
        elif kind == "set_font_family":
            val = str(op.get("value") or DEFAULT_FONT_STACK)
            for el in root.iter():
                if _ltag(el) in ("text", "tspan", "svg"):
                    el.attrib["font-family"] = val
                    hits += 1
        elif kind == "italicize_terms":
            terms = [str(t) for t in (op.get("terms") or []) if t]
            for el in root.iter():
                if _ltag(el) == "text" and el.text and any(t in el.text for t in terms):
                    el.attrib["font-style"] = "italic"
                    hits += 1
        elif kind == "move_element":
            tid = str(op.get("id") or "")
            dx, dy = float(op.get("dx") or 0), float(op.get("dy") or 0)
            for el in root.iter():
                if el.attrib.get("id") == tid:
                    prev = el.attrib.get("transform", "").strip()
                    el.attrib["transform"] = f"{prev} translate({dx:.1f},{dy:.1f})".strip()
                    hits += 1
                    modified_ids.add(tid)
        elif kind == "scale_rect_bar":
            tid = str(op.get("id") or "")
            factor = float(op.get("factor") or 1.0)
            anchor = str(op.get("anchor") or "bottom").lower()
            for el in root.iter():
                if _ltag(el) == "rect" and el.attrib.get("id") == tid:
                    old_h = float(el.attrib.get("height", "0"))
                    old_y = float(el.attrib.get("y", "0"))
                    new_h = old_h * factor
                    el.attrib["height"] = f"{new_h:.2f}"
                    if anchor == "bottom":
                        el.attrib["y"] = f"{old_y + (old_h - new_h):.2f}"
                    hits += 1
                    modified_ids.add(tid)
        elif kind == "set_attr":
            tid = str(op.get("id") or "")
            attr, val = str(op.get("attr") or ""), str(op.get("value") or "")
            for el in root.iter():
                if el.attrib.get("id") == tid and attr:
                    el.attrib[attr] = val
                    hits += 1
                    modified_ids.add(tid)
        elif kind == "add_text_annotation":
            t_el = ET.SubElement(root, f"{{{SVG_NS}}}text", {
                "id": str(op.get("id") or f"added-ann-{oi}"),
                "x": str(op.get("x") or 20),
                "y": str(op.get("y") or 24),
                "font-size": str(op.get("font_size") or 12),
                "fill": str(op.get("color") or "#0F172A"),
            })
            t_el.text = str(op.get("text") or "")
            hits = 1
        elif kind == "delete_element":
            tid = str(op.get("id") or "")
            for el in list(root.iter()):
                if el.attrib.get("id") == tid and el in parent_map:
                    parent_map[el].remove(el)
                    hits += 1
                    modified_ids.add(tid)
        op_logs.append({"index": oi, "op": kind, "hits": hits, "detail": {k: v for k, v in op.items() if k != "op"}})

    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    write_text_lf(out_svg, xml_bytes.decode("utf-8"))
    after_info = _inspect_svg(out_svg)
    total_after = sum(1 for _ in root.iter())
    kept_layers = sorted(set(before_info.get("layer_ids") or []) & set(after_info.get("layer_ids") or []))
    return {
        "mode": "svg_edit",
        "source_svg": src_svg.name,
        "source_sha256": sha256_file(src_svg),
        "edited_sha256": sha256_file(out_svg),
        "elements_before": total_before,
        "elements_after": total_after,
        "layers_before": len(before_info.get("layer_ids") or []),
        "layers_preserved": len(kept_layers),
        "operations_applied": op_logs,
        "zero_hit_ops": [o for o in op_logs if o["hits"] == 0],
        "ns0_polluted": "ns0:" in xml_bytes.decode("utf-8", errors="replace"),
        "red_green_warning": after_info.get("red_green_warning", False),
        "svg_inspect": after_info,
    }


# ---------------------------------------------------------------------------
# Mode 3: Editable Source-Data Chart (Matplotlib, optional fallback)
# ---------------------------------------------------------------------------

def build_source_data_chart(fig_spec: dict[str, Any], svg_path: pathlib.Path, pdf_path: pathlib.Path, png_path: pathlib.Path, input_dir: pathlib.Path, dpi: int = 300) -> dict[str, Any]:
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return {"mode": "chart", "error": "matplotlib_unavailable"}
    mpl.use("Agg")
    try:
        import matplotlib.pyplot as plt  # type: ignore
    except Exception as exc:
        return {"mode": "chart", "error": f"matplotlib_pyplot_unavailable:{exc}"}

    plt.rcParams["svg.fonttype"] = "none"  # keep real selectable <text> in SVG
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42
    cjk_fonts = _detect_cjk_fonts()
    chart_text_blob = " ".join([str(fig_spec.get("title") or ""), str(fig_spec.get("xlabel") or ""), str(fig_spec.get("ylabel") or ""), *[str(c) for c in (fig_spec.get("categories") or [])]])
    if cjk_fonts and CJK_RE.search(chart_text_blob):
        plt.rcParams["font.sans-serif"] = cjk_fonts + list(plt.rcParams.get("font.sans-serif") or ["DejaVu Sans"])
        plt.rcParams["axes.unicode_minus"] = False

    ctype = str(fig_spec.get("chart_type") or "bar").lower()
    series = list(fig_spec.get("series") or [])
    categories = list(fig_spec.get("categories") or [])
    if fig_spec.get("data_file") and not series:
        dp = pathlib.Path(str(fig_spec["data_file"]))
        if not dp.is_file():
            dp = input_dir / str(fig_spec["data_file"])
        if dp.is_file():
            delim = "\t" if dp.suffix.lower() == ".tsv" else ","
            rows = list(csv.DictReader(io.StringIO(dp.read_text(encoding="utf-8-sig", errors="replace")), delimiter=delim))
            xcol = str(fig_spec.get("x_col") or (list(rows[0].keys())[0] if rows else ""))
            ycols = list(fig_spec.get("y_cols") or ([k for k in rows[0].keys() if k != xcol][:6] if rows else []))
            categories = [str(r.get(xcol, "")) for r in rows]
            for yc in ycols:
                vals = []
                for r in rows:
                    try:
                        vals.append(float(r[yc]))
                    except Exception:
                        vals.append(float("nan"))
                series.append({"name": yc, "values": vals})

    okabe = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#334155"]
    preset = JOURNAL_PRESETS.get(str(fig_spec.get("journal_preset") or "").lower(), {})
    fig_w = float(fig_spec.get("width_in") or preset.get("width_in") or 6.6)
    fig_h = float(fig_spec.get("height_in") or preset.get("height_in") or 4.2)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    if ctype in ("bar", "grouped_bar"):
        n_s = max(1, len(series))
        bw = 0.78 / n_s
        xs = list(range(len(categories) or (len(series[0]["values"]) if series else 0)))
        for si, s in enumerate(series):
            off = [x - 0.39 + bw * (si + 0.5) for x in xs]
            yerr = s.get("errors")
            ax.bar(off, s.get("values") or [], width=bw * 0.94, yerr=yerr, capsize=3 if yerr else 0, label=s.get("name", f"S{si+1}"), color=s.get("color") or okabe[si % len(okabe)], edgecolor="#1E293B", linewidth=0.7)
        ax.set_xticks(xs)
        if categories:
            ax.set_xticklabels(categories, fontsize=9)
        if fig_spec.get("y_zero_baseline", True):
            vals_all = [v for s in series for v in (s.get("values") or []) if isinstance(v, (int, float)) and math.isfinite(v)]
            if vals_all and min(vals_all) >= 0:
                ax.set_ylim(bottom=0)
    elif ctype == "horizontal_bar":
        ys = list(range(len(categories) or (len(series[0]["values"]) if series else 0)))
        n_s = max(1, len(series))
        bh = 0.78 / n_s
        for si, s in enumerate(series):
            off = [y - 0.39 + bh * (si + 0.5) for y in ys]
            ax.barh(off, s.get("values") or [], height=bh * 0.94, xerr=s.get("errors"), capsize=3 if s.get("errors") else 0, label=s.get("name", f"S{si+1}"), color=s.get("color") or okabe[si % len(okabe)], edgecolor="#1E293B", linewidth=0.7)
        ax.set_yticks(ys)
        if categories:
            ax.set_yticklabels(categories, fontsize=9)
    elif ctype == "heatmap":
        mat = [s.get("values") or [] for s in series]
        im = ax.imshow(mat, aspect="auto", cmap=str(fig_spec.get("cmap") or "viridis"))
        fig.colorbar(im, ax=ax, label=str(fig_spec.get("cbar_label") or ""))
        ax.set_yticks(list(range(len(series))))
        ax.set_yticklabels([str(s.get("name") or f"R{i+1}") for i, s in enumerate(series)], fontsize=9)
        if categories:
            ax.set_xticks(list(range(len(categories))))
            ax.set_xticklabels(categories, fontsize=9, rotation=25, ha="right")
    elif ctype == "line":
        for si, s in enumerate(series):
            xv = s.get("x") or list(range(len(s.get("values") or [])))
            yv = s.get("values") or []
            if s.get("errors"):
                ax.errorbar(xv, yv, yerr=s["errors"], marker="o", capsize=3, linewidth=1.8, label=s.get("name", f"S{si+1}"), color=s.get("color") or okabe[si % len(okabe)])
            else:
                ax.plot(xv, yv, marker="o", linewidth=1.8, label=s.get("name", f"S{si+1}"), color=s.get("color") or okabe[si % len(okabe)])
    elif ctype == "scatter":
        for si, s in enumerate(series):
            ax.scatter(s.get("x") or [], s.get("y") or s.get("values") or [], s=42, alpha=0.85, label=s.get("name", f"S{si+1}"), color=s.get("color") or okabe[si % len(okabe)], edgecolors="#0F172A", linewidths=0.5)
    elif ctype == "box":
        data = [s.get("values") or [] for s in series]
        lbls = [str(s.get("name") or f"G{i+1}") for i, s in enumerate(series)]
        try:
            ax.boxplot(data, tick_labels=lbls, patch_artist=True)
        except TypeError:
            ax.boxplot(data, labels=lbls, patch_artist=True)
    if str(fig_spec.get("yscale") or "").lower() == "log":
        ax.set_yscale("log")
    if str(fig_spec.get("xscale") or "").lower() == "log":
        ax.set_xscale("log")
    ax.set_title(str(fig_spec.get("title") or ""), fontsize=12, fontweight="bold")
    ax.set_xlabel(str(fig_spec.get("xlabel") or ""), fontsize=10)
    ax.set_ylabel(str(fig_spec.get("ylabel") or ""), fontsize=10)
    if ctype != "heatmap":
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="y", linestyle="--", alpha=0.35, linewidth=0.6)
    if (len(series) > 1 or any(s.get("name") for s in series)) and ctype not in ("box", "heatmap"):
        ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(svg_path, format="svg")
    fig.savefig(pdf_path, format="pdf")
    fig.savefig(png_path, format="png", dpi=dpi)
    plt.close(fig)
    dpi_meta = _inspect_png_dpi(png_path)
    return {
        "mode": "chart",
        "chart_type": ctype,
        "series_count": len(series),
        "svg_inspect": _inspect_svg(svg_path),
        "export": {
            "pdf": {"exists": pdf_path.is_file(), "backend": "matplotlib", "bytes": pdf_path.stat().st_size if pdf_path.is_file() else 0, "valid_header": True},
            "png": {"exists": png_path.is_file(), "backend": "matplotlib", "bytes": png_path.stat().st_size if png_path.is_file() else 0, "dpi_x": dpi_meta.get("dpi_x"), "width_px": dpi_meta.get("width_px"), "height_px": dpi_meta.get("height_px")},
            "target_dpi": dpi,
        },
    }


# ---------------------------------------------------------------------------
# Provenance & Polarity Audit
# ---------------------------------------------------------------------------

def audit_relation_polarity(relation: str, quote: str) -> str | None:
    """Detect activate vs inhibit polarity flip against quoted source text."""
    rel = (relation or "").lower().strip()
    if not quote or not rel:
        return None
    has_act = bool(ACTIVATE_WORDS_RE.search(quote))
    has_inh = bool(INHIBIT_WORDS_RE.search(quote))
    if rel in ACTIVATE_RELS and has_inh and not has_act:
        return f"polarity_flip: edge marked '{rel}' but source quote indicates inhibition ({quote[:80]!r})"
    if rel in INHIBIT_RELS and has_act and not has_inh:
        return f"polarity_flip: edge marked '{rel}' but source quote indicates activation ({quote[:80]!r})"
    return None


def audit_unit_drift(label_text: str, quote: str) -> list[str]:
    if not label_text or not quote:
        return []
    q_u: dict[str, set[str]] = defaultdict(set)
    for num, unit in UNIT_PAT.findall(quote):
        q_u[num].add(unit.replace("μ", "u").lower())
    issues: list[str] = []
    for num, unit in UNIT_PAT.findall(label_text):
        nu = unit.replace("μ", "u").lower()
        if num in q_u and nu not in q_u[num]:
            issues.append(f"unit_drift: {num} '{unit}' in diagram vs {sorted(q_u[num])} in source quote")
    return issues


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    runtime_issues: list[str] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            runtime_issues.append(f"case.json parse error: {exc}")
    else:
        runtime_issues.append(f"Missing case file: {case_path}")

    case_id = case_obj.get("case_id", "UNKNOWN_CASE")
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    renderers = _detect_renderers()

    found: dict[str, pathlib.Path] = {}
    if input_dir.is_dir():
        rd = len(input_dir.resolve().parts)
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and len(p.resolve().parts) - rd <= 4 and p.name.lower() not in (".ds_store", "thumbs.db"):
                found[str(p.resolve())] = p
    for em in (args.material or []):
        ep = pathlib.Path(em)
        if ep.is_file():
            found[str(ep.resolve())] = ep

    inventory: list[dict[str, Any]] = []
    svg_files: list[dict[str, Any]] = []
    data_tables: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []

    for fp in sorted(found.values(), key=lambda x: str(x).lower()):
        rel = _safe_rel(fp, input_dir)
        ext = fp.suffix.lower()
        size = fp.stat().st_size
        digest = sha256_file(fp)
        item: dict[str, Any] = {"file": rel, "ext": ext, "bytes": size, "sha256": digest, "status": "ok"}
        sid = pathlib.Path(rel).stem
        if size == 0:
            item["status"] = "empty"
            runtime_issues.append(f"Empty file: {rel}")
        elif ext == ".svg":
            sinfo = _inspect_svg(fp)
            sinfo["rel_path"] = rel
            svg_files.append(sinfo)
            item["svg_texts"] = sinfo.get("text_count", 0)
            item["svg_layers"] = sinfo.get("layer_count", 0)
            for ti, tx in enumerate(sinfo.get("texts_preview") or [], start=1):
                paragraphs.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:T{ti:03d}", "section": "svg", "text": tx})
        elif ext in (".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff"):
            dims = _read_raster_dims(fp)
            if dims:
                item["width_px"], item["height_px"] = dims
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            txt = fp.read_text(encoding="utf-8-sig", errors="replace")
            rows = list(csv.DictReader(io.StringIO(txt), delimiter=delim))
            cols = list(rows[0].keys()) if rows else []
            data_tables.append({"file": rel, "rows": len(rows), "columns": cols})
            item["rows"] = len(rows)
            item["columns"] = len(cols)
            for ri, r in enumerate(rows[:200], start=1):
                paragraphs.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:R{ri:03d}", "section": "table", "text": " | ".join(f"{k}={v}" for k, v in r.items())})
        elif ext in (".md", ".txt", ".json", ".xml", ".yaml", ".yml"):
            txt = fp.read_text(encoding="utf-8", errors="replace")
            if ext == ".xml":
                try:
                    xr = ET.fromstring(txt)
                    pi = 0
                    for el in xr.iter():
                        if _ltag(el) in ("p", "caption", "article-title", "title"):
                            t = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
                            if len(t) >= 8:
                                pi += 1
                                paragraphs.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:{el.attrib.get('id') or f'X{pi:03d}'}", "section": "xml", "text": t[:4000]})
                except Exception:
                    for seg in _split_paragraphs(txt, sid):
                        paragraphs.append({"source_id": sid, "file": rel, **seg})
            else:
                for seg in _split_paragraphs(txt, sid):
                    paragraphs.append({"source_id": sid, "file": rel, **seg})
        elif ext == ".pdf":
            fm = try_import_pymupdf()
            if fm is not None:
                try:
                    doc = fm.open(str(fp))
                    try:
                        for pi, page in enumerate(doc, start=1):
                            t = (page.get_text("text") or "").strip()
                            if t:
                                paragraphs.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:page{pi}", "section": f"page{pi}", "text": t[:4000]})
                    finally:
                        doc.close()
                except Exception as exc:
                    item["status"] = f"pdf_err:{exc}"
            else:
                item["status"] = "pymupdf_unavailable"
        elif ext == ".docx":
            try:
                with zipfile.ZipFile(fp, "r") as zf:
                    if "word/document.xml" in zf.namelist():
                        dr = ET.fromstring(zf.read("word/document.xml"))
                        pi = 0
                        for el in dr.iter():
                            if _ltag(el) == "p":
                                t = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
                                if t:
                                    pi += 1
                                    paragraphs.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:D{pi:03d}", "section": "docx", "text": t[:4000]})
            except Exception:
                pass
        inventory.append(item)

    mode_hint = "svg_edit" if svg_files else ("chart" if (data_tables and "schematic" not in json.dumps(case_obj).lower()) else "schematic")
    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION, "case_id": case_id, "mode_hint": mode_hint,
        "renderers": renderers, "inventory": inventory, "svg_files": svg_files,
        "data_tables": data_tables, "paragraphs": paragraphs, "runtime_issues": runtime_issues,
    })
    write_json_lf(work_dir / "contract-summary.json", {
        "case_id": case_id, "mode_hint": mode_hint, "status_enum": status_enum,
        "contract_keys": list((contract.get("properties") or contract).keys()) if isinstance(contract, dict) else [],
    })
    if svg_files:
        write_json_lf(work_dir / "svg-inventory.json", svg_files)

    avail_rend = [k for k, v in renderers.items() if k != "cjk_fonts" and v]
    cjk_fonts = renderers.get("cjk_fonts") or []
    brief = [
        f"# Schematic Case Brief — `{case_id}`",
        "",
        f"- **Mode hint**: `{mode_hint}` | **Files**: {len(inventory)} | **SVGs**: {len(svg_files)} | **Tables**: {len(data_tables)} | **Paragraphs**: {len(paragraphs)}",
        f"- **Available renderers**: `{', '.join(avail_rend) or 'none (SVG-only)'}` | **CJK fonts**: `{', '.join(cjk_fonts[:4]) or 'none detected'}`",
        f"- **Contract keys**: `{', '.join(list((contract.get('properties') or contract).keys())[:20])}`",
        f"- **Status enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        "",
        "## Input Inventory",
    ]
    for it in inventory[:30]:
        brief.append(f"- `{it['file']}` ({it['bytes']} B, sha `{it['sha256'][:10]}`, `{it['status']}`)")
    if svg_files:
        brief.extend(["", "## Existing SVG Files (Source-Preserving Edit Ready)"])
        for sf in svg_files:
            brief.append(f"- `{sf['rel_path']}` viewBox=`{sf.get('viewBox')}` layers={sf.get('layer_count')} texts={sf.get('text_count')} fonts={sf.get('fonts')} rg_warn={sf.get('red_green_warning')}")
            if sf.get("texts_preview"):
                brief.append("  - Texts: `" + " | ".join(sf["texts_preview"][:15]) + "`")
    if data_tables:
        brief.extend(["", "## Tabular Source Data"])
        for dt in data_tables:
            brief.append(f"- `{dt['file']}` ({dt['rows']} rows, cols={dt['columns']})")
    if paragraphs:
        brief.extend(["", "## Key Indexed Text Excerpts"])
        for p in paragraphs[:16]:
            snip = p["text"].replace("\n", " ")[:240]
            brief.append(f"- `{p['paragraph_id']}` (`{p['file']}`): {snip}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    starter_fig: dict[str, Any] = {
        "id": "figure_01",
        "mode": mode_hint,
        "basename": "figure_01",
        "dpi": 300,
        "title": "",
        "subtitle": "",
        "panel_tag": "",
        "layout": "row_flow",
        "italic_terms": [],
        "show_legend": True,
        "compartments": [],
        "nodes": [],
        "edges": [],
        "footer_note": "",
    }
    if mode_hint == "svg_edit" and svg_files:
        starter_fig["source_svg"] = svg_files[0]["rel_path"]
        starter_fig["operations"] = []

    starter = {
        "case_id": case_id,
        "status": "answered",
        "figures": [starter_fig],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": list(runtime_issues)},
        "change_log": [{"version": "1.0.0", "action": f"Indexed {len(inventory)} files ({len(svg_files)} SVGs, {len(data_tables)} tables)."}],
    }
    write_json_lf(work_dir / "schematic-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early checkpoint after indexing {len(inventory)} input files; diagram build pending.",
        "result": {"stage": "init_checkpoint", "answer_markdown": "", "artifacts": [], "change_log": starter["change_log"]},
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory[:30]],
        "uncertainties": starter["uncertainties"],
        "change_log": starter["change_log"],
    }, case_obj)
    cw = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== scientific-schematic-studio init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | mode_hint={mode_hint} | files={len(inventory)} | svgs={len(svg_files)} | tables={len(data_tables)} | paras={len(paragraphs)}")
    print("renderers=" + (",".join(avail_rend) or "none") + f" | cjk_fonts={len(cjk_fonts)}")
    print(f"status_enum={status_enum or 'default'} | checkpoint_written={cw}")
    print(f"wrote: {work_dir / 'case-brief.md'}")
    print(f"wrote: {work_dir / 'schematic-spec.starter.json'}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: build
# ---------------------------------------------------------------------------

def _emit_reproduce_py(output_dir: pathlib.Path, spec_snapshot_name: str) -> None:
    code = f'''#!/usr/bin/env python3
"""Reproduce all schematic SVG/PDF/PNG artifacts from {spec_snapshot_name}."""
import os, pathlib, subprocess, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ENGINE = pathlib.Path(os.environ.get("SKILL_ROOT", "/skills/weekly-skill")) / "scripts" / "schematic_engine.py"
if not ENGINE.is_file():
    raise SystemExit(f"Set SKILL_ROOT to locate schematic_engine.py (tried {{ENGINE}})")
cmd = [
    sys.executable, "-B", str(ENGINE), "build",
    "--spec", str(HERE / "{spec_snapshot_name}"),
    "--input", os.environ.get("CASE_INPUT", "/input"),
    "--case", os.environ.get("CASE_JSON", "/input/case.json"),
    "--work", str(HERE / "_repro_work"),
    "--output", str(HERE),
]
raise SystemExit(subprocess.call(cmd))
'''
    write_text_lf(output_dir / "reproduce.py", code)


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    m_index = read_json_strict(index_path) if index_path.is_file() else {"paragraphs": [], "inventory": []}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else str(spec.get("answer_markdown") or "")

    all_paras = m_index.get("paragraphs") or []
    para_by_id = {p["paragraph_id"]: p for p in all_paras if p.get("paragraph_id")}
    paras_by_src: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in all_paras:
        paras_by_src[str(p.get("source_id") or "")].append(p)
        paras_by_src[str(p.get("file") or "")].append(p)

    def ground_quote(quote: str, src_id: str, loc: str) -> dict[str, Any]:
        if not quote:
            return {"matched": False, "level": None, "suggested": None}
        if loc in para_by_id:
            r = snap_quote_5level(quote, para_by_id[loc]["text"])
            if r["matched"]:
                return {**r, "suggested": None}
        for p in paras_by_src.get(src_id, []):
            r = snap_quote_5level(quote, p["text"])
            if r["matched"]:
                return {**r, "suggested": p["paragraph_id"] if (loc and p["paragraph_id"] != loc) else None}
        for p in all_paras:
            r = snap_quote_5level(quote, p["text"])
            if r["matched"]:
                return {**r, "suggested": f"{p['source_id']}::{p['paragraph_id']}"}
        return {"matched": False, "level": None, "suggested": None}

    figures = list(spec.get("figures") or [])
    if not figures and (spec.get("nodes") or spec.get("source_svg") or spec.get("series")):
        figures = [spec]

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    fig_audits: list[dict[str, Any]] = []
    prov_rows: list[dict[str, Any]] = []
    artifacts: list[str] = []

    polarity_flips = 0
    unit_drifts = 0
    overlap_total = 0
    clip_total = 0
    rg_warns = 0
    prov_total = 0
    prov_matched = 0

    cjk_avail = _detect_cjk_fonts()
    entity_missing_total = 0
    svg_text_geom_issues = 0
    png_bleed_issues = 0
    qa_sheets: list[str] = []

    for fi, fspec in enumerate(figures, start=1):
        fid = str(fspec.get("id") or f"figure_{fi:02d}")
        bname = re.sub(r"[^A-Za-z0-9._-]+", "_", str(fspec.get("basename") or fid)).strip("_") or f"figure_{fi:02d}"
        mode = str(fspec.get("mode") or ("svg_edit" if fspec.get("source_svg") else ("chart" if fspec.get("series") or fspec.get("data_file") else "schematic"))).lower()
        dpi = int(fspec.get("dpi") or 300)
        svg_p = output_dir / f"{bname}.svg"
        pdf_p = output_dir / f"{bname}.pdf"
        png_p = output_dir / f"{bname}.png"
        qa_quad_p = work_dir / "inspect" / f"{bname}_qa_quadrants.png"

        if mode in ("passthrough_svg", "edited_svg"):
            src_rel = str(fspec.get("source_svg") or fspec.get("svg_file") or "")
            src_p = pathlib.Path(src_rel)
            if not src_p.is_file():
                src_p = work_dir / src_rel
            if not src_p.is_file():
                src_p = input_dir / src_rel
            if not src_p.is_file():
                warnings.append(f"[{fid}] passthrough_svg not found: {src_rel!r}")
                fig_audits.append({"id": fid, "mode": mode, "error": f"missing_svg:{src_rel}"})
                continue
            if src_p.resolve() != svg_p.resolve():
                write_text_lf(svg_p, src_p.read_text(encoding="utf-8", errors="replace"))
            s_info = _inspect_svg(svg_p)
            exp = _render_svg_to_pdf_and_png(svg_p, pdf_p, png_p, dpi=dpi, qa_quad_path=qa_quad_p)
            audit = {
                "mode": "passthrough_svg", "source_svg": src_p.name, "sha256": sha256_file(svg_p),
                "red_green_warning": s_info.get("red_green_warning", False),
                "svg_inspect": s_info, "export": exp,
            }
        elif mode == "svg_edit":
            src_rel = str(fspec.get("source_svg") or "")
            src_p = pathlib.Path(src_rel)
            if not src_p.is_file():
                src_p = input_dir / src_rel
            if not src_p.is_file():
                warnings.append(f"[{fid}] source_svg not found: {src_rel!r}")
                fig_audits.append({"id": fid, "mode": "svg_edit", "error": f"missing_source_svg:{src_rel}"})
                continue
            audit = apply_svg_edits(src_p, svg_p, list(fspec.get("operations") or []))
            if audit["zero_hit_ops"]:
                warnings.append(f"[{fid}] {len(audit['zero_hit_ops'])} SVG edit operation(s) matched 0 elements")
            if audit["ns0_polluted"]:
                warnings.append(f"[{fid}] SVG namespace ns0: prefix detected")
            exp = _render_svg_to_pdf_and_png(svg_p, pdf_p, png_p, dpi=dpi, qa_quad_path=qa_quad_p)
            audit["export"] = exp
        elif mode == "chart":
            audit = build_source_data_chart(fspec, svg_p, pdf_p, png_p, input_dir, dpi=dpi)
            if "error" in audit:
                warnings.append(f"[{fid}] chart build error: {audit['error']}")
                fig_audits.append({"id": fid, **audit})
                continue
            exp = audit["export"]
        else:
            audit = build_schematic_svg(fspec, svg_p)
            exp = _render_svg_to_pdf_and_png(svg_p, pdf_p, png_p, dpi=dpi, qa_quad_path=qa_quad_p)
            audit["export"] = exp
            if audit["node_overlaps"]:
                overlap_total += len(audit["node_overlaps"])
                warnings.append(f"[{fid}] {len(audit['node_overlaps'])} node-node overlap(s): {audit['node_overlaps'][:5]}")
            if audit["edge_label_node_overlaps"]:
                warnings.append(f"[{fid}] {len(audit['edge_label_node_overlaps'])} edge-label/node overlap(s): {audit['edge_label_node_overlaps'][:5]}")
            if audit["clipped_nodes"]:
                clip_total += len(audit["clipped_nodes"])
                warnings.append(f"[{fid}] clipped node(s) outside viewBox: {audit['clipped_nodes'][:5]}")

        if audit.get("red_green_warning"):
            rg_warns += 1
            warnings.append(f"[{fid}] raw red+green color pair detected (colorblind accessibility warning)")

        si = audit.get("svg_inspect") or {}
        if si.get("text_count", 0) == 0 and (mode != "schematic" or (fspec.get("nodes") or [])):
            warnings.append(f"[{fid}] 0 selectable <text> elements in SVG")
        if si.get("min_font_size_px") is not None and si["min_font_size_px"] < 7.5:
            warnings.append(f"[{fid}] small font size {si['min_font_size_px']} px (< 7.5 px print floor)")
        if si.get("min_stroke_width_px") is not None and si["min_stroke_width_px"] < 0.5:
            warnings.append(f"[{fid}] thin stroke width {si['min_stroke_width_px']} px (< 0.5 px journal floor)")
        if si.get("text_overlaps"):
            svg_text_geom_issues += len(si["text_overlaps"])
            warnings.append(f"[{fid}] {len(si['text_overlaps'])} SVG <text> overlap(s) detected: {si['text_overlaps'][:4]}")
        if si.get("text_clips"):
            svg_text_geom_issues += len(si["text_clips"])
            warnings.append(f"[{fid}] {len(si['text_clips'])} SVG <text> clipped outside viewBox: {si['text_clips'][:4]}")

        # Scientific entity verbatim spelling check against actual rendered SVG text
        decl_ents = [str(x).strip() for x in (fspec.get("scientific_entities") or spec.get("scientific_entities") or []) if str(x).strip()]
        if decl_ents and svg_p.is_file():
            svg_raw_txt = svg_p.read_text(encoding="utf-8", errors="replace")
            missing_ents = [ent for ent in decl_ents if ent not in svg_raw_txt]
            audit["scientific_entities_missing"] = missing_ents
            if missing_ents:
                entity_missing_total += len(missing_ents)
                warnings.append(f"[{fid}] declared scientific_entities missing from SVG: {missing_ents[:8]}")
        if svg_p.is_file() and CJK_RE.search(svg_p.read_text(encoding="utf-8", errors="replace")) and not cjk_avail:
            warnings.append(f"[{fid}] CJK text detected in SVG without verified system CJK font; visually inspect PNG for fallback glyphs")

        if svg_p.is_file():
            artifacts.append(svg_p.name)
        if exp["pdf"].get("exists"):
            artifacts.append(pdf_p.name)
        else:
            warnings.append(f"[{fid}] PDF preview not rendered (no vector-to-PDF backend available)")
        if exp["png"].get("exists"):
            artifacts.append(png_p.name)
            if exp["png"].get("blank_warning"):
                warnings.append(f"[{fid}] PNG ink_ratio={exp['png'].get('ink_ratio')} looks blank or saturated")
            if dpi >= 300 and exp["png"].get("dpi_x") is not None and exp["png"]["dpi_x"] < 295:
                warnings.append(f"[{fid}] PNG DPI metadata is {exp['png']['dpi_x']} (< 300 DPI)")
            if exp["png"].get("border_bleed_edges"):
                png_bleed_issues += len(exp["png"]["border_bleed_edges"])
                warnings.append(f"[{fid}] PNG border bleed/clipping detected on edge(s): {exp['png']['border_bleed_edges']}")
            if exp["png"].get("qa_quadrants_path"):
                qa_sheets.append(str(exp["png"]["qa_quadrants_path"]))
        else:
            warnings.append(f"[{fid}] PNG preview not rendered (no SVG rasterizer available)")

        # Entity & edge provenance + polarity + unit audits
        for n in (fspec.get("nodes") or []):
            sref = n.get("source_ref") if isinstance(n.get("source_ref"), dict) else {"source_id": str(n.get("source_ref") or "")}
            sid, loc, qt = str(sref.get("source_id") or ""), str(sref.get("location") or ""), str(sref.get("quote") or "")
            aln = ground_quote(qt, sid, loc)
            if qt:
                prov_total += 1
                if aln["matched"]:
                    prov_matched += 1
                elif all_paras:
                    warnings.append(f"[{fid}] node {n.get('id')}: quote ungrounded ({qt[:50]!r})")
            elif all_paras:
                warnings.append(f"[{fid}] node {n.get('id')}: missing source_ref.quote")
            lbl_full = f"{n.get('label', '')} {n.get('subtitle', '')} {n.get('badge', '')}"
            for ud in audit_unit_drift(lbl_full, qt):
                unit_drifts += 1
                warnings.append(f"[{fid}] node {n.get('id')}: {ud}")
            prov_rows.append({
                "figure_id": fid, "element_type": "node", "element_id": n.get("id", ""),
                "label": n.get("label", ""), "category_or_relation": n.get("category", ""),
                "from_node": "", "to_node": "", "source_id": sid, "location": loc,
                "quote": qt, "quote_verified": aln["matched"], "match_level": aln["level"] or "",
                "polarity_note": "",
            })
        for ei, e in enumerate(fspec.get("edges") or [], start=1):
            eid = str(e.get("id") or f"E{ei:02d}")
            rel = str(e.get("relation") or "flow")
            sref = e.get("source_ref") if isinstance(e.get("source_ref"), dict) else {"source_id": str(e.get("source_ref") or "")}
            sid, loc, qt = str(sref.get("source_id") or ""), str(sref.get("location") or ""), str(sref.get("quote") or "")
            aln = ground_quote(qt, sid, loc)
            if qt:
                prov_total += 1
                if aln["matched"]:
                    prov_matched += 1
                elif all_paras:
                    warnings.append(f"[{fid}] edge {eid}: quote ungrounded ({qt[:50]!r})")
            pol_warn = audit_relation_polarity(rel, qt)
            if pol_warn:
                polarity_flips += 1
                warnings.append(f"[{fid}] edge {eid} ({e.get('from')}->{e.get('to')}): {pol_warn}")
            for ud in audit_unit_drift(str(e.get("label") or ""), qt):
                unit_drifts += 1
                warnings.append(f"[{fid}] edge {eid}: {ud}")
            prov_rows.append({
                "figure_id": fid, "element_type": "edge", "element_id": eid,
                "label": e.get("label", ""), "category_or_relation": rel,
                "from_node": e.get("from", ""), "to_node": e.get("to", ""),
                "source_id": sid, "location": loc, "quote": qt,
                "quote_verified": aln["matched"], "match_level": aln["level"] or "",
                "polarity_note": pol_warn or "ok",
            })

        fig_audits.append({"id": fid, "basename": bname, "files": [x for x in (svg_p.name, pdf_p.name, png_p.name) if (output_dir / x).is_file()], **audit})

    checks["svg_editable_export"] = "PASS" if any(a.endswith(".svg") for a in artifacts) else "WARN"
    checks["rendered_preview_pdf_png"] = "PASS" if (any(a.endswith(".pdf") for a in artifacts) and any(a.endswith(".png") for a in artifacts)) else "WARN"
    checks["relation_polarity_guard"] = "PASS" if polarity_flips == 0 else "WARN"
    checks["unit_fidelity_guard"] = "PASS" if unit_drifts == 0 else "WARN"
    checks["spatial_overlap_clip"] = "PASS" if (overlap_total == 0 and clip_total == 0) else "WARN"
    checks["svg_text_geometry_qa"] = "PASS" if svg_text_geom_issues == 0 else "WARN"
    checks["png_border_clip_qa"] = "PASS" if png_bleed_issues == 0 else "WARN"
    checks["colorblind_palette"] = "PASS" if rg_warns == 0 else "WARN"
    checks["scientific_entities_spelling"] = "PASS" if entity_missing_total == 0 else "WARN"
    checks["provenance_quotes"] = "PASS" if (not all_paras or prov_matched == prov_total) else "WARN"

    # Snapshot spec + runnable reproduce.py
    write_json_lf(output_dir / "schematic-spec.snapshot.json", spec)
    _emit_reproduce_py(output_dir, "schematic-spec.snapshot.json")
    _write_csv_lf(output_dir / "entity-relation-provenance.csv", [
        "figure_id", "element_type", "element_id", "label", "category_or_relation",
        "from_node", "to_node", "source_id", "location", "quote",
        "quote_verified", "match_level", "polarity_note",
    ], prov_rows)
    write_json_lf(output_dir / "export-audit.json", fig_audits)

    extra_files = ["schematic-spec.snapshot.json", "reproduce.py", "entity-relation-provenance.csv", "export-audit.json", "schematic-report.md", "validation.json", "result.json"]
    for ef in extra_files:
        if ef not in artifacts:
            artifacts.append(ef)

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": it["file"], "sha256": it["sha256"], "bytes": it["bytes"]} for it in (m_index.get("inventory") or [])]

    raw_result = {
        "case_id": case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")),
        "status": mapped_status,
        "summary": answer_md.strip()[:2000] if answer_md.strip() else f"Generated {len(fig_audits)} editable scientific figure(s) with vector/raster exports and provenance table.",
        "figures": fig_audits,
        "provenance": prov_rows,
        "deliverable": {"figures": fig_audits, "reproduce_script": "reproduce.py", "provenance_csv": "entity-relation-provenance.csv", "report_md": "schematic-report.md"},
        "editable_sources": [a for a in artifacts if a.endswith(".svg")],
        "exports": [a for a in artifacts if a.endswith((".pdf", ".png", ".tiff", ".eps"))],
        "artifacts": artifacts,
        "result": {"answer_markdown": answer_md.strip(), "figures": fig_audits, "artifacts": artifacts, "change_log": spec.get("change_log") or []},
        "sources": sources_list,
        "uncertainties": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
        "uncertainty": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
        "change_log": spec.get("change_log") or [],
    }
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val = {
        "engine_version": ENGINE_VERSION, "case_id": adapted.get("case_id"), "status": adapted.get("status"),
        "valid": len(errors) == 0, "checks": checks,
        "metrics": {
            "figures_built": len(fig_audits), "provenance_verified": f"{prov_matched}/{prov_total}",
            "polarity_flips": polarity_flips, "unit_drifts": unit_drifts,
            "node_overlaps": overlap_total, "clipped_nodes": clip_total, "red_green_warnings": rg_warns,
        },
        "errors": errors, "warnings": warnings, "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)

    # Concise Markdown summary report
    rep = [
        f"# Scientific Schematic Delivery Report — `{adapted.get('case_id')}`",
        "",
        f"- **Status**: `{adapted.get('status')}` | **Figures**: `{len(fig_audits)}` | **Valid**: `{val['valid']}` | **Warnings**: `{len(warnings)}`",
        "",
    ]
    if answer_md.strip():
        rep.extend(["## Design Rationale & Scientific Notes", "", answer_md.strip(), ""])
    rep.append("## Figure Export & Compliance Summary")
    for fa in fig_audits:
        si = fa.get("svg_inspect") or {}
        ex = fa.get("export") or {}
        rep.append(
            f"- **`{fa['id']}`** (`{fa.get('mode')}`): files=`{fa.get('files', [])}` | "
            f"texts=`{si.get('text_count', 0)}` | layers=`{si.get('layer_count', 0)}` | "
            f"pdf=`{(ex.get('pdf') or {}).get('backend')}` | png=`{(ex.get('png') or {}).get('backend')}` "
            f"ink=`{(ex.get('png') or {}).get('ink_ratio')}`"
        )
    rep.extend(["", "## Deterministic Checks"])
    for k, v in checks.items():
        rep.append(f"- `{k}`: `{v}`")
    if warnings:
        rep.extend(["", "## Warnings"])
        for w in warnings:
            rep.append(f"- {w}")
    write_text_lf(output_dir / "schematic-report.md", "\n".join(rep))

    print(f"=== scientific-schematic-studio build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | figures={len(fig_audits)} | valid={val['valid']}")
    print(f"provenance={prov_matched}/{prov_total} | polarity_flips={polarity_flips} | unit_drifts={unit_drifts} | overlaps={overlap_total} | clips={clip_total}")
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    if qa_sheets:
        print(f"qa_quadrants: {', '.join(qa_sheets)}")
    print(f"artifacts: {', '.join(artifacts)}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="schematic_engine.py",
        description="Deterministic editable scientific schematic SVG builder, source-preserving SVG editor, and journal export auditor.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("init", help="Inspect /input materials, existing SVGs, tables, available renderers, and emit early checkpoint.")
    pi.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pi.add_argument("--input", default="/input", help="Input directory")
    pi.add_argument("--work", default="/app/work", help="Work directory")
    pi.add_argument("--output", default="/app/output", help="Output directory")
    pi.add_argument("--material", action="append", default=[], help="Extra material file (repeatable)")
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Render layered editable SVG / edit source SVG / plot chart, export PDF+PNG, audit provenance & polarity.")
    pb.add_argument("--spec", required=True, help="Path to schematic-spec.json")
    pb.add_argument("--answer-file", default="", help="Optional Markdown narrative file")
    pb.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pb.add_argument("--input", default="/input", help="Input directory")
    pb.add_argument("--index", default="/app/work/material-index.json", help="Path to material-index.json")
    pb.add_argument("--work", default="/app/work", help="Work directory")
    pb.add_argument("--output", default="/app/output", help="Output directory")
    pb.add_argument("--strict", action="store_true", help="Exit 1 on any error or warning")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
