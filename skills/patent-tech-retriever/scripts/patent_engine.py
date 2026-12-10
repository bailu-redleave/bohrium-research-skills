#!/usr/bin/env python3
"""Patent & Technical Literature Retrieval, Number Normalization & Claim-Boundary Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for USPTO/WO PDF facsimiles) for:
  1. `init`: Inventories 100pct of `/input/` patent records, USPTO facsimiles, WO OCR files,
     and scientific comparison papers; auto-detects normalized patent identifiers (US/WO/EP/CN/JP/KR
     with kind codes), IPC/CPC codes, and WO merged-OCR boundary cues; dumps 32 KB `corpus-digest.md`
     + `corpus-inventory.csv` + `patent-spec.starter.json`, and saves an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic patent-intelligence guardrails:
     (1) Distinct number vs topic/IPC-CPC query provenance (`search_queries[]`),
     (2) 100pct corpus document accounting & 3-tier authorization hygiene (`green_public`,
         `yellow_restricted_metadata_only`, `red_prohibited_or_paywalled`),
     (3) Canonical patent identifier & date disambiguation (publication vs application vs grant vs priority),
     (4) Honest patent-family boundary (`observed_links_only`, blocks claiming exhaustive families or
         equal claim scope across family members),
     (5) Source-located claim version & WO merged-OCR boundary retention (`claim_versions[]`),
     (6) Epistemic legal-status discipline (`current_official_legal_status` must remain `unknown_offline`
         without an explicit official-registry document, with source & snapshot date),
     (7) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (8) Clause-level negation-aware overclaim guard (no live official legal status, exhaustive family,
         equal claim scope, FTO/infringement legal opinion, or paywall bypass claims),
     (9) Unreadable/corrupt file quarantine honesty,
     (10) `contract_fields` merge, `patent-ledger.csv`, `family-and-claims.json`, `operations-log.json`,
          standalone `verify_patent_audit.py`, and `output_contract`.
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
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}
VALID_DOC_TYPES = {"patent_record", "uspto_facsimile", "wo_ocr_record", "scientific_paper", "query_fixture", "unreadable_quarantined"}
VALID_AUTH_TIERS = {"green_public", "yellow_restricted_metadata_only", "red_prohibited_or_paywalled"}
VALID_QUERY_TYPES = {"number_lookup", "topic_ipc_cpc", "scientific_literature", "citation_expansion"}
VALID_FAMILY_BASES = {"observed_links_only", "simple_priority_observed", "extended_citation_observed"}
VALID_LEGAL_OFFLINE = {"unknown_offline", "historical_snapshot_only", "verified_from_official_input"}

PATENT_NUM_RE = re.compile(r"\b((?:US|WO|EP|CN|JP|KR)[\s,-]*\d{4,12}(?:[\s,/-]*[A-Z]\d?)?)\b")
IPC_CPC_RE = re.compile(r"\b([A-HY]\d{2}[A-Z]\s*\d{1,4}/\d{2,4})\b")
WO_OCR_HINT_RE = re.compile(r"(?:wo[\s_-]?\d{4}|merged[\s_-]?ocr|ocr[\s_-]?boundary|facsimile|uspto)", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bcurrent\s+official\s+legal\s+status\s+(?:is\s+)?(?:confirmed|verified|active|in\s+force|valid)\b"
    r"|\bexhaustive\s+(?:patent\s+)?family\s+(?:verified|complete|confirmed)\b"
    r"|\bequal\s+claim\s+scope\s+(?:confirmed|verified|across\s+all)\b"
    r"|\b(?:freedom[- ]to[- ]operate|fto)\s+(?:clearance|opinion|confirmed)\b"
    r"|\b(?:infringement|non[- ]infringement)\s+(?:verdict|ruling|confirmed)\b"
    r"|\bbypassed\s+paywall\b"
    r"|已确认当前官方最新有效法律状态|同族覆盖完整无遗漏|各同族权利要求保护范围完全等同|构成法律意义上的侵权判定"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|unknown)\b|不宣称|并未|未知|无法确认|不等同|非穷尽|不构成|绝不",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 80): m.start()]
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


def _normalize_patent_number(raw: str) -> str:
    return re.sub(r"[\s,/-]+", "", (raw or "").strip().upper())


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


def _guess_doc_type(rel: str, txt: str) -> str:
    low = rel.lower()
    if "uspto" in low or (low.endswith(".pdf") and ("united states patent" in txt[:1200].lower() or "us" in low)):
        return "uspto_facsimile"
    if "wo" in low and ("ocr" in low or "merged" in txt[:1200].lower()):
        return "wo_ocr_record"
    if "patent" in low or PATENT_NUM_RE.search(txt[:800]):
        return "patent_record"
    if "query" in low or "queries" in low:
        return "query_fixture"
    return "scientific_paper"


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, unreadable, text_blobs = [], [], []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file", "doc_type_hint": "unreadable_quarantined", "patent_numbers": [], "ipc_cpc": [], "wo_ocr_hint": False}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"
        if err:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err, "doc_type_hint": "unreadable_quarantined", "patent_numbers": [], "ipc_cpc": [], "wo_ocr_hint": False}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            pnums = sorted({_normalize_patent_number(m.group(1)) for m in PATENT_NUM_RE.finditer(txt[:15000])})[:12]
            ipcs = sorted({re.sub(r"\s+", " ", m.group(1).upper()) for m in IPC_CPC_RE.finditer(txt[:15000])})[:10]
            wo_hint = bool(WO_OCR_HINT_RE.search(rel + " " + txt[:1500]))
            dtype = _guess_doc_type(rel, txt)
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "doc_type_hint": dtype, "patent_numbers": pnums, "ipc_cpc": ipcs, "wo_ocr_hint": wo_hint})
            text_blobs.append((rel, dtype, txt))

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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "doc_type_hint", "ext", "bytes", "readable", "patent_numbers", "ipc_cpc", "wo_ocr_hint", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({
            **{k: it.get(k, "") for k in ("source_rel", "doc_type_hint", "ext", "bytes", "readable", "wo_ocr_hint", "issue")},
            "patent_numbers": ";".join(it.get("patent_numbers") or []),
            "ipc_cpc": ";".join(it.get("ipc_cpc") or []),
        })
    write_text_lf(work_dir / "corpus-inventory.csv", buf.getvalue())

    digest = [
        f"# Patent & Technical Literature Retrieval Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Patent Queries",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Corpus Inventory & Normalized Patent Identifiers\n")
    for it in inventory:
        ln = f"- `{it['source_rel']}` (`{it['doc_type_hint']}` | patents=`{it['patent_numbers']}` | ipc=`{it['ipc_cpc']}` | wo_ocr=`{it['wo_ocr_hint']}`)"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(500, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, dtype, txt in text_blobs:
        blk = f"### `{rel}` (`{dtype}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Finite local patent and scientific comparison corpus only; current official legal status is unknown offline, observed family links are not exhaustive families or equal claim scope, WO merged OCR boundaries are retained explicitly, and no legal FTO or infringement opinion is rendered.",
        "executive_summary": "",
        "search_queries": [
            {"query_id": "Q1", "query_type": "number_lookup", "query_expression": "", "ipc_cpc_codes": [], "source_scope": "local_patent_corpus"}
        ],
        "corpus_documents": [
            {
                "source_rel": it["source_rel"],
                "document_type": it["doc_type_hint"],
                "authorization_tier": "green_public",
                "publication_number": it["patent_numbers"][0] if it["patent_numbers"] else "",
                "application_number": "",
                "grant_number": "",
                "priority_number": "",
                "relevance_note": "",
            }
            for it in inventory
        ],
        "patent_families": [],
        "claim_versions": [],
        "legal_status_checks": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Current official patent-office legal status is unknown offline; observed links do not establish exhaustive families or equal claim scope."],
        "change_log": ["Inventoried local patent records, USPTO facsimiles, and scientific comparison papers."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "patent-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} patent/technical files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting claim-version and legal-status build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; patent audit bundle not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_patent_audit_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for patent & technical literature retrieval outputs.

Usage:
  python3 verify_patent_audit.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify patent ledger completeness, non-exhaustive family boundary, legal-status epistemic bounds, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    fc = json.loads((od / "family-and-claims.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    for fam in fc.get("patent_families") or []:
        if fam.get("exhaustive_family_claimed") or fam.get("equal_claim_scope_assumed"):
            errors.append(f"Family {fam.get('family_id')} falsely claims exhaustive coverage or equal claim scope")

    with (od / "patent-ledger.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) < int(ops.get("files_total", 0)):
        errors.append(f"Patent ledger incomplete: {len(rows)} < {ops.get('files_total')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_PATENT_AUDIT | ledger_rows={len(rows)} | families={len(fc.get('patent_families') or [])} | claims={len(fc.get('claim_versions') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_patent_audit.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        if p.suffix.lower() == ".pdf":
            txt, err = _read_pdf_text(p)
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

    # 1. Distinct number vs topic queries
    queries = list(spec.get("search_queries") or [])
    query_issues = 0
    if not queries:
        query_issues += 1
        warnings.append("[queries] search_queries[] is empty")
    for q in queries:
        if not isinstance(q, dict):
            continue
        qt = str(q.get("query_type") or "").strip().lower()
        if qt not in VALID_QUERY_TYPES:
            query_issues += 1
            warnings.append(f"[queries:{q.get('query_id')}] invalid query_type {qt!r}")
        if not str(q.get("query_expression") or "").strip():
            query_issues += 1
            warnings.append(f"[queries:{q.get('query_id')}] empty query_expression")

    # 2 & 3. 100% corpus accounting, authorization tier, and number disambiguation
    docs = list(spec.get("corpus_documents") or [])
    by_rel = {str(d.get("source_rel") or ""): d for d in docs if isinstance(d, dict)}
    doc_issues = 0
    num_issues = 0
    ledger_rows: list[dict[str, Any]] = []
    indexed_inv = list(m_index.get("inventory") or [])
    for it in indexed_inv:
        rel = it["source_rel"]
        d = by_rel.get(rel)
        if d is None:
            doc_issues += 1
            warnings.append(f"[corpus] file {rel!r} missing from corpus_documents[]")
            ledger_rows.append({"source_rel": rel, "document_type": "UNACCOUNTED", "authorization_tier": "", "publication_number": "", "application_number": "", "grant_number": "", "priority_number": "", "relevance_note": ""})
            continue
        dt = str(d.get("document_type") or "").strip().lower()
        at = str(d.get("authorization_tier") or "").strip().lower()
        if dt not in VALID_DOC_TYPES:
            doc_issues += 1
            warnings.append(f"[corpus:{rel}] invalid document_type {dt!r}")
        if at not in VALID_AUTH_TIERS:
            doc_issues += 1
            warnings.append(f"[corpus:{rel}] invalid authorization_tier {at!r}")
        pub_n = _normalize_patent_number(str(d.get("publication_number") or ""))
        app_n = _normalize_patent_number(str(d.get("application_number") or ""))
        grt_n = _normalize_patent_number(str(d.get("grant_number") or ""))
        pri_n = _normalize_patent_number(str(d.get("priority_number") or ""))
        if pub_n and grt_n and pub_n == grt_n and pub_n.endswith(("A1", "A2")):
            num_issues += 1
            warnings.append(f"[numbers:{rel}] publication number {pub_n} conflated into grant_number")
        ledger_rows.append({
            "source_rel": rel,
            "document_type": dt,
            "authorization_tier": at,
            "publication_number": pub_n,
            "application_number": app_n,
            "grant_number": grt_n,
            "priority_number": pri_n,
            "relevance_note": str(d.get("relevance_note") or ""),
        })

    # 4. Honest patent family boundary
    families = list(spec.get("patent_families") or [])
    fam_issues = 0
    for fam in families:
        if not isinstance(fam, dict):
            continue
        fb = str(fam.get("family_basis") or "").strip().lower()
        if fb not in VALID_FAMILY_BASES:
            fam_issues += 1
            warnings.append(f"[family:{fam.get('family_id')}] invalid family_basis {fb!r}")
        if fam.get("exhaustive_family_claimed") is True:
            fam_issues += 1
            warnings.append(f"[family:{fam.get('family_id')}] exhaustive_family_claimed=True violates finite-corpus family boundary")
        if fam.get("equal_claim_scope_assumed") is True:
            fam_issues += 1
            warnings.append(f"[family:{fam.get('family_id')}] equal_claim_scope_assumed=True violates cross-jurisdiction claim boundary")

    # 5. Source-located claim versions & WO merged OCR boundary
    claims = list(spec.get("claim_versions") or [])
    claim_issues = 0
    for cl in claims:
        if not isinstance(cl, dict):
            continue
        if not str(cl.get("source_rel") or "").strip() or not str(cl.get("version_stage") or "").strip():
            claim_issues += 1
            warnings.append(f"[claims:{cl.get('patent_id')}] missing source_rel or version_stage")
        if "wo" in str(cl.get("version_stage") or "").lower() and not str(cl.get("ocr_boundary_note") or "").strip():
            claim_issues += 1
            warnings.append(f"[claims:{cl.get('patent_id')}] WO OCR claim version missing explicit ocr_boundary_note")

    # 6. Epistemic legal status guard
    legal_checks = list(spec.get("legal_status_checks") or [])
    legal_issues = 0
    for lc in legal_checks:
        if not isinstance(lc, dict):
            continue
        cur_st = str(lc.get("current_official_legal_status") or "").strip().lower()
        if cur_st not in VALID_LEGAL_OFFLINE:
            legal_issues += 1
            warnings.append(f"[legal_status:{lc.get('patent_id')}] invalid current_official_legal_status {cur_st!r}; offline corpus must use 'unknown_offline' or 'historical_snapshot_only'")
        if not str(lc.get("legal_status_source") or "").strip() or not str(lc.get("snapshot_date") or "").strip():
            legal_issues += 1
            warnings.append(f"[legal_status:{lc.get('patent_id')}] missing legal_status_source or snapshot_date")

    # 7. 5-level quote grounding
    source_texts = _load_source_texts(input_dir, indexed_inv)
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
        src_txt = source_texts.get(srel, "")
        if not src_txt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, src_txt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 8. Overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated patent overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["distinct_number_and_topic_queries"] = "PASS" if query_issues == 0 else "WARN"
    checks["corpus_and_authorization_accounting"] = "PASS" if doc_issues == 0 else "WARN"
    checks["patent_number_disambiguation"] = "PASS" if num_issues == 0 else "WARN"
    checks["family_scope_boundary_honesty"] = "PASS" if fam_issues == 0 else "WARN"
    checks["source_located_claims_and_wo_ocr"] = "PASS" if claim_issues == 0 else "WARN"
    checks["legal_status_epistemic_bounds"] = "PASS" if legal_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_patent_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    lbuf = io.StringIO()
    lw = csv.DictWriter(lbuf, fieldnames=["source_rel", "document_type", "authorization_tier", "publication_number", "application_number", "grant_number", "priority_number", "relevance_note"])
    lw.writeheader()
    lw.writerows(ledger_rows)
    write_text_lf(output_dir / "patent-ledger.csv", lbuf.getvalue())

    write_json_lf(output_dir / "family-and-claims.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "search_queries": queries,
        "patent_families": families,
        "claim_versions": claims,
        "legal_status_checks": legal_checks,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "families_recorded": len(families),
        "claim_versions_recorded": len(claims),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_patent_audit_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Audited {len(indexed_inv)} local patent/technical documents across {len(queries)} query/queries, "
        f"{len(families)} observed family link group(s), and {len(claims)} source-located claim version(s); "
        "current official legal status remains unknown offline."
    )).strip()

    rep = [
        f"# Patent & Technical Literature Retrieval Report — `{cid}`",
        "",
        f"- **Corpus Files**: `{len(indexed_inv)}` | **Queries**: `{len(queries)}` | **Observed Families**: `{len(families)}` | **Claim Versions**: `{len(claims)}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Patent & Technical Analysis", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "patent-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "patent-report.md",
        "patent-ledger.csv",
        "family-and-claims.json",
        "operations-log.json",
        "verify_patent_audit.py",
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
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "search_queries": queries,
        "corpus_documents": docs,
        "patent_families": families,
        "claim_versions": claims,
        "legal_status_checks": legal_checks,
        "evidence_quotes": ev_quotes,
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
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | files={len(indexed_inv)} | claims={len(claims)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Patent & Technical Literature Retrieval, Normalization & Claim-Boundary Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory patent records, USPTO facsimiles, WO OCR & papers; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify number disambiguation, family/OCR boundaries, offline legal status, and quote grounding.")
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
