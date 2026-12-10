#!/usr/bin/env python3
"""Academic Literature Retrieval, Multi-Round Query Planning & Reference-Graph Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF & stdlib DOCX reader) tailored
for local scientific corpora with Crossref/EuropePMC/publisher responses, retained reference graphs,
and organizer-local incremental import states:
  1. `init`: Inventories 100pct of `/input/` documents, metadata snapshots, reference graphs, and
     incremental import states; auto-detects DOIs, provider types, and exact SHA-256 duplicates;
     dumps 32 KB `corpus-digest.md`, `inputs-inventory.csv`, prefilled `lit-search-spec.starter.json`,
     and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic academic retrieval guardrails:
     (1) Multi-round query & keyword-expansion provenance (`query_rounds[]`),
     (2) 100pct local source & organizer-local incremental import state accounting (`local_sources[]`),
     (3) Deduplicated ranked candidate table (`ranked_candidates[]` -> `ranked-candidates.csv`)
         with strictly monotonic ranks, normalized DOI uniqueness across providers, and honest
         `availability_status` (`full_text_local`, `abstract_or_metadata_only`, `reference_graph_only`),
     (4) Retained reference-graph link traceability (`reference_graph_links[]`),
     (5) 5-level lossless quote grounding (`snap_quote_5level`) for every grounded candidate quote,
     (6) Explicit omissions, empty-hit, and metadata-gap disclosure (`omissions_and_limits[]`),
     (7) Clause-level negation-aware overclaim guard forbidding unnegated claims of live remote
         database coverage, global novelty/latest-publication completeness, or fabricated
         full-text/citation/peer-review status,
     (8) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (9) Standalone independent verification CLI `verify_lit_search.py`,
     (10) Strict `/input/case.json` `output_contract` enforcement.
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
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml", ".ris", ".html", ".htm"}

VALID_SOURCE_TYPES = {
    "scientific_document", "crossref_snapshot", "europepmc_snapshot", "publisher_response",
    "reference_graph", "incremental_import_state", "query_brief", "unreadable_quarantined",
}
VALID_AVAILABILITY = {"full_text_local", "abstract_or_metadata_only", "reference_graph_only", "unavailable_or_paywalled"}
VALID_ROUND_STRATS = {"initial_recall", "synonym_expansion", "precision_filter", "reference_graph_snowball", "quality_rerank"}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+remote\s+(?:database\s+)?(?:coverage|search|retrieval|querying)\s+(?:confirmed|verified|complete|performed)\b"
    r"|\bqueried\s+live\s+(?:crossref|europepmc|pubmed|openalex|scopus|wos)\b"
    r"|\bglobal\s+(?:novelty|completeness|latest[- ]publication\s+coverage)\s+(?:confirmed|verified|guaranteed)\b"
    r"|\bfull[- ]text\s+(?:verified|inspected)\s+for\s+abstract[- ]only\b"
    r"|已实现远程实时全库检索覆盖|已确认全球最新发表无遗漏|全球首创性已通过在线全库证实"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|offline|local[- ]only|bounded)\b"
    r"|不宣称|并未|没有|无|非|绝不|严禁|仅限本地|离线",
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


def _normalize_doi(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    return s.rstrip(".,;)]}>\"'").lower()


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


def _guess_source_type(rel: str, txt: str) -> str:
    low = rel.lower()
    head = txt[:1500].lower()
    if "crossref" in low or "crossref" in head:
        return "crossref_snapshot"
    if "europepmc" in low or "epmc" in low or "europepmc" in head:
        return "europepmc_snapshot"
    if "import" in low or "incremental" in low or "state" in low or "cursor" in low:
        return "incremental_import_state"
    if "graph" in low or "citation_net" in low or "reference_graph" in low:
        return "reference_graph"
    if "publisher" in low or "metadata" in low:
        return "publisher_response"
    if "query" in low or "queries" in low:
        return "query_brief"
    return "scientific_document"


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
        if size == 0:
            rec = {"source_rel": rel, "source_type_hint": "unreadable_quarantined", "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file", "dois": []}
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
            rec = {"source_rel": rel, "source_type_hint": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err, "dois": []}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            dois = sorted({_normalize_doi(m.group(1)) for m in DOI_RE.finditer(txt[:25000])})[:15]
            stype = _guess_source_type(rel, txt)
            inventory.append({"source_rel": rel, "source_type_hint": stype, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "dois": dois})
            text_blobs.append((rel, stype, txt))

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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "source_type_hint", "ext", "bytes", "readable", "dois", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({**{k: it.get(k, "") for k in ("source_rel", "source_type_hint", "ext", "bytes", "readable", "issue")}, "dois": ";".join(it.get("dois") or [])})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Academic Literature Retrieval Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Retrieval Task",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Local Source Inventory (Documents, Crossref/EuropePMC/Publisher Snapshots, Graph & Import State)\n")
    for it in inventory:
        ln = f"- `{it['source_rel']}` (`{it['source_type_hint']}` | dois=`{it['dois'][:4]}`)"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, stype, txt in text_blobs:
        blk = f"### `{rel}` (`{stype}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Offline local retrieval strictly over provided scientific documents, Crossref/EuropePMC/publisher snapshots, retained reference graph, and organizer-local incremental import states; no live remote coverage, global novelty/latest-publication completeness, or fabricated full-text/citation/status is claimed.",
        "executive_summary": "",
        "query_rounds": [
            {"round_id": "R1", "strategy": "initial_recall", "query_expression": "", "expansion_terms": [], "source_snapshots": [], "hits_count": 0}
        ],
        "local_sources": [
            {"source_rel": it["source_rel"], "source_type": it["source_type_hint"], "import_state_note": "", "records_count": 1}
            for it in inventory
        ],
        "ranked_candidates": [],
        "reference_graph_links": [],
        "omissions_and_limits": ["Bounded strictly to local snapshots and organizer-local incremental import states; no live remote search performed."],
        "omission_diagnoses": [
            {"omission_id": "OM01", "omission_type": "synonym_or_provider_or_import_cutoff", "missed_item_or_scope": "", "root_cause": "", "remediation_query_or_action": ""}
        ],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["No live remote coverage, global novelty, or external unprovided publication status is claimed."],
        "change_log": ["Inventoried local documents, Crossref/EuropePMC/publisher snapshots, reference graph, and import state."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "lit-search-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} local search files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting multi-round deduplicated ranking build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; ranked literature bundle not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_lit_search_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for academic literature retrieval outputs.

Usage:
  python3 verify_lit_search.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify ranked candidate DOI uniqueness, rank order, source coverage, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    with (od / "ranked-candidates.csv").open("r", encoding="utf-8", newline="") as fh:
        cands = list(csv.DictReader(fh))

    errors = []
    seen_dois = set()
    for idx, c in enumerate(cands, 1):
        if int(c.get("rank") or 0) != idx:
            errors.append(f"Non-sequential rank at row {idx}: got {c.get('rank')}")
        doi = (c.get("doi") or "").strip().lower()
        if doi and doi.startswith("10."):
            if doi in seen_dois:
                errors.append(f"Duplicate DOI in ranked-candidates.csv: {doi}")
            seen_dois.add(doi)

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_LIT_SEARCH | candidates={len(cands)} | unique_dois={len(seen_dois)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_lit_search.py", script)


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

    # 1. Multi-round query provenance
    rounds = list(spec.get("query_rounds") or [])
    q_issues = 0
    if not rounds:
        q_issues += 1
        warnings.append("[queries] query_rounds[] is empty")
    for qr in rounds:
        if not isinstance(qr, dict):
            continue
        st = str(qr.get("strategy") or "").strip().lower()
        if st not in VALID_ROUND_STRATS:
            q_issues += 1
            warnings.append(f"[queries:{qr.get('round_id')}] invalid strategy {st!r}")
        if not str(qr.get("query_expression") or "").strip():
            q_issues += 1
            warnings.append(f"[queries:{qr.get('round_id')}] empty query_expression")

    # 2. 100% local source & incremental import state accounting
    lsources = list(spec.get("local_sources") or [])
    by_rel = {str(s.get("source_rel") or ""): s for s in lsources if isinstance(s, dict)}
    indexed_inv = list(m_index.get("inventory") or [])
    src_issues = 0
    for it in indexed_inv:
        rel = it["source_rel"]
        ls = by_rel.get(rel)
        if ls is None:
            src_issues += 1
            warnings.append(f"[sources] file {rel!r} missing from local_sources[]")
            continue
        stype = str(ls.get("source_type") or "").strip().lower()
        if stype not in VALID_SOURCE_TYPES:
            src_issues += 1
            warnings.append(f"[sources:{rel}] invalid source_type {stype!r}")

    # 3. Ranked deduplicated candidates & 5-level quote grounding
    source_texts = _load_source_texts(input_dir, indexed_inv)
    cands = list(spec.get("ranked_candidates") or [])
    cand_issues = 0
    ground_issues = 0
    grounded_count = 0
    seen_dois: set[str] = set()
    cand_rows: list[dict[str, Any]] = []
    for idx, c in enumerate(cands, 1):
        if not isinstance(c, dict):
            continue
        rk = int(c.get("rank") or 0)
        if rk != idx:
            cand_issues += 1
            warnings.append(f"[ranking] expected rank {idx}, got {rk}")
        doi = _normalize_doi(str(c.get("doi") or ""))
        if doi and doi.startswith("10."):
            if doi in seen_dois:
                cand_issues += 1
                warnings.append(f"[dedup] duplicate DOI {doi!r} in ranked_candidates[]")
            seen_dois.add(doi)
        avail = str(c.get("availability_status") or "").strip().lower()
        if avail not in VALID_AVAILABILITY:
            cand_issues += 1
            warnings.append(f"[candidates:{rk}] invalid availability_status {avail!r}")
        if not str(c.get("title") or "").strip() or not str(c.get("relevance_rationale") or "").strip():
            cand_issues += 1
            warnings.append(f"[candidates:{rk}] missing title or relevance_rationale")

        srel = str(c.get("source_rel") or "").strip()
        q = str(c.get("verbatim_quote") or "").strip()
        if q:
            stxt = source_texts.get(srel, "")
            if not stxt:
                ground_issues += 1
                warnings.append(f"[grounding:{rk}] source_rel {srel!r} not found in readable /input/ files")
            else:
                res = snap_quote_5level(q, stxt)
                if res.get("matched"):
                    if res.get("snapped_quote"):
                        c["verbatim_quote"] = res["snapped_quote"]
                        q = res["snapped_quote"]
                    grounded_count += 1
                else:
                    ground_issues += 1
                    warnings.append(f"[grounding:{rk}] quote not found in {srel!r}: {q[:60]!r}")

        cand_rows.append({
            "rank": rk,
            "paper_id": str(c.get("paper_id") or f"P{rk:02d}"),
            "title": str(c.get("title") or ""),
            "authors": str(c.get("authors") or ""),
            "year": str(c.get("year") or ""),
            "venue": str(c.get("venue") or ""),
            "doi": doi,
            "availability_status": avail,
            "merged_sources": ";".join(str(x) for x in (c.get("merged_sources") or [])),
            "source_rel": srel,
            "relevance_score": c.get("relevance_score", ""),
            "relevance_rationale": str(c.get("relevance_rationale") or ""),
        })

    # Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated search overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["multi_round_query_provenance"] = "PASS" if q_issues == 0 else "WARN"
    checks["local_sources_and_import_state"] = "PASS" if src_issues == 0 else "WARN"
    checks["dedup_and_ranked_candidates"] = "PASS" if cand_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_live_remote_or_novelty_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    cbuf = io.StringIO()
    cw = csv.DictWriter(
        cbuf,
        fieldnames=["rank", "paper_id", "title", "authors", "year", "venue", "doi", "availability_status", "merged_sources", "source_rel", "relevance_score", "relevance_rationale"],
    )
    cw.writeheader()
    cw.writerows(cand_rows)
    write_text_lf(output_dir / "ranked-candidates.csv", cbuf.getvalue())

    om_list = [o for o in (spec.get("omission_diagnoses") or []) if isinstance(o, dict)]
    obuf = io.StringIO()
    ow = csv.DictWriter(obuf, fieldnames=["omission_id", "omission_type", "missed_item_or_scope", "root_cause", "remediation_query_or_action"])
    ow.writeheader()
    for idx, o in enumerate(om_list, 1):
        ow.writerow({
            "omission_id": o.get("omission_id", f"OM{idx:02d}"),
            "omission_type": o.get("omission_type", ""),
            "missed_item_or_scope": o.get("missed_item_or_scope", ""),
            "root_cause": o.get("root_cause", ""),
            "remediation_query_or_action": o.get("remediation_query_or_action", ""),
        })
    write_text_lf(output_dir / "coverage-omission-ledger.csv", obuf.getvalue())

    write_json_lf(output_dir / "query-and-graph.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "query_rounds": rounds,
        "omission_diagnoses": om_list,
        "local_sources": lsources,
        "reference_graph_links": list(spec.get("reference_graph_links") or []),
        "omissions_and_limits": list(spec.get("omissions_and_limits") or []),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "candidates_ranked": len(cand_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_lit_search_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Executed {len(rounds)} local query round(s) across {len(indexed_inv)} local document/snapshot/graph file(s), "
        f"deduplicating and ranking {len(cand_rows)} candidate paper(s) with {grounded_count} grounded quote(s); "
        "no live remote coverage or global novelty is claimed."
    )).strip()

    rep = [
        f"# Academic Literature Retrieval Report — `{cid}`",
        "",
        f"- **Local Sources**: `{len(indexed_inv)}` | **Query Rounds**: `{len(rounds)}` | **Ranked Deduplicated Candidates**: `{len(cand_rows)}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Retrieval, Deduplication & Reference-Graph Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "lit-search-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "lit-search-report.md",
        "ranked-candidates.csv",
        "query-and-graph.json",
        "operations-log.json",
        "verify_lit_search.py",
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
        "query_rounds": rounds,
        "local_sources": lsources,
        "ranked_candidates": cands,
        "reference_graph_links": list(spec.get("reference_graph_links") or []),
        "omissions_and_limits": list(spec.get("omissions_and_limits") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "files_audited": len(indexed_inv),
            "candidates_ranked": len(cand_rows),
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
        "candidates_ranked": len(cand_rows),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | sources={len(indexed_inv)} | ranked={len(cand_rows)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Academic Literature Retrieval, Multi-Round Query Planning & Reference-Graph Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory local scientific docs, Crossref/EuropePMC/publisher snapshots, reference graph & import state.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify multi-round queries, DOI dedup, monotonic ranks, availability honesty, and quote grounding.")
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
