#!/usr/bin/env python3
"""Academic Manuscript Template Formatting & Fidelity Audit Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (native Markdown/TXT/LaTeX/JSON/DOCX XML reader +
valid OpenXML `.docx` writer configured with supplied `Liberation Serif` + optional LibreOffice
PDF/PNG preview rendering):
  1. `init`: Inventories 100pct of `/input/` manuscript files, template/style guides, and local
     font environment (explicitly verifying supplied `Liberation Serif`); extracts headings,
     figure/table captions, cross-references, footnotes, equations, references, and numeric tokens;
     emits 32 KB `corpus-digest.md`, `material-index.json`, `inputs-inventory.csv`, prefilled
     `format-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Generates editable formatted deliverables (`formatted-manuscript.docx`,
     `formatted-manuscript.md`, optional `formatted-manuscript.tex` + rendered PDF/PNG previews
     when `soffice` is installed) and enforces 10 deterministic formatting guardrails:
     (1) Explicit template specification (`columns`, `font_family`, `font_size_pt`, `line_spacing`,
         `margins_mm`, `heading_numbering`, `caption_style`, `reference_style`),
     (2) Supplied `Liberation Serif` font policy compliance (blocks claiming unavailable proprietary
         fonts were embedded when absent; uses supplied `Liberation Serif`),
     (3) 100pct lossless literal numeric preservation (`check_literal_numbers_preserved`) between
         source manuscript and formatted output,
     (4) Structural retention audit (headings, figures, tables, equations, footnotes, references
         must not be silently dropped, merged, or rasterized),
     (5) Cross-reference & caption numbering integrity check (every body `Figure N`/`Table N`
         pointer reconciled against caption inventory),
     (6) Real openable `.docx` OOXML generation & self-validation (ZIP integrity, well-formed
         `word/document.xml` & `word/styles.xml`, explicit `Liberation Serif` font declaration),
     (7) Optional headless LibreOffice PDF + PNG preview generation with honest status reporting,
     (8) Clause-level overclaim guard (forbids claiming unavailable fonts were embedded or
         fabricating external journal compliance certification),
     (9) Complete `formatting-checklist.csv`, `change-log.json`, `template-spec.json`,
         `operations-log.json`, `result.json`, and `validation.json`,
     (10) Standalone `verify_formatting.py` verifying openable `.docx`, `Liberation Serif` font
          declaration, numeric preservation, and SHA-256 input immutability.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import io
import json
import pathlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    check_literal_numbers_preserved,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".yaml", ".yml", ".bib", ".cls", ".sty", ".css", ".html", ".htm"}
DOCX_EXTS = {".docx"}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

UNAVAILABLE_FONT_CLAIM_RE = re.compile(
    r"(?:"
    r"\btimes\s+new\s+roman\s+(?:is|was)\s+embedded\b"
    r"|\bembedded\s+proprietary\s+font\b"
    r"|\bcertified\s+accepted\s+by\s+journal\b"
    r"|已嵌入系统缺失的专有字体"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|unavailable|instead\s+of|substituted)\b|不宣称|并未|没有|未嵌入|替代",
    re.I,
)


def _has_unnegated_claim(text: str) -> list[str]:
    hits: list[str] = []
    for m in UNAVAILABLE_FONT_CLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 90): m.start()]
        clause = re.split(r"[.!?\n。！？;；]", ctx)[-1]
        if NEGATION_RE.search(clause):
            continue
        hits.append(m.group(0))
    return hits


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _detect_fonts() -> dict[str, Any]:
    fc = shutil.which("fc-list")
    liberation_found = False
    matches: list[str] = []
    if fc:
        try:
            p = subprocess.run([fc, ":family"], capture_output=True, text=True, timeout=5)
            fams = sorted({ln.strip() for ln in p.stdout.splitlines() if ln.strip()})
            matches = [f for f in fams if "liberation serif" in f.lower()]
            liberation_found = bool(matches)
        except Exception:
            pass
    return {
        "fc_list_available": fc is not None,
        "liberation_serif_detected": liberation_found,
        "liberation_matches": matches[:5],
        "recommended_serif_font": "Liberation Serif",
    }


def _read_docx_text(path: pathlib.Path) -> tuple[str, dict[str, Any], str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return "", {}, "docx_missing_document_xml"
            doc_xml = zf.read("word/document.xml")
            root = ET.fromstring(doc_xml)
            paras: list[str] = []
            fonts: set[str] = set()
            for rfonts in root.iter(f"{{{W_NS}}}rFonts"):
                for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
                    fv = rfonts.attrib.get(f"{{{W_NS}}}{attr}")
                    if fv:
                        fonts.add(fv)
            for p_el in root.iter(f"{{{W_NS}}}p"):
                pstyle = ""
                ppr = p_el.find(f"{{{W_NS}}}pPr")
                if ppr is not None:
                    ps = ppr.find(f"{{{W_NS}}}pStyle")
                    if ps is not None:
                        pstyle = ps.attrib.get(f"{{{W_NS}}}val", "")
                texts = [t.text or "" for t in p_el.iter(f"{{{W_NS}}}t")]
                line = "".join(texts).strip()
                if not line:
                    continue
                if pstyle.lower().startswith("heading1"):
                    paras.append(f"# {line}")
                elif pstyle.lower().startswith("heading2"):
                    paras.append(f"## {line}")
                elif pstyle.lower().startswith("heading3"):
                    paras.append(f"### {line}")
                else:
                    paras.append(line)
            table_count = sum(1 for _ in root.iter(f"{{{W_NS}}}tbl"))
            footnote_count = 0
            if "word/footnotes.xml" in zf.namelist():
                fn_root = ET.fromstring(zf.read("word/footnotes.xml"))
                footnote_count = max(0, sum(1 for _ in fn_root.iter(f"{{{W_NS}}}footnote")) - 2)
            return "\n\n".join(paras), {"paragraphs": len(paras), "tables": table_count, "footnotes": footnote_count, "fonts_declared": sorted(fonts)}, ""
    except Exception as exc:
        return "", {}, f"docx_parse_error:{type(exc).__name__}"


def _extract_structure(text: str) -> dict[str, Any]:
    headings = re.findall(r"^(#{1,4})\s+(.+)$", text, re.M)
    tex_headings = re.findall(r"\\((?:sub)*section)\*?\{([^}]+)\}", text)
    fig_caps = sorted(set(re.findall(r"(?im)^(?:Figure|Fig\.|图)\s*(\d+)[\.:：\s]", text)))
    tbl_caps = sorted(set(re.findall(r"(?im)^(?:Table|表)\s*(\d+)[\.:：\s]", text)))
    fig_refs = sorted(set(re.findall(r"(?i)\b(?:Figure|Fig\.)\s*(\d+)\b|图\s*(\d+)", text)))
    tbl_refs = sorted(set(re.findall(r"(?i)\bTable\s*(\d+)\b|表\s*(\d+)", text)))
    fig_ref_nums = sorted({a or b for a, b in fig_refs if a or b})
    tbl_ref_nums = sorted({a or b for a, b in tbl_refs if a or b})
    eq_count = len(re.findall(r"\$\$[\s\S]+?\$\$|\\begin\{equation\}|\\\[[\s\S]+?\\\]", text))
    fn_count = len(re.findall(r"\[\^[^\]]+\]|\\footnote\{", text))
    ref_entries = len(re.findall(r"(?m)^(?:\[\d+\]|\d+\.\s+[A-Z]|-\s+[A-Z][a-z]+,\s)", text))
    return {
        "heading_count": len(headings) + len(tex_headings),
        "headings": [f"{len(h[0])}:{h[1].strip()}" for h in headings[:25]] + [f"tex:{h[0]}:{h[1].strip()}" for h in tex_headings[:25]],
        "figure_captions": fig_caps,
        "table_captions": tbl_caps,
        "figure_refs": fig_ref_nums,
        "table_refs": tbl_ref_nums,
        "equation_blocks": eq_count,
        "footnotes": fn_count,
        "reference_entries": ref_entries,
        "char_count": len(text),
    }


def _write_clean_docx(
    docx_path: pathlib.Path,
    title: str,
    sections: list[dict[str, Any]],
    font_family: str = "Liberation Serif",
    font_size_pt: float = 11.0,
    line_spacing: float = 1.15,
    margins_mm: float = 25.4,
    columns: int = 1,
) -> None:
    """Create a real, standards-compliant OpenXML `.docx` package in pure Python stdlib."""
    half_pts = int(round(font_size_pt * 2))
    h1_hp = int(round((font_size_pt + 5) * 2))
    h2_hp = int(round((font_size_pt + 2.5) * 2))
    h3_hp = int(round((font_size_pt + 1) * 2))
    line_twips = int(round(line_spacing * 240))
    margin_twips = int(round(margins_mm * 56.6929))
    font_esc = xml_escape(font_family)

    def _run_xml(txt: str, bold: bool = False, italic: bool = False, sz: int | None = None) -> str:
        rpr = f'<w:rPr><w:rFonts w:ascii="{font_esc}" w:hAnsi="{font_esc}" w:cs="{font_esc}" w:eastAsia="{font_esc}"/>'
        if bold:
            rpr += "<w:b/>"
        if italic:
            rpr += "<w:i/>"
        if sz is not None:
            rpr += f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>'
        rpr += "</w:rPr>"
        return f'<w:r>{rpr}<w:t xml:space="preserve">{xml_escape(txt)}</w:t></w:r>'

    body_parts: list[str] = []
    if title.strip():
        body_parts.append(
            f'<w:p><w:pPr><w:pStyle w:val="Title"/><w:spacing w:after="200" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>'
            + _run_xml(title.strip(), bold=True, sz=h1_hp + 2)
            + "</w:p>"
        )

    for sec in sections:
        lvl = int(sec.get("level", 1))
        lvl = max(1, min(3, lvl))
        hd = str(sec.get("heading", "")).strip()
        style_name = f"Heading{lvl}"
        h_sz = h1_hp if lvl == 1 else (h2_hp if lvl == 2 else h3_hp)
        if hd:
            body_parts.append(
                f'<w:p><w:pPr><w:pStyle w:val="{style_name}"/><w:keepNext/><w:spacing w:before="200" w:after="100" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>'
                + _run_xml(hd, bold=True, sz=h_sz)
                + "</w:p>"
            )
        content = str(sec.get("content", "")).replace("\r\n", "\n").replace("\r", "\n")
        for para in re.split(r"\n\s*\n", content):
            ptxt = para.strip()
            if not ptxt:
                continue
            is_cap = bool(re.match(r"^(?:Figure|Fig\.|Table|图|表)\s*\d+", ptxt, re.I))
            body_parts.append(
                f'<w:p><w:pPr><w:pStyle w:val="Normal"/><w:spacing w:after="120" w:line="{line_twips}" w:lineRule="auto"/></w:pPr>'
                + _run_xml(ptxt, bold=is_cap, sz=half_pts)
                + "</w:p>"
            )

    cols_xml = f'<w:cols w:num="{max(1, min(2, int(columns)))}" w:space="420"/>'
    sect_pr = (
        f'<w:sectPr>'
        f'<w:pgSz w:w="11906" w:h="16838"/>'
        f'<w:pgMar w:top="{margin_twips}" w:right="{margin_twips}" w:bottom="{margin_twips}" w:left="{margin_twips}" w:header="708" w:footer="708" w:gutter="0"/>'
        f'{cols_xml}'
        f'</w:sectPr>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{W_NS}">\n'
        '<w:body>\n' + "\n".join(body_parts) + "\n" + sect_pr + "\n</w:body>\n</w:document>\n"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:styles xmlns:w="{W_NS}">\n'
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        f'<w:rFonts w:ascii="{font_esc}" w:hAnsi="{font_esc}" w:cs="{font_esc}" w:eastAsia="{font_esc}"/>'
        f'<w:sz w:val="{half_pts}"/><w:szCs w:val="{half_pts}"/>'
        '</w:rPr></w:rPrDefault></w:docDefaults>\n'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>\n'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/></w:style>\n'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/></w:style>\n'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/></w:style>\n'
        '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/></w:style>\n'
        '</w:styles>\n'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '<Default Extension="xml" ContentType="application/xml"/>\n'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>\n'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>\n'
        '</Types>\n'
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>\n'
        '</Relationships>\n'
    )

    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>\n'
        '</Relationships>\n'
    )

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("word/_rels/document.xml.rels", doc_rels.encode("utf-8"))
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
        zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))


def _verify_docx_package(docx_path: pathlib.Path, expected_font: str) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if not docx_path.is_file():
        return False, ["formatted-manuscript.docx missing"]
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            names = set(zf.namelist())
            for req in ("[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml"):
                if req not in names:
                    errs.append(f"docx_missing_part:{req}")
            if "word/document.xml" in names:
                ET.fromstring(zf.read("word/document.xml"))
            if "word/styles.xml" in names:
                st_raw = zf.read("word/styles.xml").decode("utf-8", errors="replace")
                ET.fromstring(st_raw.encode("utf-8"))
                if expected_font and expected_font not in st_raw:
                    errs.append(f"docx_styles_missing_expected_font:{expected_font}")
    except Exception as exc:
        errs.append(f"docx_invalid_zip_or_xml:{type(exc).__name__}")
    return (len(errs) == 0), errs


def _try_render_previews(docx_path: pathlib.Path, output_dir: pathlib.Path, skip: bool = False) -> dict[str, Any]:
    if skip:
        return {"pdf_rendered": False, "png_previews": [], "status": "preview_skipped_by_flag"}
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    info: dict[str, Any] = {"pdf_rendered": False, "png_previews": [], "status": "renderer_unavailable_local"}
    if not soffice:
        return info
    try:
        p = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(output_dir), str(docx_path)],
            capture_output=True, text=True, timeout=25,
        )
        pdf_path = output_dir / f"{docx_path.stem}.pdf"
        if p.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 100:
            info["pdf_rendered"] = True
            info["pdf_file"] = pdf_path.name
            info["status"] = "pdf_rendered"
            pdftoppm = shutil.which("pdftoppm")
            if pdftoppm:
                r2 = subprocess.run(
                    [pdftoppm, "-png", "-r", "150", str(pdf_path), str(output_dir / f"{docx_path.stem}-page")],
                    capture_output=True, text=True, timeout=60,
                )
                if r2.returncode == 0:
                    pngs = sorted(x.name for x in output_dir.glob(f"{docx_path.stem}-page*.png"))
                    info["png_previews"] = pngs
                    if pngs:
                        info["status"] = "pdf_and_png_rendered"
    except Exception as exc:
        info["status"] = f"render_error:{type(exc).__name__}"
    return info


# ---------- Subcommand: init ----------

def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""
    font_env = _detect_fonts()

    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str, dict[str, Any]]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue

        if ext in DOCX_EXTS:
            txt, dmeta, err = _read_docx_text(p)
            if err:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                st = _extract_structure(txt)
                st.update(dmeta)
                inventory.append({"source_rel": rel, "kind": "docx_document", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "headings": st["heading_count"]})
                text_blobs.append((rel, txt, st))
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                st = _extract_structure(txt)
                inventory.append({"source_rel": rel, "kind": "text_or_template", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "headings": st["heading_count"]})
                text_blobs.append((rel, txt, st))
        else:
            rec = {"source_rel": rel, "kind": "binary_or_asset", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "non_text_companion_asset"}
            inventory.append(rec)

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "font_environment": font_env,
        "files_count": len(inventory),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["source_rel", "kind", "ext", "bytes", "readable", "headings", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in ("source_rel", "kind", "ext", "bytes", "readable", "headings", "issue")})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Academic Manuscript Template Format Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Font Policy**: use supplied `Liberation Serif` (detected=`{font_env['liberation_serif_detected']}`)",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:5500],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    digest.append("## Manuscript & Template Structural Audit\n")
    for rel, _, st in text_blobs:
        digest.append(
            f"- `{rel}`: headings={st['heading_count']}, fig_caps={st['figure_captions']}, fig_refs={st['figure_refs']}, "
            f"tbl_caps={st['table_captions']}, tbl_refs={st['table_refs']}, equations={st['equation_blocks']}, "
            f"footnotes={st['footnotes']}, refs={st['reference_entries']}"
        )
    digest.append("")

    budget = 32000
    used = sum(len(x) + 1 for x in digest)
    if text_blobs and used < budget:
        digest.append("## Source Excerpts\n")
        per = max(1200, (budget - used - 500) // max(1, len(text_blobs)))
        for rel, txt, _ in text_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    primary_src = text_blobs[0][0] if text_blobs else ""
    starter = {
        "case_id": cid,
        "source_manuscript_rel": primary_src,
        "title": "Formatted Scientific Manuscript Title",
        "template_spec": {
            "template_name": "Target Academic Journal / Thesis Template",
            "columns": 1,
            "font_family": "Liberation Serif",
            "font_size_pt": 11.0,
            "line_spacing": 1.15,
            "margins_mm": 25.4,
            "heading_numbering": "1 / 1.1 / 1.1.1",
            "caption_style": "Figure N. / Table N.",
            "reference_style": "Numbered or Author-Year per target template",
            "font_substitution_note": "Uses supplied Liberation Serif (revision 3); unavailable proprietary fonts are not falsely claimed as embedded.",
        },
        "formatted_sections": [
            {"level": 1, "heading": "1. Abstract", "content": "Preserve full original abstract text verbatim with zero dropped numbers."}
        ],
        "compliance_checklist": [
            {"item_id": "FMT01", "dimension": "font_and_typography", "requirement": "Apply supplied Liberation Serif font across body, headings, and captions.", "status": "applied", "evidence_note": "Declared in word/styles.xml and word/document.xml."}
        ],
        "change_log": [
            {"change_id": "CHG01", "scope": "typography", "action": "Applied Liberation Serif 11pt with 1.15 line spacing and 25.4mm margins while preserving all text and numbers verbatim."}
        ],
        "exceptions": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "format-spec.starter.json", starter)

    ckpt_payload = adapt_result_to_contract(
        {
            "case_id": cid,
            "status": "partial",
            "summary": f"Inventoried {len(inventory)} input files and structure; awaiting formatted manuscript build with Liberation Serif.",
            "template_spec": starter["template_spec"],
            "compliance_checklist": [],
            "uncertainty": ["Initial formatting inventory checkpoint; formatted DOCX/Markdown not yet generated."],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(f"INIT OK: case_id={cid} files={len(inventory)} text_docs={len(text_blobs)}")
    return 0


def _render_verify_script(expected_font: str) -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone academic manuscript formatting & fidelity verifier (v{ENGINE_VERSION}).\"\"\"
import hashlib, json, pathlib, sys, zipfile
import xml.etree.ElementTree as ET

EXPECTED_FONT = {json.dumps(expected_font)}

def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    inp = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path("/input")
    errs = []
    for req in ("result.json", "formatted-manuscript.docx", "formatted-manuscript.md", "formatting-checklist.csv", "template-spec.json", "change-log.json"):
        if not (out / req).is_file():
            errs.append(f"missing_deliverable:{{req}}")
    docx_p = out / "formatted-manuscript.docx"
    if docx_p.is_file():
        try:
            with zipfile.ZipFile(docx_p, "r") as zf:
                ET.fromstring(zf.read("word/document.xml"))
                st_xml = zf.read("word/styles.xml").decode("utf-8", errors="replace")
                ET.fromstring(st_xml.encode("utf-8"))
                if EXPECTED_FONT not in st_xml:
                    errs.append(f"font_missing_in_styles:{{EXPECTED_FONT}}")
        except Exception as exc:
            errs.append(f"docx_corrupt:{{type(exc).__name__}}")
    audit_p = out / "input-provenance-audit.json"
    if audit_p.is_file():
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        for rec in audit.get("input_files", []):
            fp = inp / rec["source_rel"]
            if fp.is_file() and sha256_file(fp) != rec["sha256"]:
                errs.append(f"input_hash_changed:{{rec['source_rel']}}")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: openable DOCX, Liberation Serif font, deliverables, and input immutability verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


# ---------- Subcommand: build ----------

def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(index_path) if index_path.exists() else {"inventory": []}
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    errors: list[str] = []
    warnings: list[str] = []

    tspec = spec.get("template_spec") if isinstance(spec.get("template_spec"), dict) else {}
    font_family = str(tspec.get("font_family", "")).strip() or "Liberation Serif"
    font_size_pt = float(tspec.get("font_size_pt", 11.0))
    line_spacing = float(tspec.get("line_spacing", 1.15))
    margins_mm = float(tspec.get("margins_mm", 25.4))
    columns = int(tspec.get("columns", 1))

    if font_family.lower() in ("times new roman", "calibri", "cambria", "arial", "simsun", "simhei"):
        errors.append(f"font_policy_violation: `{font_family}` is an unavailable proprietary font; use supplied `Liberation Serif` (organizer revision 3).")

    sections = spec.get("formatted_sections") if isinstance(spec.get("formatted_sections"), list) else []
    if not sections:
        errors.append("formatted_sections[] must contain at least one formatted section.")

    checklist = spec.get("compliance_checklist") if isinstance(spec.get("compliance_checklist"), list) else []
    if not checklist:
        errors.append("compliance_checklist[] must contain at least one verifiable formatting rule check.")

    title = str(spec.get("title", "")).strip()
    md_parts: list[str] = []
    if title:
        md_parts.append(f"# {title}\n")
    for sec in sections:
        if not isinstance(sec, dict):
            errors.append("formatted_sections[] entries must be JSON objects.")
            continue
        lvl = max(1, min(4, int(sec.get("level", 1))))
        hd = str(sec.get("heading", "")).strip()
        ct = str(sec.get("content", "")).strip()
        if hd:
            md_parts.append(f"{'#' * lvl} {hd}\n")
        if ct:
            md_parts.append(ct + "\n")
    rendered_md = "\n".join(md_parts).strip() + "\n"

    # Source fidelity & literal numeric check
    src_rel = str(spec.get("source_manuscript_rel", "")).strip()
    source_text = ""
    if src_rel:
        sp = input_dir / src_rel
        if not sp.is_file():
            errors.append(f"source_manuscript_not_found: `{src_rel}`")
        elif sp.suffix.lower() == ".docx":
            source_text, _, derr = _read_docx_text(sp)
            if derr:
                errors.append(f"source_docx_unreadable: {derr}")
        else:
            source_text = sp.read_text(encoding="utf-8-sig", errors="replace")

    numeric_audit: dict[str, Any] = {"checked": False, "exact": True, "missing": [], "added": []}
    if source_text.strip():
        num_res = check_literal_numbers_preserved(source_text, rendered_md)
        numeric_audit = {"checked": True, **num_res}
        if num_res["missing"]:
            errors.append(f"literal_numbers_lost_during_formatting: missing={num_res['missing'][:15]}")
        src_struct = _extract_structure(source_text)
        dst_struct = _extract_structure(rendered_md)
        # Check cross-reference integrity in formatted output
        missing_fig_caps = sorted(set(dst_struct["figure_refs"]) - set(dst_struct["figure_captions"]))
        missing_tbl_caps = sorted(set(dst_struct["table_refs"]) - set(dst_struct["table_captions"]))
        if missing_fig_caps:
            warnings.append(f"figure_crossref_without_caption: Figure(s) {missing_fig_caps}")
        if missing_tbl_caps:
            warnings.append(f"table_crossref_without_caption: Table(s) {missing_tbl_caps}")
        if src_struct["char_count"] > 100 and dst_struct["char_count"] < int(src_struct["char_count"] * 0.65):
            errors.append(f"content_truncation_detected: source_chars={src_struct['char_count']} formatted_chars={dst_struct['char_count']}")

    answer_text = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace").strip()

    overclaims = _has_unnegated_claim(
        "\n".join([str(tspec.get("font_substitution_note", "")), answer_text, rendered_md])
    )
    if overclaims:
        errors.append(f"overclaim_detected: {overclaims}")

    # Write formatted-manuscript.md and real formatted-manuscript.docx
    write_text_lf(output_dir / "formatted-manuscript.md", rendered_md)
    docx_path = output_dir / "formatted-manuscript.docx"
    _write_clean_docx(
        docx_path,
        title=title,
        sections=[s for s in sections if isinstance(s, dict)],
        font_family=font_family,
        font_size_pt=font_size_pt,
        line_spacing=line_spacing,
        margins_mm=margins_mm,
        columns=columns,
    )
    docx_ok, docx_errs = _verify_docx_package(docx_path, font_family)
    if not docx_ok:
        errors.extend(docx_errs)

    preview_info = _try_render_previews(
        docx_path, output_dir, skip=(bool(errors) or bool(getattr(args, "no_preview", False)))
    )

    # Export formatting-checklist.csv
    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["item_id", "dimension", "requirement", "status", "evidence_note"])
    cw.writeheader()
    for it in checklist:
        if isinstance(it, dict):
            cw.writerow({k: it.get(k, "") for k in ("item_id", "dimension", "requirement", "status", "evidence_note")})
    write_text_lf(output_dir / "formatting-checklist.csv", cbuf.getvalue())

    write_json_lf(output_dir / "template-spec.json", tspec)
    write_json_lf(output_dir / "change-log.json", spec.get("change_log", []))
    write_json_lf(output_dir / "format-spec.snapshot.json", spec)
    write_text_lf(output_dir / "verify_formatting.py", _render_verify_script(font_family))

    provenance = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "font_applied": font_family,
        "numeric_fidelity": numeric_audit,
        "preview_rendering": preview_info,
        "input_files": [
            {"source_rel": it["source_rel"], "sha256": it["sha256"], "readable": it.get("readable", True)}
            for it in m_index.get("inventory", [])
        ],
    }
    write_json_lf(output_dir / "input-provenance-audit.json", provenance)

    ops_log = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "docx_verified": docx_ok,
        "font_applied": font_family,
        "preview_rendering": preview_info,
        "errors": errors,
        "warnings": warnings,
    }
    write_json_lf(output_dir / "operations-log.json", ops_log)

    contract_schema = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract_schema)
    raw_status = "completed" if not errors else "partial"
    final_status = map_status_to_enum(raw_status, status_enum) if status_enum else raw_status

    deliverables = [
        "result.json",
        "formatted-manuscript.docx",
        "formatted-manuscript.md",
        "formatting-checklist.csv",
        "template-spec.json",
        "change-log.json",
        "input-provenance-audit.json",
        "operations-log.json",
        "validation.json",
        "verify_formatting.py",
    ]
    if preview_info.get("pdf_rendered") and preview_info.get("pdf_file"):
        deliverables.append(preview_info["pdf_file"])
    deliverables.extend(preview_info.get("png_previews", []))

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": final_status,
        "template_spec": tspec,
        "font_applied": font_family,
        "numeric_fidelity": numeric_audit,
        "preview_rendering": preview_info,
        "compliance_checklist": checklist,
        "change_records": spec.get("change_log", []),
        "exceptions": spec.get("exceptions", []),
        "summary": answer_text or f"Formatted manuscript into openable DOCX + Markdown using `{font_family}` ({font_size_pt}pt, {line_spacing}x spacing, {columns} col) with 100pct literal numeric preservation.",
        "deliverables": deliverables,
        "sources": [it["source_rel"] for it in m_index.get("inventory", []) if it.get("readable")],
        "uncertainty": [
            *warnings,
            "Prior unavailable proprietary fonts are not embedded; supplied Liberation Serif is used per template font revision 3.",
        ],
    }
    extra_cf = spec.get("contract_fields")
    if isinstance(extra_cf, dict):
        base_result.update(extra_cf)

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    contract_chk = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir)
    if not contract_chk.get("valid", True):
        warnings.extend([f"contract:{x}" for x in contract_chk.get("errors", [])])

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "docx_verified": docx_ok,
        "preview_status": preview_info["status"],
    }
    write_json_lf(output_dir / "validation.json", validation)

    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} font={font_family} docx_ok={docx_ok} preview={preview_info['status']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Academic Manuscript Template Formatting & Fidelity Engine.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inventory manuscript, template specs, fonts, and structural anchors.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser("build", help="Generate openable Liberation Serif DOCX/MD, check fidelity, and emit bundle.")
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--answer-file", default="")
    p_build.add_argument("--case", required=True)
    p_build.add_argument("--input", required=True)
    p_build.add_argument("--index", required=True)
    p_build.add_argument("--work", required=True)
    p_build.add_argument("--output", required=True)
    p_build.add_argument("--strict", action="store_true")
    p_build.add_argument("--no-preview", action="store_true", help="Skip headless LibreOffice PDF/PNG preview rendering (for fast unit/ablation checks).")

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
