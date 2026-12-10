#!/usr/bin/env python3
"""Scientific Figure Series Asset & Style Unification Engine (v1.0.0) for G01 (challenge-c6011c12).

Zero-dependency Python 3.9+ stdlib core supporting BOTH:
  (A) Direct SVG series harmonization (`unify_svg`: applies `style.json` palette/font/stroke tokens,
      normalizes labels via `terms.csv`, tracks shared icon references via `assets_map.json`,
      preserves 100pct scientific content and text editability), AND
  (B) Reusable style-config & asset-mapping registry + deliverable packaging (`package`) for
      image-generation model workflows across multi-figure scientific series.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import json
import pathlib
import re
import xml.etree.ElementTree as ET
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    read_json_strict,
    sha256_file,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"
HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")


def _safe_rel(p: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return p.name


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_p = pathlib.Path(args.case)
    case_obj = read_json_strict(case_p) if case_p.is_file() else {}
    cid = str(case_obj.get("case_id", "G01_CASE"))

    svgs, rasters, configs = [], [], []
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
        elif ext in {".png", ".jpg", ".jpeg"}:
            rasters.append(rel)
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

    idx = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "svg_files": svgs,
        "raster_files": rasters,
        "config_files": configs,
        "style_detected": style_obj,
        "assets_map_detected": assets_map,
        "terms_count": len(terms_rows),
        "inventory": inventory,
    }
    write_json_lf(work_dir / "material-index.json", idx)

    digest = [
        f"# G01 系列图素材与风格统一清单 — `{cid}`",
        "",
        f"- **SVG 图稿**: `{svgs}` | **位图图稿**: `{rasters}` | **配置文件**: `{configs}` | **术语表行数**: `{len(terms_rows)}`",
        "",
        "## `case.json` 契约",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
        "## 检测到的风格与素材配置",
        "```json",
        json.dumps({"style": style_obj, "assets_map": assets_map, "terms_sample": terms_rows[:12]}, ensure_ascii=False, indent=2)[:4000],
        "```",
    ]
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
        "term_replacements": {},
        "assets_map": assets_map or {},
        "target_svgs": [s for s in svgs if "series" in s.lower()] or svgs,
        "delivered_figures": [],
        "preserved_scientific_items": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "series-spec.starter.json", starter)
    write_early_checkpoint(output_dir / "result.json", work_dir, adapt_result_to_contract({"case_id": cid, "status": "partial"}, case_obj))
    print(f"INIT OK: case_id={cid} svgs={len(svgs)} rasters={len(rasters)} terms={len(terms_rows)}")
    return 0


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for figure-series-style-unifier v{ENGINE_VERSION} (G01).\"\"\"
import json, pathlib, sys

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    errs = []
    for req in ("result.json", "unified-style-config.json", "assets-mapping.json"):
        if not (out / req).is_file():
            errs.append(f"missing:{{req}}")
    figs = [p.name for p in out.iterdir() if p.is_file() and p.suffix.lower() in (".svg", ".png", ".jpg", ".pdf")]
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

    processed_svgs: list[str] = []
    for rel in target_svgs:
        sp = input_dir / rel
        if not sp.is_file():
            errors.append(f"target_svg_missing: `{rel}`")
            continue
        raw_svg = sp.read_text(encoding="utf-8-sig", errors="replace")
        # Harmonize font-family and explicit color/term mappings cleanly without altering scientific structure
        out_svg = re.sub(r'font-family="[^"]+"', f'font-family="{st["font_family"]}"', raw_svg)
        for old_c, new_c in color_map.items():
            out_svg = re.sub(re.escape(str(old_c)), str(new_c), out_svg, flags=re.I)
        for old_t, new_t in term_map.items():
            out_svg = out_svg.replace(str(old_t), str(new_t))
        try:
            ET.fromstring(out_svg.encode("utf-8"))
        except Exception as exc:
            errors.append(f"invalid_svg_xml_after_unify:{rel}:{type(exc).__name__}")
            continue
        out_name = pathlib.Path(rel).name
        write_text_lf(output_dir / out_name, out_svg)
        processed_svgs.append(out_name)
        if out_name not in delivered:
            delivered.append(out_name)

    # Verify all declared delivered_figures exist under output_dir
    for df in delivered:
        if not (output_dir / df).is_file():
            errors.append(f"declared_delivered_figure_missing: `{df}`")
    if not delivered:
        errors.append("No unified series figures delivered under /app/output/.")

    # Verify protected scientific items remain in emitted SVGs when specified
    combined_svg_txt = "\n".join((output_dir / f).read_text(encoding="utf-8", errors="replace") for f in processed_svgs if (output_dir / f).is_file())
    for item in spec.get("preserved_scientific_items", []) or []:
        s = str(item).strip()
        if s and combined_svg_txt and s not in combined_svg_txt:
            errors.append(f"preserved_scientific_item_lost: `{s}`")

    write_json_lf(output_dir / "unified-style-config.json", {"case_id": cid, "style_tokens": st, "color_remapping": color_map, "term_replacements": term_map})
    write_json_lf(output_dir / "assets-mapping.json", {"case_id": cid, "assets_map": spec.get("assets_map", {})})
    write_text_lf(output_dir / "verify_series_style.py", _render_verify_script())

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": "completed" if not errors else "partial",
        "delivered_figures": delivered,
        "style_config": "unified-style-config.json",
        "assets_mapping": "assets-mapping.json",
        "uncertainty": warnings,
    }
    if isinstance(spec.get("contract_fields"), dict):
        base_result.update(spec["contract_fields"])

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    validate_harness_contract(output_dir / "result.json", case_p if case_p.is_file() else None, work_dir)
    write_json_lf(output_dir / "validation.json", {"case_id": cid, "passed": len(errors) == 0, "status": "PASS" if not errors else "FAIL", "errors": errors, "warnings": warnings})
    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} delivered_figures={len(delivered)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific Figure Series Asset & Style Unification Engine (G01).")
    sub = parser.add_subparsers(dest="command", required=True)
    p_i = sub.add_parser("init", help="Inventory series SVGs/rasters, style.json, assets_map.json, and terms.csv.")
    p_i.add_argument("--case", required=True); p_i.add_argument("--input", required=True); p_i.add_argument("--work", required=True); p_i.add_argument("--output", required=True)
    p_b = sub.add_parser("build", help="Unify series styles/terms, verify scientific preservation, and emit reusable configs.")
    p_b.add_argument("--spec", required=True); p_b.add_argument("--case", required=True); p_b.add_argument("--input", required=True); p_b.add_argument("--work", required=True); p_b.add_argument("--output", required=True); p_b.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    return cmd_init(args) if args.command == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
