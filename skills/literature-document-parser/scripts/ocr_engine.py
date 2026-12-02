#!/usr/bin/env python3
"""Scan/mojibake page classifier, image preprocessing (deskew/contrast/Otsu), Tesseract OCR, and post-audit."""

from __future__ import annotations

import csv
import io
import math
import re
import shutil
import statistics
import subprocess
from pathlib import Path
from typing import Any, Sequence

from pdf_utils import (
    ParseError,
    bbox_round,
    bbox_union,
    box_area,
    is_cjk,
    join_sequenced_words,
    nonempty_count,
    write_json,
)

CID_RE = re.compile(r"\(cid:\d+\)")
SUSPICIOUS_NUM_CONFUSION_RE = re.compile(
    r"(?:(?<=\d)[OlI](?=\d|\.)|(?<=\.)[OlI](?=\d)|^[OlI]\.\d+|\d+[.,][OlI]+$)"
)


def classify_page_quality(page: dict[str, Any], ocr_threshold: int = 25) -> dict[str, Any]:
    """Inspect a page's native text layer and image coverage to detect scans and garbled encodings."""
    page_area = max(1.0, float(page.get("width") or 1.0) * float(page.get("height") or 1.0))
    char_count = int(page.get("character_count") or 0)
    all_text = "\n".join(
        line.get("text", "")
        for block in page.get("blocks", [])
        if block.get("type") == "text"
        for line in block.get("lines", [])
    )
    non_ws = max(1, nonempty_count(all_text))
    bad_chars = sum(1 for ch in all_text if ch in ("\ufffd", "\x00") or ("\ue000" <= ch <= "\uf8ff"))
    cid_hits = len(CID_RE.findall(all_text))
    replacement_ratio = round((bad_chars + cid_hits * 4) / non_ws, 4) if char_count > 0 else 0.0

    # Largest raster image area coverage
    max_img_cov = 0.0
    for img in page.get("images", []):
        cov = box_area(img.get("bbox", [0, 0, 0, 0])) / page_area
        if cov > max_img_cov:
            max_img_cov = cov
    max_img_cov = round(min(1.0, max_img_cov), 3)

    needs_ocr = False
    reasons: list[str] = []
    if char_count == 0 and max_img_cov >= 0.45:
        page_type = "scanned_no_text"
        needs_ocr = True
        reasons.append("full_image_zero_text")
    elif char_count < ocr_threshold and max_img_cov >= 0.35:
        page_type = "scanned_no_text"
        needs_ocr = True
        reasons.append("low_text_with_large_image")
    elif char_count < ocr_threshold:
        page_type = "blank_or_visual_only"
        needs_ocr = True
        reasons.append("low_character_count")
    elif replacement_ratio >= 0.05 or cid_hits >= 3 or bad_chars >= 5:
        page_type = "garbled_font_encoding"
        needs_ocr = True
        reasons.append("replacement_pua_or_cid_corruption")
    elif max_img_cov >= 0.72 and char_count < 90:
        page_type = "scanned_with_text_layer"
        needs_ocr = True
        reasons.append("full_page_scan_sparse_text")
    elif max_img_cov >= 0.72:
        page_type = "scanned_with_text_layer"
    else:
        page_type = "born_digital"

    quality = {
        "page_type": page_type,
        "character_count": char_count,
        "bad_glyph_count": bad_chars,
        "cid_token_count": cid_hits,
        "replacement_ratio": replacement_ratio,
        "max_image_coverage": max_img_cov,
        "ocr_recommended": needs_ocr,
        "ocr_reasons": reasons,
    }
    page["page_quality"] = quality
    return quality


