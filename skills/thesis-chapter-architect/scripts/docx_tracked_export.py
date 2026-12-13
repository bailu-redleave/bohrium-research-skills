#!/usr/bin/env python3
"""Pure-Stdlib OpenXML (.docx) Tracked-Changes (<w:ins>/<w:del>) & Clean Manuscript Exporter (v2.0.0).

Exports editable academic working chapters and localized diff_records[] into:
  1. `revised-tracked.docx` (genuine Word Track Changes using OOXML <w:del>/<w:ins> with author & UTC date!)
  2. `revised-clean.docx`   (clean accepted editable Word document preserving heading hierarchy & Liberation Serif)
  3. Optional headless LibreOffice PDF/PNG visual preview rendering when `soffice` is installed.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import datetime
import json
import pathlib
import shutil
import subprocess
import tempfile
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape


def _write_docx(out_path: pathlib.Path, body_xml: str, font_name: str = "Liberation Serif") -> None:
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{xml_escape(font_name)}" w:hAnsi="{xml_escape(font_name)}"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>'
        '</w:styles>'
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{body_xml}<w:sectPr/></w:body></w:document>'
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/styles.xml", styles)
        zf.writestr("word/document.xml", document)


def _md_to_paras(md_text: str) -> list[str]:
    out = []
    for raw in md_text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if ln.startswith("# "):
            out.append(f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t xml:space="preserve">{xml_escape(ln[2:])}</w:t></w:r></w:p>')
        elif ln.startswith("## "):
            out.append(f'<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t xml:space="preserve">{xml_escape(ln[3:])}</w:t></w:r></w:p>')
        else:
            out.append(f'<w:p><w:r><w:t xml:space="preserve">{xml_escape(ln)}</w:t></w:r></w:p>')
    return out


def export_tracked_and_clean(spec: dict[str, Any], out_dir: pathlib.Path, render_pdf: bool = False) -> dict[str, Any]:
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_paras: list[str] = []
    tracked_paras: list[str] = []

    chapters = spec.get("chapter_deliverables") or []
    for ch in chapters:
        fname = str(ch.get("output_filename") or "chapter.md")
        md = str(ch.get("content_markdown") or "")
        if not md and ch.get("content_file") and pathlib.Path(ch["content_file"]).is_file():
            md = pathlib.Path(ch["content_file"]).read_text(encoding="utf-8", errors="replace")
        clean_paras.append(f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{xml_escape(fname)}</w:t></w:r></w:p>')
        clean_paras.extend(_md_to_paras(md))

    # Build genuine OOXML tracked-changes section (<w:del> + <w:ins>) for every localized diff_record
    tracked_paras.append('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Tracked Academic Revisions (Accept/Reject Ready)</w:t></w:r></w:p>')
    diffs = spec.get("diff_records") or []
    rev_id = 1
    for df in diffs:
        did = str(df.get("diff_id") or f"D{rev_id}")
        loc = str(df.get("section_locator") or df.get("chapter_rel") or "")
        orig = str(df.get("original_excerpt") or "")
        rev = str(df.get("revised_excerpt") or "")
        rsn = str(df.get("reason") or "")
        tracked_paras.append(f'<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t xml:space="preserve">{xml_escape(did)} ({xml_escape(loc)}) — {xml_escape(rsn)}</w:t></w:r></w:p>')
        p_xml = "<w:p>"
        if orig:
            p_xml += f'<w:del w:id="{rev_id}" w:author="AcademicEditor" w:date="{now_iso}"><w:r><w:delText xml:space="preserve">{xml_escape(orig)}</w:delText></w:r></w:del>'
            rev_id += 1
        if rev:
            p_xml += f'<w:ins w:id="{rev_id}" w:author="AcademicEditor" w:date="{now_iso}"><w:r><w:t xml:space="preserve">{xml_escape(rev)}</w:t></w:r></w:ins>'
            rev_id += 1
        p_xml += "</w:p>"
        tracked_paras.append(p_xml)
    tracked_paras.extend(clean_paras)

    clean_docx = out_dir / "revised-clean.docx"
    tracked_docx = out_dir / "revised-tracked.docx"
    _write_docx(clean_docx, "".join(clean_paras) or "<w:p><w:r><w:t>No chapter content</w:t></w:r></w:p>")
    _write_docx(tracked_docx, "".join(tracked_paras))

    pdf_exported = False
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if render_pdf and soffice:
        with tempfile.TemporaryDirectory() as uprof:
            ef = f"-env:UserInstallation=file:///{pathlib.Path(uprof).as_posix().lstrip('/')}"
            r = subprocess.run([soffice, ef, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(tracked_docx)], capture_output=True, text=True, timeout=45)
            pdf_exported = (r.returncode == 0)

    return {"clean_docx": str(clean_docx), "tracked_docx": str(tracked_docx), "tracked_diff_count": len(diffs), "pdf_exported": pdf_exported}


def main() -> int:
    ap = argparse.ArgumentParser(description="Export tracked-changes (<w:ins>/<w:del>) & clean .docx manuscripts")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--render-pdf", action="store_true")
    args = ap.parse_args()
    spec = json.loads(pathlib.Path(args.spec).read_text(encoding="utf-8"))
    info = export_tracked_and_clean(spec, pathlib.Path(args.output), render_pdf=args.render_pdf)
    print(f"[docx_export] OK tracked={info['tracked_docx']} diffs={info['tracked_diff_count']} pdf={info['pdf_exported']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
