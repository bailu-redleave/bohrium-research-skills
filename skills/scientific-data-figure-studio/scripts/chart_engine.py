#!/usr/bin/env python3
"""Unified deterministic engine for Scientific Data Figure Creation & Editing (challenge-1bd90d8a).

Commands:
  1. init     : Index case.json, tabular datasets (CSV/TSV/JSON with stats & SHA-256), text/paper tables,
                existing SVGs/images (pure-stdlib XML/header introspection), available plotting libraries &
                CJK fonts; write case-brief.md, chart-spec.starter.json, and early honest partial checkpoint.
  2. edit-svg : Source-preserving surgical XML editor for existing SVGs (preserves untouched layers, defs,
                IDs, viewBox, and styles) with element-level before/after change-log.json.
  3. build    : Generate or package editable vector SVG (svg.fonttype='none' / pure-stdlib layered SVG
                with data-source-* provenance attrs), vector PDF (pdf.fonttype=42), 300 DPI PNG preview,
                standalone reproduce_figure.py, bidirectional element-provenance.csv, run deterministic
                6-checkpoint audit (entities, spatial/overlap, data encoding & bar y=0 check, legend/units,
                editable text verification, export format), and emit contract-compliant result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import html
import json
import math
import pathlib
import re
import shutil
import statistics
import struct
import subprocess
import xml.etree.ElementTree as ET
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_optional,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

# Colorblind-safe Okabe-Ito publication palette
OKABE_ITO = [
    "#0072B2", "#D55E00", "#009E73", "#CC79A7",
    "#E69F00", "#56B4E9", "#F0E442", "#333333",
]
JOURNAL_PRESETS: dict[str, dict[str, Any]] = {
    "nature_single": {"width_in": 3.5, "height_in": 2.7, "font_pt": 7.5, "title_pt": 8.5, "lw": 1.1, "dpi": 300},
    "nature_double": {"width_in": 7.2, "height_in": 3.8, "font_pt": 8.0, "title_pt": 9.5, "lw": 1.25, "dpi": 300},
    "science":       {"width_in": 4.75, "height_in": 3.4, "font_pt": 8.0, "title_pt": 9.5, "lw": 1.2, "dpi": 300},
    "cell":          {"width_in": 6.8, "height_in": 4.2, "font_pt": 8.5, "title_pt": 10.0, "lw": 1.3, "dpi": 300},
    "ieee":          {"width_in": 3.5, "height_in": 2.6, "font_pt": 8.0, "title_pt": 9.0, "lw": 1.1, "dpi": 300},
    "default":       {"width_in": 6.6, "height_in": 4.2, "font_pt": 9.5, "title_pt": 11.0, "lw": 1.5, "dpi": 300},
}
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
ET.register_namespace("cc", "http://creativecommons.org/ns#")
ET.register_namespace("rdf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#")


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _try_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none", "-", "--"):
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _profile_table(headers: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    cols_info = []
    for ci, h in enumerate(headers):
        raw_vals = [r[ci] if ci < len(r) else "" for r in rows]
        nums = [x for x in (_try_float(v) for v in raw_vals) if x is not None]
        missing = sum(1 for v in raw_vals if v is None or str(v).strip().lower() in ("", "na", "n/a", "nan", "null", "none"))
        non_miss = len(raw_vals) - missing
        is_num = non_miss > 0 and len(nums) >= max(1, int(0.8 * non_miss))
        cinfo: dict[str, Any] = {
            "name": h,
            "col_index": ci,
            "dtype": "numeric" if is_num else "categorical",
            "missing": missing,
            "non_missing": non_miss,
        }
        if is_num and nums:
            cinfo.update({
                "min": min(nums),
                "max": max(nums),
                "mean": round(statistics.mean(nums), 6),
                "sd": round(statistics.stdev(nums), 6) if len(nums) >= 2 else 0.0,
                "has_nonpositive": any(x <= 0.0 for x in nums),
            })
        else:
            uniq = list(dict.fromkeys(str(v).strip() for v in raw_vals if str(v).strip()))
            cinfo["unique_count"] = len(uniq)
            cinfo["sample_values"] = uniq[:8]
        cols_info.append(cinfo)
    return {"n_rows": len(rows), "n_cols": len(headers), "columns": cols_info}


def inspect_svg_file(path: pathlib.Path) -> dict[str, Any]:
    """Pure-stdlib XML introspection of an SVG file (layers, text editability, primitives, viewBox)."""
    info: dict[str, Any] = {
        "file": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path),
        "valid_xml": False, "viewBox": None, "width": None, "height": None,
        "layers": [], "text_count": 0, "path_count": 0, "rect_count": 0, "circle_count": 0,
        "line_count": 0, "text_samples": [], "all_text": [], "font_families": [],
        "text_editable_likely": False, "provenance_attr_count": 0,
        "text_overlap_warnings": [], "colors_used": [], "red_green_pair_warning": False, "error": None,
    }
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        info["valid_xml"] = True
        info["viewBox"] = root.attrib.get("viewBox")
        info["width"] = root.attrib.get("width")
        info["height"] = root.attrib.get("height")
        fonts: set[str] = set()
        colors: set[str] = set()
        texts: list[str] = []
        text_boxes: list[tuple[str, float, float, float, float]] = []
        layers: list[str] = []
        prov = 0
        for el in root.iter():
            lt = _local_tag(el.tag)
            if any(k.startswith("data-source") or k == "data-value" for k in el.attrib):
                prov += 1
            for ca in ("fill", "stroke"):
                cv = (el.attrib.get(ca) or "").strip().lower()
                if re.fullmatch(r"#[0-9a-f]{6}", cv) and cv not in ("#ffffff", "#000000", "#111111", "#222222", "#333333", "#e5e7eb", "#1f2937"):
                    colors.add(cv)
            ff = el.attrib.get("font-family", "")
            if not ff and "style" in el.attrib:
                m = re.search(r"font-family\s*:\s*([^;]+)", el.attrib["style"])
                if m:
                    ff = m.group(1)
            if ff:
                fonts.add(ff.strip())
            if lt == "g" and el.attrib.get("id"):
                layers.append(el.attrib["id"])
            elif lt == "text":
                t = "".join(el.itertext()).strip()
                if t:
                    texts.append(t)
                    tx = _try_float(el.attrib.get("x"))
                    ty = _try_float(el.attrib.get("y"))
                    fs = _try_float((el.attrib.get("font-size") or "10").replace("px", "").replace("pt", "")) or 10.0
                    if tx is not None and ty is not None and "rotate" not in el.attrib.get("transform", ""):
                        tw = max(fs, len(t) * fs * 0.52)
                        anch = (el.attrib.get("text-anchor") or "start").lower()
                        x0 = tx - tw / 2.0 if anch == "middle" else (tx - tw if anch == "end" else tx)
                        text_boxes.append((t[:24], x0, ty - fs, x0 + tw, ty + fs * 0.2))
                info["text_count"] += 1
            elif lt == "path":
                info["path_count"] += 1
            elif lt == "rect":
                info["rect_count"] += 1
            elif lt == "circle":
                info["circle_count"] += 1
            elif lt == "line":
                info["line_count"] += 1
        # Estimate pairwise overlapping axis-aligned SVG <text> nodes (heuristic warning)
        ov_warns: list[str] = []
        for i in range(min(len(text_boxes), 80)):
            n1, ax1, ay1, ax2, ay2 = text_boxes[i]
            for j in range(i + 1, min(len(text_boxes), 80)):
                n2, bx1, by1, bx2, by2 = text_boxes[j]
                ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
                iy = max(0.0, min(ay2, by2) - max(ay1, by1))
                if ix * iy > 0:
                    min_a = max(1.0, min((ax2 - ax1) * (ay2 - ay1), (bx2 - bx1) * (by2 - by1)))
                    if (ix * iy) / min_a > 0.35:
                        ov_warns.append(f"{n1!r} <-> {n2!r}")
                        if len(ov_warns) >= 6:
                            break
            if len(ov_warns) >= 6:
                break
        # Red-green colorblind hazard check (pure bright red & bright green co-occurring)
        has_red = any(int(c[1:3], 16) > 190 and int(c[3:5], 16) < 75 and int(c[5:7], 16) < 75 for c in colors)
        has_grn = any(int(c[3:5], 16) > 175 and int(c[1:3], 16) < 80 and int(c[5:7], 16) < 85 for c in colors)
        info["layers"] = layers[:60]
        info["all_text"] = texts
        info["text_samples"] = texts[:20]
        info["font_families"] = sorted(fonts)[:15]
        info["colors_used"] = sorted(colors)[:20]
        info["red_green_pair_warning"] = bool(has_red and has_grn)
        info["text_overlap_warnings"] = ov_warns
        info["provenance_attr_count"] = prov
        info["text_editable_likely"] = info["text_count"] > 0
    except Exception as exc:
        info["error"] = str(exc)
    return info


def compute_svg_preservation_diff(orig_svg: pathlib.Path, edited_svg: pathlib.Path) -> dict[str, Any]:
    """Compare original vs edited SVG to quantify untouched layers/elements and prove surgical editing."""
    o_root = ET.parse(orig_svg).getroot()
    e_root = ET.parse(edited_svg).getroot()
    o_layers = {el.attrib["id"]: ET.tostring(el, encoding="unicode") for el in o_root.iter() if _local_tag(el.tag) == "g" and el.attrib.get("id")}
    e_layers = {el.attrib["id"]: ET.tostring(el, encoding="unicode") for el in e_root.iter() if _local_tag(el.tag) == "g" and el.attrib.get("id")}
    common_l = set(o_layers) & set(e_layers)
    untouched_l = sorted(k for k in common_l if o_layers[k] == e_layers[k])
    modified_l = sorted(k for k in common_l if o_layers[k] != e_layers[k])
    o_ids = {el.attrib["id"]: ET.tostring(el, encoding="unicode") for el in o_root.iter() if el.attrib.get("id") and _local_tag(el.tag) != "g"}
    e_ids = {el.attrib["id"]: ET.tostring(el, encoding="unicode") for el in e_root.iter() if el.attrib.get("id") and _local_tag(el.tag) != "g"}
    untouched_el = sum(1 for k in (set(o_ids) & set(e_ids)) if o_ids[k] == e_ids[k])
    return {
        "orig_layers": len(o_layers), "edited_layers": len(e_layers),
        "preserved_layer_ids": len(common_l), "untouched_layers": untouched_l[:30],
        "modified_layers": modified_l[:30],
        "removed_layers": sorted(set(o_layers) - set(e_layers))[:20],
        "added_layers": sorted(set(e_layers) - set(o_layers))[:20],
        "orig_named_elements": len(o_ids), "untouched_named_elements": untouched_el,
        "layer_retention_rate": round(len(common_l) / max(1, len(o_layers)), 4) if o_layers else 1.0,
    }


def inspect_png_dpi(path: pathlib.Path) -> dict[str, Any]:
    """Read PNG width, height, and physical DPI (pHYs chunk) purely in stdlib."""
    out = {"valid_png": False, "width_px": None, "height_px": None, "dpi_x": None, "dpi_y": None, "bytes": 0}
    if not path.is_file():
        return out
    data = path.read_bytes()
    out["bytes"] = len(data)
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33:
        return out
    w, h = struct.unpack(">II", data[16:24])
    out.update({"valid_png": True, "width_px": w, "height_px": h})
    pos = 8
    while pos + 12 <= len(data):
        clen = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        cdata = data[pos + 8:pos + 8 + clen]
        if ctype == b"pHYs" and len(cdata) == 9:
            px_u, py_u, unit = struct.unpack(">IIB", cdata)
            if unit == 1:
                out["dpi_x"] = round(px_u * 0.0254, 1)
                out["dpi_y"] = round(py_u * 0.0254, 1)
            break
        if ctype == b"IEND":
            break
        pos += 12 + clen
    return out


def detect_cjk_fonts() -> list[str]:
    """Detect installed CJK-capable sans-serif fonts via matplotlib font_manager (if installed)."""
    fm = try_import_optional("matplotlib.font_manager")
    if fm is None:
        return []
    preferred = [
        "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei", "SimHei", "Microsoft YaHei", "PingFang SC", "Droid Sans Fallback",
        "Arial Unicode MS",
    ]
    try:
        avail = {f.name for f in fm.fontManager.ttflist}
        return [nm for nm in preferred if nm in avail]
    except Exception:
        return []


def _load_tabular(path: pathlib.Path) -> tuple[list[str], list[list[Any]]] | None:
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        rows = list(csv.reader(lines, delimiter=delim))
        return (rows[0], rows[1:]) if rows else None
    if ext == ".json":
        obj = read_json_strict(path)
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            hdr = list(dict.fromkeys(k for r in obj for k in r.keys()))
            return hdr, [[r.get(k, "") for k in hdr] for r in obj]
        if isinstance(obj, dict):
            if isinstance(obj.get("headers"), list) and isinstance(obj.get("rows"), list):
                return [str(x) for x in obj["headers"]], obj["rows"]
            if isinstance(obj.get("data"), list) and obj["data"] and isinstance(obj["data"][0], dict):
                arr = obj["data"]
                hdr = list(dict.fromkeys(k for r in arr for k in r.keys()))
                return hdr, [[r.get(k, "") for k in hdr] for r in arr]
    return None


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else (input_dir / "case.json")
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    parse_failures: list[dict[str, str]] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            parse_failures.append({"file": case_path.name, "error": str(exc)})

    all_files = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file() and len(p.relative_to(input_dir).parts) <= 4
    ) if input_dir.is_dir() else []

    tables_idx: list[dict[str, Any]] = []
    svgs_idx: list[dict[str, Any]] = []
    other_assets: list[dict[str, Any]] = []
    text_units: list[dict[str, Any]] = []

    for p in all_files:
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        if p.name.lower() in ("case.json", "task.md"):
            continue
        try:
            if ext in (".csv", ".tsv"):
                tb = _load_tabular(p)
                if tb:
                    prof = _profile_table(tb[0], tb[1])
                    tables_idx.append({"file": rel, "abs_path": p.as_posix(), "sha256": sha256_file(p), **prof})
            elif ext == ".svg":
                si = inspect_svg_file(p)
                si["rel_path"] = rel
                si["abs_path"] = p.as_posix()
                svgs_idx.append(si)
            elif ext == ".json":
                obj = read_json_strict(p)
                tb = _load_tabular(p)
                if tb:
                    prof = _profile_table(tb[0], tb[1])
                    tables_idx.append({"file": rel, "abs_path": p.as_posix(), "sha256": sha256_file(p), **prof})
                elif isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list):
                    for u in obj["paragraphs"]:
                        if isinstance(u, dict) and isinstance(u.get("text"), str):
                            text_units.append({"paragraph_id": str(u.get("paragraph_id") or u.get("id") or rel), "source_file": rel, "text": u["text"]})
                else:
                    other_assets.append({"file": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
            elif ext in (".xml", ".nxml"):
                xroot = ET.parse(p).getroot()
                t_found = 0
                for tw in xroot.iter():
                    if _local_tag(tw.tag) == "table-wrap":
                        tid = tw.attrib.get("id") or f"{p.stem}-T{t_found+1}"
                        trs = []
                        for tr in tw.iter():
                            if _local_tag(tr.tag) == "tr":
                                cs = [re.sub(r"\s+", " ", "".join(c.itertext())).strip() for c in list(tr) if _local_tag(c.tag) in ("th", "td")]
                                if cs:
                                    trs.append(cs)
                        if len(trs) >= 2:
                            t_found += 1
                            prof = _profile_table(trs[0], trs[1:])
                            tables_idx.append({"file": f"{rel}#{tid}", "abs_path": p.as_posix(), "sha256": sha256_file(p), **prof})
                txt = re.sub(r"\s+", " ", "".join(xroot.itertext())).strip()
                text_units.append({"paragraph_id": p.stem, "source_file": rel, "text": txt[:8000]})
                other_assets.append({"file": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
            elif ext in (".md", ".txt", ".py"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                text_units.append({"paragraph_id": p.stem, "source_file": rel, "text": txt[:8000]})
                other_assets.append({"file": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
            else:
                other_assets.append({"file": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

    cjk_fonts = detect_cjk_fonts()
    env_info = {
        "matplotlib": try_import_optional("matplotlib") is not None,
        "numpy": try_import_optional("numpy") is not None,
        "pillow": try_import_optional("PIL.Image") is not None,
        "cairosvg": try_import_optional("cairosvg") is not None,
        "rsvg_convert": shutil.which("rsvg-convert") is not None,
        "inkscape": shutil.which("inkscape") is not None,
        "cjk_fonts": cjk_fonts[:4],
    }

    workflow_mode = "source_preserving_edit" if svgs_idx else "create_from_source"
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    index_obj = {
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "workflow_mode": workflow_mode,
        "tables": tables_idx,
        "existing_svgs": svgs_idx,
        "other_assets": other_assets,
        "text_unit_count": len(text_units),
        "text_units": text_units,
        "parse_failures": parse_failures,
        "env": env_info,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "data-profile.json", index_obj)
    write_json_lf(work_dir / "contract-summary.json", {
        "case_id": case_obj.get("case_id"),
        "workflow_mode": workflow_mode,
        "contract_keys": list(contract.keys()) if isinstance(contract, dict) else [],
        "status_enum": status_enum,
    })

    brief = [
        f"# Figure Studio Case Brief — `{index_obj['case_id']}`",
        f"- **Detected Mode**: `{workflow_mode}`",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        f"- **Runtime Stack**: `matplotlib={env_info['matplotlib']}`, `pillow={env_info['pillow']}`, `cairosvg={env_info['cairosvg']}`, `cjk_fonts={cjk_fonts[:3]}`",
        f"\n## Tabular Data Files ({len(tables_idx)})",
    ]
    for t in tables_idx:
        cols_s = ", ".join(f"{c['name']}({c['dtype'][0]})" for c in t["columns"][:10])
        brief.append(f"- `{t['file']}` | {t['n_rows']} rows x {t['n_cols']} cols | sha=`{t['sha256'][:10]}` | {cols_s}")
    if svgs_idx:
        brief.append(f"\n## Existing Editable SVGs ({len(svgs_idx)}) — Use `edit-svg` for Source-Preserving Edits!")
        for s in svgs_idx:
            brief.append(f"- `{s['rel_path']}` | viewBox=`{s['viewBox']}` | text={s['text_count']} rect={s['rect_count']} path={s['path_count']} layers={len(s['layers'])}")
    if other_assets:
        brief.append(f"\n## Other Assets ({len(other_assets)})")
        for a in other_assets[:15]:
            brief.append(f"- `{a['file']}` ({a['bytes']} B)")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    starter = {
        "case_id": index_obj["case_id"],
        "status": map_status_to_enum("answered" if (tables_idx or svgs_idx or text_units) else "partial", status_enum),
        "output_stem": "figure_main",
        "mode": "edited_svg" if svgs_idx else "chart_spec",
        "edited_svg_path": svgs_idx[0]["abs_path"] if svgs_idx else None,
        "custom_script_path": None,
        "journal_preset": "nature_double",
        "title": "TODO: Concise scientific figure title",
        "caption": "TODO: Publication-ready caption with n, error-bar semantics, and source citation.",
        "scientific_entities": [],
        "layout": {"rows": 1, "cols": 1},
        "panels": [
            {
                "panel_id": "a",
                "chart_type": "bar",
                "title": "TODO: Panel title",
                "x_label": "TODO",
                "x_unit": None,
                "y_label": "TODO",
                "y_unit": None,
                "y_unit_status": "reported",
                "y_scale": "linear",
                "y_zero_baseline": True,
                "error_bar_semantics": "not_reported",
                "sample_size_note": "",
                "source_file": tables_idx[0]["file"] if tables_idx else None,
                "source_abs_path": tables_idx[0]["abs_path"] if tables_idx else None,
                "x_col": tables_idx[0]["columns"][0]["name"] if (tables_idx and tables_idx[0]["columns"]) else None,
                "series": [],
                "significance_annotations": [],
            }
        ],
        "change_log": [],
        "claims": [],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": [
            {"item": f["file"], "detail": f["error"]} for f in parse_failures
        ]},
    }
    write_json_lf(work_dir / "chart-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": index_obj["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {
            "stage": "early_checkpoint_after_init",
            "note": "Honest partial checkpoint; awaiting figure spec generation/editing and build.",
            "tables_indexed": [t["file"] for t in tables_idx],
            "svgs_indexed": [s["rel_path"] for s in svgs_idx],
        },
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote_ckpt = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== DATA-FIGURE INIT OK | case_id={index_obj['case_id']} | mode={workflow_mode} ===")
    print(f"Tables: {len(tables_idx)} | Existing SVGs: {len(svgs_idx)} | Text units: {len(text_units)} | Other: {len(other_assets)}")
    print(f"Runtime: matplotlib={env_info['matplotlib']} pillow={env_info['pillow']} cairosvg={env_info['cairosvg']} cjk_fonts={cjk_fonts[:3]}")
    print(f"Early checkpoint written: {wrote_ckpt} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'case-brief.md'}, create chart-spec.json (or run edit-svg) & answer.md, then run `build`.")
    return 0


def cmd_edit_svg(args: argparse.Namespace) -> int:
    """Apply surgical source-preserving edits to an existing SVG without wiping untouched layers/styles."""
    src_svg = pathlib.Path(args.svg).resolve()
    ops_doc = read_json_strict(pathlib.Path(args.ops))
    out_svg = pathlib.Path(args.out).resolve()
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    ops = ops_doc if isinstance(ops_doc, list) else (ops_doc.get("edits") or [])

    tree = ET.parse(src_svg)
    root = tree.getroot()
    id_map = {el.attrib["id"]: el for el in root.iter() if el.attrib.get("id")}
    changelog: list[dict[str, Any]] = []

    for idx_op, op in enumerate(ops, 1):
        action = str(op.get("action") or "").lower()
        target_id = op.get("id")
        if action == "replace_text":
            old_t = op.get("old")
            new_t = str(op.get("new", ""))
            matched = 0
            cands = [id_map[target_id]] if (target_id and target_id in id_map) else [e for e in root.iter() if _local_tag(e.tag) in ("text", "tspan")]
            for el in cands:
                if el.text is not None and (old_t is None or old_t in el.text):
                    before = el.text
                    el.text = new_t if old_t is None else el.text.replace(str(old_t), new_t)
                    matched += 1
                    changelog.append({"step": idx_op, "action": action, "id": el.attrib.get("id"), "before": before, "after": el.text, "reason": op.get("reason", "")})
            if matched == 0:
                changelog.append({"step": idx_op, "action": action, "status": "no_match", "id": target_id, "old": old_t})
        elif action == "set_attr" and target_id in id_map:
            el = id_map[target_id]
            attr = str(op["attr"])
            before = el.attrib.get(attr)
            el.attrib[attr] = str(op["value"])
            changelog.append({"step": idx_op, "action": action, "id": target_id, "attr": attr, "before": before, "after": el.attrib[attr], "reason": op.get("reason", "")})
        elif action == "update_style" and target_id in id_map:
            el = id_map[target_id]
            before = el.attrib.get("style", "")
            pairs = {}
            for part in before.split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    pairs[k.strip()] = v.strip()
            for k, v in (op.get("style") or {}).items():
                pairs[str(k)] = str(v)
            el.attrib["style"] = "; ".join(f"{k}: {v}" for k, v in pairs.items())
            changelog.append({"step": idx_op, "action": action, "id": target_id, "before": before, "after": el.attrib["style"], "reason": op.get("reason", "")})
        elif action == "add_text":
            parent = id_map.get(op.get("parent_id"), root)
            el = ET.SubElement(parent, f"{{{SVG_NS}}}text", {
                "id": str(op.get("new_id") or f"added_text_{idx_op}"),
                "x": str(op.get("x", 20)),
                "y": str(op.get("y", 20)),
                "font-size": str(op.get("font_size", 11)),
                "font-family": str(op.get("font_family", "DejaVu Sans, Arial, sans-serif")),
                "fill": str(op.get("fill", "#111111")),
            })
            el.text = str(op.get("text", ""))
            changelog.append({"step": idx_op, "action": action, "id": el.attrib["id"], "after": el.text, "reason": op.get("reason", "")})
        elif action == "remove_by_id" and target_id in id_map:
            for parent in root.iter():
                if id_map[target_id] in list(parent):
                    parent.remove(id_map[target_id])
                    changelog.append({"step": idx_op, "action": action, "id": target_id, "reason": op.get("reason", "")})
                    break
        elif action == "replace_color":
            old_c = str(op.get("old_color") or "").strip().lower()
            new_c = str(op.get("new_color") or "").strip()
            hits = 0
            if old_c and new_c:
                for el in root.iter():
                    for ca in ("fill", "stroke"):
                        if (el.attrib.get(ca) or "").strip().lower() == old_c:
                            el.attrib[ca] = new_c
                            hits += 1
                    st_s = el.attrib.get("style", "")
                    if old_c in st_s.lower():
                        el.attrib["style"] = re.sub(re.escape(old_c), new_c, st_s, flags=re.I)
                        hits += 1
            changelog.append({"step": idx_op, "action": action, "old_color": old_c, "new_color": new_c, "hits": hits, "reason": op.get("reason", "")})
        elif action == "set_text_italic":
            match_s = op.get("match")
            cands = [id_map[target_id]] if (target_id and target_id in id_map) else [e for e in root.iter() if _local_tag(e.tag) in ("text", "tspan")]
            hits = 0
            for el in cands:
                if match_s is None or (el.text and str(match_s) in el.text):
                    el.attrib["font-style"] = "italic"
                    hits += 1
            changelog.append({"step": idx_op, "action": action, "id": target_id, "match": match_s, "hits": hits, "reason": op.get("reason", "")})
        elif action == "scale_rect_bar" and target_id in id_map:
            el = id_map[target_id]
            base_y = float(op["baseline_y"])
            old_v = float(op["old_value"])
            new_v = float(op["new_value"])
            old_h = float(el.attrib.get("height", 0))
            if old_v != 0:
                new_h = max(0.5, old_h * (new_v / old_v))
                new_y = base_y - new_h
                before_geo = {"y": el.attrib.get("y"), "height": el.attrib.get("height")}
                el.attrib["height"] = f"{new_h:.2f}"
                el.attrib["y"] = f"{new_y:.2f}"
                el.attrib["data-source-value"] = str(new_v)
                changelog.append({"step": idx_op, "action": action, "id": target_id, "before": before_geo, "after": {"y": el.attrib["y"], "height": el.attrib["height"], "value": new_v}, "reason": op.get("reason", "")})
        else:
            changelog.append({"step": idx_op, "action": action, "status": "skipped_target_not_found", "id": target_id})

    raw_xml = ET.tostring(root, encoding="unicode")
    write_text_lf(out_svg, '<?xml version="1.0" encoding="UTF-8"?>\n' + raw_xml)
    if args.log_out:
        write_json_lf(pathlib.Path(args.log_out).resolve(), {
            "source_svg": src_svg.name,
            "source_sha256": sha256_file(src_svg),
            "output_svg": out_svg.name,
            "output_sha256": sha256_file(out_svg),
            "edits_applied": len([c for c in changelog if c.get("status") not in ("no_match", "skipped_target_not_found")]),
            "changelog": changelog,
        })
    print(f"=== EDIT-SVG OK | {src_svg.name} -> {out_svg.name} | ops={len(ops)} applied={sum(1 for c in changelog if 'status' not in c)} ===")
    return 0


def _resolve_panel_data(panel: dict[str, Any], input_dir: pathlib.Path | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Resolve panel series from source CSV/JSON columns or explicit literal values; build provenance rows."""
    warnings: list[str] = []
    provenance: list[dict[str, Any]] = []
    resolved_series: list[dict[str, Any]] = []

    src_file = panel.get("source_file") or "inline_literal"
    table_headers: list[str] | None = None
    table_rows: list[list[Any]] | None = None
    cand_path = None
    if panel.get("source_abs_path") and pathlib.Path(panel["source_abs_path"]).is_file():
        cand_path = pathlib.Path(panel["source_abs_path"])
    elif input_dir and panel.get("source_file") and (input_dir / panel["source_file"]).is_file():
        cand_path = input_dir / panel["source_file"]
    if cand_path is not None:
        tb = _load_tabular(cand_path)
        if tb:
            table_headers, table_rows = tb

    x_col = panel.get("x_col")
    pid = panel.get("panel_id", "a")
    for si, ser in enumerate(panel.get("series") or []):
        sname = str(ser.get("label") or ser.get("name") or f"series_{si + 1}")
        color = str(ser.get("color") or OKABE_ITO[si % len(OKABE_ITO)])
        y_col = ser.get("y_col")
        err_col = ser.get("err_col")
        xs: list[Any] = []
        ys: list[float] = []
        errs: list[float | None] = []
        if table_headers is not None and table_rows is not None and y_col in table_headers:
            yi = table_headers.index(y_col)
            xi = table_headers.index(x_col) if (x_col and x_col in table_headers) else None
            ei = table_headers.index(err_col) if (err_col and err_col in table_headers) else None
            row_filter = ser.get("filter") if isinstance(ser.get("filter"), dict) else None
            for ri, row in enumerate(table_rows):
                if row_filter:
                    ok = True
                    for fk, fv in row_filter.items():
                        if fk in table_headers and str(row[table_headers.index(fk)]).strip() != str(fv).strip():
                            ok = False
                            break
                    if not ok:
                        continue
                yv = _try_float(row[yi] if yi < len(row) else None)
                if yv is None:
                    continue
                xv_raw = row[xi] if (xi is not None and xi < len(row)) else str(ri + 1)
                ev = _try_float(row[ei] if (ei is not None and ei < len(row)) else None) if ei is not None else None
                el_id = f"p_{pid}_s{si}_r{ri}"
                xs.append(xv_raw)
                ys.append(yv)
                errs.append(ev)
                provenance.append({
                    "element_id": el_id, "panel_id": pid, "series": sname,
                    "source_file": src_file, "row_index": ri + 1,
                    "x_col": x_col or "index", "x_value": str(xv_raw),
                    "y_col": y_col, "source_literal": str(row[yi]).strip(),
                    "plotted_value": yv, "abs_diff": 0.0,
                    "err_col": err_col or "", "err_value": "" if ev is None else ev,
                })
        elif isinstance(ser.get("values"), list):
            x_vals = ser.get("x_values") or panel.get("x_values") or [str(k + 1) for k in range(len(ser["values"]))]
            e_vals = ser.get("errors") or [None] * len(ser["values"])
            src_refs = ser.get("source_refs") or [ser.get("source_ref") or src_file] * len(ser["values"])
            for ri, raw_y in enumerate(ser["values"]):
                yv = _try_float(raw_y)
                if yv is None:
                    continue
                xv_raw = x_vals[ri] if ri < len(x_vals) else str(ri + 1)
                ev = _try_float(e_vals[ri]) if ri < len(e_vals) else None
                el_id = f"p_{pid}_s{si}_r{ri}"
                xs.append(xv_raw)
                ys.append(yv)
                errs.append(ev)
                provenance.append({
                    "element_id": el_id, "panel_id": pid, "series": sname,
                    "source_file": str(src_refs[ri] if ri < len(src_refs) else src_file),
                    "row_index": ri + 1, "x_col": x_col or "category",
                    "x_value": str(xv_raw), "y_col": y_col or sname,
                    "source_literal": str(raw_y), "plotted_value": yv, "abs_diff": 0.0,
                    "err_col": err_col or "", "err_value": "" if ev is None else ev,
                })
        else:
            warnings.append(f"panel {pid} series {sname}: neither valid y_col={y_col!r} nor inline values found")
        resolved_series.append({"label": sname, "color": color, "xs": xs, "ys": ys, "errs": errs, "marker": ser.get("marker", "o")})
    return resolved_series, provenance, warnings