def tesseract_languages(executable: str) -> list[str]:
    try:
        result = subprocess.run(
            [executable, "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines()[1:] if line.strip() and not line.startswith("List of")]


def detect_script_osd(tesseract: str, image_path: Path) -> str | None:
    """Use Tesseract OSD (--psm 0) on a rendered scan image to detect dominant script (e.g. Han vs Latin)."""
    try:
        res = subprocess.run(
            [tesseract, str(image_path), "stdout", "--psm", "0"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (res.stdout or "") + "\n" + (res.stderr or "")
    m = re.search(r"Script:\s*([A-Za-z_]+)", output)
    return m.group(1) if m else None


def resolve_ocr_language(
    requested: str,
    available: Sequence[str],
    pages: Sequence[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
    osd_script: str | None = None,
) -> tuple[str, list[str]]:
    """Resolve '--ocr-lang auto' against installed Tesseract languages, document text, and OSD script."""
    if requested != "auto":
        req_parts = [p for p in requested.split("+") if p]
        missing = [p for p in req_parts if available and p not in available]
        return requested, missing

    if not available:
        return "eng", []

    # Check if document already exhibits CJK in other pages, PDF metadata, or OSD script probe
    sample_text = " ".join(
        str(v) for v in (metadata or {}).values() if isinstance(v, str)
    )
    for page in pages:
        for blk in page.get("blocks", []):
            if blk.get("type") == "text":
                sample_text += " " + blk.get("text", "")[:200]
                if len(sample_text) > 2000:
                    break
    has_cjk = is_cjk(sample_text) or (
        osd_script is not None and osd_script.lower() in ("han", "hans", "hant", "chinese", "japanese", "korean")
    )
    if has_cjk and "chi_sim" in available and "eng" in available:
        return "chi_sim+eng", []
    if has_cjk and "chi_sim" in available:
        return "chi_sim", []
    if "eng" in available:
        return "eng", []
    return available[0], []


def render_page(pdf_path: Path, page_number: int, dpi: int, destination: Path, fitz: Any | None) -> Path:
    output = destination / "page_raw.png"
    pdftoppm = shutil.which("pdftoppm")
    if fitz is not None:
        try:
            document = fitz.open(str(pdf_path))
            try:
                page = document.load_page(page_number - 1)
                pixmap = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
                pixmap.save(str(output))
            finally:
                document.close()
            return output
        except Exception:
            if not pdftoppm:
                raise
    if pdftoppm:
        prefix = destination / "page_raw"
        result = subprocess.run(
            [pdftoppm, "-f", str(page_number), "-l", str(page_number), "-r", str(dpi), "-png", "-singlefile", str(pdf_path), str(prefix)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        if result.returncode != 0 or not output.exists():
            raise ParseError(f"pdftoppm failed for page {page_number}: {(result.stderr or result.stdout).strip()}", 5)
        return output
    raise ParseError("Neither PyMuPDF nor pdftoppm is available to render OCR pages.", 3)


def _otsu_threshold(hist: Sequence[int]) -> int:
    """Compute Otsu's global binarization threshold from a 256-bin grayscale histogram."""
    total = sum(hist)
    if total <= 0:
        return 128
    sum_all = sum(i * hist[i] for i in range(256))
    sum_b = 0.0
    w_b = 0
    best_var = -1.0
    best_t = 128
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best_var:
            best_var = between
            best_t = t
    return best_t


def preprocess_scan_image(raw_image_path: Path, destination: Path) -> tuple[Path, dict[str, Any]]:
    """Apply deterministic scan preprocessing: grayscale, autocontrast, deskew, sharpen, Otsu binarization.

    Degrades gracefully to raw_image_path if Pillow is unavailable.
    """
    meta: dict[str, Any] = {
        "applied": False,
        "steps": [],
        "deskew_angle_deg": 0.0,
        "otsu_threshold": None,
    }
    try:
        from PIL import Image, ImageFilter, ImageOps  # type: ignore
    except ImportError:
        meta["note"] = "pillow_unavailable_used_raw_render"
        return raw_image_path, meta

    try:
        destination.mkdir(parents=True, exist_ok=True)
        img = Image.open(raw_image_path).convert("L")
        meta["steps"].append("grayscale")
        img = ImageOps.autocontrast(img, cutoff=1)
        meta["steps"].append("autocontrast")

        # Projection-profile deskew estimation (fast on downsampled thumbnail)
        best_angle = 0.0
        try:
            import numpy as np  # type: ignore

            scale = min(1.0, 900.0 / max(1, max(img.size)))
            thumb = img.resize((max(64, int(img.width * scale)), max(64, int(img.height * scale))))
            arr0 = 255.0 - np.asarray(thumb, dtype=np.float32)
            base_score = float(np.var(arr0.mean(axis=1)))
            best_score = base_score
            for step in range(-10, 11):
                angle = step * 0.5
                if angle == 0.0:
                    continue
                rot = thumb.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
                arr = 255.0 - np.asarray(rot, dtype=np.float32)
                score = float(np.var(arr.mean(axis=1)))
                if score > best_score * 1.03:
                    best_score = score
                    best_angle = angle
            if abs(best_angle) >= 0.5:
                img = img.rotate(best_angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
                meta["deskew_angle_deg"] = best_angle
                meta["steps"].append(f"deskew_{best_angle:+.1f}deg")
        except ImportError:
            pass

        # Mild unsharp mask improves small subscripts and serif scans before binarization
        img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=110, threshold=3))
        meta["steps"].append("unsharp_mask")

        # Save grayscale enhanced image (useful fallback if binarization loses faint ink)
        gray_path = destination / "page_gray.png"
        img.save(str(gray_path))

        # Otsu binarization
        hist = img.histogram()
        thresh = _otsu_threshold(hist)
        # Keep safe bounds so very dark or mostly white pages don't clip entirely
        thresh = max(60, min(220, thresh))
        bw = img.point(lambda p: 255 if p > thresh else 0, mode="1").convert("L")
        out_path = destination / "page_preprocessed.png"
        bw.save(str(out_path))
        meta["applied"] = True
        meta["otsu_threshold"] = thresh
        meta["steps"].append(f"otsu_binarize_{thresh}")
        meta["grayscale_fallback_path"] = str(gray_path)
        return out_path, meta
    except Exception as exc:
        meta["error"] = str(exc)
        return raw_image_path, meta


def parse_tesseract_tsv(text: str, page_number: int, dpi: int) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    lines: dict[tuple[int, int, int, int], list[dict[str, Any]]] = {}
    word_sequence = 0
    for row in reader:
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        try:
            key = (int(row["page_num"]), int(row["block_num"]), int(row["par_num"]), int(row["line_num"]))
            left, top = float(row["left"]), float(row["top"])
            width, height = float(row["width"]), float(row["height"])
            confidence = float(row.get("conf", -1))
        except (KeyError, TypeError, ValueError):
            continue
        scale = 72.0 / dpi
        lines.setdefault(key, []).append({
            "text": row["text"],
            "bbox": bbox_round([left * scale, top * scale, (left + width) * scale, (top + height) * scale]),
            "confidence": confidence if confidence >= 0 else None,
            "pixel_bbox": [left, top, width, height],
            "sequence": word_sequence,
        })
        word_sequence += 1

    groups: dict[tuple[int, int], list[tuple[tuple[int, int, int, int], list[dict[str, Any]]]]] = {}
    for key, words in lines.items():
        groups.setdefault((key[1], key[2]), []).append((key, words))

    blocks: list[dict[str, Any]] = []
    for group_key in sorted(groups):
        block_id = f"p{page_number:04d}_ocr_b{len(blocks) + 1:03d}"
        block: dict[str, Any] = {"id": block_id, "type": "text", "source": "tesseract_ocr", "role": "body", "lines": []}
        for key, words in sorted(groups[group_key], key=lambda item: item[0]):
            words = sorted(words, key=lambda w: w["sequence"])
            confs = [w["confidence"] for w in words if w["confidence"] is not None]
            block["lines"].append({
                "id": f"{block_id}_l{len(block['lines']) + 1:02d}",
                "bbox": bbox_round(bbox_union([w["bbox"] for w in words])),
                "text": join_sequenced_words(words),
                "spans": [
                    {
                        "text": w["text"],
                        "bbox": w["bbox"],
                        "font": None,
                        "size": None,
                        "kind": "ocr_word",
                        "confidence": w["confidence"],
                    }
                    for w in words
                ],
                "confidence": round(statistics.mean(confs), 3) if confs else None,
                "ocr_order": list(key),
                "dir": None,
                "wmode": None,
            })
        block["bbox"] = bbox_round(bbox_union([ln["bbox"] for ln in block["lines"]]))
        block["text"] = "\n".join(ln["text"] for ln in block["lines"])
        block["character_count"] = nonempty_count(block["text"])
        confs = [ln["confidence"] for ln in block["lines"] if ln["confidence"] is not None]
        block["confidence"] = round(statistics.mean(confs), 3) if confs else None
        blocks.append(block)
    return blocks


def audit_ocr_blocks(blocks: Sequence[dict[str, Any]], page_number: int) -> dict[str, Any]:
    """Post-process OCR output to flag suspicious tokens and compute confidence distribution without altering raw words."""
    word_confs: list[float] = []
    suspicious: list[dict[str, Any]] = []
    for blk in blocks:
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                txt = str(sp.get("text", "")).strip()
                conf = sp.get("confidence")
                if conf is not None:
                    word_confs.append(float(conf))
                reasons: list[str] = []
                if conf is not None and float(conf) < 62.0 and len(txt) >= 2:
                    reasons.append("low_confidence")
                if SUSPICIOUS_NUM_CONFUSION_RE.search(txt):
                    reasons.append("digit_letter_confusion")
                if reasons and len(suspicious) < 40:
                    suspicious.append({
                        "page": page_number,
                        "block_id": blk["id"],
                        "line_id": ln["id"],
                        "text": txt,
                        "confidence": conf,
                        "bbox": sp.get("bbox"),
                        "reasons": reasons,
                    })
    mean_conf = round(statistics.mean(word_confs), 2) if word_confs else None
    sorted_confs = sorted(word_confs)
    p10_conf = round(sorted_confs[int(len(sorted_confs) * 0.10)], 2) if sorted_confs else None
    return {
        "word_count": len(word_confs),
        "mean_confidence": mean_conf,
        "p10_confidence": p10_conf,
        "suspicious_token_count": len(suspicious),
        "suspicious_tokens": suspicious,
    }


def compute_dual_layer_diff(original_blocks: Sequence[dict[str, Any]], ocr_blocks: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Compare token overlap between preserved native text layer and OCR layer."""
    if not original_blocks or not ocr_blocks:
        return None
    tok_re = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]+")
    orig_tokens = [t.lower() for b in original_blocks for t in tok_re.findall(b.get("text", ""))]
    ocr_tokens = [t.lower() for b in ocr_blocks for t in tok_re.findall(b.get("text", ""))]
    if not orig_tokens:
        return None
    set_orig = set(orig_tokens)
    set_ocr = set(ocr_tokens)
    union = set_orig | set_ocr
    jaccard = round(len(set_orig & set_ocr) / len(union), 4) if union else 1.0
    return {
        "native_token_count": len(orig_tokens),
        "ocr_token_count": len(ocr_tokens),
        "token_jaccard": jaccard,
        "significant_divergence": jaccard < 0.70,
        "native_only_sample": sorted(set_orig - set_ocr)[:15],
        "ocr_only_sample": sorted(set_ocr - set_orig)[:15],
    }


def _run_tesseract(tesseract: str, image_path: Path, language: str, psm: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [tesseract, str(image_path), "stdout", "-l", language, "--psm", psm, "tsv"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )


def apply_ocr(
    pdf_path: Path,
    pages: Sequence[dict[str, Any]],
    candidates: Sequence[int],
    language: str,
    dpi: int,
    fitz: Any | None,
    temporary_root: Path,
    metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    if not candidates:
        return warnings
    candidate_set = set(candidates)
    for page in pages:
        if page["page"] in candidate_set:
            page["ocr_status"] = "candidate"

    tesseract = shutil.which("tesseract")
    if not tesseract:
        for page in pages:
            if page["page"] in candidate_set:
                page["ocr_status"] = "unavailable"
        return [{
            "code": "ocr_unavailable",
            "pages": list(candidates),
            "message": "Pages need OCR or visual inspection, but the Tesseract executable was not found; no OCR attempt was made.",
        }]

    available_languages = tesseract_languages(tesseract)
    osd_script: str | None = None
    if language == "auto" and "chi_sim" in available_languages and candidates:
        total_native = sum(int(p.get("character_count") or 0) for p in pages)
        if total_native < 50:
            try:
                probe_dir = temporary_root / "ocr_pages" / "_osd_probe"
                probe_dir.mkdir(parents=True, exist_ok=True)
                probe_img = render_page(pdf_path, int(candidates[0]), min(200, dpi), probe_dir, fitz)
                osd_script = detect_script_osd(tesseract, probe_img)
            except Exception:
                osd_script = None
    resolved_lang, missing = resolve_ocr_language(language, available_languages, pages, metadata, osd_script=osd_script)
    if missing:
        for page in pages:
            if page["page"] in candidate_set:
                page["ocr_status"] = "language_unavailable"
        return [{
            "code": "ocr_language_unavailable",
            "pages": list(candidates),
            "missing_languages": missing,
            "available_languages": available_languages,
        }]

    failure_count = 0
    for page in pages:
        if page["page"] not in candidate_set or page.get("ocr_status") != "candidate":
            continue
        page["ocr_status"] = "attempted"
        original_blocks = page["blocks"]
        original_text_blocks = [b for b in original_blocks if b["type"] == "text"]
        image_blocks = [b for b in original_blocks if b["type"] == "image"]
        try:
            ocr_dir = temporary_root / "ocr_pages" / f"page_{page['page']:04d}"
            ocr_dir.mkdir(parents=True, exist_ok=True)
            raw_img = render_page(pdf_path, page["page"], dpi, ocr_dir, fitz)
            pre_img, pre_meta = preprocess_scan_image(raw_img, ocr_dir)
            page["ocr_preprocessing"] = {k: v for k, v in pre_meta.items() if k != "grayscale_fallback_path"}

            res = _run_tesseract(tesseract, pre_img, resolved_lang, "3")
            if res.returncode != 0:
                raise ParseError((res.stderr or res.stdout or "Tesseract failed").strip(), 5)
            blocks = parse_tesseract_tsv(res.stdout, page["page"], dpi)
            audit = audit_ocr_blocks(blocks, page["page"])
            used_psm = "3"

            # Adaptive retry if primary OCR returned empty or weak confidence (< 58%)
            if not blocks or (audit["mean_confidence"] is not None and audit["mean_confidence"] < 58.0):
                alt_img = Path(pre_meta["grayscale_fallback_path"]) if pre_meta.get("grayscale_fallback_path") else raw_img
                alt_res = _run_tesseract(tesseract, alt_img, resolved_lang, "6")
                if alt_res.returncode == 0:
                    alt_blocks = parse_tesseract_tsv(alt_res.stdout, page["page"], dpi)
                    alt_audit = audit_ocr_blocks(alt_blocks, page["page"])
                    score_a = (audit["mean_confidence"] or 0.0) * math.log1p(audit["word_count"])
                    score_b = (alt_audit["mean_confidence"] or 0.0) * math.log1p(alt_audit["word_count"])
                    if score_b > score_a * 1.05:
                        blocks = alt_blocks
                        audit = alt_audit
                        used_psm = "6_grayscale_retry"

            page["ocr_language_used"] = resolved_lang
            page["ocr_psm_used"] = used_psm
            page["ocr_audit"] = audit
            page["original_text_character_count"] = page.get("character_count", 0)
            page["original_text_blocks_preserved"] = original_text_blocks

            if not blocks:
                page["blocks"] = original_blocks
                page["character_count"] = sum(b["character_count"] for b in original_text_blocks)
                page["extraction"] = "text" if original_text_blocks else "ocr_empty"
                page["ocr_status"] = "empty"
                warnings.append({
                    "code": "ocr_empty",
                    "page": page["page"],
                    "message": "OCR returned no words; original blocks remain active and the page may be blank or unreadable.",
                })
            else:
                page["blocks"] = blocks + image_blocks
                page["character_count"] = sum(b["character_count"] for b in blocks)
                page["extraction"] = "ocr"
                page["active_text_source"] = "tesseract_ocr"
                page["ocr_status"] = "succeeded"
                diff = compute_dual_layer_diff(original_text_blocks, blocks)
                if diff is not None:
                    page["dual_layer_diff"] = diff
                    if diff["significant_divergence"]:
                        warnings.append({
                            "code": "ocr_native_layer_divergence",
                            "page": page["page"],
                            "token_jaccard": diff["token_jaccard"],
                            "message": "Preserved native text layer and OCR text diverge substantially; inspect rendered page for ground truth.",
                        })
                low_conf_blocks = [b["id"] for b in blocks if b.get("confidence") is not None and b["confidence"] < 60]
                if low_conf_blocks:
                    warnings.append({"code": "ocr_low_confidence", "page": page["page"], "blocks": low_conf_blocks})
        except (OSError, subprocess.SubprocessError, ParseError) as exc:
            page["ocr_status"] = "failed"
            failure_count += 1
            warnings.append({"code": "ocr_failed", "page": page["page"], "message": str(exc)})

        write_json(temporary_root / "ocr_checkpoint.json", {"schema_version": "2.0", "status": "partial", "pages": list(pages)})
        if failure_count >= 2:
            skipped: list[int] = []
            for remaining in pages:
                if remaining["page"] in candidate_set and remaining.get("ocr_status") == "candidate":
                    remaining["ocr_status"] = "skipped_after_repeated_failures"
                    skipped.append(remaining["page"])
            warnings.append({
                "code": "ocr_aborted_after_failures",
                "pages": skipped,
                "message": "OCR stopped after two page failures; remaining candidate pages were not attempted.",
            })
            break
    return warnings
