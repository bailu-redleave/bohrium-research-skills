#!/usr/bin/env python3
"""Render targeted PDF pages or high-DPI cropped regions (tables, formulas, blocks, or QC-flagged targets).

Saves agent time and token budget by cropping only the exact evidence/flagged regions needed for visual verification.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True

from pathlib import Path
from typing import Any, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from pdf_utils import ParseError, import_pymupdf, suppress_stdout


def _lookup_target(parsed_dir: Path, target: str) -> tuple[int, list[float] | None, str]:
    """Resolve a target specifier like 'p0002_t01', 'table:p0002_t01', 'formula:...', 'page:3', or block/line ID."""
    kind = "auto"
    key = target.strip()
    if ":" in key:
        kind, key = key.split(":", 1)
        kind = kind.lower().strip()
        key = key.strip()

    if kind == "page":
        pno = int(key)
        if pno < 1:
            raise ValueError("Page number must be >= 1")
        return pno, None, f"page_{pno:04d}"

    # Search tables.json
    if kind in ("auto", "table"):
        t_path = parsed_dir / "tables.json"
        if t_path.exists():
            tables = json.loads(t_path.read_text(encoding="utf-8-sig"))
            for t in tables:
                if t.get("id") == key:
                    return int(t["page"]), list(t["bbox"]), f"table_{key}"

    # Search formulas.json
    if kind in ("auto", "formula"):
        f_path = parsed_dir / "formulas.json"
        if f_path.exists():
            formulas = json.loads(f_path.read_text(encoding="utf-8-sig"))
            for f in formulas:
                if f.get("id") == key or f.get("source_line_id") == key:
                    return int(f["page"]), list(f["bbox"]), f"formula_{key}"

    # Search figures.json (embedded images, vector figure regions, and captions)
    if kind in ("auto", "figure", "image", "caption"):
        fig_path = parsed_dir / "figures.json"
        if fig_path.exists():
            figures = json.loads(fig_path.read_text(encoding="utf-8-sig"))
            for fig in figures:
                if fig.get("id") == key or fig.get("source_block_id") == key:
                    return int(fig["page"]), list(fig["bbox"]), f"figure_{key}"

    # Search document.json blocks & lines
    if kind in ("auto", "block", "line"):
        d_path = parsed_dir / "document.json"
        if d_path.exists():
            doc = json.loads(d_path.read_text(encoding="utf-8-sig"))
            for pg in doc.get("pages", []):
                for blk in pg.get("blocks", []):
                    if blk.get("id") == key:
                        return int(pg["page"]), list(blk["bbox"]), f"block_{key}"
                    for ln in blk.get("lines", []):
                        if ln.get("id") == key:
                            return int(pg["page"]), list(ln["bbox"]), f"line_{key}"

    raise ValueError(f"Target '{target}' not found in {parsed_dir}")


def render_region(
    pdf_path: Path,
    page_number: int,
    bbox: Sequence[float] | None,
    output_path: Path,
    dpi: int = 250,
    pad: float = 16.0,
) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fitz = import_pymupdf()
    if fitz is not None:
        with suppress_stdout():
            doc = fitz.open(str(pdf_path))
        try:
            if page_number < 1 or page_number > doc.page_count:
                raise ParseError(f"Requested page {page_number} out of range (1..{doc.page_count})", 2)
            page = doc.load_page(page_number - 1)
            clip = None
            fallback_full_page = False
            if bbox is not None:
                pw = max(1.0, float(page.rect.width))
                ph = max(1.0, float(page.rect.height))
                raw_x0, raw_y0 = min(float(bbox[0]), float(bbox[2])), min(float(bbox[1]), float(bbox[3]))
                raw_x1, raw_y1 = max(float(bbox[0]), float(bbox[2])), max(float(bbox[1]), float(bbox[3]))
                x0 = max(0.0, min(pw, raw_x0 - pad))
                y0 = max(0.0, min(ph, raw_y0 - pad))
                x1 = max(0.0, min(pw, raw_x1 + pad))
                y1 = max(0.0, min(ph, raw_y1 + pad))
                if (x1 - x0) >= 2.0 and (y1 - y0) >= 2.0:
                    # page.get_pixmap clip uses page.rect displayed coordinates in PyMuPDF
                    clip = fitz.Rect(x0, y0, x1, y1)
                else:
                    # Guard against degenerate/out-of-bounds bbox crashing fitz.Rect crop
                    fallback_full_page = True
            pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), clip=clip, alpha=False)
            pix.save(str(output_path))
            return {
                "path": str(output_path),
                "page": page_number,
                "cropped": clip is not None,
                "fallback_full_page": fallback_full_page,
                "clip_bbox": [round(clip.x0, 2), round(clip.y0, 2), round(clip.x1, 2), round(clip.y1, 2)] if clip else None,
                "width_px": pix.width,
                "height_px": pix.height,
                "dpi": dpi,
                "backend": "pymupdf",
            }
        finally:
            doc.close()

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = output_path.with_suffix("")
        cmd = [pdftoppm, "-f", str(page_number), "-l", str(page_number), "-r", str(dpi), "-png", "-singlefile"]
        if bbox is not None:
            scale = dpi / 72.0
            rx = max(0, int((float(bbox[0]) - pad) * scale))
            ry = max(0, int((float(bbox[1]) - pad) * scale))
            rw = max(16, int((float(bbox[2]) - float(bbox[0]) + 2 * pad) * scale))
            rh = max(16, int((float(bbox[3]) - float(bbox[1]) + 2 * pad) * scale))
            cmd.extend(["-x", str(rx), "-y", str(ry), "-W", str(rw), "-H", str(rh)])
        cmd.extend([str(pdf_path), str(prefix)])
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=False)
        out_png = prefix.with_suffix(".png")
        if res.returncode != 0 or not out_png.exists():
            raise ParseError(f"pdftoppm failed: {(res.stderr or res.stdout).strip()}", 5)
        if out_png != output_path:
            out_png.replace(output_path)
        return {
            "path": str(output_path),
            "page": page_number,
            "cropped": bbox is not None,
            "dpi": dpi,
            "backend": "pdftoppm",
        }

    raise ParseError("Neither PyMuPDF nor pdftoppm is available for rendering.", 3)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path, help="Source PDF path")
    parser.add_argument("--output", required=True, type=Path, help="Directory to write rendered PNGs")
    parser.add_argument("--parsed-dir", type=Path, help="Parsed output directory from parse_pdf.py (required for --target or --flagged-only)")
    parser.add_argument("--page", action="append", type=int, help="Render full physical page(s) (repeatable)")
    parser.add_argument("--target", action="append", help="Render specific ID(s), e.g. p0002_t01, table:p0002_t01, formula:..., block:...")
    parser.add_argument("--bbox", help="Manual crop 'x0,y0,x1,y1' (requires single --page)")
    parser.add_argument("--flagged-only", action="store_true", help="Render all targeted_visual_review_targets listed in qc_report.json")
    parser.add_argument("--max-crops", type=int, default=8, help="Maximum images to emit with --flagged-only (default: 8)")
    parser.add_argument("--dpi", type=int, default=250, help="Render resolution in DPI (default: 250)")
    parser.add_argument("--pad", type=float, default=16.0, help="Margin padding in PDF points around cropped targets (default: 16)")
    args = parser.parse_args(argv)

    if args.dpi < 72 or args.dpi > 600:
        parser.error("--dpi must be between 72 and 600")

    pdf_path = args.pdf.expanduser().resolve()
    out_dir = args.output.expanduser().resolve()
    rendered: list[dict[str, Any]] = []

    try:
        if args.bbox:
            if not args.page or len(args.page) != 1:
                raise ValueError("--bbox requires exactly one --page")
            coords = [float(x.strip()) for x in args.bbox.split(",")]
            if len(coords) != 4:
                raise ValueError("--bbox must have 4 comma-separated floats: x0,y0,x1,y1")
            out_png = out_dir / f"page_{args.page[0]:04d}_crop.png"
            rendered.append(render_region(pdf_path, args.page[0], coords, out_png, args.dpi, args.pad))
        elif args.page:
            for pno in args.page:
                out_png = out_dir / f"page_{pno:04d}.png"
                rendered.append(render_region(pdf_path, pno, None, out_png, args.dpi, args.pad))

        targets = list(args.target or [])
        if args.flagged_only:
            if not args.parsed_dir:
                raise ValueError("--flagged-only requires --parsed-dir")
            qc_path = args.parsed_dir / "qc_report.json"
            qc = json.loads(qc_path.read_text(encoding="utf-8-sig"))
            targets.extend(qc.get("targeted_visual_review_targets", [])[: args.max_crops])

        seen_outputs = {str(item["path"]) for item in rendered}
        for tgt in dict.fromkeys(targets):
            if not args.parsed_dir:
                raise ValueError("--target requires --parsed-dir")
            pno, box, slug = _lookup_target(args.parsed_dir, tgt)
            safe_slug = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in slug)
            out_png = out_dir / f"{safe_slug}.png"
            if str(out_png) in seen_outputs:
                continue
            info = render_region(pdf_path, pno, box, out_png, args.dpi, args.pad)
            info["target"] = tgt
            rendered.append(info)
            seen_outputs.add(str(out_png))

        if not rendered:
            if args.flagged_only and not args.page and not args.target and not args.bbox:
                print(json.dumps({
                    "status": "ok",
                    "count": 0,
                    "rendered": [],
                    "note": "No flagged visual review targets in qc_report.json.",
                }, ensure_ascii=False, indent=2))
                return 0
            raise ValueError("Specify at least one of --page, --target, or --flagged-only")
    except (OSError, ValueError, KeyError, ParseError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    print(json.dumps({"status": "ok", "count": len(rendered), "rendered": rendered}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