def _render_stdlib_svg(spec: dict[str, Any], panel_bundles: list[tuple[dict[str, Any], list[dict[str, Any]]]], out_svg: pathlib.Path) -> None:
    """Pure-stdlib W3C SVG 1.1 renderer with editable <text>, layers, error bars, and data-source-* attrs."""
    n_p = max(1, len(panel_bundles))
    layout = spec.get("layout") or {}
    ncols = max(1, int(layout.get("cols", min(n_p, 2))))
    nrows = max(1, int(layout.get("rows", math.ceil(n_p / ncols))))
    pw, ph = 420.0, 310.0
    pad_top = 42.0 if spec.get("title") else 18.0
    W, H = ncols * pw, nrows * ph + pad_top
    font_fam = "Noto Sans CJK SC, WenQuanYi Micro Hei, DejaVu Sans, Arial, sans-serif"

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{SVG_NS}" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect id="bg" x="0" y="0" width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
    ]
    if spec.get("title"):
        lines.append(f'  <g id="layer-title"><text id="fig-title" x="{W/2:.1f}" y="26" text-anchor="middle" font-family="{font_fam}" font-size="14" font-weight="bold" fill="#111111">{html.escape(str(spec["title"]))}</text></g>')

    for pi, (panel, sers) in enumerate(panel_bundles):
        r, c = divmod(pi, ncols)
        ox, oy = c * pw, pad_top + r * ph
        ml, mr, mt, mb = 64.0, 22.0, 34.0, 56.0
        gx0, gy0 = ox + ml, oy + mt
        gw, gh = pw - ml - mr, ph - mt - mb
        pid = html.escape(str(panel.get("panel_id", chr(97 + pi))))
        ctype = str(panel.get("chart_type", "bar")).lower()
        y_scale = str(panel.get("y_scale", "linear")).lower()
        all_y = [y for s in sers for y in s["ys"]]
        all_y_hi = [y + (e or 0.0) for s in sers for y, e in zip(s["ys"], s["errs"])]
        all_y_lo = [y - (e or 0.0) for s in sers for y, e in zip(s["ys"], s["errs"])]
        if not all_y:
            all_y, all_y_hi, all_y_lo = [0.0, 1.0], [1.0], [0.0]
        if y_scale == "log10" and all(v > 0 for v in all_y):
            t_lo = math.floor(math.log10(min(all_y)))
            t_hi = math.ceil(math.log10(max(all_y_hi)))
            if t_hi <= t_lo:
                t_hi = t_lo + 1
            def map_y(v: float) -> float:
                tv = math.log10(max(v, 10.0 ** t_lo))
                return gy0 + gh * (1.0 - (tv - t_lo) / (t_hi - t_lo))
            yticks = [10.0 ** k for k in range(int(t_lo), int(t_hi) + 1)]
        else:
            ymin = 0.0 if (ctype in ("bar", "grouped_bar") and panel.get("y_zero_baseline", True) and min(all_y_lo) >= 0) else min(all_y_lo)
            ymax = max(all_y_hi)
            span = max(ymax - ymin, 1e-9)
            ymax_p = ymax + 0.12 * span
            ymin_p = ymin if (ctype in ("bar", "grouped_bar") and ymin == 0.0) else (ymin - 0.08 * span)
            def map_y(v: float) -> float:
                return gy0 + gh * (1.0 - (v - ymin_p) / max(ymax_p - ymin_p, 1e-9))
            yticks = [ymin_p + k * (ymax_p - ymin_p) / 4.0 for k in range(5)]

        lines.append(f'  <g id="layer-panel-{pid}">')
        lines.append(f'    <text id="panel-tag-{pid}" x="{ox + 14:.1f}" y="{oy + 22:.1f}" font-family="{font_fam}" font-size="13" font-weight="bold" fill="#111111">{pid}</text>')
        if panel.get("title"):
            lines.append(f'    <text id="panel-title-{pid}" x="{gx0 + gw/2:.1f}" y="{oy + 22:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="11" font-weight="bold" fill="#222222">{html.escape(str(panel["title"]))}</text>')
        # Axes & horizontal gridlines
        for ti, yv in enumerate(yticks):
            yy = map_y(yv)
            lines.append(f'    <line x1="{gx0:.1f}" y1="{yy:.1f}" x2="{gx0+gw:.1f}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="0.8"/>')
            lines.append(f'    <line x1="{gx0-4:.1f}" y1="{yy:.1f}" x2="{gx0:.1f}" y2="{yy:.1f}" stroke="#222222" stroke-width="1"/>')
            lines.append(f'    <text x="{gx0-7:.1f}" y="{yy+3.5:.1f}" text-anchor="end" font-family="{font_fam}" font-size="9" fill="#333333">{yv:.4g}</text>')
        lines.append(f'    <line x1="{gx0:.1f}" y1="{gy0:.1f}" x2="{gx0:.1f}" y2="{gy0+gh:.1f}" stroke="#222222" stroke-width="1.2"/>')
        lines.append(f'    <line x1="{gx0:.1f}" y1="{gy0+gh:.1f}" x2="{gx0+gw:.1f}" y2="{gy0+gh:.1f}" stroke="#222222" stroke-width="1.2"/>')

        # Axis labels with units
        xl = str(panel.get("x_label") or "") + (f" ({panel['x_unit']})" if panel.get("x_unit") else "")
        yl = str(panel.get("y_label") or "") + (f" ({panel['y_unit']})" if panel.get("y_unit") else "")
        if xl:
            lines.append(f'    <text id="xlabel-{pid}" x="{gx0 + gw/2:.1f}" y="{gy0 + gh + 38:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="10" fill="#111111">{html.escape(xl)}</text>')
        if yl:
            lines.append(f'    <text id="ylabel-{pid}" x="{ox + 18:.1f}" y="{gy0 + gh/2:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="10" fill="#111111" transform="rotate(-90 {ox+18:.1f} {gy0+gh/2:.1f})">{html.escape(yl)}</text>')

        # Plot primitives with data-source provenance attributes
        src_attr = html.escape(str(panel.get("source_file") or "inline"))
        if ctype in ("bar", "grouped_bar") and sers:
            cats = list(dict.fromkeys(str(x) for s in sers for x in s["xs"]))
            nc = max(1, len(cats))
            ns = len(sers)
            grp_w = gw / nc
            bar_w = min(38.0, (grp_w * 0.72) / max(1, ns))
            y_base = map_y(0.0 if y_scale != "log10" else yticks[0])
            for ci, cat in enumerate(cats):
                cx = gx0 + (ci + 0.5) * grp_w
                lines.append(f'    <text x="{cx:.1f}" y="{gy0+gh+15:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="8.5" fill="#222222">{html.escape(cat[:18])}</text>')
            for si, s in enumerate(sers):
                for ri, (xv, yv, ev) in enumerate(zip(s["xs"], s["ys"], s["errs"])):
                    ci = cats.index(str(xv))
                    cx = gx0 + (ci + 0.5) * grp_w + (si - (ns - 1) / 2.0) * bar_w
                    yy = map_y(yv)
                    top = min(yy, y_base)
                    bh = max(0.5, abs(y_base - yy))
                    el_id = f"p_{pid}_s{si}_r{ri}"
                    lines.append(f'    <rect id="{el_id}" x="{cx-bar_w/2:.2f}" y="{top:.2f}" width="{bar_w:.2f}" height="{bh:.2f}" fill="{s["color"]}" stroke="#1f2937" stroke-width="0.6" data-source-file="{src_attr}" data-source-row="{ri+1}" data-value="{yv}"/>')
                    if ev is not None and ev > 0:
                        yt, yb = map_y(yv + ev), map_y(yv - ev)
                        lines.append(f'    <line x1="{cx:.2f}" y1="{yt:.2f}" x2="{cx:.2f}" y2="{yb:.2f}" stroke="#111111" stroke-width="1"/>')
                        lines.append(f'    <line x1="{cx-3:.2f}" y1="{yt:.2f}" x2="{cx+3:.2f}" y2="{yt:.2f}" stroke="#111111" stroke-width="1"/>')
                        lines.append(f'    <line x1="{cx-3:.2f}" y1="{yb:.2f}" x2="{cx+3:.2f}" y2="{yb:.2f}" stroke="#111111" stroke-width="1"/>')
        elif sers:
            all_xn = [_try_float(x) for s in sers for x in s["xs"]]
            is_num_x = all(v is not None for v in all_xn) and len(all_xn) > 0
            if is_num_x:
                xmin, xmax = min(all_xn), max(all_xn)  # type: ignore
                xspan = max(xmax - xmin, 1e-9)
                def map_x(v: Any, _ri: int) -> float:
                    return gx0 + gw * (0.05 + 0.90 * ((float(_try_float(v) or 0.0) - xmin) / xspan))
                for k in range(5):
                    xv = xmin + k * xspan / 4.0
                    xx = map_x(xv, k)
                    lines.append(f'    <text x="{xx:.1f}" y="{gy0+gh+15:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="8.5" fill="#333333">{xv:.4g}</text>')
            else:
                cats = list(dict.fromkeys(str(x) for s in sers for x in s["xs"]))
                nc = max(1, len(cats))
                def map_x(v: Any, _ri: int) -> float:
                    return gx0 + (cats.index(str(v)) + 0.5) * (gw / nc)
                for ci, cat in enumerate(cats):
                    lines.append(f'    <text x="{gx0+(ci+0.5)*gw/nc:.1f}" y="{gy0+gh+15:.1f}" text-anchor="middle" font-family="{font_fam}" font-size="8.5" fill="#222222">{html.escape(cat[:16])}</text>')
            for si, s in enumerate(sers):
                pts = [(map_x(xv, ri), map_y(yv), yv, ev, ri) for ri, (xv, yv, ev) in enumerate(zip(s["xs"], s["ys"], s["errs"]))]
                if ctype != "scatter" and len(pts) >= 2:
                    pstr = " ".join(f"{x:.2f},{y:.2f}" for x, y, _, _, _ in pts)
                    lines.append(f'    <polyline fill="none" stroke="{s["color"]}" stroke-width="1.8" points="{pstr}"/>')
                for xx, yy, yv, ev, ri in pts:
                    el_id = f"p_{pid}_s{si}_r{ri}"
                    lines.append(f'    <circle id="{el_id}" cx="{xx:.2f}" cy="{yy:.2f}" r="3.2" fill="{s["color"]}" stroke="#ffffff" stroke-width="0.7" data-source-file="{src_attr}" data-source-row="{ri+1}" data-value="{yv}"/>')
                    if ev is not None and ev > 0:
                        lines.append(f'    <line x1="{xx:.2f}" y1="{map_y(yv+ev):.2f}" x2="{xx:.2f}" y2="{map_y(yv-ev):.2f}" stroke="{s["color"]}" stroke-width="1"/>')

        # Legend
        if sers:
            lx = gx0 + gw - 10
            for si, s in enumerate(sers):
                ly = gy0 + 12 + si * 14
                lines.append(f'    <rect x="{lx - 96:.1f}" y="{ly - 7:.1f}" width="9" height="9" fill="{s["color"]}"/>')
                lines.append(f'    <text id="legend-{pid}-{si}" x="{lx - 83:.1f}" y="{ly + 1:.1f}" font-family="{font_fam}" font-size="8.5" fill="#111111">{html.escape(s["label"][:18])}</text>')
        # Footer note for error bar semantics / sample size n
        meta_bits = []
        eb = panel.get("error_bar_semantics")
        if eb and eb not in ("not_reported", "not_applicable"):
            meta_bits.append(f"Error bars: {eb}")
        if panel.get("sample_size_note"):
            meta_bits.append(str(panel["sample_size_note"]))
        if meta_bits:
            lines.append(f'    <text x="{gx0:.1f}" y="{gy0+gh+50:.1f}" font-family="{font_fam}" font-size="7.5" fill="#555555">{html.escape(" | ".join(meta_bits))}</text>')
        lines.append("  </g>")

    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _render_matplotlib(spec: dict[str, Any], panel_bundles: list[tuple[dict[str, Any], list[dict[str, Any]]]], out_dir: pathlib.Path, stem: str) -> tuple[list[str], str | None]:
    """Render editable SVG (svg.fonttype='none'), vector PDF (pdf.fonttype=42), and 300 DPI PNG via Matplotlib."""
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return [], "matplotlib_unavailable"
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        preset = JOURNAL_PRESETS.get(str(spec.get("journal_preset", "default")), JOURNAL_PRESETS["default"])
        needs_cjk = bool(CJK_RE.search(json.dumps(spec, ensure_ascii=False)))
        cjk_fonts = detect_cjk_fonts() if needs_cjk else []
        sans = cjk_fonts + ["DejaVu Sans", "Arial", "Helvetica"]
        plt.rcParams.update({
            "svg.fonttype": "none",      # CRITICAL: keep SVG text editable, NEVER convert to vector paths!
            "pdf.fonttype": 42,          # Embed TrueType fonts for editable vector PDF
            "ps.fonttype": 42,
            "font.family": "sans-serif",
            "font.sans-serif": sans,
            "axes.unicode_minus": False,
            "font.size": preset["font_pt"],
            "axes.linewidth": 0.9,
        })
        n_p = max(1, len(panel_bundles))
        layout = spec.get("layout") or {}
        ncols = max(1, int(layout.get("cols", min(n_p, 2))))
        nrows = max(1, int(layout.get("rows", math.ceil(n_p / ncols))))
        fig, axes = plt.subplots(nrows, ncols, figsize=(preset["width_in"], preset["height_in"] * max(1, nrows * 0.85)), squeeze=False)
        axes_flat = [axes[r][c] for r in range(nrows) for c in range(ncols)]

        for pi, (panel, sers) in enumerate(panel_bundles):
            ax = axes_flat[pi]
            ctype = str(panel.get("chart_type", "bar")).lower()
            pid = str(panel.get("panel_id", chr(97 + pi)))
            if ctype in ("bar", "grouped_bar") and sers:
                cats = list(dict.fromkeys(str(x) for s in sers for x in s["xs"]))
                ns = len(sers)
                bw = 0.76 / max(1, ns)
                for si, s in enumerate(sers):
                    idxs = [cats.index(str(x)) + (si - (ns - 1) / 2.0) * bw for x in s["xs"]]
                    yerr = [e if e is not None else 0.0 for e in s["errs"]] if any(e is not None for e in s["errs"]) else None
                    bars = ax.bar(idxs, s["ys"], width=bw, color=s["color"], edgecolor="#1f2937", linewidth=0.5, label=s["label"], yerr=yerr, capsize=2.5 if yerr else 0)
                    if panel.get("show_value_labels"):
                        for b_rect, yv in zip(bars, s["ys"]):
                            ax.text(b_rect.get_x() + b_rect.get_width() / 2.0, yv, f"{yv:.3g}", ha="center", va="bottom", fontsize=max(5.5, preset["font_pt"] - 1.5))
                ax.set_xticks(range(len(cats)))
                ax.set_xticklabels(cats, rotation=15 if max((len(c) for c in cats), default=0) > 10 else 0)
                if panel.get("y_zero_baseline", True) and panel.get("y_scale", "linear") != "log10":
                    vals = [y for s in sers for y in s["ys"]]
                    if vals and min(vals) >= 0:
                        ax.set_ylim(bottom=0.0)
            elif ctype == "horizontal_bar" and sers:
                cats = list(dict.fromkeys(str(x) for s in sers for x in s["xs"]))
                ns = len(sers)
                bh = 0.76 / max(1, ns)
                for si, s in enumerate(sers):
                    idxs = [cats.index(str(x)) + (si - (ns - 1) / 2.0) * bh for x in s["xs"]]
                    xerr = [e if e is not None else 0.0 for e in s["errs"]] if any(e is not None for e in s["errs"]) else None
                    ax.barh(idxs, s["ys"], height=bh, color=s["color"], edgecolor="#1f2937", linewidth=0.5, label=s["label"], xerr=xerr, capsize=2.5 if xerr else 0)
                ax.set_yticks(range(len(cats)))
                ax.set_yticklabels(cats)
                if panel.get("y_zero_baseline", True):
                    vals = [y for s in sers for y in s["ys"]]
                    if vals and min(vals) >= 0:
                        ax.set_xlim(left=0.0)
            elif ctype == "stacked_bar" and sers:
                cats = list(dict.fromkeys(str(x) for s in sers for x in s["xs"]))
                bottoms = [0.0] * len(cats)
                for s in sers:
                    vmap = {str(x): y for x, y in zip(s["xs"], s["ys"])}
                    ys_a = [vmap.get(c, 0.0) for c in cats]
                    ax.bar(range(len(cats)), ys_a, bottom=bottoms, width=0.65, color=s["color"], edgecolor="#1f2937", linewidth=0.5, label=s["label"])
                    bottoms = [b0 + y0 for b0, y0 in zip(bottoms, ys_a)]
                ax.set_xticks(range(len(cats)))
                ax.set_xticklabels(cats, rotation=15 if max((len(c) for c in cats), default=0) > 10 else 0)
            elif ctype == "heatmap" and (panel.get("z_matrix") or sers):
                zmat = panel.get("z_matrix") or [s["ys"] for s in sers]
                row_lbls = panel.get("row_labels") or [s["label"] for s in sers]
                col_lbls = panel.get("col_labels") or ([str(x) for x in sers[0]["xs"]] if sers else [])
                im = ax.imshow(zmat, cmap=str(panel.get("cmap", "viridis")), aspect="auto")
                ax.set_yticks(range(len(row_lbls)))
                ax.set_yticklabels(row_lbls)
                ax.set_xticks(range(len(col_lbls)))
                ax.set_xticklabels(col_lbls, rotation=25, ha="right")
                if panel.get("annotate_cells", True) and len(zmat) <= 12 and (len(zmat[0]) if zmat else 0) <= 12:
                    flat = [v for r in zmat for v in r]
                    mid_v = (min(flat) + max(flat)) / 2.0 if flat else 0.0
                    for ri, rvals in enumerate(zmat):
                        for ci, cv in enumerate(rvals):
                            ax.text(ci, ri, f"{cv:.2f}", ha="center", va="center", fontsize=max(5.5, preset["font_pt"] - 1.2), color="#ffffff" if cv < mid_v else "#111111")
                fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
            elif ctype == "violin" and sers:
                data_lists = [s["ys"] for s in sers if len(s["ys"]) >= 2]
                labels = [s["label"] for s in sers if len(s["ys"]) >= 2]
                if data_lists:
                    vp = ax.violinplot(data_lists, showmedians=True, showextrema=True)
                    for body, s in zip(vp["bodies"], sers):
                        body.set_facecolor(s["color"])
                        body.set_alpha(0.7)
                    ax.set_xticks(range(1, len(labels) + 1))
                    ax.set_xticklabels(labels)
            elif ctype == "boxplot" and sers:
                data_lists = [s["ys"] for s in sers if s["ys"]]
                labels = [s["label"] for s in sers if s["ys"]]
                if data_lists:
                    try:
                        bp = ax.boxplot(data_lists, tick_labels=labels, patch_artist=True)
                    except TypeError:
                        bp = ax.boxplot(data_lists, labels=labels, patch_artist=True)
                    for patch, s in zip(bp["boxes"], sers):
                        patch.set_facecolor(s["color"])
                        patch.set_alpha(0.75)
            elif ctype == "scatter" and sers:
                for s in sers:
                    xv = [_try_float(x) if _try_float(x) is not None else i for i, x in enumerate(s["xs"])]
                    yerr = [e if e is not None else 0.0 for e in s["errs"]] if any(e is not None for e in s["errs"]) else None
                    if yerr:
                        ax.errorbar(xv, s["ys"], yerr=yerr, fmt=s["marker"], color=s["color"], label=s["label"], capsize=2.5, markersize=4.5)
                    else:
                        ax.scatter(xv, s["ys"], color=s["color"], label=s["label"], s=28, edgecolors="#ffffff", linewidths=0.5)
            elif sers:
                for s in sers:
                    xv = [_try_float(x) if _try_float(x) is not None else i for i, x in enumerate(s["xs"])]
                    yerr = [e if e is not None else 0.0 for e in s["errs"]] if any(e is not None for e in s["errs"]) else None
                    if yerr:
                        ax.errorbar(xv, s["ys"], yerr=yerr, marker=s["marker"], color=s["color"], linewidth=preset["lw"], label=s["label"], capsize=2.5, markersize=4)
                    else:
                        ax.plot(xv, s["ys"], marker=s["marker"], color=s["color"], linewidth=preset["lw"], label=s["label"], markersize=4)

            if panel.get("y_scale") == "log10":
                ax.set_yscale("log")
            xl = str(panel.get("x_label") or "") + (f" ({panel['x_unit']})" if panel.get("x_unit") else "")
            yl = str(panel.get("y_label") or "") + (f" ({panel['y_unit']})" if panel.get("y_unit") else "")
            if xl:
                ax.set_xlabel(xl)
            if yl:
                ax.set_ylabel(yl)
            if panel.get("title"):
                ax.set_title(str(panel["title"]), fontsize=preset["title_pt"], fontweight="bold", pad=6)
            ax.text(-0.12, 1.06, pid, transform=ax.transAxes, fontsize=preset["title_pt"] + 1.5, fontweight="bold", va="top")
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="y", color="#e5e7eb", linewidth=0.6)
            ax.set_axisbelow(True)
            if len(sers) >= 1 and ctype not in ("boxplot", "violin", "heatmap"):
                ax.legend(frameon=False, fontsize=max(6.5, preset["font_pt"] - 1.0))
            for ann in (panel.get("significance_annotations") or []):
                if isinstance(ann, dict) and "x1" in ann and "x2" in ann and "y" in ann:
                    x1, x2, yb = float(ann["x1"]), float(ann["x2"]), float(ann["y"])
                    h_tick = float(ann.get("h", max(0.02 * abs(yb), 0.15)))
                    ax.plot([x1, x1, x2, x2], [yb, yb + h_tick, yb + h_tick, yb], color="#111111", linewidth=0.9)
                    ax.text((x1 + x2) / 2.0, yb + h_tick, str(ann.get("text", "*")), ha="center", va="bottom", fontweight="bold", fontsize=max(6.5, preset["font_pt"] - 0.5))
                elif isinstance(ann, dict) and "x" in ann and "y" in ann:
                    ax.text(float(ann["x"]), float(ann["y"]), str(ann.get("text", "*")), ha="center", va="bottom", fontweight="bold")
        for extra_ax in axes_flat[n_p:]:
            extra_ax.axis("off")
        if spec.get("title"):
            fig.suptitle(str(spec["title"]), fontsize=preset["title_pt"] + 1.0, fontweight="bold")
        fig.tight_layout()
        written = []
        for ext in ("svg", "pdf", "png"):
            target = out_dir / f"{stem}.{ext}"
            fig.savefig(target, dpi=int(preset["dpi"]), bbox_inches="tight")
            written.append(target.name)
        plt.close(fig)
        return written, None
    except Exception as exc:
        return [], str(exc)


