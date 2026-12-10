#!/usr/bin/env python3
"""Thesis & Long-Form Academic Writing Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback and stdlib DOCX reader)
supporting sectioned editable working chapters and native `/input/organizer-edit-workorder.json`
ingestion:
  1. `init`: Inventories 100pct of `/input/` working chapters, outlines, references, and
     `organizer-edit-workorder.json`; extracts headings, figure/table/equation refs, citations,
     acronyms, and word counts; writes 32 KB `corpus-digest.md`, `chapters-inventory.csv`,
     prefilled `thesis-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic long-form academic writing guardrails:
     (1) Workorder item accounting (`edit_workorder_items[]` linked to `organizer-edit-workorder.json`),
     (2) 100pct working-chapter & reference accounting (`input_chapters[]`),
     (3) Cross-chapter terminology, symbol & numbering consistency (`consistency_registry`),
     (4) Real editable revised chapter deliverables emitted under `/app/output/chapters/` plus
         residual legacy-term leak scan across all emitted chapters,
     (5) Minimal-diff sentence/section edit ledger (`diff_records[]`) with original excerpt grounding,
     (6) Claim-to-source/citation traceability (`claim_source_map[]`) with 5-level lossless quote
         grounding (`snap_quote_5level`),
     (7) Explicit `author_confirmation_items[]` for missing material or unresolved conflicts,
     (8) Clause-level negation-aware overclaim guard (forbids claiming a completed thesis when
         editing working chapters, online live citation lookups, or zero author review needed),
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Pure-backend deliverables, standalone `verify_thesis_revision.py`, and `output_contract`.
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
import xml.etree.ElementTree as ET
import zipfile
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
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}

VALID_WO_STATUS = {"completed", "partially_completed", "deferred_missing_evidence", "flagged_for_author"}
VALID_WO_ACTIONS = {"targeted_edit", "consistency_sync", "citation_fix", "structure_plan", "numbering_fix", "deferred_for_author_review"}
VALID_CHAPTER_ROLES = {"working_chapter", "outline_or_plan", "workorder", "bibliography_or_source", "notes_or_comments", "unreadable_quarantined"}
VALID_CLAIM_STATUS = {"verified_in_input", "author_confirmation_required", "citation_missing_flagged", "conflict_flagged"}
VALID_NUM_STATUS = {"continuous", "gap_fixed", "broken_ref_fixed", "flagged_for_author"}

HEADING_RE = re.compile(r"^(?:#{1,4}\s+.+|\\(?:chapter|section|subsection)\*?\{.+\})$", re.M)
CROSSREF_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?|Chapter|Section)\s*\d+(?:\.\d+)*|[图表式第]\s*\d+(?:\.\d+)*", re.I)
CITE_RE = re.compile(r"\\cite[a-z]*\{[^}]+\}|\[@\w[^\]]*\]|\[\d+(?:[,\s-]+\d+)*\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?\)")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:full|complete|completed)\s+(?:doctoral\s+|master'?s?\s+)?(?:thesis|dissertation)\s+(?:is\s+)?(?:finalized|completed|ready\s+for\s+submission|defended)\b"
    r"|\bqueried\s+(?:live|online)\s+(?:crossref|pubmed|google\s+scholar|wos|scopus)\b"
    r"|\bno\s+author\s+(?:review|confirmation)\s+(?:is\s+)?(?:needed|required)\b"
    r"|\bready\s+for\s+direct\s+defense\s+without\s+author\s+review\b"
    r"|已完成整篇完整学位论文定稿|无需作者复核即可直接答辩提交|已在线联网检索补充了外部新文献"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|rather\s+than|instead\s+of|working\s+chapters?\s+only)\b"
    r"|并非|不是|不宣称|并未|严禁|绝不|仍需作者确认|仅限本地|离线",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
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


def _read_pdf_text(path: pathlib.Path) -> tuple[str, str]:
    fitz = try_import_pymupdf()
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            parts = [f"[Page {i + 1}]\n{page.get_text('text')}" for i, page in enumerate(doc)]
            doc.close()
            txt = "\n".join(parts).strip()
            return (txt, "") if txt else ("", "pdf_no_extractable_text")
        except Exception as exc:
            return "", f"corrupt_pdf:{type(exc).__name__}"
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF"):
        return "", "invalid_pdf_header"
    chunks = re.findall(rb"\(([^()]{4,400})\)", raw)
    decoded = " ".join(c.decode("latin-1", errors="ignore") for c in chunks[:500]).strip()
    return (decoded, "") if decoded else ("", "pdf_requires_pymupdf")


def _read_docx_text(path: pathlib.Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paras: list[str] = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                chunks = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                if chunks:
                    paras.append("".join(chunks))
        txt = "\n".join(paras).strip()
        return (txt, "") if txt else ("", "docx_empty_text")
    except Exception as exc:
        return "", f"corrupt_docx:{type(exc).__name__}"


def _guess_role(rel: str) -> str:
    low = rel.lower()
    if "workorder" in low or "work-order" in low or "work_order" in low:
        return "workorder"
    if any(k in low for k in ("chapter", "ch0", "ch1", "ch2", "ch3", "ch4", "ch5", "ch_", "sec_", "section", "draft", "manuscript", "intro", "method", "result", "discuss")):
        return "working_chapter"
    if any(k in low for k in ("outline", "plan", "toc", "structure")):
        return "outline_or_plan"
    if any(k in low for k in ("ref", "bib", "source", "paper", "lit", "evidence")):
        return "bibliography_or_source"
    if any(k in low for k in ("comment", "review", "advisor", "note", "feedback")):
        return "notes_or_comments"
    return "working_chapter"


def _extract_workorder_targets(input_dir: pathlib.Path) -> tuple[str, Any, list[dict[str, Any]]]:
    wo_candidates = [input_dir / "organizer-edit-workorder.json"]
    for p in sorted(input_dir.rglob("*workorder*.json")):
        if p not in wo_candidates:
            wo_candidates.append(p)
    for p in wo_candidates:
        if p.is_file():
            try:
                obj = read_json_strict(p)
            except Exception:
                continue
            rel = _safe_rel(p, input_dir)
            raw_items: list[Any] = []
            if isinstance(obj, dict):
                for key in ("edit_targets", "targets", "items", "tasks", "workorder_items", "edits", "revisions"):
                    if isinstance(obj.get(key), list):
                        raw_items = obj[key]
                        break
            elif isinstance(obj, list):
                raw_items = obj
            parsed: list[dict[str, Any]] = []
            for idx, item in enumerate(raw_items, 1):
                if isinstance(item, dict):
                    iid = str(item.get("id") or item.get("item_id") or item.get("target_id") or f"WO-{idx:02d}")
                    tgt = str(item.get("target_chapter") or item.get("chapter") or item.get("file") or item.get("target") or "")
                    desc = str(item.get("instruction") or item.get("description") or item.get("task") or item.get("summary") or json.dumps(item, ensure_ascii=False)[:180])
                    parsed.append({"item_id": iid, "target_chapter": tgt, "description": desc})
                else:
                    parsed.append({"item_id": f"WO-{idx:02d}", "target_chapter": "", "description": str(item)[:180]})
            return rel, obj, parsed
    return "", None, []


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""
    wo_rel, wo_obj, wo_targets = _extract_workorder_targets(input_dir)

    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        role = _guess_role(rel)
        if size == 0:
            rec = {
                "source_rel": rel, "role_hint": "unreadable_quarantined", "ext": ext, "bytes": 0,
                "sha256": sha, "readable": False, "issue": "empty_file",
                "word_count": 0, "headings_count": 0, "crossrefs": [], "citations": [],
            }
            inventory.append(rec)
            unreadable.append(rec)
            continue

        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"

        if err:
            rec = {
                "source_rel": rel, "role_hint": "unreadable_quarantined", "ext": ext, "bytes": size,
                "sha256": sha, "readable": False, "issue": err,
                "word_count": 0, "headings_count": 0, "crossrefs": [], "citations": [],
            }
            inventory.append(rec)
            unreadable.append(rec)
        else:
            headings = [h.strip() for h in HEADING_RE.findall(txt)[:20]]
            crossrefs = sorted({m.group(0).strip() for m in CROSSREF_RE.finditer(txt)})[:20]
            cites = sorted({m.group(0).strip() for m in CITE_RE.finditer(txt)})[:20]
            wcnt = len(re.findall(r"\S+", txt))
            inventory.append({
                "source_rel": rel, "role_hint": role, "ext": ext, "bytes": size, "sha256": sha,
                "readable": True, "issue": "", "word_count": wcnt,
                "headings_count": len(headings), "headings_preview": headings[:6],
                "crossrefs": crossrefs, "citations": cites,
            })
            text_blobs.append((rel, role, txt))

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workorder_rel": wo_rel,
        "workorder_targets": wo_targets,
        "files_count": len(inventory),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(
        buf,
        fieldnames=["source_rel", "role_hint", "ext", "bytes", "word_count", "headings_count", "readable", "crossrefs", "citations", "issue"],
    )
    w.writeheader()
    for it in inventory:
        w.writerow({
            **{k: it.get(k, "") for k in ("source_rel", "role_hint", "ext", "bytes", "word_count", "headings_count", "readable", "issue")},
            "crossrefs": ";".join(it.get("crossrefs") or []),
            "citations": ";".join(it.get("citations") or []),
        })
    write_text_lf(work_dir / "chapters-inventory.csv", buf.getvalue())

    digest = [
        f"# Thesis & Long-Form Working Chapters Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Workorder**: `{wo_rel or 'none'}` (`{len(wo_targets)}` target(s)) | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:6000],
        "```",
        "",
    ]
    if wo_obj is not None:
        digest.extend([
            f"## Native Organizer Edit Workorder (`{wo_rel}`)",
            "```json",
            json.dumps(wo_obj, ensure_ascii=False, indent=2)[:5000],
            "```",
            "",
        ])
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Working Chapters & Source Inventory\n")
    for it in inventory:
        ln = f"- `{it['source_rel']}` (`{it['role_hint']}` | words=`{it['word_count']}` | refs=`{it['crossrefs'][:5]}` | cites=`{it['citations'][:5]}`)"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1

    digest.append("\n## Working Chapter & Material Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, role, txt in text_blobs:
        blk = f"### `{rel}` (`{role}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_wo = [
        {
            "item_id": t["item_id"],
            "target_chapter": t["target_chapter"],
            "action_type": "targeted_edit",
            "status": "completed",
            "affected_sections": [],
            "resolution_summary": "",
        }
        for t in wo_targets
    ] or [
        {
            "item_id": "WO-01",
            "target_chapter": "",
            "action_type": "consistency_sync",
            "status": "completed",
            "affected_sections": [],
            "resolution_summary": "",
        }
    ]

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Offline local workflow over sectioned editable working chapters (not a completed thesis); preserves author intent, records minimal diffs and cross-chapter ripple impacts, and flags missing evidence for author confirmation.",
        "executive_summary": "",
        "edit_workorder_items": starter_wo,
        "input_chapters": [
            {
                "source_rel": it["source_rel"],
                "role": it["role_hint"],
                "edit_status": "revised" if it["role_hint"] == "working_chapter" else "reference_only",
                "summary": "",
            }
            for it in inventory
        ],
        "consistency_registry": {
            "terminology_terms": [],
            "symbol_table": [],
            "numbering_and_crossrefs": [],
        },
        "chapter_deliverables": [],
        "diff_records": [],
        "claim_source_map": [],
        "author_confirmation_items": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Working chapters only (not a completed thesis); author review required for flagged items."],
        "change_log": ["Inventoried working chapters, organizer-edit-workorder.json, headings, cross-references, and citations."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "thesis-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} working-chapter/reference files ({len(wo_targets)} workorder target(s), {len(unreadable)} unreadable). Awaiting targeted chapter revision and cross-chapter consistency build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; revised editable chapters and consistency ledger not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | workorder_targets={len(wo_targets)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_thesis_revision_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for thesis & long-form working-chapter revisions.

Usage:
  python3 verify_thesis_revision.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib, re


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify emitted editable chapters, cross-chapter terminology consistency, diff ledger, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    reg = json.loads((od / "consistency-registry.json").read_text(encoding="utf-8"))
    with (od / "chapter-diffs.csv").open("r", encoding="utf-8", newline="") as fh:
        diffs = list(csv.DictReader(fh))
    with (od / "claim-source-map.csv").open("r", encoding="utf-8", newline="") as fh:
        claims = list(csv.DictReader(fh))

    errors = []
    emitted = ops.get("emitted_chapters") or []
    if not emitted:
        errors.append("No editable chapter deliverables were emitted under chapters/")

    legacy_terms = []
    for t in reg.get("terminology_terms") or []:
        for lv in t.get("forbidden_legacy_variants") or []:
            if str(lv).strip():
                legacy_terms.append((str(lv).strip(), str(t.get("canonical_term") or "")))

    for rel in emitted:
        p = od / rel
        if not p.is_file() or p.stat().st_size == 0:
            errors.append(f"Emitted chapter missing or empty: {rel}")
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        for lv, canon in legacy_terms:
            if re.search(re.escape(lv), txt):
                errors.append(f"Legacy term variant {lv!r} (should be {canon!r}) still present in {rel}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_THESIS_REVISION | chapters={len(emitted)} | diffs={len(diffs)} | claims={len(claims)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_thesis_revision.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        else:
            texts[it["source_rel"]] = p.read_bytes().decode("utf-8-sig", errors="replace")
    return texts


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Workorder accounting
    wo_items = list(spec.get("edit_workorder_items") or [])
    wo_issues = 0
    if not wo_items:
        wo_issues += 1
        warnings.append("[workorder] edit_workorder_items[] is empty")
    seen_wo_ids: set[str] = set()
    for it in wo_items:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("item_id") or "").strip()
        st = str(it.get("status") or "").strip().lower()
        act = str(it.get("action_type") or "").strip().lower()
        seen_wo_ids.add(iid)
        if not iid or not str(it.get("resolution_summary") or "").strip():
            wo_issues += 1
            warnings.append(f"[workorder:{iid}] missing item_id or resolution_summary")
        if st not in VALID_WO_STATUS:
            wo_issues += 1
            warnings.append(f"[workorder:{iid}] invalid status {st!r}")
        if act not in VALID_WO_ACTIONS:
            wo_issues += 1
            warnings.append(f"[workorder:{iid}] invalid action_type {act!r}")
    for req_t in m_index.get("workorder_targets") or []:
        tid = str(req_t.get("item_id") or "").strip()
        if tid and tid not in seen_wo_ids:
            wo_issues += 1
            warnings.append(f"[workorder] native organizer-edit-workorder target {tid!r} missing from edit_workorder_items[]")

    # 2. 100% input file accounting
    in_chaps = list(spec.get("input_chapters") or [])
    by_rel = {str(c.get("source_rel") or ""): c for c in in_chaps if isinstance(c, dict)}
    indexed_inv = list(m_index.get("inventory") or [])
    chap_issues = 0
    for it in indexed_inv:
        rel = it["source_rel"]
        c = by_rel.get(rel)
        if c is None:
            chap_issues += 1
            warnings.append(f"[chapters] input file {rel!r} omitted from input_chapters[]")
            continue
        role = str(c.get("role") or "").strip().lower()
        if role not in VALID_CHAPTER_ROLES:
            chap_issues += 1
            warnings.append(f"[chapters:{rel}] invalid role {role!r}")

    # 3. Cross-chapter consistency registry
    reg = spec.get("consistency_registry") if isinstance(spec.get("consistency_registry"), dict) else {}
    terms = list(reg.get("terminology_terms") or [])
    symbols = list(reg.get("symbol_table") or [])
    numrefs = list(reg.get("numbering_and_crossrefs") or [])
    cons_issues = 0
    for t in terms:
        if not isinstance(t, dict):
            continue
        if not str(t.get("canonical_term") or "").strip():
            cons_issues += 1
            warnings.append("[consistency] terminology_terms entry missing canonical_term")
    for s in symbols:
        if not isinstance(s, dict):
            continue
        if not str(s.get("symbol") or "").strip() or not str(s.get("definition") or "").strip():
            cons_issues += 1
            warnings.append("[consistency] symbol_table entry missing symbol or definition")
    for nr in numrefs:
        if not isinstance(nr, dict):
            continue
        nst = str(nr.get("status") or "").strip().lower()
        if nst not in VALID_NUM_STATUS:
            cons_issues += 1
            warnings.append(f"[consistency:{nr.get('ref_id')}] invalid numbering status {nst!r}")

    # 4. Emit real editable revised chapters + scan for legacy terminology leaks
    deliverables = list(spec.get("chapter_deliverables") or [])
    emitted_rels: list[str] = []
    deliverable_issues = 0
    legacy_pairs: list[tuple[str, str]] = []
    for t in terms:
        if isinstance(t, dict):
            canon = str(t.get("canonical_term") or "").strip()
            for lv in t.get("forbidden_legacy_variants") or []:
                if str(lv).strip():
                    legacy_pairs.append((str(lv).strip(), canon))

    if not deliverables:
        deliverable_issues += 1
        warnings.append("[deliverables] chapter_deliverables[] is empty; must emit at least one editable chapter file")
    chapters_out = output_dir / "chapters"
    for cd in deliverables:
        if not isinstance(cd, dict):
            continue
        fname = pathlib.Path(str(cd.get("output_filename") or "")).name
        content = str(cd.get("content_markdown") or "")
        src_file = str(cd.get("content_file") or "").strip()
        if not content and src_file and pathlib.Path(src_file).is_file():
            content = pathlib.Path(src_file).read_text(encoding="utf-8", errors="replace")
        if not fname or not content.strip():
            deliverable_issues += 1
            warnings.append(f"[deliverables] chapter deliverable missing output_filename or non-empty content ({fname!r})")
            continue
        out_p = chapters_out / fname
        write_text_lf(out_p, content)
        rel_out = f"chapters/{fname}"
        emitted_rels.append(rel_out)
        for lv, canon in legacy_pairs:
            if re.search(re.escape(lv), content):
                cons_issues += 1
                warnings.append(f"[consistency:{rel_out}] forbidden legacy term variant {lv!r} leaked into revised chapter (canonical: {canon!r})")

    # 5. Minimal-diff ledger with original excerpt grounding
    source_texts = _load_source_texts(input_dir, indexed_inv)
    diffs = list(spec.get("diff_records") or [])
    diff_issues = 0
    diff_rows: list[dict[str, Any]] = []
    for idx, df in enumerate(diffs, 1):
        if not isinstance(df, dict):
            continue
        did = str(df.get("diff_id") or f"D{idx:02d}")
        crel = str(df.get("chapter_rel") or "").strip()
        orig = str(df.get("original_excerpt") or "").strip()
        rev = str(df.get("revised_excerpt") or "").strip()
        reason = str(df.get("reason") or "").strip()
        if not crel or not reason or not rev:
            diff_issues += 1
            warnings.append(f"[diffs:{did}] missing chapter_rel, revised_excerpt, or reason")
        if orig:
            stxt = source_texts.get(crel, "")
            if not stxt:
                diff_issues += 1
                warnings.append(f"[diffs:{did}] chapter_rel {crel!r} not found in readable /input/ files")
            else:
                res = snap_quote_5level(orig, stxt)
                if res.get("matched"):
                    if res.get("snapped_quote"):
                        df["original_excerpt"] = res["snapped_quote"]
                        orig = res["snapped_quote"]
                else:
                    diff_issues += 1
                    warnings.append(f"[diffs:{did}] original_excerpt not grounded in {crel!r}: {orig[:60]!r}")
        diff_rows.append({
            "diff_id": did,
            "chapter_rel": crel,
            "section_locator": str(df.get("section_locator") or ""),
            "workorder_ref": str(df.get("workorder_ref") or ""),
            "author_intent_preserved": bool(df.get("author_intent_preserved", True)),
            "reason": reason,
            "original_excerpt": orig,
            "revised_excerpt": rev,
        })

    # 6. Claim-to-source traceability & 5-level lossless quote grounding
    claims = list(spec.get("claim_source_map") or [])
    claim_issues = 0
    grounded_count = 0
    claim_rows: list[dict[str, Any]] = []
    for idx, cl in enumerate(claims, 1):
        if not isinstance(cl, dict):
            continue
        clid = str(cl.get("claim_id") or f"C{idx:02d}")
        vst = str(cl.get("verification_status") or "").strip().lower()
        srel = str(cl.get("source_rel") or "").strip()
        quote = str(cl.get("verbatim_quote") or "").strip()
        if vst not in VALID_CLAIM_STATUS:
            claim_issues += 1
            warnings.append(f"[claims:{clid}] invalid verification_status {vst!r}")
        if vst == "verified_in_input":
            if not srel or not quote:
                claim_issues += 1
                warnings.append(f"[claims:{clid}] verified_in_input requires source_rel and verbatim_quote")
            else:
                stxt = source_texts.get(srel, "")
                if not stxt:
                    claim_issues += 1
                    warnings.append(f"[claims:{clid}] source_rel {srel!r} not found in readable /input/ files")
                else:
                    res = snap_quote_5level(quote, stxt)
                    if res.get("matched"):
                        cl["grounding_level"] = res.get("level")
                        if res.get("snapped_quote"):
                            cl["verbatim_quote"] = res["snapped_quote"]
                            quote = res["snapped_quote"]
                        grounded_count += 1
                    else:
                        claim_issues += 1
                        warnings.append(f"[claims:{clid}] verbatim_quote not found in {srel!r}: {quote[:60]!r}")
        claim_rows.append({
            "claim_id": clid,
            "chapter_rel": str(cl.get("chapter_rel") or ""),
            "claim_summary": str(cl.get("claim_summary") or ""),
            "source_rel": srel,
            "citation_key": str(cl.get("citation_key") or ""),
            "verification_status": vst,
            "verbatim_quote": quote,
        })

    # 8. Clause-level negation-aware overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated thesis overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["workorder_targets_accounted"] = "PASS" if wo_issues == 0 else "WARN"
    checks["input_chapters_accounting"] = "PASS" if chap_issues == 0 else "WARN"
    checks["cross_chapter_consistency_registry"] = "PASS" if cons_issues == 0 else "WARN"
    checks["editable_chapters_emitted"] = "PASS" if deliverable_issues == 0 else "WARN"
    checks["minimal_diff_grounding"] = "PASS" if diff_issues == 0 else "WARN"
    checks["claim_source_traceability"] = "PASS" if claim_issues == 0 else "WARN"
    checks["no_completed_thesis_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    dbuf = io.StringIO()
    dw = csv.DictWriter(
        dbuf,
        fieldnames=["diff_id", "chapter_rel", "section_locator", "workorder_ref", "author_intent_preserved", "reason", "original_excerpt", "revised_excerpt"],
    )
    dw.writeheader()
    dw.writerows(diff_rows)
    write_text_lf(output_dir / "chapter-diffs.csv", dbuf.getvalue())

    cbuf = io.StringIO()
    cw = csv.DictWriter(
        cbuf,
        fieldnames=["claim_id", "chapter_rel", "claim_summary", "source_rel", "citation_key", "verification_status", "verbatim_quote"],
    )
    cw.writeheader()
    cw.writerows(claim_rows)
    write_text_lf(output_dir / "claim-source-map.csv", cbuf.getvalue())

    write_json_lf(output_dir / "consistency-registry.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "terminology_terms": terms,
        "symbol_table": symbols,
        "numbering_and_crossrefs": numrefs,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "workorder_rel": m_index.get("workorder_rel", ""),
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "emitted_chapters": emitted_rels,
        "workorder_items_count": len(wo_items),
        "diffs_count": len(diff_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_thesis_revision_py(output_dir)

    confirm_items = list(spec.get("author_confirmation_items") or [])
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Processed {len(indexed_inv)} working-chapter/reference files across {len(wo_items)} workorder item(s), "
        f"emitted {len(emitted_rels)} editable chapter file(s) with {len(diff_rows)} grounded diff record(s), "
        f"{len(terms)} unified term(s), and {len(confirm_items)} item(s) flagged for author confirmation."
    )).strip()

    rep = [
        f"# Thesis & Long-Form Working Chapter Revision Report — `{cid}`",
        "",
        f"- **Input Files**: `{len(indexed_inv)}` | **Workorder Items**: `{len(wo_items)}` | **Editable Chapters Emitted**: `{len(emitted_rels)}` | **Diffs**: `{len(diff_rows)}` | **Verified Claims**: `{grounded_count}` | **Author Confirmations**: `{len(confirm_items)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Emitted Editable Working Chapters",
        "",
    ]
    for r in emitted_rels:
        rep.append(f"- `{r}`")
    rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed Revision & Consistency Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "thesis-revision-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "thesis-revision-report.md",
        "chapter-diffs.csv",
        "claim-source-map.csv",
        "consistency-registry.json",
        "operations-log.json",
        "verify_thesis_revision.py",
        "validation.json",
    ] + emitted_rels

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "edit_workorder_items": wo_items,
        "input_chapters": in_chaps,
        "consistency_registry": {
            "terminology_terms": terms,
            "symbol_table": symbols,
            "numbering_and_crossrefs": numrefs,
        },
        "emitted_chapters": emitted_rels,
        "diff_records": diffs,
        "claim_source_map": claims,
        "author_confirmation_items": confirm_items,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "files_audited": len(indexed_inv),
            "chapters_emitted": len(emitted_rels),
            "quotes_grounded": grounded_count,
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v

    final_result = adapt_result_to_contract(raw_result, case_obj)
    write_json_lf(output_dir / "result.json", final_result)
    clear_checkpoint_marker(work_dir)

    hc = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir, harness_contract=True)
    for ce in hc["errors"]:
        warnings.append(f"[contract] {ce}")
    checks["harness_output_contract"] = "PASS" if hc["valid"] else "WARN"

    val = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "files_audited": len(indexed_inv),
        "chapters_emitted": len(emitted_rels),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | files={len(indexed_inv)} | chapters={len(emitted_rels)} | diffs={len(diff_rows)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Thesis & Long-Form Working Chapter Revision, Consistency & Diff Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory working chapters, organizer-edit-workorder.json, cross-refs & citations; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Emit editable revised chapters, verify workorder coverage, cross-chapter consistency, minimal diffs, and claim grounding.")
    p_bld.add_argument("--spec", required=True)
    p_bld.add_argument("--answer-file", default="")
    p_bld.add_argument("--case", required=True)
    p_bld.add_argument("--input", required=True)
    p_bld.add_argument("--index", required=True)
    p_bld.add_argument("--work", required=True)
    p_bld.add_argument("--output", required=True)
    p_bld.add_argument("--strict", action="store_true")
    p_bld.set_defaults(func=cmd_build)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
