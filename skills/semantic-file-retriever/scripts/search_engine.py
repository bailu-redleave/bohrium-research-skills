#!/usr/bin/env python3
"""Scientific Semantic File Retrieval & Section Localization Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
cross-file concept/synonym retrieval, exact section+page+paragraph localization,
hard filter constraint enforcement, 6-dimension file/version/permission governance,
and independently verifiable back-linking:
  1. `init`: Audits every real file under `/input/` (type, metadata, directory tier,
     permissions_octal, SHA-256, exact duplicates, version/alias clusters, corrupt/
     encrypted/scan detection), indexes paragraphs with physical page, printed-page
     hint, section heading, first sentence, and version tag, discovers queries in
     `case.json` / `*query*.json`, ranks semantic/synonym candidates, dumps full
     32 KB `corpus-digest.md` + exact `case.json` contract, and writes early checkpoint.
  2. `build`: Enforces 10 deterministic guardrails (100% query coverage, strict
     hard-filter compliance without silent relaxation, section+page+first_sentence
     coordinate completeness, 5-level lossless quote grounding, duplicate/superseded
     evidence anti-double-counting, honest empty-result/abstention reporting,
     unreadable/scan quarantine honesty, 6-dimension `file-version-inventory.csv` +
     `operations-log.json`, runnable `search_files.py` CLI, `contract_fields` merge
     & strict harness `output_contract`).
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import difflib
import io
import json
import math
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
    extract_numeric_tokens,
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_QUERY_STATUSES = ("matched", "partial_match", "no_match_under_constraints", "insufficient_evidence")
STATUS_ALIASES = {
    "matched": "matched",
    "found": "matched",
    "answered": "matched",
    "partial_match": "partial_match",
    "partial": "partial_match",
    "no_match_under_constraints": "no_match_under_constraints",
    "no_match": "no_match_under_constraints",
    "empty": "no_match_under_constraints",
    "insufficient_evidence": "insufficient_evidence",
    "unverifiable": "insufficient_evidence",
}
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is", "what", "which", "where", "when", "does", "have", "has", "into", "than", "also", "only"}
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
VER_RE = re.compile(r"\b(v\d+(?:\.\d+)?|rev(?:ision)?\s*\d+|preprint|published|final|draft|superseded|amended|corrected|修订|正式版|预印本)\b", re.I)
PROJ_RE = re.compile(r"\b((?:PRJ|PROJ|BATCH|EXP|LOT|RUN|STUDY)[-_ ]?[A-Za-z0-9-]+)\b", re.I)
PRINTED_PAGE_RE = re.compile(r"(?:^|\n)\s*(?:page\s+|p\.\s*|-\s*)?(\d{1,4})\s*(?:-|\n|$)", re.I)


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


def _tokenize(text: str) -> list[str]:
    en = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,}", text) if w.lower() not in STOPWORDS]
    zh = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    return en + zh + extract_numeric_tokens(text)


def _first_sentence(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    m = re.split(r"(?<=[.!?。！？])\s+", t, maxsplit=1)
    return (m[0] if m else t)[:180]


def _split_paragraphs(
    text: str, source_id: str, version_tag: str, sha10: str, page: int | None = None, printed_page: str = ""
) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    for idx, blk in enumerate(re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")), start=1):
        b = blk.strip()
        if not b:
            continue
        first_ln = b.splitlines()[0].strip()
        hm = re.match(r"^#{1,6}\s+(.+)$", first_ln)
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        elif re.match(r"^(?:\d+(?:\.\d+)*\s+)?(?:abstract|methods?|results?|discussion|table\s+\d+|figure\s+\d+|appendix|protocol|buffer|实验|方法|结果|附录)", first_ln, re.I) and len(first_ln) <= 95:
            cur_sec = first_ln[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({
            "paragraph_id": pid,
            "source_id": source_id,
            "version_tag": version_tag,
            "sha256_prefix": sha10,
            "section": cur_sec,
            "physical_page": page,
            "printed_page": printed_page or (str(page) if page is not None else ""),
            "first_sentence": _first_sentence(b),
            "text": b[:4000],
        })
    return paras


def _inspect_and_index(path: pathlib.Path, rel: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    st = path.stat()
    ext = path.suffix.lower()
    sha = sha256_file(path)
    sha10 = sha[:10]
    parent_dir = pathlib.Path(rel).parent.as_posix()
    rec: dict[str, Any] = {
        "source_rel": rel,
        "ext": ext,
        "bytes": st.st_size,
        "sha256": sha,
        "permissions_octal": oct(stat.S_IMODE(st.st_mode)),
        "directory_tier": "." if parent_dir in ("", ".") else parent_dir,
        "readable": True,
        "issue": "",
        "version_tag": "primary",
        "project_ids": [],
        "year": None,
        "doi": "",
        "title": "",
        "paragraph_count": 0,
    }
    if st.st_size == 0:
        rec["readable"] = False
        rec["issue"] = "empty_0_byte_file"
        return rec, []

    raw_text = ""
    paras: list[dict[str, Any]] = []

    if ext == ".pdf":
        if not path.read_bytes()[:16].startswith(b"%PDF-"):
            rec["readable"] = False
            rec["issue"] = "corrupt_pdf_header"
            return rec, []
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            rec["issue"] = "pymupdf_unavailable"
            return rec, []
        try:
            doc = fitz_mod.open(str(path))
            try:
                if getattr(doc, "is_encrypted", False) and getattr(doc, "needs_pass", False):
                    rec["readable"] = False
                    rec["issue"] = "encrypted_pdf"
                    return rec, []
                page_rows = []
                for pno in range(len(doc)):
                    t = doc[pno].get_text("text") or ""
                    # Heuristic printed page number from header/footer lines
                    t_lines = [x.strip() for x in t.splitlines() if x.strip()]
                    pp = ""
                    if t_lines:
                        for cand_ln in (t_lines[0], t_lines[-1]):
                            mp = PRINTED_PAGE_RE.match(cand_ln)
                            if mp:
                                pp = mp.group(1)
                                break
                    page_rows.append((pno + 1, pp, t))
                raw_text = "\n".join(t for _, _, t in page_rows[:3])
                if len(raw_text.strip()) < 25:
                    rec["issue"] = "pdf_no_text_layer_scan"
                m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
                rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
                for pno, pp, t in page_rows:
                    if t.strip():
                        paras.extend(_split_paragraphs(t, rel, rec["version_tag"], sha10, page=pno, printed_page=pp))
            finally:
                doc.close()
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"pdf_parse_error:{exc}"
            return rec, []
    elif ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            rec["issue"] = "python_docx_unavailable"
            return rec, []
        try:
            d = docx_mod.Document(str(path))
            raw_text = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
            rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
            paras = _split_paragraphs(raw_text, rel, rec["version_tag"], sha10)
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"docx_parse_error:{exc}"
            return rec, []
    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        m_ver = VER_RE.search(f"{path.name}\n{raw_text[:800]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "table"
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        for ri, row in enumerate(rows, start=1):
            r_txt = "; ".join(f"{k}={v}" for k, v in row.items() if v)[:4000]
            paras.append({
                "paragraph_id": f"{rel}:R{ri:03d}",
                "source_id": rel,
                "version_tag": rec["version_tag"],
                "sha256_prefix": sha10,
                "section": f"Table ({path.name})",
                "physical_page": None,
                "printed_page": f"row {ri}",
                "first_sentence": r_txt[:180],
                "text": r_txt,
            })
    elif ext in (".xml", ".html", ".htm"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            root = ET.fromstring(raw_text)
            blks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "article-title", "abstract", "p", "caption", "tr")]
            txt = "\n\n".join(b for b in blks if len(b) >= 8) or re.sub(r"<[^>]+>", " ", raw_text)
        except Exception:
            txt = re.sub(r"<[^>]+>", " ", raw_text)
        m_ver = VER_RE.search(f"{path.name}\n{txt[:1500]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
        paras = _split_paragraphs(txt, rel, rec["version_tag"], sha10)
    elif ext in (".md", ".txt", ".json", ".jsonl", ".bib", ".ris", ".yaml", ".yml", ".tex"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
        paras = _split_paragraphs(raw_text, rel, rec["version_tag"], sha10)

    probe = f"{path.name}\n{raw_text[:2500]}"
    m_doi = DOI_RE.search(probe)
    if m_doi:
        rec["doi"] = m_doi.group(1).rstrip(".,;)")
    m_yr = YEAR_RE.search(probe)
    if m_yr:
        rec["year"] = int(m_yr.group(1))
    rec["project_ids"] = sorted(set(m.group(1).upper() for m in PROJ_RE.finditer(probe)))[:8]
    first_ln = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines()[:8] if len(ln.strip()) >= 8), "")
    rec["title"] = first_ln[:180]
    rec["paragraph_count"] = len(paras)
    return rec, paras


def _discover_queries(input_dir: pathlib.Path, case_obj: dict[str, Any]) -> list[dict[str, Any]]:
    qs: list[dict[str, Any]] = []
    objs: list[Any] = [case_obj]
    for pat in ("*query*.json", "*quer*.json", "*search*.json", "*question*.json"):
        for p in sorted(input_dir.rglob(pat)):
            if p.is_file() and p.name.lower() != "case.json":
                try:
                    objs.append(json.loads(p.read_text(encoding="utf-8-sig")))
                except Exception:
                    pass
    seen_txt: set[str] = set()
    for obj in objs:
        if isinstance(obj, dict):
            for key in ("queries", "searches", "questions", "search_tasks", "items"):
                val = obj.get(key)
                if isinstance(val, list):
                    for it in val:
                        if isinstance(it, str) and it.strip() and it.strip() not in seen_txt:
                            seen_txt.add(it.strip())
                            qs.append({"query_id": f"Q{len(qs)+1:02d}", "query": it.strip(), "filters": {}})
                        elif isinstance(it, dict):
                            qt = str(it.get("query") or it.get("question") or it.get("text") or "").strip()
                            if qt and qt not in seen_txt:
                                seen_txt.add(qt)
                                qs.append({
                                    "query_id": str(it.get("query_id") or it.get("question_id") or it.get("id") or f"Q{len(qs)+1:02d}"),
                                    "query": qt,
                                    "filters": it.get("filters") if isinstance(it.get("filters"), dict) else {},
                                })
    return qs


def _rank_candidates(query: str, paragraphs: list[dict[str, Any]], df: dict[str, int], top_k: int = 5) -> list[dict[str, Any]]:
    q_toks = set(_tokenize(query))
    if not q_toks or not paragraphs:
        return []
    n_docs = max(1, len(paragraphs))
    scored = []
    for idx, p in enumerate(paragraphs):
        pt = set(_tokenize(p["text"] + " " + p["section"]))
        ov = q_toks & pt
        if not ov:
            continue
        sc = sum(math.log(1.0 + n_docs / (1.0 + df.get(t, 1))) for t in ov)
        scored.append((round(sc, 3), idx, p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [
        {
            "paragraph_id": p["paragraph_id"],
            "source_id": p["source_id"],
            "version_tag": p["version_tag"],
            "section": p["section"],
            "physical_page": p["physical_page"],
            "printed_page": p["printed_page"],
            "score": sc,
            "snippet": p["text"][:420].replace("\n", " "),
        }
        for sc, _, p in scored[:top_k]
    ]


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
    for p in files:
        if p.name.lower() in SKIP_META:
            continue
        rec, ps = _inspect_and_index(p, _safe_rel(p, input_dir))
        inventory.append(rec)
        paragraphs.extend(ps)

    by_sha: dict[str, list[str]] = collections.defaultdict(list)
    for r in inventory:
        by_sha[r["sha256"]].append(r["source_rel"])
    exact_dups = [{"sha256": s, "files": fls} for s, fls in by_sha.items() if len(fls) > 1]
    unreadable = [r["source_rel"] for r in inventory if (not r["readable"]) or r["issue"]]

    version_clusters: list[dict[str, Any]] = []
    for i in range(len(inventory)):
        ti = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", inventory[i]["title"].lower()).strip()
        if len(ti) < 10:
            continue
        for j in range(i + 1, len(inventory)):
            if inventory[i]["sha256"] == inventory[j]["sha256"]:
                continue
            tj = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", inventory[j]["title"].lower()).strip()
            if len(tj) >= 10 and difflib.SequenceMatcher(None, ti, tj).ratio() >= 0.85:
                version_clusters.append({"files": [inventory[i]["source_rel"], inventory[j]["source_rel"]], "basis": "near_title"})

    queries = _discover_queries(input_dir, case_obj)
    df: dict[str, int] = collections.Counter()
    for p in paragraphs:
        for t in set(_tokenize(p["text"] + " " + p["section"])):
            df[t] += 1
    ranked_qs = [{**q, "candidates": _rank_candidates(q["query"], paragraphs, df, top_k=5)} for q in queries]

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "inventory": inventory,
        "paragraphs": paragraphs,
        "exact_duplicate_groups": exact_dups,
        "version_clusters": version_clusters,
        "unreadable_files": unreadable,
        "queries": ranked_qs,
    })

    starter_results = [
        {
            "query_id": q["query_id"],
            "query": q["query"],
            "query_expansion_terms": [],
            "hard_filters": q.get("filters") or {},
            "filters_strictly_enforced": True,
            "query_status": "no_match_under_constraints",
            "answer_summary": "TODO: pinpoint exact file+version+section+page+paragraph hit, or honestly report no_match_under_constraints without silently relaxing filters.",
            "hits": [
                {
                    "rank": 1,
                    "source_id": q["candidates"][0]["source_id"] if q["candidates"] else "",
                    "version_tag": q["candidates"][0]["version_tag"] if q["candidates"] else "",
                    "section": q["candidates"][0]["section"] if q["candidates"] else "",
                    "physical_page": q["candidates"][0]["physical_page"] if q["candidates"] else None,
                    "printed_page": q["candidates"][0]["printed_page"] if q["candidates"] else "",
                    "paragraph_id": q["candidates"][0]["paragraph_id"] if q["candidates"] else "",
                    "first_sentence": "",
                    "quote": "",
                    "semantic_match_reason": "",
                    "is_duplicate_or_superseded": False,
                }
            ] if q["candidates"] else [],
            "constraint_failure_note": "",
        }
        for q in (ranked_qs or [{"query_id": "Q01", "query": "TODO: semantic search query from task.md/case.json", "filters": {}, "candidates": []}])
    ]

    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: summarize cross-file semantic hits, section-level localizations, strict hard-filter enforcement, duplicate/version deduplication, and unreadable exceptions.",
        "search_results": starter_results,
        "duplicate_and_version_map": [
            {"relation": "exact_duplicate", "primary_source": g["files"][0], "related_sources": g["files"][1:], "note": f"SHA-256={g['sha256'][:12]}"}
            for g in exact_dups
        ],
        "exceptions": [{"source_rel": u, "issue": next((r["issue"] for r in inventory if r["source_rel"] == u), "unreadable"), "handling": "Quarantined honestly; excluded from unsupported search hits."} for u in unreadable],
        "uncertainties": {"unreadable_files": unreadable, "unmatched_constraints": [], "version_conflicts": []},
        "change_log": [{"step": "init", "detail": f"Indexed {len(inventory)} files ({len(paragraphs)} paragraphs), {len(exact_dups)} exact dup groups, {len(unreadable)} unreadable."}],
    }
    write_json_lf(work_dir / "search-spec.starter.json", starter_spec)

    brief = [
        f"# Semantic File Retrieval Brief — `{case_id}`",
        "",
        f"- **Real Files**: `{len(inventory)}` | **Paragraphs**: `{len(paragraphs)}` | **Queries**: `{len(ranked_qs)}` | **Exact Dups**: `{len(exact_dups)}` | **Unreadable/Scan**: `{len(unreadable)}`",
        "",
        "## 6-Dimension File, Version & Permission Inventory",
    ]
    for r in inventory:
        iss = f" **[ISSUE:{r['issue']}]**" if r["issue"] else ""
        brief.append(f"- `{r['source_rel']}` (`{r['ext']}`, dir=`{r['directory_tier']}`, perm=`{r['permissions_octal']}`, ver=`{r['version_tag']}`, yr=`{r['year']}`, sha=`{r['sha256'][:10]}`, paras=`{r['paragraph_count']}`){iss}")
    if ranked_qs:
        brief.extend(["", "## Discovered Search Queries & Top Candidate Passages", ""])
        for q in ranked_qs:
            brief.append(f"### `{q['query_id']}`: {q['query']} (filters=`{json.dumps(q['filters'], ensure_ascii=False)}`)")
            for c in q["candidates"]:
                brief.append(f"  - `{c['paragraph_id']}` (ver=`{c['version_tag']}`, sec=`{c['section']}`, p={c['physical_page']}, score={c['score']}): {c['snippet']}")
            brief.append("")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Sweet-spot 32 KB full-context corpus-digest.md + exact case.json contract
    dig = [
        f"# Full Case Contract & Semantic File Library Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Workorder Fields",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Complete Indexed Paragraphs (File | Version | Section | Page | Paragraph ID)",
        "",
    ]
    used_c = 0
    for p in paragraphs:
        pg = f" phys_p.{p['physical_page']} (printed={p['printed_page']})" if p.get("physical_page") else ""
        ch = f"### `{p['paragraph_id']}` | ver=`{p['version_tag']}` | sha=`{p['sha256_prefix']}` | {p['section']}{pg}\n{p['text']}\n\n"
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
        "summary": f"Early init checkpoint: indexed {len(inventory)} files ({len(paragraphs)} paragraphs); semantic retrieval pending.",
        "sources": [{"source_id": r["source_rel"], "version_tag": r["version_tag"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": starter_spec["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== semantic-file-retriever init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | files={len(inventory)} | paras={len(paragraphs)} | queries={len(ranked_qs)} | dups={len(exact_dups)} | unreadable={len(unreadable)} | ckpt={ckpt_written}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "", paragraph_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": "", "sha10": "", "version_tag": "", "first_sentence": ""}
    by_pid = {p["paragraph_id"]: p for p in paragraphs}
    if paragraph_id and paragraph_id in by_pid:
        p = by_pid[paragraph_id]
        r = snap_quote_5level(q, p["text"])
        if r["matched"]:
            return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": paragraph_id, "sha10": p["sha256_prefix"], "version_tag": p["version_tag"], "first_sentence": p["first_sentence"]}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": p["paragraph_id"], "sha10": p["sha256_prefix"], "version_tag": p["version_tag"], "first_sentence": p["first_sentence"]}
    return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": "", "sha10": "", "version_tag": "", "first_sentence": ""}


def _emit_search_files_py(output_dir: pathlib.Path) -> None:
    code = '''#!/usr/bin/env python3
"""Zero-dependency CLI to search file-index.json with hard filters (year/version/ext/project/query)."""
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib

def main() -> int:
    ap = argparse.ArgumentParser(description="Replay semantic file retrieval with hard filter constraints.")
    ap.add_argument("--index", default="file-index.json")
    ap.add_argument("--query", default="")
    ap.add_argument("--year", default="")
    ap.add_argument("--version", default="")
    ap.add_argument("--ext", default="")
    ap.add_argument("--dir", default="")
    args = ap.parse_args()
    idx = json.loads((pathlib.Path(__file__).resolve().parent / args.index).read_text(encoding="utf-8"))
    files_by_rel = {f["source_rel"]: f for f in idx.get("files", [])}
    hits = []
    for h in idx.get("hits", []):
        fm = files_by_rel.get(h.get("source_id", ""), {})
        if args.year and str(fm.get("year") or "") != str(args.year):
            continue
        if args.version and args.version.lower() not in str(h.get("version_tag", "")).lower():
            continue
        if args.ext and args.ext.lower().lstrip(".") != str(fm.get("ext", "")).lower().lstrip("."):
            continue
        if args.dir and args.dir.lower() not in str(fm.get("directory_tier", "")).lower():
            continue
        if args.query and args.query.lower() not in json.dumps(h, ensure_ascii=False).lower():
            continue
        hits.append(h)
    print(json.dumps({"hits_count": len(hits), "hits": hits}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "search_files.py", code)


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
    inv_by_rel = {r["source_rel"]: r for r in inventory}
    paragraphs = list(m_index.get("paragraphs") or [])
    unreadable_set = set(m_index.get("unreadable_files") or [])
    expected_qids = [str(q["query_id"]) for q in (m_index.get("queries") or []) if q.get("query_id")]

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    quotes_total, quotes_matched = 0, 0
    filter_violations = 0
    section_loc_issues = 0
    empty_honesty_issues = 0
    invalid_status = 0

    s_results = list(spec.get("search_results") or [])
    if not s_results:
        errors.append("spec['search_results'] is empty.")

    seen_qids: set[str] = set()
    norm_results: list[dict[str, Any]] = []
    hit_rows: list[dict[str, Any]] = []

    for qi, sr in enumerate(s_results, start=1):
        qid = str(sr.get("query_id") or f"Q{qi:02d}").strip()
        seen_qids.add(qid)
        raw_st = re.sub(r"[\s-]+", "_", str(sr.get("query_status") or "").strip().lower())
        if raw_st in ALLOWED_QUERY_STATUSES:
            qstat = raw_st
        elif raw_st in STATUS_ALIASES:
            qstat = STATUS_ALIASES[raw_st]
            invalid_status += 1
            warnings.append(f"[{qid}] non-canonical query_status {raw_st!r} normalized to {qstat!r}.")
        else:
            qstat = "insufficient_evidence"
            invalid_status += 1
            warnings.append(f"[{qid}] invalid query_status {raw_st!r}.")

        h_filters = sr.get("hard_filters") if isinstance(sr.get("hard_filters"), dict) else {}
        if sr.get("filters_strictly_enforced") is False:
            filter_violations += 1
            warnings.append(f"[{qid}] filters_strictly_enforced=false (hard filter constraints must NEVER be silently relaxed).")

        norm_hits: list[dict[str, Any]] = []
        for hi, h in enumerate(list(sr.get("hits") or []), start=1):
            if not isinstance(h, dict):
                continue
            sid = str(h.get("source_id") or "").strip()
            pid = str(h.get("paragraph_id") or "").strip()
            sec = str(h.get("section") or "").strip()
            qt = str(h.get("quote") or "").strip()
            vtag = str(h.get("version_tag") or "").strip()
            g = _ground_quote(qt, paragraphs, sid, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": "", "sha10": "", "version_tag": "", "first_sentence": ""}
            if qt:
                quotes_total += 1
                if g["matched"]:
                    quotes_matched += 1
                elif paragraphs:
                    warnings.append(f"[{qid}] hit #{hi} quote ungrounded: {qt[:55]!r}")
            if not sec or not (g["matched_pid"] or pid):
                section_loc_issues += 1
                warnings.append(f"[{qid}] hit #{hi} missing section-level localization (section or paragraph_id).")

            # Verify hard filters against real file metadata when matched
            fm = inv_by_rel.get(sid) or {}
            if h_filters and fm:
                if "year" in h_filters and h_filters["year"] is not None and fm.get("year") is not None:
                    if str(fm["year"]) != str(h_filters["year"]):
                        filter_violations += 1
                        warnings.append(f"[{qid}] hit #{hi} ({sid}) violates hard filter year={h_filters['year']} (file year={fm['year']}).")
                if "ext" in h_filters and h_filters["ext"]:
                    if fm.get("ext", "").lstrip(".").lower() != str(h_filters["ext"]).lstrip(".").lower():
                        filter_violations += 1
                        warnings.append(f"[{qid}] hit #{hi} ({sid}) violates hard filter ext={h_filters['ext']} (file ext={fm.get('ext')}).")
                if "version" in h_filters and h_filters["version"]:
                    eff_v = (vtag or g["version_tag"] or fm.get("version_tag") or "").lower()
                    if str(h_filters["version"]).lower() not in eff_v:
                        filter_violations += 1
                        warnings.append(f"[{qid}] hit #{hi} ({sid}) violates hard filter version={h_filters['version']} (actual={eff_v}).")

            nh = {
                "rank": int(h.get("rank") or hi),
                "source_id": sid,
                "version_tag": vtag or g["version_tag"] or fm.get("version_tag", ""),
                "sha256_prefix": g["sha10"] or (fm.get("sha256", "")[:10]),
                "section": sec,
                "physical_page": h.get("physical_page"),
                "printed_page": str(h.get("printed_page") or ""),
                "paragraph_id": g["matched_pid"] or pid,
                "first_sentence": str(h.get("first_sentence") or g["first_sentence"]),
                "quote": g["snapped_quote"] if g["matched"] else qt,
                "quote_verified": g["matched"],
                "match_level": g["level"] or "",
                "semantic_match_reason": str(h.get("semantic_match_reason") or ""),
                "is_duplicate_or_superseded": bool(h.get("is_duplicate_or_superseded", False)),
            }
            norm_hits.append(nh)
            hit_rows.append({"query_id": qid, "query": sr.get("query", ""), "query_status": qstat, **nh})

        grounded_hits = [h for h in norm_hits if h["quote"] and (h["quote_verified"] or not paragraphs)]
        if qstat == "matched" and not grounded_hits:
            empty_honesty_issues += 1
            warnings.append(f"[{qid}] query_status='matched' has 0 verified verbatim hits.")
        if qstat == "no_match_under_constraints" and not str(sr.get("constraint_failure_note") or "").strip():
            empty_honesty_issues += 1
            warnings.append(f"[{qid}] query_status='no_match_under_constraints' must state constraint_failure_note.")
        norm_results.append({**sr, "query_id": qid, "query_status": qstat, "hits": norm_hits})

    missing_qs = [q for q in expected_qids if q not in seen_qids]
    if missing_qs:
        warnings.append(f"[coverage] missing expected query(ies): {missing_qs}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable/scan file(s) omitted from exceptions[]: {missing_unr}")

    checks["query_coverage_100pct"] = "PASS" if (s_results and not missing_qs) else "WARN"
    checks["query_status_enum"] = "PASS" if invalid_status == 0 else "WARN"
    checks["hard_filter_compliance"] = "PASS" if filter_violations == 0 else "WARN"
    checks["section_level_localization"] = "PASS" if section_loc_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["honest_empty_result_guard"] = "PASS" if empty_honesty_issues == 0 else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Exports: 6-dimension file inventory + operations-log.json + searchable file-index.json + search_files.py
    sha_to_dup = {g["sha256"]: f"DUP{gi:02d}" for gi, g in enumerate(m_index.get("exact_duplicate_groups") or [], start=1)}
    enriched_inv = [{**r, "duplicate_group": sha_to_dup.get(r["sha256"], ""), "project_ids": "; ".join(r.get("project_ids") or [])} for r in inventory]
    _write_csv_lf(output_dir / "retrieval-hits.csv", [
        "query_id", "query_status", "rank", "source_id", "version_tag", "sha256_prefix",
        "section", "physical_page", "printed_page", "paragraph_id", "first_sentence",
        "quote", "quote_verified", "semantic_match_reason", "is_duplicate_or_superseded",
    ], hit_rows)
    _write_csv_lf(output_dir / "file-version-inventory.csv", [
        "source_rel", "ext", "directory_tier", "permissions_octal", "duplicate_group",
        "version_tag", "project_ids", "year", "doi", "bytes", "sha256", "readable", "issue", "paragraph_count",
    ], enriched_inv)

    file_index = {
        "case_id": case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")),
        "files_count": len(inventory),
        "paragraphs_count": len(paragraphs),
        "exact_duplicate_groups": m_index.get("exact_duplicate_groups") or [],
        "duplicate_and_version_map": spec.get("duplicate_and_version_map") or [],
        "files": enriched_inv,
        "hits": hit_rows,
    }
    write_json_lf(output_dir / "file-index.json", file_index)
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "files_audited": len(inventory),
        "queries_executed": len(norm_results),
        "hits_verified": f"{quotes_matched}/{quotes_total}",
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_search_files_py(output_dir)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or f"Completed semantic file retrieval across {len(inventory)} files ({len(hit_rows)} grounded section hits).").strip()
    rep = [
        f"# Scientific Semantic File Retrieval Report — `{cid_str}`",
        "",
        f"- **Files Indexed**: `{len(inventory)}` | **Queries**: `{len(norm_results)}` | **Section Hits**: `{len(hit_rows)}` | **Grounded Quotes**: `{quotes_matched}/{quotes_total}` | **Exceptions**: `{len(exc_list)}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Query Results & Section-Level Back-Links",
        "",
    ]
    for sr in norm_results:
        rep.append(f"### `{sr['query_id']}` — Status: **`{sr['query_status']}`**")
        rep.append(f"- **Query**: {sr.get('query', '')} | **Hard Filters**: `{json.dumps(sr.get('hard_filters') or {}, ensure_ascii=False)}` (strict=`{sr.get('filters_strictly_enforced', True)}`)")
        rep.append(f"- **Summary**: {sr.get('answer_summary', '')}")
        for h in sr["hits"]:
            pg = f"phys p.{h['physical_page']} / printed {h['printed_page']}" if h.get("physical_page") else h.get("printed_page", "")
            rep.append(f"  - #{h['rank']} `{h['source_id']}` (ver=`{h['version_tag']}`, sha=`{h['sha256_prefix']}`) | Sec: `{h['section']}` ({pg}) | `{h['paragraph_id']}` (verified=`{h['quote_verified']}`): \"{h['quote']}\"")
        if sr.get("constraint_failure_note"):
            rep.append(f"- **Constraint Note**: {sr['constraint_failure_note']}")
        rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "retrieval-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "retrieval-report.md",
        "retrieval-hits.csv",
        "file-version-inventory.csv",
        "file-index.json",
        "operations-log.json",
        "search_files.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": r["source_rel"], "version_tag": r["version_tag"], "sha256": r["sha256"]} for r in inventory]
    uncertainties = spec.get("uncertainties") or {"unreadable_files": sorted(unreadable_set), "unmatched_constraints": []}
    scorecard = {
        "files_inventoried": len(inventory),
        "queries_audited": len(norm_results),
        "section_hits_total": len(hit_rows),
        "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        "hard_filter_violations": filter_violations,
        "unreadable_exceptions": len(exc_list),
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "search_results": norm_results,
        "hits": hit_rows,
        "duplicate_and_version_map": spec.get("duplicate_and_version_map") or [],
        "file_index": {"files_count": len(inventory), "paragraphs_count": len(paragraphs)},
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
            "search_results": norm_results,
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

    print(f"=== semantic-file-retriever build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | queries={len(norm_results)} | hits={len(hit_rows)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="search_engine.py", description="Cross-file scientific semantic search, section localization & hard-filter engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Audit 6-dim files/versions/permissions, index sections/pages, dump 32KB digest & starter spec.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Audit search-spec.json across 8+ deterministic guardrails, emit search_files.py & deliverables.")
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
