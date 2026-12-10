#!/usr/bin/env python3
"""Research-Question-Driven Literature Retrieval, DAG Query Planning & Screening Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` files (JSON/JSONL/CSV/TSV/BibTeX/RIS/MD/TXT/PDF),
     extracts bibliographic records with canonical dedup keys (DOI > arXiv > normalized title > file),
     auto-clusters duplicate exports, explicitly tags labelled synthetic input fixtures (e.g., search09),
     dumps 32 KB `corpus-digest.md` + `records-inventory.csv` + `rq-plan.starter.json`, and saves
     an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails:
     (1) Structured RQ decomposition (object/mechanism/method/time_range/comparator/evidence_req + term expansion),
     (2) Kahn topological DAG scheduling (acyclic check, prerequisites vs parallel stages),
     (3) 100pct all-record screening disposition accounting (included/excluded/duplicate_merged/conflict_flagged/unreadable_quarantined),
     (4) Multi-round query iteration trace with marginal-gain tracking,
     (5) Explicit stopping-rule justification (evidence_sufficient/marginal_gain_low/escalate_human/snapshot_exhausted),
     (6) 5-level lossless quote grounding against actual `/input/` source text,
     (7) Duplicate cluster & conflicting-evidence preservation (never silently dropped),
     (8) Clause-level negation-aware scope overclaim guard (no live DB / global recall / fabricated human review),
     (9) Unreadable file quarantine honesty,
     (10) `contract_fields` merge, `screening-ledger.csv`, `query-plan-dag.json`, `operations-log.json`,
          standalone runnable `verify_search_plan.py`, and strict `output_contract` validation.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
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
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".xml", ".yaml", ".yml"}
VALID_DISPOSITIONS = {"included", "excluded", "duplicate_merged", "conflict_flagged", "unreadable_quarantined"}
VALID_STOP_CRITERIA = {"evidence_sufficient", "marginal_gain_low", "escalate_human", "snapshot_exhausted"}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\b(?:arXiv:)?(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
FIXTURE_HINT_RE = re.compile(r"(?:search09|synthetic|fixture|mock_conflict|dup_export)", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+(?:remote\s+)?database\s+(?:search|query|access|coverage)\b"
    r"|\bglobal\s+recall\s+(?:achieved|verified|guaranteed|100%)\b"
    r"|\bexhaustive\s+(?:global|internet|worldwide)\s+coverage\b"
    r"|\bhuman\s+expert\s+review\s+(?:completed|verified|panel\s+approved)\b"
    r"|已实时联网检索|实现全球全量召回|已完成人工专家双盲终审"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未进行|非实时|绝不|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 75): m.start()]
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


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _canonical_key(doi: str, arxiv_id: str, title: str, fallback_rel: str) -> str:
    if doi:
        return f"doi:{doi.strip().lower().rstrip('.,;)')}"
    if arxiv_id:
        return f"arxiv:{re.sub(r'v\d+$', '', arxiv_id.strip().lower())}"
    nt = _norm_title(title)
    if len(nt) >= 12:
        return f"title:{nt[:80]}"
    return f"file:{fallback_rel.lower()}"


def _read_pdf_text(path: pathlib.Path) -> tuple[str, str]:
    fitz = try_import_pymupdf()
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            parts = []
            for i, page in enumerate(doc):
                parts.append(f"[Page {i + 1}]\n{page.get_text('text')}")
            doc.close()
            txt = "\n".join(parts).strip()
            if txt:
                return txt, ""
            return "", "pdf_no_extractable_text"
        except Exception as exc:
            return "", f"corrupt_pdf:{type(exc).__name__}"
    # Pure stdlib fallback for simple uncompressed text PDFs
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF"):
        return "", "invalid_pdf_header"
    chunks = re.findall(rb"\(([^()]{4,400})\)", raw)
    decoded = " ".join(c.decode("latin-1", errors="ignore") for c in chunks[:500]).strip()
    if decoded:
        return decoded, ""
    return "", "pdf_requires_pymupdf"


def _extract_records_from_file(path: pathlib.Path, rel: str, raw_text: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    is_fixture = bool(FIXTURE_HINT_RE.search(rel))
    records: list[dict[str, Any]] = []

    def _make_rec(idx: int, obj: dict[str, Any]) -> dict[str, Any]:
        rid = str(obj.get("record_id") or obj.get("paper_id") or obj.get("id") or f"{path.stem}#{idx}").strip()
        title = str(obj.get("title") or obj.get("paper_title") or obj.get("name") or "").strip()
        doi_raw = str(obj.get("doi") or "").strip()
        if not doi_raw:
            m = DOI_RE.search(json.dumps(obj, ensure_ascii=False))
            doi_raw = m.group(1) if m else ""
        arx_raw = str(obj.get("arxiv_id") or obj.get("arxiv") or "").strip()
        if not arx_raw:
            m = ARXIV_RE.search(json.dumps(obj, ensure_ascii=False))
            arx_raw = m.group(1) if m else ""
        year = str(obj.get("year") or obj.get("pub_year") or obj.get("date") or "").strip()[:10]
        abstract = str(obj.get("abstract") or obj.get("snippet") or obj.get("summary") or obj.get("opinion") or "").strip()[:500]
        fix = is_fixture or bool(obj.get("is_fixture")) or bool(FIXTURE_HINT_RE.search(json.dumps(obj, ensure_ascii=False)[:300]))
        ck = _canonical_key(doi_raw, arx_raw, title, f"{rel}#{idx}")
        return {
            "record_id": rid,
            "source_rel": rel,
            "title": title or path.stem,
            "doi": doi_raw,
            "arxiv_id": arx_raw,
            "year": year,
            "canonical_key": ck,
            "is_synthetic_fixture": fix,
            "excerpt": abstract,
        }

    if ext == ".csv" or ext == ".tsv":
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        if rows and any(k and k.lower() in {"title", "paper_title", "doi", "record_id", "paper_id", "abstract"} for k in rows[0].keys()):
            for i, row in enumerate(rows, 1):
                clean_row = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
                records.append(_make_rec(i, clean_row))
            return records

    if ext == ".jsonl":
        for i, line in enumerate(raw_text.splitlines(), 1):
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    records.append(_make_rec(i, obj))
            except Exception:
                pass
        if records:
            return records

    if ext == ".json":
        try:
            obj = json.loads(raw_text)
            items = None
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                items = obj
            elif isinstance(obj, dict):
                for k in ("records", "papers", "items", "results", "entries", "documents", "candidates"):
                    if isinstance(obj.get(k), list) and obj[k] and isinstance(obj[k][0], dict):
                        items = obj[k]
                        break
            if items is not None:
                for i, it in enumerate(items, 1):
                    if isinstance(it, dict):
                        records.append(_make_rec(i, it))
                return records
        except Exception:
            pass

    if ext == ".bib":
        entries = re.split(r"(?=@\w+\s*\{)", raw_text)
        idx = 0
        for ent in entries:
            m_head = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", ent.strip())
            if not m_head:
                continue
            idx += 1
            citekey = m_head.group(1)
            t_m = re.search(r"\btitle\s*=\s*[\{\"](.+?)[\}\"]\s*(?:,|\n|\})", ent, re.I | re.S)
            d_m = re.search(r"\bdoi\s*=\s*[\{\"](.+?)[\}\"]\s*(?:,|\n|\})", ent, re.I)
            y_m = re.search(r"\byear\s*=\s*[\{\"]?(\d{4})[\}\"]?", ent, re.I)
            records.append(_make_rec(idx, {
                "record_id": citekey,
                "title": re.sub(r"\s+", " ", t_m.group(1)).strip() if t_m else citekey,
                "doi": d_m.group(1).strip() if d_m else "",
                "year": y_m.group(1) if y_m else "",
                "abstract": ent.strip()[:400],
            }))
        if records:
            return records

    # Fallback: treat the document itself as 1 bibliographic/evidence record
    first_line = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines() if ln.strip()), path.stem)
    doi_m = DOI_RE.search(raw_text[:4000])
    arx_m = ARXIV_RE.search(raw_text[:4000])
    yr_m = YEAR_RE.search(raw_text[:2000])
    records.append({
        "record_id": path.stem,
        "source_rel": rel,
        "title": first_line[:180],
        "doi": doi_m.group(1) if doi_m else "",
        "arxiv_id": arx_m.group(1) if arx_m else "",
        "year": yr_m.group(1) if yr_m else "",
        "canonical_key": _canonical_key(doi_m.group(1) if doi_m else "", arx_m.group(1) if arx_m else "", first_line, rel),
        "is_synthetic_fixture": is_fixture or bool(FIXTURE_HINT_RE.search(raw_text[:400])),
        "excerpt": re.sub(r"\s+", " ", raw_text[:420]).strip(),
    })
    return records


def _compute_kahn_dag(sub_questions: list[dict[str, Any]]) -> tuple[list[list[str]], list[str]]:
    """Run deterministic Kahn topological sort over sub_questions[].depends_on[]."""
    ids = [str(sq.get("subq_id") or "").strip() for sq in sub_questions if isinstance(sq, dict) and str(sq.get("subq_id") or "").strip()]
    id_set = set(ids)
    indeg: dict[str, int] = {sid: 0 for sid in ids}
    adj: dict[str, list[str]] = {sid: [] for sid in ids}
    errors: list[str] = []

    for sq in sub_questions:
        if not isinstance(sq, dict):
            continue
        sid = str(sq.get("subq_id") or "").strip()
        if not sid:
            continue
        for dep in sq.get("depends_on") or []:
            d = str(dep).strip()
            if not d:
                continue
            if d not in id_set:
                errors.append(f"subq {sid!r} depends on unknown subq_id {d!r}")
                continue
            if d == sid:
                errors.append(f"subq {sid!r} has self-dependency cycle")
                continue
            adj[d].append(sid)
            indeg[sid] += 1

    stages: list[list[str]] = []
    ready = sorted(sid for sid, deg in indeg.items() if deg == 0)
    visited = 0
    while ready:
        stages.append(ready)
        visited += len(ready)
        nxt: list[str] = []
        for u in ready:
            for v in adj[u]:
                indeg[v] -= 1
                if indeg[v] == 0:
                    nxt.append(v)
        ready = sorted(nxt)

    if visited < len(ids):
        cyc = sorted(sid for sid, deg in indeg.items() if deg > 0)
        errors.append(f"dependency cycle detected involving sub_questions: {cyc}")
    return stages, errors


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
    all_records: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if err:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
                all_records.extend(_extract_records_from_file(p, rel, txt))
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
                all_records.extend(_extract_records_from_file(p, rel, txt))
        else:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    # Deduplicate cluster assignment across extracted records
    ck_map: dict[str, list[int]] = collections.defaultdict(list)
    for idx, r in enumerate(all_records):
        ck_map[r["canonical_key"]].append(idx)
    dup_clusters: list[dict[str, Any]] = []
    d_idx = 0
    for ck, idxs in sorted(ck_map.items()):
        if len(idxs) > 1:
            d_idx += 1
            gid = f"DUP_{d_idx:02d}"
            for i in idxs:
                all_records[i]["duplicate_group"] = gid
            dup_clusters.append({
                "duplicate_group": gid,
                "canonical_key": ck,
                "record_ids": [all_records[i]["record_id"] for i in idxs],
                "sources": sorted({all_records[i]["source_rel"] for i in idxs}),
            })
        else:
            all_records[idxs[0]]["duplicate_group"] = ""

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "records_count": len(all_records),
        "duplicate_clusters_count": len(dup_clusters),
        "inventory": inventory,
        "records": all_records,
        "duplicate_clusters": dup_clusters,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # Emit 100% records-inventory.csv
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["record_id", "source_rel", "title", "doi", "arxiv_id", "year", "canonical_key", "duplicate_group", "is_synthetic_fixture"])
    w.writeheader()
    for r in all_records:
        w.writerow({k: r.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "records-inventory.csv", buf.getvalue())

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Research-Question-Driven Retrieval Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Extracted Records**: `{len(all_records)}` | **Duplicate Clusters**: `{len(dup_clusters)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Research Questions",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])
    if dup_clusters:
        digest.extend(["## Auto-Detected Duplicate Clusters", "```json", json.dumps(dup_clusters, ensure_ascii=False, indent=2)[:2500], "```", ""])
    fixture_recs = [r["record_id"] for r in all_records if r.get("is_synthetic_fixture")]
    if fixture_recs:
        digest.append(f"- **Explicitly Labelled Input Fixtures Detected**: `{fixture_recs[:30]}` (treat as input fixtures, not ground-truth answers)\n")

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## All-Record Screening Snapshot\n")
    for r in all_records:
        line = f"- `{r['record_id']}` (`{r['source_rel']}` | key=`{r['canonical_key']}` | dup=`{r['duplicate_group'] or '-'}` | fix=`{r['is_synthetic_fixture']}`): **{r['title'][:110]}** — {r['excerpt'][:140]}"
        if cur_len + len(line) + 1 <= budget - 8000:
            digest.append(line)
            cur_len += len(line) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(450, (budget - cur_len - 1000) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Finite local input snapshot only; no live database search, global recall, or fabricated human review is claimed.",
        "executive_summary": "",
        "sub_questions": [
            {
                "subq_id": "SQ1",
                "question": "Primary sub-question decomposed from the research question.",
                "depends_on": [],
                "facets": {
                    "object": "",
                    "mechanism": "",
                    "method": "",
                    "time_range": "",
                    "comparator": "",
                    "evidence_req": "",
                },
                "term_expansion": {
                    "canonical_terms": [],
                    "synonyms_or_abbreviations": [],
                    "bilingual_or_variants": [],
                    "divergence_guard": "Restrict expansions to the target domain and evidence requirement.",
                },
            }
        ],
        "search_rounds": [
            {
                "round_id": 1,
                "subq_ids": ["SQ1"],
                "query_terms": [],
                "hits_found": 0,
                "new_unique_hits": 0,
                "gap_or_adjustment": "Initial screening round over finite local snapshot.",
            }
        ],
        "screening_decisions": [
            {
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "decision": "included",
                "matched_subq_ids": ["SQ1"],
                "rationale": "",
            }
            for r in all_records
        ],
        "subquestion_evidence": [],
        "conflicts_and_duplicates": [],
        "stopping_decision": {
            "criterion": "snapshot_exhausted",
            "justification": "All records in the finite local snapshot were screened across planned sub-question stages.",
            "remaining_gaps": [],
        },
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Finite local snapshot only; no live external database or global recall is claimed."],
        "change_log": ["Indexed all local inputs, computed duplicate clusters, and initialized RQ plan starter."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "rq-plan.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(all_records)} records, {len(dup_clusters)} duplicate clusters). Awaiting RQ decomposition, DAG plan, and screening build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; final RQ retrieval plan not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | records={len(all_records)} | dup_clusters={len(dup_clusters)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_search_plan_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for research-question-driven retrieval outputs.

Usage:
  python3 verify_search_plan.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify Kahn query DAG acyclicity, 100pct screening ledger, and input immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    dag = json.loads((od / "query-plan-dag.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    if dag.get("dag_errors"):
        errors.append(f"DAG errors: {dag['dag_errors']}")
    if not dag.get("execution_stages"):
        errors.append("execution_stages is empty")
    if not (dag.get("stopping_decision") or {}).get("criterion"):
        errors.append("Missing stopping_decision.criterion")

    ledger_p = od / "screening-ledger.csv"
    with ledger_p.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) < int(ops.get("records_total", 0)):
        errors.append(f"Screening ledger incomplete: {len(rows)} < {ops.get('records_total')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_SEARCH_PLAN | stages={len(dag.get('execution_stages') or [])} | screened={len(rows)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_search_plan.py", script)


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

    # 1. RQ decomposition & term expansion
    sub_qs = list(spec.get("sub_questions") or [])
    decomp_issues = 0
    if not sub_qs:
        decomp_issues += 1
        warnings.append("[decomposition] sub_questions[] is empty")
    for sq in sub_qs:
        if not isinstance(sq, dict) or not str(sq.get("subq_id") or "").strip() or not str(sq.get("question") or "").strip():
            decomp_issues += 1
            warnings.append("[decomposition] sub_question missing subq_id or question")
            continue
        te = sq.get("term_expansion") or {}
        if not (te.get("canonical_terms") or []):
            decomp_issues += 1
            warnings.append(f"[decomposition:{sq.get('subq_id')}] missing term_expansion.canonical_terms[]")

    # 2. Kahn DAG scheduling
    stages, dag_errors = _compute_kahn_dag(sub_qs)
    for de in dag_errors:
        warnings.append(f"[query_dag] {de}")

    # 3. 100% all-record screening disposition accounting
    decisions = list(spec.get("screening_decisions") or [])
    dec_by_rid: dict[str, dict[str, Any]] = {}
    dec_by_rel: dict[str, dict[str, Any]] = {}
    screen_issues = 0
    for d in decisions:
        if not isinstance(d, dict):
            continue
        disp = str(d.get("decision") or "").strip().lower()
        if disp not in VALID_DISPOSITIONS:
            screen_issues += 1
            warnings.append(f"[screening:{d.get('record_id')}] invalid decision {disp!r}; expected one of {sorted(VALID_DISPOSITIONS)}")
        if not str(d.get("rationale") or "").strip():
            screen_issues += 1
            warnings.append(f"[screening:{d.get('record_id')}] missing screening rationale")
        if d.get("record_id"):
            dec_by_rid[str(d["record_id"])] = d
        if d.get("source_rel"):
            dec_by_rel[str(d["source_rel"])] = d

    indexed_records = list(m_index.get("records") or [])
    rel_counts = collections.Counter(r["source_rel"] for r in indexed_records)
    unscreened: list[str] = []
    ledger_rows: list[dict[str, Any]] = []
    for r in indexed_records:
        d = dec_by_rid.get(r["record_id"])
        if d is None and rel_counts[r["source_rel"]] == 1:
            d = dec_by_rel.get(r["source_rel"])
        if d is None:
            unscreened.append(r["record_id"])
            ledger_rows.append({
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "canonical_key": r["canonical_key"],
                "duplicate_group": r.get("duplicate_group", ""),
                "is_synthetic_fixture": str(r.get("is_synthetic_fixture", False)),
                "decision": "UNSCREENED",
                "matched_subq_ids": "",
                "rationale": "",
            })
        else:
            ledger_rows.append({
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "canonical_key": r["canonical_key"],
                "duplicate_group": r.get("duplicate_group", ""),
                "is_synthetic_fixture": str(r.get("is_synthetic_fixture", False)),
                "decision": str(d.get("decision") or ""),
                "matched_subq_ids": ";".join(str(x) for x in (d.get("matched_subq_ids") or [])),
                "rationale": str(d.get("rationale") or ""),
            })
    if unscreened:
        screen_issues += len(unscreened)
        warnings.append(f"[screening] {len(unscreened)} record(s) missing explicit disposition: {unscreened[:10]}")

    # 4. Multi-round iteration trace
    rounds = list(spec.get("search_rounds") or [])
    round_issues = 0
    if not rounds:
        round_issues += 1
        warnings.append("[rounds] search_rounds[] is empty")
    prev_rid = 0
    for rd in rounds:
        if not isinstance(rd, dict):
            continue
        rn = int(rd.get("round_id", 0))
        if rn <= prev_rid:
            round_issues += 1
            warnings.append(f"[rounds] non-monotonic round_id {rn} after {prev_rid}")
        prev_rid = rn
        if not (rd.get("query_terms") or []):
            round_issues += 1
            warnings.append(f"[rounds:R{rn}] missing query_terms[]")

    # 5. Explicit stopping rule
    stop_dec = spec.get("stopping_decision") if isinstance(spec.get("stopping_decision"), dict) else {}
    stop_crit = str(stop_dec.get("criterion") or "").strip().lower()
    stop_just = str(stop_dec.get("justification") or "").strip()
    stop_issues = 0
    if stop_crit not in VALID_STOP_CRITERIA or not stop_just:
        stop_issues += 1
        warnings.append(f"[stopping_rule] invalid criterion {stop_crit!r} or empty justification")

    # 6. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, list(m_index.get("inventory") or []))
    evidence_items = list(spec.get("subquestion_evidence") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in evidence_items:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        src_txt = source_texts.get(srel, "")
        if not src_txt:
            ground_issues += 1
            warnings.append(f"[grounding:{ev.get('subq_id')}] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, src_txt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding:{ev.get('subq_id')}] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 7. Duplicate & conflict integrity
    dup_clusters = list(m_index.get("duplicate_clusters") or [])
    dup_issues = 0
    for dc in dup_clusters:
        rids = dc.get("record_ids") or []
        disps = [str((dec_by_rid.get(rid) or {}).get("decision") or "").lower() for rid in rids]
        if len(rids) > 1 and disps.count("included") > 1:
            dup_issues += 1
            warnings.append(f"[duplicates:{dc['duplicate_group']}] multiple copies marked 'included' without duplicate_merged: {rids}")

    # 8. Scope overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{stop_just}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated scope overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["rq_decomposition_structured"] = "PASS" if decomp_issues == 0 else "WARN"
    checks["query_dag_acyclic_and_staged"] = "PASS" if not dag_errors else "WARN"
    checks["all_record_screening_100pct"] = "PASS" if screen_issues == 0 else "WARN"
    checks["multi_round_iteration_trace"] = "PASS" if round_issues == 0 else "WARN"
    checks["explicit_stopping_rule"] = "PASS" if stop_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["duplicate_cluster_integrity"] = "PASS" if dup_issues == 0 else "WARN"
    checks["no_scope_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Write pure-backend audit artifacts
    lbuf = io.StringIO()
    lw = csv.DictWriter(lbuf, fieldnames=["record_id", "source_rel", "canonical_key", "duplicate_group", "is_synthetic_fixture", "decision", "matched_subq_ids", "rationale"])
    lw.writeheader()
    lw.writerows(ledger_rows)
    write_text_lf(output_dir / "screening-ledger.csv", lbuf.getvalue())

    dag_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "execution_stages": [{"stage": i, "parallel_subq_ids": st} for i, st in enumerate(stages)],
        "dag_errors": dag_errors,
        "sub_questions": sub_qs,
        "search_rounds": rounds,
        "stopping_decision": stop_dec,
    }
    write_json_lf(output_dir / "query-plan-dag.json", dag_obj)

    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "records_total": len(indexed_records),
        "duplicate_clusters": dup_clusters,
        "rounds_executed": len(rounds),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_search_plan_py(output_dir)

    inc_n = sum(1 for r in ledger_rows if r["decision"] == "included")
    exc_n = sum(1 for r in ledger_rows if r["decision"] == "excluded")
    dup_n = sum(1 for r in ledger_rows if r["decision"] == "duplicate_merged")
    cnf_n = sum(1 for r in ledger_rows if r["decision"] == "conflict_flagged")

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Decomposed research question into {len(sub_qs)} structured sub-questions across {len(stages)} Kahn DAG stage(s), "
        f"screened all {len(indexed_records)} snapshot records (included={inc_n}, excluded={exc_n}, duplicate_merged={dup_n}, conflict_flagged={cnf_n}), "
        f"and converged under stopping criterion '{stop_crit}'."
    )).strip()

    rep = [
        f"# Research-Question-Driven Retrieval Report — `{cid}`",
        "",
        f"- **Sub-Questions**: `{len(sub_qs)}` | **DAG Stages**: `{len(stages)}` | **Rounds**: `{len(rounds)}` | **Screened**: `{len(indexed_records)}` (inc={inc_n}, exc={exc_n}, dup={dup_n}, conflict={cnf_n})",
        f"- **Stopping Criterion**: `{stop_crit}` — {stop_just}",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Query Plan DAG Stages",
        "",
    ]
    for i, st in enumerate(stages):
        rep.append(f"- **Stage {i}** (`parallel` if len>1 else `prerequisite`): `{st}`")
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Retrieval & Synthesis Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "search-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "search-report.md",
        "screening-ledger.csv",
        "query-plan-dag.json",
        "operations-log.json",
        "verify_search_plan.py",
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
        "sub_questions": sub_qs,
        "execution_stages": dag_obj["execution_stages"],
        "search_rounds": rounds,
        "screening_decisions": decisions,
        "subquestion_evidence": evidence_items,
        "conflicts_and_duplicates": list(spec.get("conflicts_and_duplicates") or dup_clusters),
        "stopping_decision": stop_dec,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "records_screened": len(indexed_records),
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
        "records_screened": len(indexed_records),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | subq={len(sub_qs)} | stages={len(stages)} | screened={len(indexed_records)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Research-Question-Driven Retrieval, DAG Planning & Screening Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory all local records, cluster duplicates, dump 32 KB digest and RQ starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Validate RQ decomposition, Kahn DAG, all-record screening, stopping rule, and quote grounding.")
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
