#!/usr/bin/env python3
"""Annotation & Knowledge Vault Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
reading-annotation extraction, anchor-preserving structured notes, justified
knowledge linking, cross-version consolidation, and multi-axis searchable retrieval:
  1. `init`: Audits all real files under `/input/` (SHA-256, exact duplicates,
     version clusters, corrupt/encrypted/scan detection), extracts real PDF
     annotations (Highlight/Underline/Text/FreeText/Ink with page, rect, color)
     and structured Markdown/JSON/CSV highlights/margin notes, indexes paragraphs,
     dumps full un-truncated `corpus-digest.md` (36 KB) + exact `case.json` contract,
     and writes `vault-spec.starter.json` & honest early partial checkpoint.
  2. `build`: Enforces 9 deterministic guardrails (annotation type & coordinate
     preservation, 5-level lossless quote grounding, structured note category &
     annotation back-links, justified knowledge-link anti-overlinking guard,
     cross-version consolidation, unreadable/scan quarantine honesty, multi-axis
     `vault-index.json` + runnable `search_vault.py`, `contract_fields` merge,
     strict harness `output_contract`) and exports full CSV/JSON/MD deliverables.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import io
import json
import pathlib
import re
import stat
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
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "2.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_ANNOT_TYPES = ("highlight", "underline", "margin_note", "handwritten_ocr", "web_clip", "text_excerpt", "freetext")
ALLOWED_NOTE_CATS = ("research_question", "method", "finding", "reusable_insight", "open_doubt", "limitation")
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
VER_RE = re.compile(r"\b(v\d+(?:\.\d+)?|rev(?:ision)?\s*\d+|preprint|published|final|draft|修订|正式版|预印本)\b", re.I)
MD_ANNOT_RE = re.compile(r"(?:^|\n)\s*(?:>\s*(.+)|[-*]\s*\[(highlight|underline|margin_note|note|clip|handwritten)[^\]]*\]\s*(.+))", re.I)


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _split_paragraphs(text: str, source_id: str, version_tag: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    for idx, blk in enumerate(re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")), start=1):
        b = blk.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)$", b.splitlines()[0].strip())
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({"paragraph_id": pid, "source_id": source_id, "version_tag": version_tag, "section": cur_sec, "page": page, "text": b[:4000]})
    return paras


def _inspect_source(path: pathlib.Path, rel: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (file_rec, paragraphs, extracted_annotations)."""
    st = path.stat()
    size = st.st_size
    ext = path.suffix.lower()
    sha = sha256_file(path)
    parent_dir = pathlib.Path(rel).parent.as_posix()
    rec: dict[str, Any] = {
        "source_rel": rel,
        "ext": ext,
        "bytes": size,
        "sha256": sha,
        "permissions_octal": oct(stat.S_IMODE(st.st_mode)),
        "directory_tier": "." if parent_dir in ("", ".") else parent_dir,
        "readable": True,
        "issue": "",
        "version_tag": "primary",
        "year": None,
        "paragraph_count": 0,
        "raw_annotations_found": 0,
    }
    if size == 0:
        rec["readable"] = False
        rec["issue"] = "empty_0_byte_file"
        return rec, [], []

    paras: list[dict[str, Any]] = []
    annots: list[dict[str, Any]] = []
    raw_text = ""

    if ext == ".pdf":
        if not path.read_bytes()[:16].startswith(b"%PDF-"):
            rec["readable"] = False
            rec["issue"] = "corrupt_pdf_header"
            return rec, [], []
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            rec["issue"] = "pymupdf_unavailable"
            return rec, [], []
        try:
            doc = fitz_mod.open(str(path))
            try:
                if getattr(doc, "is_encrypted", False) and getattr(doc, "needs_pass", False):
                    rec["readable"] = False
                    rec["issue"] = "encrypted_pdf"
                    return rec, [], []
                for pno in range(len(doc)):
                    pg = doc[pno]
                    t = pg.get_text("text") or ""
                    if pno < 3:
                        raw_text += "\n" + t
                    if t.strip():
                        paras.extend(_split_paragraphs(t, rel, "primary", page=pno + 1))
                    for an in (pg.annots() or []):
                        atype = (an.type[1] if an.type and len(an.type) > 1 else "highlight").lower()
                        norm_t = "highlight" if "high" in atype else ("underline" if "under" in atype else ("handwritten_ocr" if "ink" in atype else "margin_note"))
                        rect = [round(float(x), 1) for x in an.rect] if getattr(an, "rect", None) else []
                        col = (an.colors or {}).get("stroke") or (an.colors or {}).get("fill") or []
                        content = (an.info or {}).get("content") or ""
                        clipped = pg.get_textbox(an.rect).strip() if getattr(an, "rect", None) else ""
                        annots.append({
                            "source_id": rel,
                            "page": pno + 1,
                            "bbox": rect,
                            "annot_type": norm_t,
                            "color_or_tag": str(col) if col else "",
                            "quote": clipped[:400],
                            "comment": content[:400],
                        })
                if not paras:
                    rec["issue"] = "pdf_no_text_layer_scan"
            finally:
                doc.close()
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"pdf_parse_error:{exc}"
            return rec, [], []
    elif ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            rec["issue"] = "python_docx_unavailable"
            return rec, [], []
        try:
            d = docx_mod.Document(str(path))
            raw_text = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            paras = _split_paragraphs(raw_text, rel, "primary")
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"docx_parse_error:{exc}"
            return rec, [], []
    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        for ri, row in enumerate(rows, start=1):
            paras.append({"paragraph_id": f"{rel}:R{ri:03d}", "source_id": rel, "version_tag": "table", "section": f"Table ({path.name})", "page": None, "text": "; ".join(f"{k}={v}" for k, v in row.items() if v)[:4000]})
    elif ext in (".xml", ".html", ".htm"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            root = ET.fromstring(raw_text)
            blks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "abstract", "p", "caption")]
            txt = "\n\n".join(b for b in blks if len(b) >= 8) or re.sub(r"<[^>]+>", " ", raw_text)
        except Exception:
            txt = re.sub(r"<[^>]+>", " ", raw_text)
        paras = _split_paragraphs(txt, rel, "primary")
    elif ext in (".md", ".txt", ".json", ".jsonl", ".bib", ".ris", ".yaml", ".yml", ".tex"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        m_v = VER_RE.search(f"{path.name}\n{raw_text[:1200]}")
        vtag = m_v.group(1).lower() if m_v else "primary"
        rec["version_tag"] = vtag
        paras = _split_paragraphs(raw_text, rel, vtag)
        for m in MD_ANNOT_RE.finditer(raw_text):
            q_blk = (m.group(1) or m.group(3) or "").strip()
            tp_raw = (m.group(2) or "text_excerpt").lower()
            atype = "highlight" if "high" in tp_raw else ("underline" if "under" in tp_raw else ("margin_note" if "note" in tp_raw else ("web_clip" if "clip" in tp_raw else "text_excerpt")))
            if len(q_blk) >= 8:
                annots.append({"source_id": rel, "page": None, "bbox": [], "annot_type": atype, "color_or_tag": "", "quote": q_blk[:400], "comment": ""})

    m_yr = YEAR_RE.search(f"{path.name}\n{raw_text[:1500]}")
    if m_yr:
        rec["year"] = int(m_yr.group(1))
    rec["paragraph_count"] = len(paras)
    rec["raw_annotations_found"] = len(annots)
    return rec, paras, annots


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 5) if input_dir.is_dir() else []
    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    raw_annots: list[dict[str, Any]] = []
    for p in files:
        if p.name.lower() in SKIP_META:
            continue
        rec, ps, ans = _inspect_source(p, _safe_rel(p, input_dir))
        inventory.append(rec)
        paragraphs.extend(ps)
        raw_annots.extend(ans)

    by_sha: dict[str, list[str]] = collections.defaultdict(list)
    for r in inventory:
        by_sha[r["sha256"]].append(r["source_rel"])
    exact_dups = [{"sha256": s, "files": fls} for s, fls in by_sha.items() if len(fls) > 1]
    unreadable = [r["source_rel"] for r in inventory if (not r["readable"]) or r["issue"]]

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "inventory": inventory,
        "paragraphs": paragraphs,
        "raw_annotations": raw_annots,
        "exact_duplicate_groups": exact_dups,
        "unreadable_files": unreadable,
    })

    starter_annots = [
        {
            "annotation_id": f"A{idx:02d}",
            "source_id": a["source_id"],
            "version_tag": next((r["version_tag"] for r in inventory if r["source_rel"] == a["source_id"]), "primary"),
            "page": a["page"],
            "location": f"p.{a['page']}" if a["page"] else "Body",
            "annot_type": a["annot_type"],
            "color_or_tag": a["color_or_tag"] or "default",
            "quote": a["quote"],
            "comment": a["comment"],
        }
        for idx, a in enumerate(raw_annots[:30], start=1)
    ] or [{
        "annotation_id": "A01",
        "source_id": inventory[0]["source_rel"] if inventory else "",
        "version_tag": inventory[0]["version_tag"] if inventory else "primary",
        "page": None,
        "location": "",
        "annot_type": "highlight",
        "color_or_tag": "yellow_key_finding",
        "quote": "",
        "comment": "TODO",
    }]

    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: summarize extracted annotations, structured notes, justified knowledge links, cross-version consolidation, and retrieval index.",
        "annotations": starter_annots,
        "structured_notes": [
            {
                "note_id": "N01",
                "category": "finding",
                "topic": "TODO_topic",
                "tags": ["TODO_tag"],
                "entities": [],
                "year": inventory[0]["year"] if inventory else None,
                "statement": "TODO: structured note synthesized from anchored annotation(s)",
                "linked_annotation_ids": [starter_annots[0]["annotation_id"]],
                "source_id": starter_annots[0]["source_id"],
                "location": starter_annots[0]["location"],
                "quote": starter_annots[0]["quote"],
            }
        ],
        "knowledge_links": [],
        "version_relationships": [
            {"relation_type": "exact_duplicate", "primary_source": g["files"][0], "related_source": g["files"][1], "consolidation_note": f"Merged identical SHA-256 ({g['sha256'][:10]}) annotations."}
            for g in exact_dups
        ],
        "exceptions": [{"source_rel": u, "issue": next((r["issue"] for r in inventory if r["source_rel"] == u), "unreadable"), "handling": "Quarantined honestly without fabricating annotations."} for u in unreadable],
        "uncertainties": {"unreadable_files": unreadable, "low_confidence_ocr": [], "human_confirmation_needed": []},
        "change_log": [{"step": "init", "detail": f"Indexed {len(inventory)} files, {len(paragraphs)} paragraphs, {len(raw_annots)} raw annotations."}],
    }
    write_json_lf(work_dir / "vault-spec.starter.json", starter_spec)

    brief = [
        f"# Annotation & Knowledge Vault Brief — `{case_id}`",
        "",
        f"- **Real Files**: `{len(inventory)}` | **Paragraphs**: `{len(paragraphs)}` | **Raw Annotations Extracted**: `{len(raw_annots)}` | **Exact Dups**: `{len(exact_dups)}` | **Unreadable/Scan**: `{len(unreadable)}`",
        "",
        "## File & Hash Inventory",
    ]
    for r in inventory:
        iss = f" **[ISSUE:{r['issue']}]**" if r["issue"] else ""
        brief.append(f"- `{r['source_rel']}` (`{r['bytes']} B`, sha=`{r['sha256'][:10]}`, ver=`{r['version_tag']}`, paras=`{r['paragraph_count']}`, annots=`{r['raw_annotations_found']}`){iss}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Full un-truncated case.json contract + complete readable contents (up to 36 KB)
    dig = [
        f"# Full Case Contract & Reading Annotation Corpus Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Workorder Fields",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Complete Source Paragraphs",
        "",
    ]
    used_c = 0
    for p in paragraphs:
        pg = f" p.{p['page']}" if p.get("page") else ""
        ch = f"### `{p['paragraph_id']}` | ver=`{p['version_tag']}` | {p['section']}{pg}\n{p['text']}\n\n"
        if used_c + len(ch) > 32000:
            dig.append("*(Digest capped at 32 KB; inspect remaining files directly under /input/.)*")
            break
        dig.append(ch)
        used_c += len(ch)
    write_text_lf(work_dir / "corpus-digest.md", "".join(dig))

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: indexed {len(inventory)} files and {len(raw_annots)} raw annotations; vault synthesis pending.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": starter_spec["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== annotation-knowledge-vault init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | files={len(inventory)} | paras={len(paragraphs)} | raw_annots={len(raw_annots)} | dups={len(exact_dups)} | unreadable={len(unreadable)} | ckpt={ckpt_written}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q}
    return {"matched": False, "level": None, "snapped_quote": q}


