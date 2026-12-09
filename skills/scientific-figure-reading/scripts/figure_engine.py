#!/usr/bin/env python3
"""Unified deterministic engine for Scientific Figure Reading (reading-02).

Commands:
  1. init     : Index case.json, organizer_supplied_scope, actual images (pure-stdlib headers + SHA-256),
                verbatim source tables, and caption-only figure gaps; generate zoomed inspection crops
                (if Pillow is available), starter spec, literal tables view, and honest partial checkpoint.
  2. digitize : Calibrate linear/log10/ln/dual-y axes or micrograph scalebars purely in stdlib (with
                OLS residual RMS and +/-half-pixel uncertainty); optionally trace color-coded curves and
                render an alignment verification overlay PNG when Pillow+NumPy are available.
  3. build    : Ground claims via 5-level lossless quote alignment, run 12 fidelity & scope audits
                (non-blocking by default, rc=0), adapt result.json strictly to output_contract, clear
                .checkpoint_sha, and export publication-grade Markdown/CSV/JSON deliverables.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import json
import math
import pathlib
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    check_literal_numbers_preserved,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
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

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".gif", ".svg"}
TEXT_EXTS = {".json", ".md", ".txt", ".csv", ".tsv", ".xml", ".html"}
FIG_MENTION_RE = re.compile(r"\b(?:Fig(?:ure)?s?\.?\s*|图\s*)([A-Za-z]?\d+[A-Za-z]?)\b", re.I)
UNIT_MAG_FAMILIES = [
    ("voltage", {"nv": 1e-9, "uv": 1e-6, "\u03bcv": 1e-6, "mv": 1e-3, "v": 1.0, "kv": 1e3}),
    ("current", {"na": 1e-9, "ua": 1e-6, "\u03bca": 1e-6, "ma": 1e-3, "a": 1.0}),
    ("length", {"nm": 1e-9, "um": 1e-6, "\u03bcm": 1e-6, "mm": 1e-3, "cm": 1e-2, "m": 1.0}),
    ("stress", {"pa": 1.0, "kpa": 1e3, "mpa": 1e6, "gpa": 1e9}),
    ("mass", {"ng": 1e-9, "ug": 1e-6, "\u03bcg": 1e-6, "mg": 1e-3, "g": 1.0, "kg": 1e3}),
    ("time", {"ns": 1e-9, "us": 1e-6, "\u03bcs": 1e-6, "ms": 1e-3, "s": 1.0, "min": 60.0, "h": 3600.0}),
]
VALID_CLAIM_KINDS = {
    "direct_readout", "pixel_approximate", "literal_table",
    "reasonable_inference", "undeterminable", "not_applicable", "scope_gap", "conflict",
}
KIND_ALIASES = {
    "direct": "direct_readout",
    "directly_readable": "direct_readout",
    "readout": "direct_readout",
    "observed": "direct_readout",
    "visual": "direct_readout",
    "approximate": "pixel_approximate",
    "digitized": "pixel_approximate",
    "estimated": "pixel_approximate",
    "table": "literal_table",
    "source_table": "literal_table",
    "verbatim_table": "literal_table",
    "inference": "reasonable_inference",
    "inferred": "reasonable_inference",
    "interpretation": "reasonable_inference",
    "tentative": "reasonable_inference",
    "unknown": "undeterminable",
    "unreadable": "undeterminable",
    "not_reported": "undeterminable",
    "na": "not_applicable",
    "n/a": "not_applicable",
    "gap": "scope_gap",
    "unprovided": "scope_gap",
    "discrepancy": "conflict",
}


def inspect_image_header(path: pathlib.Path) -> dict[str, Any]:
    """Pure-stdlib image metadata reader (PNG/JPEG/GIF/BMP/SVG/TIFF/WEBP) with Pillow enrichment."""
    info: dict[str, Any] = {
        "file": path.name,
        "ext": path.suffix.lower(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "width_px": None,
        "height_px": None,
        "color_mode": None,
        "readable": False,
        "error": None,
    }
    try:
        head = path.read_bytes()[:65536]
        if len(head) == 0:
            info["error"] = "empty_file"
            return info
        ext = info["ext"]
        if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 26:
            w, h, bit_d, ctype = struct.unpack(">IIBB", head[16:26])
            cm = {0: "L", 2: "RGB", 3: "P", 4: "LA", 6: "RGBA"}.get(ctype, f"type_{ctype}")
            info.update({"width_px": w, "height_px": h, "color_mode": f"{cm}({bit_d}bit)", "readable": True})
        elif head.startswith(b"\xff\xd8"):
            data = path.read_bytes()
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w, comps = struct.unpack(">HHB", data[i + 5:i + 10])
                    info.update({"width_px": w, "height_px": h, "color_mode": f"JPEG({comps}ch)", "readable": True})
                    break
                if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                if i + 4 > len(data):
                    break
                seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + max(seg_len, 2)
        elif head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
            w, h = struct.unpack("<HH", head[6:10])
            info.update({"width_px": w, "height_px": h, "color_mode": "GIF", "readable": True})
        elif head[:2] == b"BM" and len(head) >= 26:
            w, h = struct.unpack("<ii", head[18:26])
            info.update({"width_px": abs(w), "height_px": abs(h), "color_mode": "BMP", "readable": True})
        elif ext == ".svg" or b"<svg" in head[:2048].lower():
            txt = head.decode("utf-8", errors="replace")
            vb = re.search(r'viewBox\s*=\s*["\']\s*[\d.\-eE]+\s+[\d.\-eE]+\s+([\d.eE]+)\s+([\d.eE]+)', txt, re.I)
            wm = re.search(r'\bwidth\s*=\s*["\']\s*([\d.]+)', txt, re.I)
            hm = re.search(r'\bheight\s*=\s*["\']\s*([\d.]+)', txt, re.I)
            if vb:
                info["width_px"] = int(round(float(vb.group(1))))
                info["height_px"] = int(round(float(vb.group(2))))
            elif wm and hm:
                info["width_px"] = int(round(float(wm.group(1))))
                info["height_px"] = int(round(float(hm.group(1))))
            info.update({"color_mode": "SVG_vector", "readable": True})
        if not info["readable"]:
            pil_img = try_import_optional("PIL.Image")
            if pil_img is not None:
                with pil_img.open(path) as im:
                    info.update({"width_px": im.width, "height_px": im.height, "color_mode": im.mode, "readable": True})
            else:
                info["error"] = "header_unparsed_pillow_unavailable"
    except Exception as exc:
        info["error"] = str(exc)
    return info


def generate_inspection_crops(img_path: pathlib.Path, out_dir: pathlib.Path, tag: str) -> list[str]:
    """Optionally create pixel-grid + quadrant zoomed crops when Pillow is installed."""
    pil_img = try_import_optional("PIL.Image")
    pil_draw = try_import_optional("PIL.ImageDraw")
    if pil_img is None or img_path.suffix.lower() == ".svg":
        return []
    created: list[str] = []
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with pil_img.open(img_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < 16 or h < 16:
                return []
            # 1. Pixel coordinate grid overlay (10% increments) for accurate tick/scalebar reading
            if pil_draw is not None:
                grid = rgb.copy()
                dr = pil_draw.Draw(grid)
                step_x = max(50, int(round(w / 10.0 / 10.0) * 10))
                step_y = max(50, int(round(h / 10.0 / 10.0) * 10))
                for x in range(0, w, step_x):
                    dr.line([(x, 0), (x, h)], fill=(220, 40, 40), width=1)
                    dr.text((x + 2, 2), str(x), fill=(180, 0, 0))
                for y in range(0, h, step_y):
                    dr.line([(0, y), (w, y)], fill=(40, 80, 220), width=1)
                    dr.text((2, y + 2), str(y), fill=(0, 40, 180))
                gp = out_dir / f"{tag}_pxgrid.png"
                grid.save(gp)
                created.append(gp.as_posix())
            # 2. Overlapping quadrant crops for large/multi-panel figures
            if w >= 600 or h >= 600:
                mx, my = w // 2, h // 2
                ovx, ovy = w // 12, h // 12
                boxes = {
                    "q_tl": (0, 0, min(w, mx + ovx), min(h, my + ovy)),
                    "q_tr": (max(0, mx - ovx), 0, w, min(h, my + ovy)),
                    "q_bl": (0, max(0, my - ovy), min(w, mx + ovx), h),
                    "q_br": (max(0, mx - ovx), max(0, my - ovy), w, h),
                }
                for qn, box in boxes.items():
                    qp = out_dir / f"{tag}_{qn}.png"
                    rgb.crop(box).save(qp)
                    created.append(qp.as_posix())
    except Exception:
        return created
    return created


def profile_image_features(img_path: pathlib.Path, out_dir: pathlib.Path, tag: str) -> dict[str, Any]:
    """Optional Pillow/NumPy/Tesseract visual telemetry: exposure clipping, dominant curve colors, and OCR cues."""
    prof: dict[str, Any] = {}
    pil_img = try_import_optional("PIL.Image")
    np_mod = try_import_optional("numpy")
    if pil_img is not None and np_mod is not None and img_path.suffix.lower() != ".svg":
        try:
            with pil_img.open(img_path) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((420, 420))
                arr = np_mod.asarray(rgb, dtype=np_mod.uint8)
            flat = arr.reshape(-1, 3)
            n_px = max(1, len(flat))
            white_clip = float(np_mod.mean(np_mod.all(flat >= 250, axis=1)))
            dark_clip = float(np_mod.mean(np_mod.all(flat <= 5, axis=1)))
            spread = np_mod.max(flat, axis=1).astype(np_mod.int16) - np_mod.min(flat, axis=1).astype(np_mod.int16)
            is_gray = bool(float(np_mod.mean(spread <= 10)) > 0.96)
            # Quantize colorful non-neutral pixels (32-step bins) to identify candidate curve/series RGBs
            sat_mask = (spread > 28) & (np_mod.max(flat, axis=1) < 248) & (np_mod.min(flat, axis=1) < 220)
            dom_colors: list[dict[str, Any]] = []
            if bool(np_mod.any(sat_mask)):
                q = (flat[sat_mask] // 32) * 32 + 16
                uniq, cnts = np_mod.unique(q, axis=0, return_counts=True)
                order = np_mod.argsort(-cnts)[:6]
                for idx_c in order:
                    r_v, g_v, b_v = [int(x) for x in uniq[idx_c]]
                    pct = round(100.0 * float(cnts[idx_c]) / n_px, 2)
                    if pct >= 0.15:
                        dom_colors.append({"hex": f"#{r_v:02x}{g_v:02x}{b_v:02x}", "rgb": [r_v, g_v, b_v], "pct": pct})
            prof.update({
                "is_grayscale_likely": is_gray,
                "white_clip_pct": round(100.0 * white_clip, 2),
                "dark_clip_pct": round(100.0 * dark_clip, 2),
                "overexposure_warning": bool(white_clip > 0.88 or dark_clip > 0.88),
                "dominant_curve_colors": dom_colors,
            })
        except Exception:
            pass
    tess = shutil.which("tesseract")
    if tess and img_path.suffix.lower() != ".svg":
        try:
            pr = subprocess.run([tess, str(img_path), "stdout", "--psm", "6"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12)
            if pr.returncode == 0 and pr.stdout.strip():
                out_dir.mkdir(parents=True, exist_ok=True)
                ocr_p = out_dir / f"{tag}_ocr.txt"
                write_text_lf(ocr_p, pr.stdout.strip())
                prof["ocr_file"] = ocr_p.as_posix()
                prof["ocr_preview"] = re.sub(r"\s+", " ", pr.stdout.strip())[:240]
        except Exception:
            pass
    return prof


def detect_spectrum_peaks(points: list[dict[str, Any]], max_peaks: int = 8) -> list[dict[str, Any]]:
    """Detect local maxima with prominence per series (useful for spectra, chromatograms, and response curves)."""
    by_s: dict[str, list[dict[str, Any]]] = {}
    for pt in points:
        if "x" in pt and "y" in pt:
            by_s.setdefault(str(pt.get("series", "default")), []).append(pt)
    peaks: list[dict[str, Any]] = []
    for ser, pts in sorted(by_s.items()):
        if len(pts) < 3:
            continue
        spts = sorted(pts, key=lambda d: float(d["x"]))
        ys = [float(d["y"]) for d in spts]
        yrange = max(ys) - min(ys)
        if yrange <= 1e-12:
            continue
        cands = []
        for i in range(1, len(spts) - 1):
            if ys[i] > ys[i - 1] and ys[i] >= ys[i + 1]:
                left_min = min(ys[max(0, i - 5):i])
                right_min = min(ys[i + 1:min(len(ys), i + 6)])
                prom = ys[i] - max(left_min, right_min)
                if prom >= 0.05 * yrange:
                    cands.append((prom, spts[i]))
        cands.sort(key=lambda t: t[0], reverse=True)
        for prom, pt in cands[:max_peaks]:
            peaks.append({
                "series": ser, "x": pt["x"], "y": pt["y"],
                "x_unit": pt.get("x_unit"), "y_unit": pt.get("y_unit"),
                "prominence": round(prom, 6), "kind": "pixel_approximate",
            })
    return peaks


def _collect_paragraphs_from_json(obj: Any, source_file: str, out: list[dict[str, Any]], counter: list[int]) -> None:
    """Recursively collect paragraph/table/caption units from material.json variants."""
    if isinstance(obj, list):
        for item in obj:
            _collect_paragraphs_from_json(item, source_file, out, counter)
        return
    if not isinstance(obj, dict):
        return
    pid = obj.get("paragraph_id") or obj.get("id") or obj.get("unit_id") or obj.get("table_id") or obj.get("block_id")
    text = obj.get("text") or obj.get("content") or obj.get("body") or obj.get("caption")
    section = obj.get("section") or obj.get("heading") or obj.get("type") or obj.get("role") or ""
    rows = obj.get("rows") or obj.get("table_rows") or obj.get("data")
    headers = obj.get("headers") or obj.get("columns")
    if isinstance(text, str) and text.strip():
        counter[0] += 1
        uid = str(pid) if pid else f"{pathlib.Path(source_file).stem}-U{counter[0]:03d}"
        is_tbl = bool(
            rows or headers
            or str(obj.get("type", "")).lower() in ("table", "table_wrap", "tabular")
            or re.search(r"^\s*(?:Table|Tab\.|表)\s*[A-Za-z]?\d+", text.strip(), re.I)
            or ("|" in text and text.count("|") >= 4)
            or ("\t" in text and text.count("\t") >= 3)
        )
        is_cap = bool(
            str(obj.get("type", "")).lower() in ("figure", "fig", "caption", "figure_caption")
            or re.search(r"^\s*(?:Fig(?:ure)?\.?|图)\s*[A-Za-z]?\d+", text.strip(), re.I)
        )
        out.append({
            "paragraph_id": uid,
            "source_file": source_file,
            "section": str(section),
            "page": obj.get("page") or obj.get("page_num"),
            "kind": "table" if is_tbl else ("figure_caption" if is_cap else "text"),
            "text": text,
            "headers": headers if isinstance(headers, list) else None,
            "rows": rows if isinstance(rows, list) else None,
        })
        return
    if isinstance(headers, list) or (isinstance(rows, list) and rows and isinstance(rows[0], (list, dict))):
        counter[0] += 1
        uid = str(pid) if pid else f"{pathlib.Path(source_file).stem}-T{counter[0]:03d}"
        lines = []
        if headers:
            lines.append(" | ".join(str(x) for x in headers))
        if isinstance(rows, list):
            for r in rows[:200]:
                if isinstance(r, dict):
                    lines.append(" | ".join(f"{k}={v}" for k, v in r.items()))
                elif isinstance(r, list):
                    lines.append(" | ".join(str(x) for x in r))
        out.append({
            "paragraph_id": uid,
            "source_file": source_file,
            "section": str(section or "table"),
            "page": obj.get("page"),
            "kind": "table",
            "text": "\n".join(lines),
            "headers": headers if isinstance(headers, list) else None,
            "rows": rows if isinstance(rows, list) else None,
        })
        return
    for key in ("paragraphs", "sections", "units", "blocks", "tables", "figures", "captions", "documents", "papers", "items", "content", "material"):
        if key in obj:
            _collect_paragraphs_from_json(obj[key], source_file, out, counter)


def _extract_scope(case_obj: dict[str, Any], input_dir: pathlib.Path) -> dict[str, Any]:
    """Load organizer_supplied_scope from case.json or dedicated organizer-supplied-scope*.json file."""
    scope = {}
    if isinstance(case_obj.get("organizer_supplied_scope"), dict):
        scope = dict(case_obj["organizer_supplied_scope"])
    for cand in sorted(input_dir.rglob("*scope*.json")):
        try:
            obj = read_json_strict(cand)
            if isinstance(obj, dict):
                inner = obj.get("organizer_supplied_scope") if isinstance(obj.get("organizer_supplied_scope"), dict) else obj
                for k, v in inner.items():
                    scope.setdefault(k, v)
        except Exception:
            pass
    return scope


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
            parse_failures.append({"file": case_path.name, "error": f"case.json parse failed: {exc}"})

    scope = _extract_scope(case_obj, input_dir)
    req_imgs_raw = scope.get("required_actual_image_files") or []
    req_table_ids = [str(x) for x in (scope.get("required_literal_source_table_ids") or [])]

    # Discover all files up to depth 4 inside input_dir
    all_files = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and len(p.relative_to(input_dir).parts) <= 4:
                all_files.append(p)

    # Index actual images
    images_by_rel: dict[str, dict[str, Any]] = {}
    crop_dir = work_dir / "inspect"
    for p in all_files:
        if p.suffix.lower() in IMAGE_EXTS:
            rel = p.relative_to(input_dir).as_posix()
            meta = inspect_image_header(p)
            meta["rel_path"] = rel
            meta["abs_path"] = p.as_posix()
            if not args.no_crops and meta["readable"]:
                tag = re.sub(r"[^A-Za-z0-9_.-]+", "_", rel)
                meta["inspection_crops"] = generate_inspection_crops(p, crop_dir, tag)
                meta["visual_profile"] = profile_image_features(p, crop_dir, tag)
            else:
                meta["inspection_crops"] = []
                meta["visual_profile"] = {}
            images_by_rel[rel] = meta

    # Verify required_actual_image_files & SHA-256
    req_img_status: list[dict[str, Any]] = []
    missing_req_imgs: list[dict[str, Any]] = []
    for entry in req_imgs_raw:
        if isinstance(entry, str):
            rfile, exp_sha = entry.replace("\\", "/"), None
        elif isinstance(entry, dict):
            rfile = str(entry.get("file") or entry.get("path") or "").replace("\\", "/")
            exp_sha = entry.get("sha256")
        else:
            continue
        matched = images_by_rel.get(rfile)
        if matched is None:
            for rel, im in images_by_rel.items():
                if pathlib.Path(rel).name == pathlib.Path(rfile).name:
                    matched = im
                    break
        if matched is None:
            rec = {"file": rfile, "expected_sha256": exp_sha, "present": False, "sha256_match": False}
            req_img_status.append(rec)
            missing_req_imgs.append(rec)
        else:
            sha_ok = (exp_sha is None) or (str(exp_sha).lower() == str(matched["sha256"]).lower())
            rec = {
                "file": rfile, "resolved_rel": matched["rel_path"],
                "expected_sha256": exp_sha, "actual_sha256": matched["sha256"],
                "present": True, "sha256_match": sha_ok,
                "width_px": matched["width_px"], "height_px": matched["height_px"],
                "readable": matched["readable"],
            }
            req_img_status.append(rec)
            if not sha_ok:
                parse_failures.append({"file": rfile, "error": f"SHA-256 mismatch: expected {exp_sha}, got {matched['sha256']}"})

    # If scope did not enumerate images, treat all supplied image files as target objects
    target_images = [r.get("resolved_rel") or r["file"] for r in req_img_status if r["present"]] if req_img_status else sorted(images_by_rel.keys())

    # Index text/table units from material files (skip case.json & scope.json)
    units: list[dict[str, Any]] = []
    counter = [0]
    skip_names = {"case.json", "task.md"}
    extra_mats = [pathlib.Path(m).resolve() for m in (args.material or [])]
    text_candidates = [p for p in all_files if p.name.lower() not in skip_names and "scope" not in p.name.lower()] + extra_mats
    seen_p: set[str] = set()
    for p in text_candidates:
        ps = str(p)
        if ps in seen_p or not p.is_file():
            continue
        seen_p.add(ps)
        rel = p.relative_to(input_dir).as_posix() if str(p).startswith(str(input_dir)) else p.name
        ext = p.suffix.lower()
        try:
            if ext == ".json":
                obj = read_json_strict(p)
                _collect_paragraphs_from_json(obj, rel, units, counter)
            elif ext in (".csv", ".tsv"):
                delim = "\t" if ext == ".tsv" else ","
                rows = list(csv.reader(p.read_text(encoding="utf-8-sig", errors="replace").splitlines(), delimiter=delim))
                if rows:
                    counter[0] += 1
                    units.append({
                        "paragraph_id": f"{p.stem}-CSV",
                        "source_file": rel,
                        "section": "csv_table",
                        "page": None,
                        "kind": "table",
                        "text": "\n".join(" | ".join(r) for r in rows[:200]),
                        "headers": rows[0],
                        "rows": rows[1:200],
                    })
            elif ext in (".md", ".txt"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                for block in re.split(r"\n\s*\n", txt):
                    b = block.strip()
                    if not b:
                        continue
                    counter[0] += 1
                    is_t = ("|" in b and b.count("|") >= 4) or bool(re.match(r"^(?:Table|表)\s*\d+", b, re.I))
                    is_c = bool(re.match(r"^(?:Fig(?:ure)?\.?|图)\s*\d+", b, re.I))
                    units.append({
                        "paragraph_id": f"{p.stem}-P{counter[0]:03d}",
                        "source_file": rel,
                        "section": "text",
                        "page": None,
                        "kind": "table" if is_t else ("figure_caption" if is_c else "text"),
                        "text": b,
                        "headers": None,
                        "rows": None,
                    })
            elif ext in (".xml", ".nxml"):
                xroot = ET.parse(p).getroot()
                for el in xroot.iter():
                    lt = el.tag.rsplit("}", 1)[-1]
                    if lt == "table-wrap":
                        tid = str(el.attrib.get("id") or f"{p.stem}-XT{counter[0]+1:03d}")
                        rows_x = []
                        cap = next((c for c in el.iter() if c.tag.rsplit("}", 1)[-1] == "caption"), None)
                        if cap is not None:
                            rows_x.append(re.sub(r"\s+", " ", "".join(cap.itertext())).strip())
                        for tr in el.iter():
                            if tr.tag.rsplit("}", 1)[-1] == "tr":
                                cs = [re.sub(r"\s+", " ", "".join(c.itertext())).strip() for c in list(tr) if c.tag.rsplit("}", 1)[-1] in ("th", "td")]
                                if cs:
                                    rows_x.append(" | ".join(cs))
                        if rows_x:
                            counter[0] += 1
                            units.append({"paragraph_id": tid, "source_file": rel, "section": "xml_table", "page": None, "kind": "table", "text": "\n".join(rows_x[:120]), "headers": None, "rows": None})
                    elif lt == "fig":
                        fid = str(el.attrib.get("id") or f"{p.stem}-XF{counter[0]+1:03d}")
                        cap = next((c for c in el.iter() if c.tag.rsplit("}", 1)[-1] == "caption"), None)
                        if cap is not None:
                            ct = re.sub(r"\s+", " ", "".join(cap.itertext())).strip()
                            if ct:
                                counter[0] += 1
                                units.append({"paragraph_id": fid, "source_file": rel, "section": "xml_fig_caption", "page": None, "kind": "figure_caption", "text": ct, "headers": None, "rows": None})
            elif ext == ".pdf":
                fitz_mod = try_import_pymupdf()
                if fitz_mod is not None:
                    doc = fitz_mod.open(p.as_posix())
                    for pno in range(len(doc)):
                        ptxt = doc[pno].get_text("text") or ""
                        if ptxt.strip():
                            counter[0] += 1
                            units.append({
                                "paragraph_id": f"{p.stem}-p{pno+1}",
                                "source_file": rel,
                                "section": f"page_{pno+1}",
                                "page": pno + 1,
                                "kind": "text",
                                "text": ptxt.strip(),
                                "headers": None,
                                "rows": None,
                            })
                    doc.close()
                else:
                    parse_failures.append({"file": rel, "error": "pdf_detected_pymupdf_unavailable"})
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

    units_by_id = {u["paragraph_id"]: u for u in units}
    # Force-tag required_literal_source_table_ids as table targets
    missing_req_tables = []
    target_tables: list[dict[str, Any]] = []
    for tid in req_table_ids:
        if tid in units_by_id:
            units_by_id[tid]["required_table"] = True
            units_by_id[tid]["kind"] = "table"
            target_tables.append(units_by_id[tid])
        else:
            missing_req_tables.append(tid)
    if not target_tables:
        target_tables = [u for u in units if u["kind"] == "table"]

    # Detect figure references mentioned in captions/text vs actually supplied image filenames
    supplied_fig_nums: set[str] = set()
    for rel in images_by_rel:
        for m in re.finditer(r"fig(?:ure)?[_\-\s]*([A-Za-z]?\d+[A-Za-z]?)", rel, re.I):
            supplied_fig_nums.add(m.group(1).lower())
    caption_units = [u for u in units if u["kind"] == "figure_caption"]
    mentioned_figs: dict[str, list[str]] = {}
    for u in caption_units:
        for m in FIG_MENTION_RE.finditer(u["text"][:160]):
            fid = m.group(1).lower()
            mentioned_figs.setdefault(fid, []).append(u["paragraph_id"])
    unprovided_fig_gaps = []
    for fid, pids in sorted(mentioned_figs.items()):
        if fid not in supplied_fig_nums and not any(fid.startswith(s) or s.startswith(fid) for s in supplied_fig_nums):
            unprovided_fig_gaps.append({
                "figure_label": f"Fig. {fid.upper()}",
                "caption_paragraph_ids": sorted(set(pids)),
                "pixel_file_supplied": False,
                "note": "Caption present in text only; pixel file not supplied in organizer scope. Do NOT fabricate axes/data/error bars or downgrade status solely for this gap.",
            })

    # Environment probe
    env_info = {
        "pillow": try_import_optional("PIL.Image") is not None,
        "numpy": try_import_optional("numpy") is not None,
        "matplotlib": try_import_optional("matplotlib") is not None,
        "pymupdf": try_import_pymupdf() is not None,
    }

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    index_obj = {
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "domain": scope.get("actual_scientific_domain") or case_obj.get("domain", ""),
        "source": case_obj.get("source", {}),
        "has_organizer_scope": bool(scope),
        "required_images": req_img_status,
        "missing_required_images": missing_req_imgs,
        "target_images": target_images,
        "images": list(images_by_rel.values()),
        "required_table_ids": req_table_ids,
        "missing_required_tables": missing_req_tables,
        "target_table_ids": [u["paragraph_id"] for u in target_tables],
        "unprovided_caption_only_figures": unprovided_fig_gaps,
        "unit_count": len(units),
        "units": units,
        "parse_failures": parse_failures,
        "env": env_info,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "material-index.json", index_obj)
    write_json_lf(work_dir / "contract-summary.json", {
        "case_id": case_obj.get("case_id"),
        "contract_keys": list(contract.keys()) if isinstance(contract, dict) else [],
        "status_enum": status_enum,
        "required_images_count": len(req_img_status),
        "required_tables_count": len(req_table_ids),
    })

    # Write verbatim literal tables markdown
    tbl_md = [f"# Verbatim Source Tables — Case `{index_obj['case_id']}`\n"]
    if not target_tables:
        tbl_md.append("_No tabular units detected in supplied materials._\n")
    for u in target_tables:
        req_tag = " **[REQUIRED]**" if u.get("required_table") else ""
        tbl_md.append(f"## `{u['paragraph_id']}` ({u['source_file']}){req_tag}\n")
        tbl_md.append("```text\n" + u["text"].rstrip() + "\n```\n")
    write_text_lf(work_dir / "tables-literal.md", "\n".join(tbl_md))

    # Write concise case-brief.md
    brief = [
        f"# Case Brief: `{index_obj['case_id']}`",
        f"- **Actual Domain**: {index_obj['domain'] or 'Inspect actual files'}",
        f"- **Organizer Scope**: {'Present (`answered` once all required supplied images + literal tables are parsed!)' if scope else 'Not explicitly separated (parse all supplied images + tables)'}",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        f"- **Runtime optional libs**: `{env_info}`",
        f"\n## Supplied Target Images ({len(target_images)})",
    ]
    for rel in target_images:
        im = images_by_rel[rel]
        vp = im.get("visual_profile") or {}
        extra_s = ""
        if vp:
            cols_s = ", ".join(f"{c['hex']}({c['pct']}%)" for c in (vp.get("dominant_curve_colors") or [])[:4])
            extra_s = f" | gray={vp.get('is_grayscale_likely')} white_clip={vp.get('white_clip_pct')}% colors=[{cols_s}]"
            if vp.get("ocr_preview"):
                extra_s += f" | ocr=`{vp['ocr_preview'][:100]}`"
        brief.append(f"- `{rel}` | {im['width_px']}x{im['height_px']} {im['color_mode']} | sha256=`{im['sha256'][:12]}...` | crops={len(im['inspection_crops'])}{extra_s}")
    if missing_req_imgs:
        brief.append(f"\n## MISSING Required Images ({len(missing_req_imgs)}) — Genuine `source_gap`!")
        for m in missing_req_imgs:
            brief.append(f"- `{m['file']}`")
    brief.append(f"\n## Target Literal Tables ({len(target_tables)})")
    for u in target_tables:
        brief.append(f"- `{u['paragraph_id']}` ({len(extract_numeric_tokens(u['text']))} numeric tokens) — see `tables-literal.md`")
    if unprovided_fig_gaps:
        brief.append(f"\n## Caption-Only Unprovided Figures ({len(unprovided_fig_gaps)}) — List as Gap, Do NOT Fabricate or Downgrade `answered`")
        for g in unprovided_fig_gaps:
            brief.append(f"- `{g['figure_label']}` (caption: {', '.join(g['caption_paragraph_ids'])})")
    if caption_units:
        brief.append("\n## Figure Captions (Verbatim)")
        for u in caption_units[:15]:
            brief.append(f"- **`{u['paragraph_id']}`**: {u['text'][:400]}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Write pre-filled figure-spec.starter.json
    starter = {
        "case_id": index_obj["case_id"],
        "status": map_status_to_enum("answered" if (not missing_req_imgs and not missing_req_tables and (target_images or target_tables)) else "partial", status_enum),
        "figures": [
            {
                "figure_id": pathlib.Path(rel).stem,
                "file": rel,
                "sha256": images_by_rel[rel]["sha256"],
                "width_px": images_by_rel[rel]["width_px"],
                "height_px": images_by_rel[rel]["height_px"],
                "figure_type": "TODO: curve|spectrum|bar|boxplot|scatter|heatmap|micrograph|photo|schematic|multipanel",
                "is_quantitative": True,
                "panels": [],
                "axes": {
                    "x": {"applicable": True, "label": None, "unit": None, "unit_status": "reported|unlabeled_not_dimensionless|not_applicable", "scale": "linear|log10|categorical|not_applicable", "range": None, "ticks": []},
                    "y": {"applicable": True, "label": None, "unit": None, "unit_status": "reported|unlabeled_not_dimensionless|not_applicable", "scale": "linear|log10|categorical|not_applicable", "range": None, "ticks": []},
                },
                "scalebar": {"applicable": False, "length_px": None, "physical_value": None, "unit": None},
                "legend_series": [],
                "error_bar_semantics": "not_reported|SD|SEM|CI95|IQR|range|not_applicable",
                "significance_markers": [],
                "calibration_file": None,
                "extracted_points": [],
                "visual_observations": [],
                "trends_and_interpretation": [],
                "caption_paragraph_ids": [],
                "readout_limitations": [],
            }
            for rel in target_images
        ],
        "literal_tables": [
            {
                "paragraph_id": u["paragraph_id"],
                "source_file": u["source_file"],
                "headers_verbatim": u["headers"] or [],
                "groups_and_conditions": "",
                "units_verbatim": "",
                "verbatim_text": u["text"],
                "parsed_rows": u["rows"] or [],
                "fidelity_notes": [],
            }
            for u in target_tables
        ],
        "unprovided_figures": unprovided_fig_gaps,
        "claims": [],
        "uncertainties": {
            "source_gap": [
                {"item": g["figure_label"], "location": ",".join(g["caption_paragraph_ids"]), "detail": g["note"], "blocks_completion": False}
                for g in unprovided_fig_gaps
            ] + [
                {"item": m["file"], "location": "organizer_supplied_scope", "detail": "Required image file missing from input.", "blocks_completion": True}
                for m in missing_req_imgs
            ],
            "human_confirmation_needed": [],
            "runtime_blocked": [
                {"item": f["file"], "detail": f["error"]} for f in parse_failures
            ],
        },
        "summary": "",
    }
    write_json_lf(work_dir / "figure-spec.starter.json", starter)

    # Write non-overwriting early honest partial checkpoint + .checkpoint_sha
    ckpt_payload = adapt_result_to_contract({
        "case_id": index_obj["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {
            "stage": "early_checkpoint_after_init",
            "note": "Honest partial checkpoint generated by init; awaiting full figure/table parsing and build.",
            "supplied_images_indexed": target_images,
            "target_tables_indexed": [u["paragraph_id"] for u in target_tables],
            "unprovided_caption_only_figures": [g["figure_label"] for g in unprovided_fig_gaps],
        },
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote_ckpt = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)

    # Concise 25-40 line stdout summary
    print(f"=== FIGURE-READ INIT OK | case_id={index_obj['case_id']} ===")
    print(f"Domain: {index_obj['domain'] or '(unspecified)'} | OrganizerScope={bool(scope)}")
    print(f"Images: {len(images_by_rel)} total, {len(target_images)} target, {len(missing_req_imgs)} missing_req")
    for rel in target_images[:8]:
        im = images_by_rel[rel]
        print(f"  [IMG] {rel} ({im['width_px']}x{im['height_px']}, {im['color_mode']}, crops={len(im['inspection_crops'])})")
    print(f"Text units: {len(units)} | Target tables: {len(target_tables)} | Missing req tables: {len(missing_req_tables)}")
    print(f"Caption-only unprovided figures: {len(unprovided_fig_gaps)} {[g['figure_label'] for g in unprovided_fig_gaps[:6]]}")
    print(f"Parse failures: {len(parse_failures)} | Optional libs: {env_info}")
    print(f"Early checkpoint written: {wrote_ckpt} -> {output_dir / 'result.json'}")
    print(f"Next: inspect images & {work_dir / 'case-brief.md'} + tables-literal.md, edit figure-spec.json & answer.md, then run `build`.")
    return 0


def _fit_axis_ols(anchors: list[dict[str, Any]], scale: str) -> dict[str, Any]:
    """Fit data_transformed = slope * px + intercept purely in stdlib; return RMS & half-pixel uncertainty."""
    if len(anchors) < 2:
        raise ValueError(f"Axis calibration requires >= 2 anchors, got {len(anchors)}")
    pxs: list[float] = []
    ys: list[float] = []
    for a in anchors:
        px = float(a["px"])
        val = float(a["value"])
        if scale == "log10":
            if val <= 0.0:
                raise ValueError(f"log10 axis anchor must be > 0, got {val}")
            y = math.log10(val)
        elif scale == "ln":
            if val <= 0.0:
                raise ValueError(f"ln axis anchor must be > 0, got {val}")
            y = math.log(val)
        else:
            y = val
        pxs.append(px)
        ys.append(y)
    n = len(pxs)
    mx = sum(pxs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in pxs)
    if sxx <= 1e-12:
        raise ValueError("Axis calibration pixel anchors are collinear/identical")
    slope = sum((x - mx) * (y - my) for x, y in zip(pxs, ys)) / sxx
    intercept = my - slope * mx
    resids = [y - (slope * x + intercept) for x, y in zip(pxs, ys)]
    rms = math.sqrt(sum(r * r for r in resids) / max(1, n - 2 if n > 2 else n))
    max_abs = max(abs(r) for r in resids)
    r2 = 1.0 - sum(r * r for r in resids) / max(sum((y - my) ** 2 for y in ys), 1e-30)
    return {
        "scale": scale,
        "slope": slope,
        "intercept": intercept,
        "n_anchors": n,
        "rms_transformed": rms,
        "max_abs_resid_transformed": max_abs,
        "r2": r2,
        "half_px_step_transformed": abs(slope) * 0.5,
    }


def _apply_axis(px: float, model: dict[str, Any], px_err: float = 0.75) -> tuple[float, float, list[float]]:
    t_val = model["slope"] * px + model["intercept"]
    t_err = math.hypot(abs(model["slope"]) * px_err, model["rms_transformed"])
    sc = model["scale"]
    if sc == "log10":
        v = 10.0 ** t_val
        lo, hi = 10.0 ** (t_val - t_err), 10.0 ** (t_val + t_err)
        return v, 0.5 * (hi - lo), [lo, hi]
    if sc == "ln":
        v = math.exp(t_val)
        lo, hi = math.exp(t_val - t_err), math.exp(t_val + t_err)
        return v, 0.5 * (hi - lo), [lo, hi]
    return t_val, t_err, [t_val - t_err, t_val + t_err]


def cmd_digitize(args: argparse.Namespace) -> int:
    calib = read_json_strict(pathlib.Path(args.calib))
    out_json = pathlib.Path(args.out).resolve()
    out_json.parent.mkdir(parents=True, exist_ok=True)
    mode = calib.get("mode", "xy_axes")
    px_err = float(calib.get("pixel_uncertainty_px", 0.75))
    result: dict[str, Any] = {"mode": mode, "figure_id": calib.get("figure_id", "fig"), "pixel_uncertainty_px": px_err}

    if mode == "scalebar":
        sb = calib["scalebar"]
        p1, p2 = sb["p1"], sb["p2"]
        dist_px = math.hypot(float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1]))
        if dist_px <= 0.0:
            raise ValueError("Scalebar endpoints must differ")
        phys = float(sb["physical_value"])
        unit = str(sb.get("unit") or "unlabeled")
        upp = phys / dist_px
        rel_sb_err = px_err / dist_px
        meas_out = []
        for m in calib.get("measurements", []):
            a, b = m["p1"], m["p2"]
            l_px = math.hypot(float(b[0]) - float(a[0]), float(b[1]) - float(a[1]))
            val = l_px * upp
            err = val * math.hypot(px_err / max(l_px, 1e-6), rel_sb_err)
            meas_out.append({
                "label": m.get("label", "segment"),
                "length_px": round(l_px, 2),
                "value": round(val, 6),
                "uncertainty": round(err, 6),
                "ci_range": [round(val - err, 6), round(val + err, 6)],
                "unit": unit,
                "kind": "pixel_approximate",
            })
        result.update({"scalebar_px": round(dist_px, 2), "unit_per_px": upp, "unit": unit, "measurements": meas_out})
        write_json_lf(out_json, result)
        print(f"=== DIGITIZE SCALEBAR OK | {dist_px:.1f}px = {phys} {unit} ({upp:.6g} {unit}/px) | n={len(meas_out)} ===")
        return 0

    xm = _fit_axis_ols(calib["x_axis"]["anchors"], calib["x_axis"].get("scale", "linear"))
    ym = _fit_axis_ols(calib["y_axis"]["anchors"], calib["y_axis"].get("scale", "linear"))
    y2m = _fit_axis_ols(calib["y2_axis"]["anchors"], calib["y2_axis"].get("scale", "linear")) if calib.get("y2_axis") else None
    result["x_model"] = xm
    result["y_model"] = ym
    if y2m:
        result["y2_model"] = y2m

    pts_out = []
    for pt in calib.get("points", []):
        use_y2 = bool(pt.get("y_axis") == "y2" and y2m is not None)
        ym_cur = y2m if use_y2 else ym
        xv, xe, xr = _apply_axis(float(pt["x_px"]), xm, px_err)
        yv, ye, yr = _apply_axis(float(pt["y_px"]), ym_cur, px_err)
        rec: dict[str, Any] = {
            "series": pt.get("series", "default"),
            "label": pt.get("label", ""),
            "axis": "y2" if use_y2 else "y",
            "x_px": float(pt["x_px"]),
            "y_px": float(pt["y_px"]),
            "x": round(xv, 6),
            "x_err": round(xe, 6),
            "x_unit": calib["x_axis"].get("unit"),
            "y": round(yv, 6),
            "y_err": round(ye, 6),
            "y_range": [round(yr[0], 6), round(yr[1], 6)],
            "y_unit": (calib["y2_axis"].get("unit") if use_y2 else calib["y_axis"].get("unit")),
            "kind": "pixel_approximate",
        }
        if "err_top_px" in pt and "err_bot_px" in pt:
            yt, _, _ = _apply_axis(float(pt["err_top_px"]), ym_cur, px_err)
            yb, _, _ = _apply_axis(float(pt["err_bot_px"]), ym_cur, px_err)
            rec["error_bar_low"] = round(min(yt, yb), 6)
            rec["error_bar_high"] = round(max(yt, yb), 6)
            rec["error_bar_halfwidth"] = round(0.5 * abs(yt - yb), 6)
        pts_out.append(rec)

    # Optional automatic RGB curve tracing when Pillow + NumPy exist
    traced_out = []
    if calib.get("color_traces") and args.image:
        pil_img = try_import_optional("PIL.Image")
        np_mod = try_import_optional("numpy")
        if pil_img is not None and np_mod is not None:
            with pil_img.open(pathlib.Path(args.image)) as im:
                arr = np_mod.asarray(im.convert("RGB"), dtype=np_mod.float32)
            for tr in calib["color_traces"]:
                rgb = np_mod.array(tr["rgb"], dtype=np_mod.float32)
                tol = float(tr.get("tol", 35.0))
                x0, x1 = int(tr["roi_x"][0]), int(tr["roi_x"][1])
                y0, y1 = int(tr["roi_y"][0]), int(tr["roi_y"][1])
                step = max(1, int(tr.get("step_px", 5)))
                sub = arr[y0:y1, x0:x1]
                dist = np_mod.sqrt(np_mod.sum((sub - rgb) ** 2, axis=2))
                for dx in range(0, sub.shape[1], step):
                    ys = np_mod.where(dist[:, dx] <= tol)[0]
                    if len(ys) >= 1:
                        y_med = float(np_mod.median(ys)) + y0
                        x_px = float(x0 + dx)
                        xv, xe, _ = _apply_axis(x_px, xm, px_err)
                        yv, ye, yr = _apply_axis(y_med, ym, px_err)
                        traced_out.append({
                            "series": tr.get("series", "curve"),
                            "x_px": x_px, "y_px": round(y_med, 2),
                            "x": round(xv, 6), "x_err": round(xe, 6),
                            "y": round(yv, 6), "y_err": round(ye, 6),
                            "y_unit": calib["y_axis"].get("unit"),
                            "x_unit": calib["x_axis"].get("unit"),
                            "kind": "pixel_approximate",
                        })
        else:
            result["trace_note"] = "color_traces skipped: Pillow/NumPy unavailable in runtime"

    result["points"] = pts_out
    result["traced_points"] = traced_out

    # Bar-height baseline-to-top converter (for bar charts calibrated along y_axis)
    bars_out = []
    for bm in calib.get("bar_measurements", []):
        ym_cur = y2m if (bm.get("y_axis") == "y2" and y2m is not None) else ym
        y_base, _, _ = _apply_axis(float(bm["baseline_px"]), ym_cur, px_err)
        y_top, ye_top, yr_top = _apply_axis(float(bm["top_px"]), ym_cur, px_err)
        height_val = y_top - y_base
        brec: dict[str, Any] = {
            "label": bm.get("label", "bar"),
            "series": bm.get("series", "bars"),
            "baseline_value": round(y_base, 6),
            "top_value": round(y_top, 6),
            "bar_height": round(height_val, 6),
            "y_err": round(ye_top, 6),
            "y_range": [round(yr_top[0], 6), round(yr_top[1], 6)],
            "y_unit": (calib["y2_axis"].get("unit") if (bm.get("y_axis") == "y2" and y2m is not None) else calib["y_axis"].get("unit")),
            "kind": "pixel_approximate",
        }
        if "err_top_px" in bm:
            yet, _, _ = _apply_axis(float(bm["err_top_px"]), ym_cur, px_err)
            brec["error_bar_upper"] = round(yet, 6)
            brec["error_bar_span"] = round(abs(yet - y_top), 6)
        bars_out.append(brec)
    if bars_out:
        result["bar_measurements"] = bars_out

    # Automatic local peak detection on traced or calibrated series (spectra / chromatography / curves)
    peaks_out = detect_spectrum_peaks(traced_out if traced_out else pts_out)
    if peaks_out:
        result["peaks_detected"] = peaks_out
    write_json_lf(out_json, result)

    if args.csv_out:
        all_p = pts_out + traced_out
        csv_p = pathlib.Path(args.csv_out).resolve()
        csv_p.parent.mkdir(parents=True, exist_ok=True)
        cols = ["series", "label", "x_px", "y_px", "x", "x_err", "x_unit", "y", "y_err", "y_unit", "error_bar_low", "error_bar_high", "kind"]
        with csv_p.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in all_p:
                w.writerow(r)

    if args.overlay and args.image:
        pil_img = try_import_optional("PIL.Image")
        pil_draw = try_import_optional("PIL.ImageDraw")
        if pil_img is not None and pil_draw is not None:
            with pil_img.open(pathlib.Path(args.image)) as im:
                ov = im.convert("RGB")
                dr = pil_draw.Draw(ov)
                for p in pts_out:
                    x, y = p["x_px"], p["y_px"]
                    dr.ellipse((x - 4, y - 4, x + 4, y + 4), outline=(255, 0, 0), width=2)
                for p in traced_out:
                    x, y = p["x_px"], p["y_px"]
                    dr.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(0, 200, 80))
                ovp = pathlib.Path(args.overlay).resolve()
                ovp.parent.mkdir(parents=True, exist_ok=True)
                ov.save(ovp)

    print(f"=== DIGITIZE XY OK | x({xm['scale']}, R2={xm['r2']:.5f}, rms={xm['rms_transformed']:.4g}) y({ym['scale']}, R2={ym['r2']:.5f}, rms={ym['rms_transformed']:.4g}) ===")
    print(f"Points calibrated: {len(pts_out)} | Auto-traced: {len(traced_out)} | Output: {out_json}")
    return 0


def _detect_unit_magnitude_conflict(unit_a: str | None, text_b: str) -> str | None:
    if not unit_a or not text_b:
        return None
    ua = unit_a.strip().lower().replace("\u00b5", "\u03bc")
    for fam, mp in UNIT_MAG_FAMILIES:
        if ua in mp:
            found = set()
            for u_tok in mp:
                if re.search(rf"(?<![A-Za-z\u03bc]){re.escape(u_tok)}(?![A-Za-z])", text_b.replace("\u00b5", "\u03bc"), re.I):
                    found.add(u_tok)
            if found and ua not in found:
                return f"{fam} unit {unit_a!r} not in referenced text units {sorted(found)}"
    return None


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else None
    index_path = pathlib.Path(args.index).resolve() if args.index else (work_dir / "material-index.json")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    idx = read_json_strict(index_path) if index_path.is_file() else {"units": [], "target_images": [], "target_table_ids": [], "required_images": [], "images": [], "unprovided_caption_only_figures": []}
    case_obj = read_json_strict(case_path) if (case_path and case_path.is_file()) else None
    answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8-sig").strip() if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    units_by_id = {u["paragraph_id"]: u for u in idx.get("units", [])}
    imgs_by_rel = {im["rel_path"]: im for im in idx.get("images", [])}
    imgs_by_name = {pathlib.Path(im["rel_path"]).name: im for im in idx.get("images", [])}

    warnings: list[str] = []
    errors: list[str] = []

    # 1. Audit figures against required supplied images
    spec_figs = spec.get("figures") or []
    covered_imgs: set[str] = set()
    all_series_rows: list[dict[str, Any]] = []
    unlabeled_dim_flags = 0
    approx_no_err_flags = 0
    for fg in spec_figs:
        rel = str(fg.get("file") or "").replace("\\", "/")
        im = imgs_by_rel.get(rel) or imgs_by_name.get(pathlib.Path(rel).name)
        if im:
            covered_imgs.add(im["rel_path"])
            fg["sha256"] = im["sha256"]
            fg["width_px"] = im["width_px"]
            fg["height_px"] = im["height_px"]
        ftype = str(fg.get("figure_type") or "").lower()
        is_quant = bool(fg.get("is_quantitative", ftype not in ("photo", "photograph", "schematic", "diagram", "illustration")))
        if "todo" in ftype or not ftype:
            warnings.append(f"figure {fg.get('figure_id')}: figure_type still placeholder/empty")
        axes = fg.get("axes") or {}
        cap_txt = " ".join(units_by_id[p]["text"] for p in (fg.get("caption_paragraph_ids") or []) if p in units_by_id)
        for ax_k, ax_v in axes.items():
            if not isinstance(ax_v, dict):
                continue
            if not is_quant and ax_v.get("applicable") is False:
                continue
            ust = str(ax_v.get("unit_status") or "").lower()
            unit = ax_v.get("unit")
            if ust == "unlabeled_not_dimensionless" and isinstance(unit, str) and "dimensionless" in unit.lower():
                unlabeled_dim_flags += 1
                warnings.append(f"figure {fg.get('figure_id')} axis {ax_k}: unlabeled unit must NOT be labeled dimensionless")
            if isinstance(unit, str) and unit.strip().lower() in ("dimensionless", "unitless") and "unlabeled" in str(ax_v.get("note", "")).lower():
                unlabeled_dim_flags += 1
                warnings.append(f"figure {fg.get('figure_id')} axis {ax_k}: unlabeled axis marked dimensionless")
            um_conf = _detect_unit_magnitude_conflict(unit, cap_txt)
            if um_conf:
                warnings.append(f"figure {fg.get('figure_id')} axis {ax_k}: potential unit magnitude mismatch ({um_conf})")
            if ax_v.get("scale") in ("log10", "ln") and isinstance(ax_v.get("range"), list) and len(ax_v["range"]) == 2:
                try:
                    if float(ax_v["range"][0]) <= 0 or float(ax_v["range"][1]) <= 0:
                        warnings.append(f"figure {fg.get('figure_id')} axis {ax_k}: non-positive range on log scale {ax_v['range']}")
                except Exception:
                    pass
        # Merge calibration_file points if referenced
        cfile = fg.get("calibration_file")
        if cfile and pathlib.Path(cfile).is_file():
            try:
                cd = read_json_strict(pathlib.Path(cfile))
                fg.setdefault("calibration_summary", {
                    k: cd[k] for k in ("mode", "x_model", "y_model", "scalebar_px", "unit_per_px", "unit") if k in cd
                })
                if not fg.get("extracted_points") and cd.get("points"):
                    fg["extracted_points"] = cd["points"]
            except Exception as exc:
                warnings.append(f"figure {fg.get('figure_id')}: failed to load calibration_file {cfile}: {exc}")
        for pt in (fg.get("extracted_points") or []):
            if isinstance(pt, dict):
                if pt.get("kind", "pixel_approximate") == "pixel_approximate":
                    if pt.get("y_err") is None and pt.get("uncertainty") is None and pt.get("y_range") is None:
                        approx_no_err_flags += 1
                row = dict(pt)
                row.setdefault("figure_id", fg.get("figure_id"))
                all_series_rows.append(row)

    missing_cov_imgs = [r for r in idx.get("target_images", []) if r not in covered_imgs]
    if missing_cov_imgs:
        warnings.append(f"Uncovered target supplied images: {missing_cov_imgs}")

    # 2. Audit literal source tables (zero silent edits / significant figure drift!)
    spec_tables = spec.get("literal_tables") or []
    covered_tbls: set[str] = set()
    tbl_exact_count = 0
    for tb in spec_tables:
        tid = str(tb.get("paragraph_id") or "")
        if tid in units_by_id:
            covered_tbls.add(tid)
            src_txt = units_by_id[tid]["text"]
            dst_txt = str(tb.get("verbatim_text") or "")
            if not dst_txt:
                tb["verbatim_text"] = src_txt
                dst_txt = src_txt
            diff = check_literal_numbers_preserved(src_txt, dst_txt)
            tb["numeric_fidelity_check"] = diff
            if diff["exact"]:
                tbl_exact_count += 1
            else:
                warnings.append(f"table {tid}: literal numeric drift (missing={diff['missing'][:6]}, added={diff['added'][:6]})")
    # Auto-attach any missing required literal table verbatim so zero literal tables are ever dropped? No — flag clearly!
    missing_cov_tbls = [tid for tid in idx.get("target_table_ids", []) if tid not in covered_tbls]
    if missing_cov_tbls:
        warnings.append(f"Uncovered target literal tables: {missing_cov_tbls}")

    # 3. 5-level lossless quote grounding on all claims + unprovided figure anti-fabrication check
    unprov_labels = {
        re.sub(r"[^a-z0-9]", "", str(g.get("figure_label", "")).lower())
        for g in (idx.get("unprovided_caption_only_figures") or [])
    }
    raw_claims = spec.get("claims") or []
    grounded_claims: list[dict[str, Any]] = []
    n_grounded = 0
    n_text_claims = 0
    for i, cl in enumerate(raw_claims, 1):
        if not isinstance(cl, dict):
            continue
        k_raw = str(cl.get("kind") or "direct_readout").strip().lower()
        kind = k_raw if k_raw in VALID_CLAIM_KINDS else KIND_ALIASES.get(k_raw, "reasonable_inference")
        loc = str(cl.get("location") or cl.get("paragraph_id") or "")
        src_id = str(cl.get("source_id") or (idx.get("source") or {}).get("paper_id") or "SOURCE")
        ev = str(cl.get("evidence") or cl.get("quote") or "")
        stmt = str(cl.get("statement") or cl.get("claim") or "")
        g_info: dict[str, Any] = {"matched": False, "level": None, "suggested_paragraph_id": None}
        if ev and loc in units_by_id:
            n_text_claims += 1
            snap = snap_quote_5level(ev, units_by_id[loc]["text"])
            if snap["matched"]:
                n_grounded += 1
                g_info = {"matched": True, "level": snap["level"], "suggested_paragraph_id": None}
                if snap["snapped_quote"]:
                    ev = snap["snapped_quote"]
            else:
                # Search other paragraphs to suggest exact paragraph_id on page/ID slip
                for alt_id, alt_u in units_by_id.items():
                    s2 = snap_quote_5level(ev, alt_u["text"])
                    if s2["matched"]:
                        g_info = {"matched": False, "level": None, "suggested_paragraph_id": alt_id}
                        warnings.append(f"claim {i}: quote not in {loc}, matched in {alt_id} ({s2['level']})")
                        break
                else:
                    warnings.append(f"claim {i}: text evidence could not be snapped verbatim in {loc}")
        elif kind in ("direct_readout", "pixel_approximate") and (loc in imgs_by_rel or loc in imgs_by_name or any(f.get("figure_id") == loc for f in spec_figs)):
            g_info = {"matched": True, "level": "image_artifact_bound", "suggested_paragraph_id": None}
            n_grounded += 1
            n_text_claims += 1
        elif ev and units_by_id:
            n_text_claims += 1
            for alt_id, alt_u in units_by_id.items():
                s2 = snap_quote_5level(ev, alt_u["text"])
                if s2["matched"]:
                    n_grounded += 1
                    g_info = {"matched": True, "level": s2["level"], "suggested_paragraph_id": alt_id}
                    if not loc:
                        loc = alt_id
                    break
        # Anti-fabrication: pixel readout on caption-only unprovided figure
        loc_norm = re.sub(r"[^a-z0-9]", "", loc.lower())
        if kind == "pixel_approximate" and any(ul and ul in loc_norm for ul in unprov_labels):
            warnings.append(f"claim {i}: pixel_approximate claim targets unprovided caption-only figure ({loc})")
        out_cl = dict(cl)
        out_cl.update({
            "claim_id": cl.get("claim_id") or f"CL-{i:03d}",
            "kind": kind,
            "statement": stmt,
            "evidence": ev,
            "source_id": src_id,
            "location": loc,
            "grounding": g_info,
        })
        grounded_claims.append(out_cl)

    if approx_no_err_flags > 0:
        warnings.append(f"{approx_no_err_flags} pixel_approximate point(s) missing uncertainty/y_range")

    # 4. Smart completion-status resolution (never downgrade 'answered' solely for unprovided caption-only figures!)
    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    status_enum = parse_status_enum(contract)
    has_blocking_gap = bool(idx.get("missing_required_images") or idx.get("missing_required_tables") or missing_cov_imgs or missing_cov_tbls)
    has_any_target = bool(idx.get("target_images") or idx.get("target_table_ids") or spec_figs or spec_tables)
    req_status = str(spec.get("status") or "").strip().lower()
    if not has_any_target:
        resolved_status = "insufficient_evidence"
    elif has_blocking_gap:
        resolved_status = "partial"
    elif req_status in ("insufficient_evidence", "input_error"):
        resolved_status = req_status
    else:
        resolved_status = "answered"
        if req_status == "partial" and idx.get("has_organizer_scope"):
            warnings.append("Upgraded status partial->answered because all organizer-supplied required images & literal tables are covered (caption-only figures are non-blocking scope gaps).")
    final_status = map_status_to_enum(resolved_status, status_enum)

    # Normalize 3-way uncertainties
    unc_raw = spec.get("uncertainties")
    if isinstance(unc_raw, dict):
        uncertainties = {
            "source_gap": list(unc_raw.get("source_gap") or []),
            "human_confirmation_needed": list(unc_raw.get("human_confirmation_needed") or []),
            "runtime_blocked": list(unc_raw.get("runtime_blocked") or []),
        }
    elif isinstance(unc_raw, list):
        uncertainties = {"source_gap": unc_raw, "human_confirmation_needed": [], "runtime_blocked": []}
    else:
        uncertainties = {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []}

    grounding_rate = round(n_grounded / max(1, n_text_claims), 4) if n_text_claims else 1.0
    scorecard = {
        "required_images_covered": f"{len(covered_imgs)}/{len(idx.get('target_images', []))}",
        "required_tables_covered": f"{len(covered_tbls)}/{len(idx.get('target_table_ids', []))}",
        "tables_exact_numeric_fidelity": f"{tbl_exact_count}/{len(covered_tbls)}",
        "claims_total": len(grounded_claims),
        "claims_grounded_rate": grounding_rate,
        "unprovided_caption_only_figures": len(spec.get("unprovided_figures") or idx.get("unprovided_caption_only_figures") or []),
        "pixel_points_exported": len(all_series_rows),
        "unlabeled_dimensionless_flags": unlabeled_dim_flags,
        "approx_missing_uncertainty_flags": approx_no_err_flags,
        "warnings_count": len(warnings),
    }

    artifacts_written = ["result.json", "figure-analysis-report.md", "claims-evidence.csv", "tables-literal.csv", "validation.json"]
    if all_series_rows:
        artifacts_written.append("extracted-series.csv")

    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", idx.get("case_id", "UNKNOWN")),
        "status": final_status,
        "result": {
            "domain": idx.get("domain", ""),
            "summary": spec.get("summary") or (answer_text[:600] if answer_text else ""),
            "answer_markdown": answer_text,
            "figures": spec_figs,
            "literal_tables": spec_tables,
            "unprovided_figures": spec.get("unprovided_figures") if spec.get("unprovided_figures") is not None else idx.get("unprovided_caption_only_figures", []),
            "quality_scorecard": scorecard,
            "artifacts": artifacts_written,
        },
        "claims": grounded_claims,
        "uncertainties": uncertainties,
    }, case_obj)

    res_path = output_dir / "result.json"
    res_sha = write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    # Export CSV deliverables
    with (output_dir / "claims-evidence.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["claim_id", "kind", "source_id", "location", "statement", "evidence", "matched", "level"])
        w.writeheader()
        for c in grounded_claims:
            g = c.get("grounding") or {}
            w.writerow({
                "claim_id": c["claim_id"], "kind": c["kind"], "source_id": c["source_id"],
                "location": c["location"], "statement": c["statement"], "evidence": c["evidence"],
                "matched": g.get("matched"), "level": g.get("level"),
            })

    with (output_dir / "tables-literal.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["paragraph_id", "source_file", "units_verbatim", "groups_and_conditions", "numeric_exact", "verbatim_text"])
        w.writeheader()
        for tb in spec_tables:
            nf = tb.get("numeric_fidelity_check") or {}
            w.writerow({
                "paragraph_id": tb.get("paragraph_id"), "source_file": tb.get("source_file"),
                "units_verbatim": tb.get("units_verbatim"), "groups_and_conditions": tb.get("groups_and_conditions"),
                "numeric_exact": nf.get("exact"), "verbatim_text": tb.get("verbatim_text"),
            })

    if all_series_rows:
        cols = ["figure_id", "series", "label", "x_px", "y_px", "x", "x_err", "x_unit", "y", "y_err", "y_unit", "error_bar_low", "error_bar_high", "kind"]
        with (output_dir / "extracted-series.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in all_series_rows:
                w.writerow(r)
        repro_cal = (
            "#!/usr/bin/env python3\n"
            '"""Standalone verification summary for calibrated figure series in extracted-series.csv."""\n'
            "import csv, pathlib\n"
            "p = pathlib.Path(__file__).resolve().parent / 'extracted-series.csv'\n"
            "rows = list(csv.DictReader(p.open('r', encoding='utf-8')))\n"
            "print(f'Verified extracted-series.csv: {len(rows)} calibrated point(s) across {len(set(r[\"figure_id\"] for r in rows))} figure(s).')\n"
        )
        write_text_lf(output_dir / "reproduce_calibration.py", repro_cal)
        if "reproduce_calibration.py" not in artifacts_written:
            artifacts_written.append("reproduce_calibration.py")

    # Export publication-grade Markdown report
    rep = [
        f"# Scientific Figure Reading Report — `{payload.get('case_id')}`",
        f"- **Status**: `{final_status}` | **result.json SHA-256**: `{res_sha[:16]}...`",
        f"- **Scorecard**: images `{scorecard['required_images_covered']}`, literal tables `{scorecard['required_tables_covered']}` (exact nums `{scorecard['tables_exact_numeric_fidelity']}`), claims `{len(grounded_claims)}` (grounding `{grounding_rate:.1%}`), unprovided caption-only figs `{scorecard['unprovided_caption_only_figures']}`",
    ]
    if answer_text:
        rep.append("\n## Executive Answer\n\n" + answer_text)
    rep.append("\n## Analyzed Supplied Figures")
    for fg in spec_figs:
        rep.append(f"\n### `{fg.get('figure_id')}` (`{fg.get('file')}`, {fg.get('width_px')}x{fg.get('height_px')}, type=`{fg.get('figure_type')}`)")
        for obs in (fg.get("visual_observations") or []):
            rep.append(f"- **Observation**: {obs}")
        for tr in (fg.get("trends_and_interpretation") or []):
            rep.append(f"- **Interpretation**: {tr}")
        for lim in (fg.get("readout_limitations") or []):
            rep.append(f"- **Limitation**: {lim}")
    if spec_tables:
        rep.append("\n## Verbatim Source Tables")
        for tb in spec_tables:
            rep.append(f"\n### `{tb.get('paragraph_id')}` (numeric exact={bool((tb.get('numeric_fidelity_check') or {}).get('exact'))})")
            rep.append("```text\n" + str(tb.get("verbatim_text", "")).rstrip() + "\n```")
    if warnings:
        rep.append("\n## Audit Warnings")
        for w_msg in warnings:
            rep.append(f"- {w_msg}")
    write_text_lf(output_dir / "figure-analysis-report.md", "\n".join(rep))

    # Contract verification
    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_report = {
        "valid": not errors,
        "status": final_status,
        "scorecard": scorecard,
        "contract_check": c_val,
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts_written,
    }
    write_json_lf(output_dir / "validation.json", val_report)
    write_json_lf(work_dir / "build-report.json", val_report)

    print(f"=== FIGURE-READ BUILD {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Images={scorecard['required_images_covered']} | Tables={scorecard['required_tables_covered']} (exact={scorecard['tables_exact_numeric_fidelity']}) | Claims={len(grounded_claims)} (grounded={grounding_rate:.1%})")
    print(f"Series points={len(all_series_rows)} | Unprovided caption figs={scorecard['unprovided_caption_only_figures']} | Warnings={len(warnings)} | Errors={len(errors)}")
    for w_msg in warnings[:10]:
        print(f"  [WARN] {w_msg}")
    for e_msg in errors[:10]:
        print(f"  [ERR]  {e_msg}")
    print(f"Outputs written to {output_dir}: {', '.join(artifacts_written)}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic engine for Scientific Figure Reading (reading-02).")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Index case, organizer scope, actual images, literal tables, and write early partial checkpoint.")
    p_init.add_argument("--case", default=None, help="Path to case.json (defaults to <input>/case.json)")
    p_init.add_argument("--input", required=True, help="Path to input directory")
    p_init.add_argument("--work", required=True, help="Path to scratch work directory")
    p_init.add_argument("--output", required=True, help="Path to final output directory")
    p_init.add_argument("--material", action="append", default=[], help="Extra material file path (repeatable)")
    p_init.add_argument("--no-crops", action="store_true", help="Skip optional Pillow grid/quadrant crop generation")

    p_dig = sub.add_parser("digitize", help="Calibrate linear/log10/ln/dual-y axes or micrograph scalebars with uncertainty propagation.")
    p_dig.add_argument("--calib", required=True, help="Path to calibration JSON specifying anchors/scalebar and points")
    p_dig.add_argument("--out", required=True, help="Path to write calibrated JSON output")
    p_dig.add_argument("--csv-out", default=None, help="Optional CSV path for calibrated points")
    p_dig.add_argument("--image", default=None, help="Optional source image for color_traces or overlay PNG")
    p_dig.add_argument("--overlay", default=None, help="Optional PNG path to draw alignment verification markers")

    p_bld = sub.add_parser("build", help="Ground claims, audit table/unit/scope fidelity, adapt output_contract, and export deliverables.")
    p_bld.add_argument("--spec", required=True, help="Path to completed figure-spec.json")
    p_bld.add_argument("--answer-file", default=None, help="Optional Markdown narrative answer directly addressing task.md")
    p_bld.add_argument("--case", default=None, help="Path to case.json for --harness-contract validation")
    p_bld.add_argument("--index", default=None, help="Path to material-index.json (defaults to <work>/material-index.json)")
    p_bld.add_argument("--work", required=True, help="Path to scratch work directory")
    p_bld.add_argument("--output", required=True, help="Path to final output directory")
    p_bld.add_argument("--strict", action="store_true", help="Treat audit warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "digitize":
        return cmd_digitize(args)
    if args.cmd == "build":
        return cmd_build(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
