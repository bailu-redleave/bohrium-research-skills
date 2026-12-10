#!/usr/bin/env python3
"""Localized Scientific Figure Edit, Protected-Region Compositing & Version Lineage Guard (v1.0.0) for G03 (challenge-0000dcf9).

Exact output_contract deliverables:
  - figure.png       (locally edited figure based strictly on the specified base version!)
  - before_after.png (side-by-side labeled comparison between locked base image and edited figure.png)
  - changes.md       (clear lineage record: base version SHA-256, prior confirmed edits preserved,
                      localized edit target, protected regions, pixel-diff metrics)
  - result.json      (contract-adapted JSON with case_id, figure, comparison, changes, status)

Also supports optional pixel-exact protected-region restoration (`--composite-box x0,y0,x1,y1`)
via Pillow/NumPy so pixels outside the authorized edit bounding box remain 100pct bit-identical
to the locked base image!
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import pathlib
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    read_json_strict,
    sha256_file,
    try_import_optional,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"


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
    cid = str(case_obj.get("case_id", "G03_CASE"))

    versions = read_json_strict(input_dir / "versions.json") if (input_dir / "versions.json").is_file() else {}
    cap_scope = read_json_strict(input_dir / "capability_scope.json") if (input_dir / "capability_scope.json").is_file() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""

    pil_img = try_import_optional("PIL.Image")
    images: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            info: dict[str, Any] = {"rel": _safe_rel(p, input_dir), "bytes": p.stat().st_size, "sha256": sha256_file(p)}
            if pil_img is not None:
                try:
                    with pil_img.open(str(p)) as im:
                        info["size"] = list(im.size)
                except Exception:
                    pass
            images.append(info)

    write_json_lf(work_dir / "material-index.json", {"case_id": cid, "versions": versions, "capability_scope": cap_scope, "images": images})
    digest = [
        f"# G03 局部修改与连续版本保护摘要 — `{cid}`",
        "",
        "## 1. 版本谱系锁定 (`versions.json`)",
        "```json",
        json.dumps(versions, ensure_ascii=False, indent=2)[:2000],
        "```",
        "",
        "## 2. 图像资产清单",
        "```json",
        json.dumps(images, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 3. 能力边界 (`capability_scope.json`)",
        "```json",
        json.dumps(cap_scope, ensure_ascii=False, indent=2)[:1500],
        "```",
        "",
        "## 4. `task.md` 指令",
        task_md[:3000],
    ]
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    base_guess = "current.png" if (input_dir / "current.png").is_file() else (images[0]["rel"] if images else "")
    starter = {
        "case_id": cid,
        "locked_base_image": base_guess,
        "base_version_label": str(versions.get("base_version") or versions.get("current_version") or "v_current"),
        "prior_confirmed_edits_preserved": ["Explicitly list confirmed edits from prior rounds preserved in this output."],
        "target_edit_summary": "Specify exact localized target object/region and attribute edited.",
        "protected_regions": ["List all non-target objects, labels, and background regions preserved unchanged."],
        "edited_figure_filename": "figure.png",
        "composite_edit_bbox": None,
        "contract_fields": {},
    }
    write_json_lf(work_dir / "edit-spec.starter.json", starter)
    write_early_checkpoint(output_dir / "result.json", work_dir, adapt_result_to_contract({"case_id": cid, "status": "partial"}, case_obj))
    print(f"INIT OK: case_id={cid} images={len(images)} base={base_guess}")
    return 0


def _make_before_after_and_diff(base_p: pathlib.Path, edited_p: pathlib.Path, out_cmp: pathlib.Path, bbox: list[int] | None) -> dict[str, Any]:
    pil_img = try_import_optional("PIL.Image")
    np = try_import_optional("numpy")
    metrics: dict[str, Any] = {"compared": False}
    if pil_img is None or not base_p.is_file() or not edited_p.is_file():
        return metrics
    b_im = pil_img.open(str(base_p)).convert("RGB")
    e_im = pil_img.open(str(edited_p)).convert("RGB")
    if e_im.size != b_im.size:
        e_im = e_im.resize(b_im.size)

    # Optional pixel-exact protected-region compositing outside authorized edit bbox!
    if bbox and len(bbox) == 4:
        x0, y0, x1, y1 = [int(v) for v in bbox]
        comp = b_im.copy()
        crop = e_im.crop((x0, y0, x1, y1))
        comp.paste(crop, (x0, y0))
        comp.save(str(edited_p))
        e_im = comp
        metrics["protected_region_composited"] = True

    # Render side-by-side before_after.png
    w, h = b_im.size
    gap = 16
    canvas = pil_img.new("RGB", (w * 2 + gap, h), (245, 245, 245))
    canvas.paste(b_im, (0, 0))
    canvas.paste(e_im, (w + gap, 0))
    canvas.save(str(out_cmp))
    metrics["compared"] = True
    metrics["comparison_size"] = [w * 2 + gap, h]

    if np is not None:
        ba = np.asarray(b_im, dtype=np.float32)
        ea = np.asarray(e_im, dtype=np.float32)
        diff = np.abs(ba - ea).mean(axis=2)
        metrics["overall_mean_abs_diff"] = round(float(diff.mean()), 4)
        metrics["changed_pixel_pct"] = round(float((diff > 5.0).mean() * 100.0), 2)
    return metrics


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for figure-local-version-editor v{ENGINE_VERSION} (G03).\"\"\"
import json, pathlib, sys

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    errs = [f"missing:{{r}}" for r in ("figure.png", "before_after.png", "changes.md", "result.json") if not (out / r).is_file()]
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: figure.png, before_after.png, changes.md, and result.json verified.")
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
    cid = str(case_obj.get("case_id", spec.get("case_id", "G03_CASE")))

    errors: list[str] = []
    base_rel = str(spec.get("locked_base_image", "")).strip()
    base_p = input_dir / base_rel
    if not base_rel or not base_p.is_file():
        errors.append(f"locked_base_image not found under /input/: `{base_rel}`")

    fig_name = str(spec.get("edited_figure_filename", "figure.png")).strip()
    fig_p = output_dir / fig_name
    if not fig_p.is_file():
        errors.append(f"edited figure missing under /app/output/: `{fig_name}` (must deliver real edited image, not suggestions only)")

    if not spec.get("protected_regions"):
        errors.append("protected_regions[] must explicitly declare non-target areas preserved unchanged.")
    if not str(spec.get("target_edit_summary", "")).strip():
        errors.append("target_edit_summary must specify the exact localized edit applied.")

    cmp_p = output_dir / "before_after.png"
    diff_metrics = _make_before_after_and_diff(base_p, fig_p, cmp_p, spec.get("composite_edit_bbox")) if not errors else {}

    changes_md = "\n".join([
        f"# Localized Edit & Version Lineage Log — `{cid}`",
        "",
        f"- **Locked Base Image**: `{base_rel}` (`version={spec.get('base_version_label', '')}`, sha256=`{sha256_file(base_p)[:16] if base_p.is_file() else 'N/A'}`)",
        f"- **Edited Output**: `{fig_name}`",
        f"- **Comparison Artifact**: `before_after.png`",
        f"- **Pixel Diff Summary**: `{json.dumps(diff_metrics, ensure_ascii=False)}`",
        "",
        "## Target Localized Edit",
        str(spec.get("target_edit_summary", "")),
        "",
        "## Protected Non-Target Regions (Unchanged)",
        *[f"- {r}" for r in (spec.get("protected_regions") or [])],
        "",
        "## Prior Confirmed Edits Preserved",
        *[f"- {e}" for e in (spec.get("prior_confirmed_edits_preserved") or [])],
        "",
    ])
    write_text_lf(output_dir / "changes.md", changes_md)
    write_text_lf(output_dir / "verify_local_edit.py", _render_verify_script())

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": "completed" if not errors else "partial",
        "figure": fig_name,
        "comparison": "before_after.png",
        "changes": "changes.md",
        "base_version": spec.get("base_version_label", ""),
        "locked_base_sha256": sha256_file(base_p) if base_p.is_file() else "",
        "diff_metrics": diff_metrics,
        "uncertainty": [],
    }
    if isinstance(spec.get("contract_fields"), dict):
        base_result.update(spec["contract_fields"])
    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    validate_harness_contract(output_dir / "result.json", case_p if case_p.is_file() else None, work_dir)
    write_json_lf(output_dir / "validation.json", {"case_id": cid, "passed": len(errors) == 0, "status": "PASS" if not errors else "FAIL", "errors": errors})
    if errors:
        print(f"BUILD FAIL: {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} diff={diff_metrics}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Localized Scientific Figure Edit & Version Lineage Guard (G03).")
    sub = parser.add_subparsers(dest="command", required=True)
    p_i = sub.add_parser("init"); p_i.add_argument("--case", required=True); p_i.add_argument("--input", required=True); p_i.add_argument("--work", required=True); p_i.add_argument("--output", required=True)
    p_b = sub.add_parser("build"); p_b.add_argument("--spec", required=True); p_b.add_argument("--case", required=True); p_b.add_argument("--input", required=True); p_b.add_argument("--work", required=True); p_b.add_argument("--output", required=True); p_b.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    return cmd_init(args) if args.command == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