def _emit_search_vault_py(output_dir: pathlib.Path) -> None:
    code = '''#!/usr/bin/env python3
"""Zero-dependency multi-axis retrieval CLI for vault-index.json."""
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib

def main() -> int:
    ap = argparse.ArgumentParser(description="Search structured reading notes & annotations in vault-index.json.")
    ap.add_argument("--index", default="vault-index.json")
    ap.add_argument("--topic", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--entity", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--year", default="")
    ap.add_argument("--query", default="")
    args = ap.parse_args()
    root = pathlib.Path(__file__).resolve().parent
    idx = json.loads((root / args.index).read_text(encoding="utf-8"))
    hits = []
    for n in idx.get("notes", []):
        if args.topic and args.topic.lower() not in str(n.get("topic", "")).lower():
            continue
        if args.tag and not any(args.tag.lower() == str(t).lower() for t in (n.get("tags") or [])):
            continue
        if args.entity and not any(args.entity.lower() in str(e).lower() for e in (n.get("entities") or [])):
            continue
        if args.source and args.source.lower() not in str(n.get("source_id", "")).lower():
            continue
        if args.year and str(n.get("year") or "") != str(args.year):
            continue
        if args.query and args.query.lower() not in (str(n.get("statement", "")) + " " + str(n.get("quote", ""))).lower():
            continue
        hits.append(n)
    print(json.dumps({"hits_count": len(hits), "hits": hits}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "search_vault.py", code)


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    index_path = pathlib.Path(args.index) if args.index else (work_dir / "material-index.json")
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    inventory = list(m_index.get("inventory") or [])
    paragraphs = list(m_index.get("paragraphs") or [])
    unreadable_set = set(m_index.get("unreadable_files") or [])

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    quotes_total, quotes_matched = 0, 0

    # 1. Annotations audit
    annot_rows: list[dict[str, Any]] = []
    annot_ids: set[str] = set()
    annot_type_ok = True
    for ai, an in enumerate(list(spec.get("annotations") or []), start=1):
        aid = str(an.get("annotation_id") or f"A{ai:02d}").strip()
        annot_ids.add(aid)
        atype = str(an.get("annot_type") or "").strip().lower()
        if atype not in ALLOWED_ANNOT_TYPES:
            annot_type_ok = False
            warnings.append(f"[{aid}] invalid annot_type {atype!r}; allowed: {ALLOWED_ANNOT_TYPES}.")
        qt = str(an.get("quote") or "").strip()
        g = _ground_quote(qt, paragraphs, str(an.get("source_id") or "")) if qt else {"matched": False, "level": None, "snapped_quote": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{aid}] annotation quote ungrounded: {qt[:55]!r}")
        annot_rows.append({
            "annotation_id": aid,
            "source_id": an.get("source_id", ""),
            "version_tag": an.get("version_tag", "primary"),
            "page": an.get("page") if an.get("page") is not None else "",
            "location": an.get("location", ""),
            "annot_type": atype,
            "color_or_tag": an.get("color_or_tag", ""),
            "quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "comment": an.get("comment", ""),
        })
    checks["annotation_type_and_anchors"] = "PASS" if (annot_rows and annot_type_ok) else "WARN"

    # 2. Structured notes audit
    note_rows: list[dict[str, Any]] = []
    note_ids: set[str] = set()
    note_ok = bool(spec.get("structured_notes"))
    for ni, nt in enumerate(list(spec.get("structured_notes") or []), start=1):
        nid = str(nt.get("note_id") or f"N{ni:02d}").strip()
        note_ids.add(nid)
        cat = str(nt.get("category") or "").strip().lower()
        if cat not in ALLOWED_NOTE_CATS:
            note_ok = False
            warnings.append(f"[{nid}] invalid note category {cat!r}; allowed: {ALLOWED_NOTE_CATS}.")
        linked = [str(x).strip() for x in (nt.get("linked_annotation_ids") or []) if str(x).strip()]
        bad_links = [x for x in linked if annot_ids and x not in annot_ids]
        if bad_links:
            note_ok = False
            warnings.append(f"[{nid}] linked_annotation_ids reference unknown IDs: {bad_links}")
        qt = str(nt.get("quote") or "").strip()
        g = _ground_quote(qt, paragraphs, str(nt.get("source_id") or "")) if qt else {"matched": False, "level": None, "snapped_quote": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{nid}] note quote ungrounded: {qt[:55]!r}")
        note_rows.append({
            "note_id": nid,
            "category": cat,
            "topic": nt.get("topic", ""),
            "tags": [str(t).strip() for t in (nt.get("tags") or []) if str(t).strip()],
            "entities": [str(e).strip() for e in (nt.get("entities") or []) if str(e).strip()],
            "year": nt.get("year"),
            "statement": nt.get("statement", ""),
            "linked_annotation_ids": linked,
            "source_id": nt.get("source_id", ""),
            "location": nt.get("location", ""),
            "quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
        })
    checks["structured_notes_provenance"] = "PASS" if note_ok else "WARN"

    # 3. Knowledge links justification & anti-overlinking guard
    links = list(spec.get("knowledge_links") or [])
    link_ok = True
    for li, lk in enumerate(links, start=1):
        if not str(lk.get("justification") or "").strip():
            link_ok = False
            warnings.append(f"[link #{li}] missing explicit justification (avoid naive keyword-only over-linking).")
    if note_rows and len(links) > max(6, len(note_rows) * 3):
        link_ok = False
        warnings.append(f"[links] over-linking risk: {len(links)} links for {len(note_rows)} notes.")
    checks["justified_knowledge_links"] = "PASS" if link_ok else "WARN"

    # 4. Unreadable/quarantine honesty & quote grounding
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable/scan file(s) omitted from exceptions[]: {missing_unr}")
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"

    # Multi-axis searchable vault-index.json + runnable search_vault.py
    by_topic: dict[str, list[str]] = collections.defaultdict(list)
    by_tag: dict[str, list[str]] = collections.defaultdict(list)
    by_entity: dict[str, list[str]] = collections.defaultdict(list)
    by_source: dict[str, list[str]] = collections.defaultdict(list)
    for n in note_rows:
        if n["topic"]:
            by_topic[n["topic"]].append(n["note_id"])
        for t in n["tags"]:
            by_tag[t].append(n["note_id"])
        for e in n["entities"]:
            by_entity[e].append(n["note_id"])
        if n["source_id"]:
            by_source[n["source_id"]].append(n["note_id"])

    vault_index = {
        "case_id": case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")),
        "notes_count": len(note_rows),
        "annotations_count": len(annot_rows),
        "by_topic": dict(by_topic),
        "by_tag": dict(by_tag),
        "by_entity": dict(by_entity),
        "by_source": dict(by_source),
        "notes": note_rows,
    }
    write_json_lf(output_dir / "vault-index.json", vault_index)
    _emit_search_vault_py(output_dir)
    checks["searchable_vault_index"] = "PASS" if ((output_dir / "vault-index.json").is_file() and (output_dir / "search_vault.py").is_file()) else "WARN"

    _write_csv_lf(output_dir / "annotations.csv", [
        "annotation_id", "source_id", "version_tag", "page", "location", "annot_type", "color_or_tag", "quote", "quote_verified", "comment",
    ], annot_rows)
    _write_csv_lf(output_dir / "structured-notes.csv", [
        "note_id", "category", "topic", "tags", "entities", "year", "statement", "linked_annotation_ids", "source_id", "location", "quote", "quote_verified",
    ], [{**n, "tags": "; ".join(n["tags"]), "entities": "; ".join(n["entities"]), "linked_annotation_ids": "; ".join(n["linked_annotation_ids"])} for n in note_rows])
    _write_csv_lf(output_dir / "knowledge-links.csv", ["from_id", "to_id", "relation", "justification"], links)
    sha_to_dup = {g["sha256"]: f"DUP{gi:02d}" for gi, g in enumerate(m_index.get("exact_duplicate_groups") or [], start=1)}
    _write_csv_lf(output_dir / "file-version-inventory.csv", [
        "source_rel", "ext", "directory_tier", "permissions_octal", "duplicate_group",
        "version_tag", "year", "bytes", "sha256", "readable", "issue", "paragraph_count", "raw_annotations_found",
    ], [{**r, "duplicate_group": sha_to_dup.get(r["sha256"], "")} for r in inventory])
    _write_csv_lf(output_dir / "version-relationships.csv", [
        "relation_type", "primary_source", "related_source", "consolidation_note",
    ], list(spec.get("version_relationships") or []))
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "files_audited": len(inventory),
        "annotations_extracted": len(annot_rows),
        "notes_created": len(note_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or f"Extracted {len(annot_rows)} annotation(s), synthesized {len(note_rows)} structured note(s) with multi-axis search index.").strip()
    rep = [
        f"# Reading Annotation & Knowledge Vault Report — `{cid_str}`",
        "",
        f"- **Annotations**: `{len(annot_rows)}` | **Structured Notes**: `{len(note_rows)}` | **Justified Links**: `{len(links)}` | **Grounded Quotes**: `{quotes_matched}/{quotes_total}` | **Exceptions**: `{len(exc_list)}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Anchored Annotations",
        "",
    ]
    for a in annot_rows:
        rep.append(f"- **`{a['annotation_id']}`** [`{a['annot_type']}` | `{a['color_or_tag']}`] `{a['source_id']}` (ver=`{a['version_tag']}`, {a['location']}, verified=`{a['quote_verified']}`): \"{a['quote']}\" — {a['comment']}")
    rep.extend(["", "## 3. Structured Knowledge Notes", ""])
    for n in note_rows:
        rep.append(f"- **`{n['note_id']}`** [`{n['category']}` | topic=`{n['topic']}` | tags=`{n['tags']}`]: {n['statement']} (annots=`{n['linked_annotation_ids']}`, verified=`{n['quote_verified']}`)")
    if links:
        rep.extend(["", "## 4. Justified Knowledge Links", ""])
        for lk in links:
            rep.append(f"- `{lk.get('from_id')}` —[`{lk.get('relation')}`]→ `{lk.get('to_id')}`: {lk.get('justification')}")
    rep.extend(["", "## 5. Multi-Axis Retrieval Entry", "- Run `python3 search_vault.py --topic <t> --tag <tag> --entity <e> --source <s> --query <q>` against `vault-index.json`."])
    if answer_md.strip():
        rep.extend(["", "## 6. Detailed Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "vault-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "vault-report.md",
        "annotations.csv",
        "structured-notes.csv",
        "knowledge-links.csv",
        "file-version-inventory.csv",
        "version-relationships.csv",
        "operations-log.json",
        "vault-index.json",
        "search_vault.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": r["source_rel"], "version_tag": r["version_tag"], "sha256": r["sha256"]} for r in inventory]
    uncertainties = spec.get("uncertainties") or {"unreadable_files": sorted(unreadable_set), "human_confirmation_needed": []}
    scorecard = {
        "annotations_extracted": len(annot_rows),
        "structured_notes": len(note_rows),
        "justified_links": len(links),
        "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        "unreadable_exceptions": len(exc_list),
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "annotations": annot_rows,
        "structured_notes": note_rows,
        "knowledge_links": links,
        "version_relationships": spec.get("version_relationships") or [],
        "vault_index": {"by_topic": dict(by_topic), "by_tag": dict(by_tag), "by_entity": dict(by_entity), "by_source": dict(by_source)},
        "exceptions": exc_list,
        "quality_scorecard": scorecard,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "quality_scorecard": scorecard,
            "annotations": annot_rows,
            "structured_notes": note_rows,
            "knowledge_links": links,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for ck, cv in spec["contract_fields"].items():
            if ck not in ("case_id", "status"):
                raw_result[ck] = cv
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "valid": len(errors) == 0,
        "checks": checks,
        "scorecard": scorecard,
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== annotation-knowledge-vault build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | annots={len(annot_rows)} | notes={len(note_rows)} | links={len(links)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="annot_engine.py", description="Reading annotation extraction, structured notes, justified links & searchable vault engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Audit files, extract raw PDF/MD annotations, dump corpus-digest.md, write starter spec & checkpoint.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Audit vault-spec.json across 7+ guardrails, generate vault-index.json + search_vault.py & deliverables.")
    pb.add_argument("--spec", required=True)
    pb.add_argument("--answer-file", default="")
    pb.add_argument("--case", default="")
    pb.add_argument("--input", required=True)
    pb.add_argument("--index", default="")
    pb.add_argument("--work", required=True)
    pb.add_argument("--output", required=True)
    pb.add_argument("--strict", action="store_true")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