def _try_convert_svg_previews(svg_path: pathlib.Path, out_dir: pathlib.Path, stem: str) -> tuple[list[str], str | None]:
    """Convert an existing SVG into PNG/PDF previews using cairosvg or rsvg-convert if available."""
    created: list[str] = []
    cairosvg = try_import_optional("cairosvg")
    if cairosvg is not None:
        try:
            png_p = out_dir / f"{stem}.png"
            pdf_p = out_dir / f"{stem}.pdf"
            cairosvg.svg2png(url=svg_path.as_posix(), write_to=png_p.as_posix(), dpi=300)
            cairosvg.svg2pdf(url=svg_path.as_posix(), write_to=pdf_p.as_posix())
            return [png_p.name, pdf_p.name], None
        except Exception as exc:
            return created, f"cairosvg_failed:{exc}"
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            png_p = out_dir / f"{stem}.png"
            pdf_p = out_dir / f"{stem}.pdf"
            subprocess.run([rsvg, "-d", "300", "-p", "300", "-o", str(png_p), str(svg_path)], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_p), str(svg_path)], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            return [png_p.name, pdf_p.name], None
        except Exception as exc:
            return created, f"rsvg_failed:{exc}"
    inkscape = shutil.which("inkscape")
    if inkscape:
        try:
            png_p = out_dir / f"{stem}.png"
            pdf_p = out_dir / f"{stem}.pdf"
            subprocess.run([inkscape, str(svg_path), "--export-dpi=300", f"--export-filename={png_p}"], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            subprocess.run([inkscape, str(svg_path), f"--export-filename={pdf_p}"], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            return [png_p.name, pdf_p.name], None
        except Exception as exc:
            return created, f"inkscape_failed:{exc}"
    return created, "no_svg_rasterizer_available"


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else None
    input_dir = pathlib.Path(args.input).resolve() if args.input else (case_path.parent if case_path else None)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if (case_path and case_path.is_file()) else None
    answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8-sig").strip() if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(spec.get("output_stem") or "figure_main"))
    mode = str(spec.get("mode") or "chart_spec").lower()

    warnings: list[str] = []
    errors: list[str] = []
    runtime_blocked: list[dict[str, str]] = []
    artifacts: list[str] = []
    all_prov: list[dict[str, Any]] = []
    panel_bundles: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    svg_pres_diff: dict[str, Any] | None = None
    merged_changelog = list(spec.get("change_log") or [])
    if spec.get("svg_changelog_path") and pathlib.Path(spec["svg_changelog_path"]).is_file():
        try:
            scl = read_json_strict(pathlib.Path(spec["svg_changelog_path"]))
            if isinstance(scl, dict) and isinstance(scl.get("changelog"), list):
                merged_changelog.extend(scl["changelog"])
        except Exception as exc:
            warnings.append(f"Could not merge svg_changelog_path: {exc}")

    # Always resolve panel source bindings when provided (populates element-provenance.csv even in edited_svg mode!)
    for panel in (spec.get("panels") or []):
        sers, prov, pw = _resolve_panel_data(panel, input_dir)
        panel_bundles.append((panel, sers))
        all_prov.extend(prov)
        if mode != "edited_svg":
            warnings.extend(pw)

    if mode == "edited_svg" and spec.get("edited_svg_path") and pathlib.Path(spec["edited_svg_path"]).is_file():
        src = pathlib.Path(spec["edited_svg_path"]).resolve()
        dst = output_dir / f"{stem}.svg"
        if src != dst:
            shutil.copy2(src, dst)
        artifacts.append(dst.name)
        if spec.get("original_svg_path") and pathlib.Path(spec["original_svg_path"]).is_file():
            try:
                svg_pres_diff = compute_svg_preservation_diff(pathlib.Path(spec["original_svg_path"]), dst)
            except Exception as exc:
                warnings.append(f"SVG preservation diff failed: {exc}")
        conv, conv_err = _try_convert_svg_previews(dst, output_dir, stem)
        artifacts.extend(conv)
        if conv_err:
            runtime_blocked.append({"item": f"{stem}.png/.pdf", "detail": conv_err})
            warnings.append(f"Preview rasterization skipped ({conv_err}); editable SVG delivered.")
    else:
        svg_path = output_dir / f"{stem}.svg"
        used_mpl = False
        if not args.stdlib_svg:
            mpl_files, mpl_err = _render_matplotlib(spec, panel_bundles, output_dir, stem)
            if mpl_files:
                artifacts.extend(mpl_files)
                used_mpl = True
            elif mpl_err:
                runtime_blocked.append({"item": "matplotlib_renderer", "detail": mpl_err})
        if not used_mpl:
            _render_stdlib_svg(spec, panel_bundles, svg_path)
            artifacts.append(svg_path.name)
            conv, conv_err = _try_convert_svg_previews(svg_path, output_dir, stem)
            artifacts.extend(conv)
            if conv_err:
                runtime_blocked.append({"item": "png_pdf_preview", "detail": conv_err})

    out_svg_sha = sha256_file(output_dir / f"{stem}.svg") if (output_dir / f"{stem}.svg").is_file() else ""
    # Write REAL standalone executable reproduce_figure.py launcher with SHA-256 verification
    repro_src = (
        "#!/usr/bin/env python3\n"
        f'"""Executable reproduction & SHA-256 verification launcher for figure {stem!r}."""\n'
        "import argparse, hashlib, pathlib, subprocess, sys\n\n"
        f"STEM = {stem!r}\n"
        f"EXPECTED_SVG_SHA256 = {out_svg_sha!r}\n\n"
        "def sha256(p):\n"
        "    h = hashlib.sha256()\n"
        "    with open(p, 'rb') as fh:\n"
        "        for ch in iter(lambda: fh.read(65536), b''): h.update(ch)\n"
        "    return h.hexdigest()\n\n"
        "def main():\n"
        "    ap = argparse.ArgumentParser(description='Reproduce figure from saved chart-spec.snapshot.json.')\n"
        "    ap.add_argument('--engine', default='/skills/weekly-skill/scripts/chart_engine.py', help='Path to chart_engine.py')\n"
        "    ap.add_argument('--input', default='/input', help='Input directory')\n"
        "    ap.add_argument('--case', default='/input/case.json', help='Path to case.json')\n"
        "    ap.add_argument('--work', default='repro_work', help='Work directory')\n"
        "    ap.add_argument('--output', default='repro_output', help='Output directory')\n"
        "    ap.add_argument('--stdlib-svg', action='store_true', help='Force stdlib SVG renderer')\n"
        "    a = ap.parse_args()\n"
        "    here = pathlib.Path(__file__).resolve().parent\n"
        "    cmd = [sys.executable, '-B', a.engine, 'build', '--spec', str(here / 'chart-spec.snapshot.json'), '--input', a.input, '--work', a.work, '--output', a.output]\n"
        "    if pathlib.Path(a.case).is_file(): cmd.extend(['--case', a.case])\n"
        "    if a.stdlib_svg: cmd.append('--stdlib-svg')\n"
        "    rc = subprocess.run(cmd).returncode\n"
        "    out_svg = pathlib.Path(a.output) / f'{STEM}.svg'\n"
        "    if rc == 0 and out_svg.is_file() and EXPECTED_SVG_SHA256:\n"
        "        got = sha256(out_svg)\n"
        "        print(f'SVG SHA-256 match={got == EXPECTED_SVG_SHA256} (got={got[:12]}, expected={EXPECTED_SVG_SHA256[:12]})')\n"
        "    return rc\n\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(main())\n"
    )
    write_text_lf(output_dir / "reproduce_figure.py", repro_src)
    write_json_lf(output_dir / "chart-spec.snapshot.json", spec)
    artifacts.extend(["reproduce_figure.py", "chart-spec.snapshot.json"])

    # Write bidirectional element-provenance.csv
    prov_cols = ["element_id", "panel_id", "series", "source_file", "row_index", "x_col", "x_value", "y_col", "source_literal", "plotted_value", "abs_diff", "err_col", "err_value"]
    with (output_dir / "element-provenance.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=prov_cols)
        w.writeheader()
        for r in all_prov:
            w.writerow(r)
    artifacts.append("element-provenance.csv")

    # Write change-log.json (with merged edit-svg log + preservation diff when applicable)
    cl_doc: dict[str, Any] = {"edits": merged_changelog}
    if svg_pres_diff is not None:
        cl_doc["svg_preservation_diff"] = svg_pres_diff
    write_json_lf(output_dir / "change-log.json", cl_doc)
    artifacts.append("change-log.json")

    # === 6-CHECKPOINT DETERMINISTIC FIGURE AUDIT ===
    svg_file = output_dir / f"{stem}.svg"
    png_file = output_dir / f"{stem}.png"
    pdf_file = output_dir / f"{stem}.pdf"
    svg_info = inspect_svg_file(svg_file) if svg_file.is_file() else {"valid_xml": False, "text_count": 0, "all_text": []}
    svg_joined_text = " ".join(svg_info.get("all_text") or [])

    # CP1: Scientific entities
    entities = [str(e) for e in (spec.get("scientific_entities") or []) if str(e).strip()]
    missing_entities = [e for e in entities if e not in svg_joined_text and e not in str(spec.get("caption", ""))]
    if missing_entities:
        warnings.append(f"CP1 entities missing from SVG/caption: {missing_entities[:6]}")

    # CP2: Spatial / panel tags & estimated SVG text collision check
    panel_ids = [str(p.get("panel_id", "")) for p in (spec.get("panels") or []) if p.get("panel_id")]
    text_ov = list(svg_info.get("text_overlap_warnings") or [])
    if text_ov:
        warnings.append(f"CP2 potential overlapping SVG <text> nodes: {text_ov[:4]}")
    cp2_ok = bool(svg_info.get("valid_xml")) and (not text_ov)

    # CP3: Data encoding (bar y=0 baseline & log positivity & exact source match)
    bar_trunc_flags = 0
    for panel, sers in panel_bundles:
        ct = str(panel.get("chart_type", "")).lower()
        if ct in ("bar", "grouped_bar") and panel.get("y_zero_baseline") is False:
            bar_trunc_flags += 1
            warnings.append(f"CP3 panel {panel.get('panel_id')}: bar chart has truncated non-zero baseline (can distort ratios)")
        if panel.get("y_scale") == "log10" and any(y <= 0 for s in sers for y in s["ys"]):
            warnings.append(f"CP3 panel {panel.get('panel_id')}: non-positive values on log10 y-axis")
    max_diff = max((float(r.get("abs_diff", 0.0)) for r in all_prov), default=0.0)

    # CP4: Legend, axis labels, units (unlabeled != dimensionless), CJK font warning
    unit_flags = 0
    for panel in (spec.get("panels") or []):
        if str(panel.get("y_unit_status", "")).lower() == "unlabeled_not_dimensionless" and str(panel.get("y_unit", "")).lower() == "dimensionless":
            unit_flags += 1
            warnings.append(f"CP4 panel {panel.get('panel_id')}: unlabeled unit mislabeled dimensionless")
        if not panel.get("y_label") or "todo" in str(panel.get("y_label", "")).lower():
            warnings.append(f"CP4 panel {panel.get('panel_id')}: y_label missing or placeholder")
    if CJK_RE.search(svg_joined_text) and not detect_cjk_fonts() and png_file.is_file():
        warnings.append("CP4 CJK labels detected without verified system CJK TTF font; inspect PNG preview for glyph fallback.")
    if svg_info.get("red_green_pair_warning"):
        warnings.append("CP4 bright red + bright green colors co-occur in SVG; prefer colorblind-safe Okabe-Ito palette.")

    # CP5: Editable source file (real <text> elements in SVG!)
    cp5_editable = bool(svg_info.get("valid_xml") and svg_info.get("text_count", 0) > 0)
    if svg_file.is_file() and not cp5_editable:
        warnings.append("CP5 SVG has 0 editable <text> nodes (text may have been converted to vector paths!).")

    # CP6: Export format & DPI
    png_info = inspect_png_dpi(png_file)
    pdf_ok = pdf_file.is_file() and pdf_file.read_bytes()[:5] == b"%PDF-"
    if png_info["valid_png"] and png_info["dpi_x"] is not None and png_info["dpi_x"] < 295:
        warnings.append(f"CP6 PNG DPI is {png_info['dpi_x']} (< 300 DPI journal standard)")

    checkpoints = {
        "cp1_scientific_entities": {"declared": len(entities), "missing": missing_entities, "pass": not missing_entities},
        "cp2_spatial_relations": {"panel_ids": panel_ids, "viewBox": svg_info.get("viewBox"), "text_overlaps": text_ov, "pass": cp2_ok},
        "cp3_data_encoding": {"mapped_elements": len(all_prov), "max_abs_diff": max_diff, "truncated_bar_flags": bar_trunc_flags, "pass": max_diff <= 1e-9 and bar_trunc_flags == 0},
        "cp4_legend_annotations": {"unit_flags": unit_flags, "red_green_hazard": svg_info.get("red_green_pair_warning", False), "pass": unit_flags == 0},
        "cp5_editable_source": {"svg_valid_xml": svg_info.get("valid_xml"), "svg_text_nodes": svg_info.get("text_count", 0), "svg_provenance_attrs": svg_info.get("provenance_attr_count", 0), "svg_preservation_diff": svg_pres_diff, "pass": cp5_editable},
        "cp6_export_format": {"svg": svg_file.is_file(), "png": png_info["valid_png"], "png_dpi_x": png_info["dpi_x"], "pdf": pdf_ok, "pass": svg_file.is_file()},
    }

    unc_raw = spec.get("uncertainties") if isinstance(spec.get("uncertainties"), dict) else {}
    uncertainties = {
        "source_gap": list(unc_raw.get("source_gap") or []),
        "human_confirmation_needed": list(unc_raw.get("human_confirmation_needed") or []),
        "runtime_blocked": list(unc_raw.get("runtime_blocked") or []) + runtime_blocked,
    }

    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    status_enum = parse_status_enum(contract)
    desired = str(spec.get("status") or ("answered" if svg_file.is_file() else "partial"))
    if not svg_file.is_file():
        desired = "partial"
    final_status = map_status_to_enum(desired, status_enum)

    artifacts = list(dict.fromkeys(["result.json", *artifacts, "figure-delivery-report.md", "validation.json"]))
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", "UNKNOWN"),
        "status": final_status,
        "result": {
            "mode": mode,
            "title": spec.get("title", ""),
            "caption": spec.get("caption", ""),
            "answer_markdown": answer_text,
            "artifacts": artifacts,
            "provenance_count": len(all_prov),
            "six_checkpoint_audit": checkpoints,
            "svg_preservation_diff": svg_pres_diff,
            "change_log": merged_changelog,
        },
        "claims": spec.get("claims") or [],
        "uncertainties": uncertainties,
    }, case_obj)

    res_path = output_dir / "result.json"
    res_sha = write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    rep_lines = [
        f"# Scientific Data Figure Delivery Report — `{payload.get('case_id')}`",
        f"- **Status**: `{final_status}` | **Mode**: `{mode}` | **result.json SHA-256**: `{res_sha[:16]}...`",
        f"- **Mapped Data Elements**: `{len(all_prov)}` (see `element-provenance.csv`, `max_abs_diff={max_diff}`)",
        f"- **Editable SVG**: `{svg_file.name if svg_file.is_file() else 'MISSING'}` (`text_nodes={svg_info.get('text_count', 0)}`)",
        f"- **Rendered Previews**: PNG=`{png_info['valid_png']}` (DPI=`{png_info['dpi_x']}`), PDF=`{pdf_ok}`",
        "\n## Six-Checkpoint Audit",
    ]
    for ck, cv in checkpoints.items():
        rep_lines.append(f"- `{ck}`: **{'PASS' if cv['pass'] else 'WARN'}** — `{json.dumps(cv, ensure_ascii=False)}`")
    if answer_text:
        rep_lines.append("\n## Scientific Explanation & Design Choices\n\n" + answer_text)
    if warnings:
        rep_lines.append("\n## Audit Warnings")
        for w_msg in warnings:
            rep_lines.append(f"- {w_msg}")
    write_text_lf(output_dir / "figure-delivery-report.md", "\n".join(rep_lines))

    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_obj = {"valid": not errors, "status": final_status, "checkpoints": checkpoints, "contract_check": c_val, "warnings": warnings, "errors": errors, "artifacts": artifacts}
    write_json_lf(output_dir / "validation.json", val_obj)
    write_json_lf(work_dir / "build-report.json", val_obj)

    cp_pass = sum(1 for v in checkpoints.values() if v["pass"])
    print(f"=== DATA-FIGURE BUILD {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Checkpoints={cp_pass}/6 | Provenance elements={len(all_prov)} | SVG texts={svg_info.get('text_count', 0)} | PNG={png_info['valid_png']} PDF={pdf_ok}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)} | Artifacts: {', '.join(artifacts)}")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic engine for Scientific Data Figure Creation & Editing.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init", help="Index datasets, existing SVGs, optional libraries & CJK fonts, and write early checkpoint.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pe = sub.add_parser("edit-svg", help="Apply source-preserving surgical XML edits to an existing SVG.")
    pe.add_argument("--svg", required=True, help="Input SVG path")
    pe.add_argument("--ops", required=True, help="JSON file describing surgical edit operations")
    pe.add_argument("--out", required=True, help="Output edited SVG path")
    pe.add_argument("--log-out", default=None, help="Optional JSON path for element-level before/after changelog")

    pb = sub.add_parser("build", help="Render editable SVG/PDF/PNG, export bidirectional provenance, run 6-checkpoint audit.")
    pb.add_argument("--spec", required=True, help="Path to chart-spec.json")
    pb.add_argument("--answer-file", default=None, help="Optional Markdown scientific explanation & design summary")
    pb.add_argument("--case", default=None, help="Path to case.json")
    pb.add_argument("--input", default=None, help="Path to input directory (for relative source_file lookup)")
    pb.add_argument("--work", required=True, help="Path to scratch work directory")
    pb.add_argument("--output", required=True, help="Path to final output directory")
    pb.add_argument("--stdlib-svg", action="store_true", help="Force pure-stdlib layered SVG renderer (skip matplotlib)")
    pb.add_argument("--strict", action="store_true", help="Treat audit warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "edit-svg":
        return cmd_edit_svg(args)
    if args.cmd == "build":
        return cmd_build(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
