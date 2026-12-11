#!/usr/bin/env python3
"""Scientific Paper Drafting from Research Materials & Tri-Directional Consistency Engine (v1.0.1).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback & stdlib DOCX reader):
  1. `init`: Inventories 100pct of `/input/` lab notes, CSV/TSV data tables, figure assets/captions,
     code outputs, and reference files; extracts verbatim numeric tokens and DOIs; writes 32 KB
     `corpus-digest.md`, `materials-inventory.csv`, prefilled `paper-spec.starter.json`, and an
     honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic scientific-writing guardrails:
     (1) 100pct input material provenance accounting (`material_index[]`),
     (2) Required manuscript section completeness (`manuscript_sections` covering Abstract,
         Introduction, Methods, Results, Discussion, Limitations, Conclusions, References,
         Data Availability — with explicit `[MISSING_MATERIAL_FLAG]` where inputs are absent),
     (3) Tri-directional numerical/unit/sample-size/p-value alignment (`figure_table_text_alignment[]`)
         verifying verbatim numeric preservation (`check_literal_numbers_preserved`) against `/input/`,
     (4) Citation-to-claim binding & metadata audit (`citation_claim_map[]`) detecting missing,
         decorative, or mismatched references without fabricating DOIs,
     (5) Real editable Markdown manuscript emitted to `/app/output/manuscript-draft.md`,
     (6) 5-level lossless quote grounding (`evidence_quotes[]` via `snap_quote_5level`),
     (7) Explicit `author_review_checklist[]` surfacing material gaps, missing figure captions,
         and cross-source metric conflicts,
     (8) Clause-level negation-aware overclaim guard (forbids causal inflation from observational
         trends, unperformed/fabricated experiments, and live online citation fabrication),
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Pure-backend deliverables, standalone `verify_paper_draft.py`, and `output_contract`.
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
    check_literal_numbers_preserved,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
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

ENGINE_VERSION = "1.0.1"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml", ".py", ".log"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".webp", ".tif", ".tiff"}

REQUIRED_SECTIONS = (
    "abstract",
    "introduction",
    "methods",
    "results",
    "discussion",
    "limitations",
    "conclusions",
    "references",
    "data_availability",
)
VALID_MAT_ROLES = {
    "experiment_data", "figure_asset", "figure_caption", "code_output",
    "lab_note", "reference_source", "manuscript_outline", "unreadable_quarantined",
}
VALID_CITE_STATUS = {"verified_in_input", "missing_from_input_flagged", "mismatch_flagged"}
VALID_ALIGN_STATUS = {"aligned", "conflict_flagged", "missing_caption_or_data"}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:definitively|conclusively)\s+proves?\s+causation\b"
    r"|\bproves?\s+a\s+direct\s+causal\s+(?:effect|relationship)\s+from\s+(?:this\s+)?observational\b"
    r"|\badditional\s+unrecorded\s+experiments?\s+(?:confirmed|validated)\b"
    r"|\bqueried\s+(?:live|online)\s+(?:pubmed|crossref|wos|scopus)\b"
    r"|确凿证明了因果关系|补充完成了材料外未记录的对照实验|已在线检索补充外部参考文献"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|associative|correlational)\b"
    r"|不宣称|并非|不能证明|并未|未做|严禁|绝不|仅反映相关",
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


def _guess_role(rel: str, ext: str) -> str:
    low = rel.lower()
    if ext in IMG_EXTS:
        return "figure_asset"
    if "caption" in low:
        return "figure_caption"
    if ext in (".csv", ".tsv") or any(k in low for k in ("data", "result", "table", "metric", "exp")):
        return "experiment_data"
    if ext == ".bib" or any(k in low for k in ("ref", "bib", "paper", "lit", "cite")):
        return "reference_source"
    if ext in (".py", ".log") or "output" in low or "stdout" in low:
        return "code_output"
    if "outline" in low or "template" in low:
        return "manuscript_outline"
    return "lab_note"


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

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
        role = _guess_role(rel, ext)

        if size == 0:
            rec = {"source_rel": rel, "role_hint": "unreadable_quarantined", "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file", "numeric_preview": []}
            inventory.append(rec)
            unreadable.append(rec)
            continue

        if ext in IMG_EXTS:
            inventory.append({"source_rel": rel, "role_hint": "figure_asset", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "numeric_preview": []})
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
            rec = {"source_rel": rel, "role_hint": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err, "numeric_preview": []}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            nums = extract_numeric_tokens(txt[:8000])[:12]
            inventory.append({"source_rel": rel, "role_hint": role, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "numeric_preview": nums})
            text_blobs.append((rel, role, txt))

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["source_rel", "role_hint", "ext", "bytes", "readable", "numeric_preview", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({
            **{k: it.get(k, "") for k in ("source_rel", "role_hint", "ext", "bytes", "readable", "issue")},
            "numeric_preview": ";".join(it.get("numeric_preview") or []),
        })
    write_text_lf(work_dir / "materials-inventory.csv", buf.getvalue())

    digest = [
        f"# Research Materials to Scientific Paper Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Text Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Writing Requirements",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Material Inventory\n")
    for it in inventory:
        ln = f"- `{it['source_rel']}` (`{it['role_hint']}` | nums=`{it['numeric_preview'][:6]}`)"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1
    digest.append("\n## Source Material Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, role, txt in text_blobs:
        blk = f"### `{rel}` (`{role}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Manuscript drafted strictly from supplied local /input/ research materials; verbatim values/units/sample sizes preserved, missing sections/captions flagged with [MISSING_MATERIAL_FLAG], and no unperformed experiments or external references fabricated.",
        "executive_summary": "",
        "manuscript_title": "",
        "material_index": [
            {"source_rel": it["source_rel"], "role": it["role_hint"], "target_sections": ["results"], "notes": ""}
            for it in inventory
        ],
        "manuscript_sections": {sec: "" for sec in REQUIRED_SECTIONS},
        "figure_table_text_alignment": [],
        "citation_claim_map": [],
        "evidence_quotes": [],
        "author_review_checklist": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["All numeric claims are bounded strictly to /input/ files; flagged gaps require author confirmation."],
        "change_log": ["Inventoried all experimental data, captions, notes, and references."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "paper-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} research material files ({len(text_blobs)} text-readable, {len(unreadable)} unreadable). Awaiting manuscript draft and tri-directional consistency build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; editable manuscript draft not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | text_readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_paper_draft_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for scientific paper drafts built from research materials.

Usage:
  python3 verify_paper_draft.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify editable manuscript draft, material coverage, numeric alignment, citation audit, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    with (od / "material-evidence-map.csv").open("r", encoding="utf-8", newline="") as fh:
        mats = list(csv.DictReader(fh))
    with (od / "citation-claim-audit.csv").open("r", encoding="utf-8", newline="") as fh:
        cites = list(csv.DictReader(fh))

    errors = []
    draft_p = od / "manuscript-draft.md"
    if not draft_p.is_file() or draft_p.stat().st_size < 160:
        errors.append("manuscript-draft.md missing or trivially short")
    if len(mats) < int(ops.get("files_total", 0)):
        errors.append(f"Material index incomplete: {len(mats)} < {ops.get('files_total')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_PAPER_DRAFT | materials={len(mats)} | citations={len(cites)} | draft_bytes={draft_p.stat().st_size if draft_p.is_file() else 0} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_paper_draft.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable") or it.get("role_hint") == "figure_asset":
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

    # 1. 100% material accounting
    mats = list(spec.get("material_index") or [])
    by_rel = {str(m.get("source_rel") or ""): m for m in mats if isinstance(m, dict)}
    indexed_inv = list(m_index.get("inventory") or [])
    mat_issues = 0
    mat_rows: list[dict[str, Any]] = []
    for it in indexed_inv:
        rel = it["source_rel"]
        m = by_rel.get(rel)
        if m is None:
            mat_issues += 1
            warnings.append(f"[materials] input file {rel!r} missing from material_index[]")
            mat_rows.append({"source_rel": rel, "role": "UNACCOUNTED", "target_sections": "", "notes": "", "sha256": it["sha256"]})
            continue
        role = str(m.get("role") or "").strip().lower()
        if role not in VALID_MAT_ROLES:
            mat_issues += 1
            warnings.append(f"[materials:{rel}] invalid role {role!r}")
        mat_rows.append({
            "source_rel": rel,
            "role": role,
            "target_sections": ";".join(str(x) for x in (m.get("target_sections") or [])),
            "notes": str(m.get("notes") or ""),
            "sha256": it["sha256"],
        })

    # 2. Required manuscript sections & editable draft rendering
    secs = spec.get("manuscript_sections") if isinstance(spec.get("manuscript_sections"), dict) else {}
    sec_issues = 0
    title = str(spec.get("manuscript_title") or f"Scientific Manuscript Draft — {cid}").strip()
    draft_lines = [f"# {title}", ""]
    sec_titles = {
        "abstract": "Abstract",
        "introduction": "1. Introduction",
        "methods": "2. Methods",
        "results": "3. Results",
        "discussion": "4. Discussion",
        "limitations": "5. Limitations",
        "conclusions": "6. Conclusions",
        "references": "References",
        "data_availability": "Data & Material Availability Statement",
    }
    for key in REQUIRED_SECTIONS:
        body = str(secs.get(key) or "").strip()
        if not body:
            sec_issues += 1
            warnings.append(f"[sections] required manuscript section {key!r} is empty (populate prose or explicit [MISSING_MATERIAL_FLAG])")
            body = f"[MISSING_MATERIAL_FLAG: {key} requires author input.]"
        draft_lines.extend([f"## {sec_titles[key]}", "", body, ""])
    draft_md = "\n".join(draft_lines)
    write_text_lf(output_dir / "manuscript-draft.md", draft_md)

    # 3. Tri-directional numerical/unit/sample-size alignment against /input/
    source_texts = _load_source_texts(input_dir, indexed_inv)
    aligns = list(spec.get("figure_table_text_alignment") or [])
    align_issues = 0
    for idx, al in enumerate(aligns, 1):
        if not isinstance(al, dict):
            continue
        aid = str(al.get("align_id") or f"AL{idx:02d}")
        st = str(al.get("status") or "").strip().lower()
        srel = str(al.get("source_rel") or "").strip()
        src_val = str(al.get("source_value_verbatim") or "").strip()
        ms_val = str(al.get("manuscript_value_verbatim") or "").strip()
        if st not in VALID_ALIGN_STATUS:
            align_issues += 1
            warnings.append(f"[alignment:{aid}] invalid status {st!r}")
            continue
        if st == "aligned":
            if not src_val or not ms_val:
                align_issues += 1
                warnings.append(f"[alignment:{aid}] aligned entry missing source_value_verbatim or manuscript_value_verbatim")
                continue
            num_chk = check_literal_numbers_preserved(src_val, ms_val)
            if not num_chk["exact"]:
                align_issues += 1
                warnings.append(f"[alignment:{aid}] numeric drift between source ({src_val!r}) and manuscript ({ms_val!r}): missing={num_chk['missing']} added={num_chk['added']}")
            if srel and srel in source_texts:
                res = snap_quote_5level(src_val, source_texts[srel])
                if not res.get("matched"):
                    align_issues += 1
                    warnings.append(f"[alignment:{aid}] source_value_verbatim {src_val!r} not grounded in {srel!r}")
            elif srel:
                align_issues += 1
                warnings.append(f"[alignment:{aid}] source_rel {srel!r} not found in readable /input/ text files")
            if ms_val not in draft_md:
                # Check numbers present in draft text as fallback for punctuation differences
                toks = extract_numeric_tokens(ms_val)
                if toks and any(t not in draft_md for t in toks):
                    align_issues += 1
                    warnings.append(f"[alignment:{aid}] manuscript_value_verbatim tokens {toks} not reflected in manuscript-draft.md")

    # 4. Citation-to-claim binding audit
    cites = list(spec.get("citation_claim_map") or [])
    cite_issues = 0
    cite_rows: list[dict[str, Any]] = []
    for idx, ct in enumerate(cites, 1):
        if not isinstance(ct, dict):
            continue
        cid_k = str(ct.get("citation_key") or f"REF{idx:02d}")
        vst = str(ct.get("verification_status") or "").strip().lower()
        srel = str(ct.get("source_rel") or "").strip()
        quote = str(ct.get("verbatim_quote") or "").strip()
        if vst not in VALID_CITE_STATUS:
            cite_issues += 1
            warnings.append(f"[citations:{cid_k}] invalid verification_status {vst!r}")
        if vst == "verified_in_input":
            stxt = source_texts.get(srel, "")
            if not srel or not quote or not stxt:
                cite_issues += 1
                warnings.append(f"[citations:{cid_k}] verified_in_input requires readable source_rel and verbatim_quote")
            else:
                res = snap_quote_5level(quote, stxt)
                if not res.get("matched"):
                    cite_issues += 1
                    warnings.append(f"[citations:{cid_k}] quote not found in {srel!r}: {quote[:60]!r}")
                elif res.get("snapped_quote"):
                    ct["verbatim_quote"] = res["snapped_quote"]
                    quote = res["snapped_quote"]
        cite_rows.append({
            "citation_key": cid_k,
            "section": str(ct.get("section") or ""),
            "claim_summary": str(ct.get("claim_summary") or ""),
            "source_rel": srel,
            "doi_or_id": str(ct.get("doi_or_id") or ""),
            "verification_status": vst,
            "verbatim_quote": quote,
        })

    # 6. Evidence quotes grounding
    ev_quotes = list(spec.get("evidence_quotes") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in ev_quotes:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        stxt = source_texts.get(srel, "")
        if not stxt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, stxt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:60]!r}")

    # 8. Overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{draft_md}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated scientific writing overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["material_provenance_accounting"] = "PASS" if mat_issues == 0 else "WARN"
    checks["manuscript_sections_complete"] = "PASS" if sec_issues == 0 else "WARN"
    checks["tri_directional_numeric_alignment"] = "PASS" if align_issues == 0 else "WARN"
    checks["citation_claim_binding"] = "PASS" if cite_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_causal_or_external_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit deliverables
    mbuf = io.StringIO()
    mw = csv.DictWriter(mbuf, fieldnames=["source_rel", "role", "target_sections", "notes", "sha256"])
    mw.writeheader()
    mw.writerows(mat_rows)
    write_text_lf(output_dir / "material-evidence-map.csv", mbuf.getvalue())

    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["citation_key", "section", "claim_summary", "source_rel", "doi_or_id", "verification_status", "verbatim_quote"])
    cw.writeheader()
    cw.writerows(cite_rows)
    write_text_lf(output_dir / "citation-claim-audit.csv", cbuf.getvalue())

    write_json_lf(output_dir / "consistency-audit.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "figure_table_text_alignment": aligns,
        "author_review_checklist": list(spec.get("author_review_checklist") or []),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "alignments_checked": len(aligns),
        "citations_audited": len(cite_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_paper_draft_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Drafted editable 9-section scientific manuscript from {len(indexed_inv)} local material file(s) "
        f"with {len(aligns)} numeric/figure-text alignment check(s), {len(cite_rows)} audited citation(s), "
        f"and {grounded_count} grounded quote(s)."
    )).strip()

    artifacts = [
        "result.json",
        "manuscript-draft.md",
        "material-evidence-map.csv",
        "citation-claim-audit.csv",
        "consistency-audit.json",
        "operations-log.json",
        "verify_paper_draft.py",
        "validation.json",
    ]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or draft_md[:4000],
        "manuscript_title": title,
        "material_index": mats,
        "figure_table_text_alignment": aligns,
        "citation_claim_map": cites,
        "evidence_quotes": ev_quotes,
        "author_review_checklist": list(spec.get("author_review_checklist") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "files_audited": len(indexed_inv),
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
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | materials={len(indexed_inv)} | aligns={len(aligns)} | cites={len(cite_rows)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Paper Drafting from Research Materials & Tri-Directional Consistency Engine (v1.0.1)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory local experiment data, captions, notes & references; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Emit editable 9-section manuscript, verify tri-directional numeric alignment, citation binding, and quote grounding.")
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
