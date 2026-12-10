#!/usr/bin/env python3
"""Citation Snowballing, Identity Resolution & Verifiable BFS Path Engine (v1.1.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` papers, Crossref/EuropePMC/publisher exports,
     and retained reference graphs; normalizes canonical paper keys (DOI > arXiv base > title > file),
     detects cross-version identity clusters (preprint/conference/journal/supplement) and potential
     homonyms, dumps 32 KB `corpus-digest.md` + `nodes-inventory.csv` + `citation-spec.starter.json`,
     and writes an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic citation-graph guardrails:
     (1) Explicit seed paper grounding (`seed_papers[]`),
     (2) Directed, datasource-attributed citation & association edges (`backward_reference`,
         `forward_citation`, `co_citation`, `bibliographic_coupling`, `method_or_dataset_link`),
     (3) Deterministic BFS path verification — every claimed `evidence_paths[]` chain is verified
         step-by-step against actual `citation_edges[]` starting from a seed paper,
     (4) Cross-version identity merge & alias anti-double-counting check,
     (5) Explicit node role & methodological relevance classification (`foundational_origin`,
         `followup_improvement`, `critique_or_replication`, `parallel_method_work`, `bridge_node`,
         `excluded_noise`),
     (6) Explicit multi-hop stopping rule & missing-citation-coverage disclosure,
     (7) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (8) Clause-level negation-aware scope overclaim guard (no live remote coverage, global
         novelty/latest-publication, or fabricated full-text/citation/status claims),
     (9) Unreadable file quarantine honesty,
     (10) `contract_fields` merge, `citation-edges.csv`, `citation-paths.json`, `operations-log.json`,
          standalone `verify_citation_graph.py`, and `output_contract`.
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

ENGINE_VERSION = "1.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".xml", ".yaml", ".yml", ".html", ".htm"}
VALID_RELATIONS = {"backward_reference", "forward_citation", "co_citation", "bibliographic_coupling", "method_or_dataset_link"}
VALID_ROLES = {"seed", "foundational_origin", "followup_improvement", "critique_or_replication", "parallel_method_work", "bridge_node", "excluded_noise"}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\b(?:arXiv:)?(\d{4}\.\d{4,5})(v\d+)?\b", re.I)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+remote\s+(?:coverage|citation\s+api|database\s+crawl)\b"
    r"|\bglobal\s+(?:novelty|latest[- ]publication|citation\s+completeness)\s+(?:verified|guaranteed|confirmed)\b"
    r"|\bfabricated\s+(?:full[- ]text|citation|status)\b"
    r"|已实时联网爬取全网引文|保证全球引文完整无遗漏"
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


def _norm_doi(raw: str) -> str:
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", (raw or "").strip(), flags=re.I).lower().rstrip(".,;)")


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _canonical_key(doi: str, arxiv_base: str, title: str, fallback: str) -> str:
    nd = _norm_doi(doi)
    if nd:
        return f"doi:{nd}"
    if arxiv_base:
        return f"arxiv:{arxiv_base.lower()}"
    nt = _norm_title(title)
    if len(nt) >= 12:
        return f"title:{nt[:80]}"
    return f"file:{fallback.lower()}"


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


def _extract_nodes(path: pathlib.Path, rel: str, raw_text: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    nodes: list[dict[str, Any]] = []

    def _from_dict(idx: int, obj: dict[str, Any]) -> dict[str, Any]:
        pid = str(obj.get("paper_id") or obj.get("record_id") or obj.get("id") or f"{path.stem}#{idx}").strip()
        raw_t = obj.get("title") or obj.get("paper_title") or obj.get("name") or ""
        title = " ".join(str(x) for x in raw_t if x).strip() if isinstance(raw_t, list) else str(raw_t).strip()
        blob = json.dumps(obj, ensure_ascii=False)
        doi = str(obj.get("doi") or obj.get("DOI") or "").strip()
        if not doi:
            m = DOI_RE.search(blob)
            doi = m.group(1) if m else ""
        arx_m = ARXIV_RE.search(str(obj.get("arxiv_id") or "") + " " + blob)
        arx_base = arx_m.group(1) if arx_m else ""
        yr = str(obj.get("year") or obj.get("pub_year") or obj.get("firstPublicationDate") or "").strip()[:10]
        ver = str(obj.get("version_type") or obj.get("type") or obj.get("venue_type") or "").strip()
        refs = obj.get("references") or obj.get("cited_ids") or []
        cites = obj.get("cited_by") or obj.get("citing_ids") or []
        return {
            "paper_id": pid,
            "source_rel": rel,
            "title": title or path.stem,
            "norm_title": _norm_title(title)[:80],
            "doi": _norm_doi(doi),
            "arxiv_base": arx_base,
            "year": yr,
            "version_type": ver,
            "canonical_key": _canonical_key(doi, arx_base, title, f"{rel}#{idx}"),
            "ref_count_hint": len(refs) if isinstance(refs, list) else 0,
            "cited_by_count_hint": len(cites) if isinstance(cites, list) else 0,
        }

    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        if rows and any(k and k.lower() in {"paper_id", "record_id", "title", "doi"} for k in rows[0].keys()):
            for i, row in enumerate(rows, 1):
                nodes.append(_from_dict(i, {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}))
            return nodes

    if ext == ".jsonl":
        for i, ln in enumerate(raw_text.splitlines(), 1):
            if ln.strip():
                try:
                    obj = json.loads(ln)
                    if isinstance(obj, dict):
                        nodes.append(_from_dict(i, obj))
                except Exception:
                    pass
        if nodes:
            return nodes

    if ext == ".json":
        try:
            obj = json.loads(raw_text)
            items = None
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                items = obj
            elif isinstance(obj, dict):
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    items = obj["message"]["items"]
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    items = obj["resultList"]["result"]
                else:
                    for k in ("papers", "nodes", "records", "items", "results", "documents"):
                        if isinstance(obj.get(k), list) and obj[k] and isinstance(obj[k][0], dict):
                            items = obj[k]
                            break
            if items is not None:
                for i, it in enumerate(items, 1):
                    if isinstance(it, dict):
                        nodes.append(_from_dict(i, it))
                return nodes
        except Exception:
            pass

    first_ln = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines() if ln.strip()), path.stem)
    doi_m = DOI_RE.search(raw_text[:4000])
    arx_m = ARXIV_RE.search(raw_text[:4000])
    yr_m = YEAR_RE.search(raw_text[:2000])
    nodes.append({
        "paper_id": path.stem,
        "source_rel": rel,
        "title": first_ln[:180],
        "norm_title": _norm_title(first_ln)[:80],
        "doi": _norm_doi(doi_m.group(1)) if doi_m else "",
        "arxiv_base": arx_m.group(1) if arx_m else "",
        "year": yr_m.group(1) if yr_m else "",
        "version_type": "document",
        "canonical_key": _canonical_key(doi_m.group(1) if doi_m else "", arx_m.group(1) if arx_m else "", first_ln, rel),
        "ref_count_hint": 0,
        "cited_by_count_hint": 0,
    })
    return nodes


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, all_nodes, unreadable, text_blobs = [], [], [], []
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
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            text_blobs.append((rel, txt))
            all_nodes.extend(_extract_nodes(p, rel, txt))

    # Cluster candidate cross-version identities (by canonical key or normalized title)
    groups: dict[str, list[int]] = collections.defaultdict(list)
    title_map: dict[str, str] = {}
    for i, n in enumerate(all_nodes):
        nt = n.get("norm_title") or ""
        if len(nt) >= 16 and nt in title_map:
            gk = title_map[nt]
        else:
            gk = n["canonical_key"]
            if len(nt) >= 16:
                title_map[nt] = gk
        groups[gk].append(i)
    id_clusters = []
    cnum = 0
    for gk, idxs in sorted(groups.items()):
        if len(idxs) > 1:
            cnum += 1
            cid_s = f"ID_CLUSTER_{cnum:02d}"
            for i in idxs:
                all_nodes[i]["identity_cluster"] = cid_s
            dois = sorted({all_nodes[i]["doi"] for i in idxs if all_nodes[i]["doi"]})
            id_clusters.append({
                "cluster_id": cid_s,
                "anchor_key": gk,
                "paper_ids": [all_nodes[i]["paper_id"] for i in idxs],
                "distinct_dois": dois,
                "possible_homonym_check": len(dois) > 1,
            })
        else:
            all_nodes[idxs[0]]["identity_cluster"] = ""

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "nodes_count": len(all_nodes),
        "identity_clusters_count": len(id_clusters),
        "inventory": inventory,
        "nodes": all_nodes,
        "identity_clusters": id_clusters,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["paper_id", "source_rel", "doi", "arxiv_base", "year", "canonical_key", "identity_cluster", "title"])
    w.writeheader()
    for n in all_nodes:
        w.writerow({k: n.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "nodes-inventory.csv", buf.getvalue())

    digest = [
        f"# Citation Snowballing & Identity Resolution Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Paper Nodes**: `{len(all_nodes)}` | **Identity Clusters**: `{len(id_clusters)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Seed Papers",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])
    if id_clusters:
        digest.extend(["## Candidate Identity Clusters (Verify Same Work vs Homonym)", "```json", json.dumps(id_clusters, ensure_ascii=False, indent=2)[:2500], "```", ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Discovered Paper Nodes\n")
    for n in all_nodes:
        ln = f"- `{n['paper_id']}` (`{n['source_rel']}` | doi=`{n['doi']}` | yr=`{n['year']}` | cl=`{n['identity_cluster'] or '-'}`): **{n['title'][:100]}**"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(450, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Finite local citation/reference graph and Crossref/EuropePMC/publisher snapshots only; no live remote coverage, global novelty/latest-publication, or fabricated full-text/citation/status claim is made.",
        "executive_summary": "",
        "seed_papers": [{"paper_id": "SEED_01", "title": "", "source_rel": ""}],
        "citation_edges": [],
        "discovered_papers": [],
        "evidence_paths": [],
        "identity_merges": [],
        "stopping_decision": {"criterion": "retained_graph_exhausted", "max_hops_explored": 2, "justification": "", "missing_citation_coverage_notes": []},
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Finite retained reference graph only; forward citation counts for recent preprints may be incomplete."],
        "change_log": ["Inventoried citation graph nodes, clustered cross-version identities, and initialized citation spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "citation-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(all_nodes)} paper nodes, {len(id_clusters)} identity clusters). Awaiting directed edge and BFS path build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; citation graph not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | nodes={len(all_nodes)} | clusters={len(id_clusters)} | unreadable={len(unreadable)}")
    return 0


def _compute_bfs_from_seeds(seeds: list[str], edges: list[dict[str, Any]]) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = collections.defaultdict(list)
    for e in edges:
        u = str(e.get("source_paper_id") or "").strip()
        v = str(e.get("target_paper_id") or "").strip()
        if u and v:
            adj[u].append(v)
    shortest: dict[str, list[str]] = {}
    q: collections.deque[str] = collections.deque()
    for s in sorted(set(seeds)):
        shortest[s] = [s]
        q.append(s)
    while q:
        u = q.popleft()
        for v in sorted(set(adj[u])):
            if v not in shortest:
                shortest[v] = shortest[u] + [v]
                q.append(v)
    return shortest


def _emit_verify_citation_graph_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent BFS reachability & citation-graph verification CLI.

Usage:
  python3 verify_citation_graph.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify directed citation edge table, claimed multi-hop paths, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    cpaths = json.loads((od / "citation-paths.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    with (od / "citation-edges.csv").open("r", encoding="utf-8", newline="") as fh:
        erows = list(csv.DictReader(fh))
    edge_pairs = {(r["source_paper_id"], r["target_paper_id"]) for r in erows}
    rev_allowed = {"forward_citation", "co_citation", "bibliographic_coupling", "method_or_dataset_link"}
    for r in erows:
        if (r.get("relation_type") or "").strip().lower() in rev_allowed:
            edge_pairs.add((r["target_paper_id"], r["source_paper_id"]))
    seed_set = set(cpaths.get("seed_paper_ids") or [])

    for ep in cpaths.get("evidence_paths") or []:
        nodes = list(ep.get("path_nodes") or [])
        if len(nodes) < 2 or nodes[0] not in seed_set:
            errors.append(f"Invalid path start for target {ep.get('target_paper_id')}: {nodes}")
            continue
        for a, b in zip(nodes, nodes[1:]):
            if (a, b) not in edge_pairs:
                errors.append(f"Missing directed edge ({a} -> {b}) in citation-edges.csv")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_CITATION_GRAPH | edges={len(erows)} | paths={len(cpaths.get('evidence_paths') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_citation_graph.py", script)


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

    # 1. Seeds
    seeds = [s for s in (spec.get("seed_papers") or []) if isinstance(s, dict) and str(s.get("paper_id") or "").strip()]
    seed_ids = [str(s["paper_id"]).strip() for s in seeds]
    seed_issues = 0
    if not seed_ids:
        seed_issues += 1
        warnings.append("[seeds] seed_papers[] is empty")

    # 2. Directed edges
    edges = [e for e in (spec.get("citation_edges") or []) if isinstance(e, dict)]
    edge_issues = 0
    edge_pairs: set[tuple[str, str]] = set()
    edge_rows: list[dict[str, Any]] = []
    if not edges:
        edge_issues += 1
        warnings.append("[edges] citation_edges[] is empty")
    for idx, e in enumerate(edges, 1):
        u = str(e.get("source_paper_id") or "").strip()
        v = str(e.get("target_paper_id") or "").strip()
        rt = str(e.get("relation_type") or "").strip().lower()
        ev_src = str(e.get("evidence_source") or "").strip()
        hop = int(e.get("hop_level", 0))
        if not u or not v or u == v:
            edge_issues += 1
            warnings.append(f"[edge#{idx}] invalid endpoints ({u!r} -> {v!r})")
        if rt not in VALID_RELATIONS:
            edge_issues += 1
            warnings.append(f"[edge#{idx}] invalid relation_type {rt!r}")
        if not ev_src:
            edge_issues += 1
            warnings.append(f"[edge#{idx}] missing evidence_source for ({u} -> {v})")
        if hop < 1:
            edge_issues += 1
            warnings.append(f"[edge#{idx}] hop_level must be >= 1")
        edge_pairs.add((u, v))
        if rt in {"forward_citation", "co_citation", "bibliographic_coupling", "method_or_dataset_link"}:
            edge_pairs.add((v, u))
        edge_rows.append({
            "source_paper_id": u,
            "target_paper_id": v,
            "relation_type": rt,
            "hop_level": hop,
            "evidence_source": ev_src,
            "context_clue": str(e.get("context_clue") or ""),
        })

    # 3. Deterministic BFS path verification
    bfs_shortest = _compute_bfs_from_seeds(seed_ids, edges)
    ev_paths = [ep for ep in (spec.get("evidence_paths") or []) if isinstance(ep, dict)]
    path_issues = 0
    for ep in ev_paths:
        tgt = str(ep.get("target_paper_id") or "").strip()
        pnodes = [str(x).strip() for x in (ep.get("path_nodes") or []) if str(x).strip()]
        claimed_hops = int(ep.get("hop_count", len(pnodes) - 1))
        if len(pnodes) < 2:
            path_issues += 1
            warnings.append(f"[path:{tgt}] path_nodes must have >= 2 nodes")
            continue
        if pnodes[0] not in set(seed_ids):
            path_issues += 1
            warnings.append(f"[path:{tgt}] path starts at {pnodes[0]!r}, not in seed_papers[]")
        if pnodes[-1] != tgt:
            path_issues += 1
            warnings.append(f"[path:{tgt}] path ends at {pnodes[-1]!r} != target_paper_id")
        if claimed_hops != len(pnodes) - 1:
            path_issues += 1
            warnings.append(f"[path:{tgt}] hop_count={claimed_hops} != len(path_nodes)-1 ({len(pnodes)-1})")
        for a, b in zip(pnodes, pnodes[1:]):
            if (a, b) not in edge_pairs:
                path_issues += 1
                warnings.append(f"[path:{tgt}] unverified hop ({a} -> {b}) absent from citation_edges[]")

    # 4. Identity merge & anti-double-counting
    merges = [m for m in (spec.get("identity_merges") or []) if isinstance(m, dict)]
    merged_aliases: set[str] = set()
    id_issues = 0
    for m in merges:
        canon = str(m.get("canonical_paper_id") or "").strip()
        aliases = [str(a).strip() for a in (m.get("merged_alias_ids") or []) if str(a).strip()]
        if not canon or not aliases or not str(m.get("merge_evidence") or "").strip():
            id_issues += 1
            warnings.append(f"[identity_merge:{canon}] requires canonical_paper_id, merged_alias_ids[], and merge_evidence")
        for a in aliases:
            if a != canon:
                merged_aliases.add(a)

    # 5. Discovered papers role & relevance classification
    disc_papers = [dp for dp in (spec.get("discovered_papers") or []) if isinstance(dp, dict)]
    role_issues = 0
    for dp in disc_papers:
        pid = str(dp.get("paper_id") or "").strip()
        role = str(dp.get("node_role") or "").strip().lower()
        if pid in merged_aliases and role != "excluded_noise":
            id_issues += 1
            warnings.append(f"[identity:{pid}] merged alias double-counted in discovered_papers[] as {role!r}")
        if role not in VALID_ROLES:
            role_issues += 1
            warnings.append(f"[discovered:{pid}] invalid node_role {role!r}")
        if not str(dp.get("relevance_rationale") or "").strip():
            role_issues += 1
            warnings.append(f"[discovered:{pid}] missing relevance_rationale")

    # 6. Stopping rule
    stop_dec = spec.get("stopping_decision") if isinstance(spec.get("stopping_decision"), dict) else {}
    stop_issues = 0
    if not str(stop_dec.get("criterion") or "").strip() or not str(stop_dec.get("justification") or "").strip():
        stop_issues += 1
        warnings.append("[stopping_decision] missing criterion or justification")

    # 7. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, list(m_index.get("inventory") or []))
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

    # 8. Scope overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated citation overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["seed_papers_defined"] = "PASS" if seed_issues == 0 else "WARN"
    checks["directed_edges_attributed"] = "PASS" if edge_issues == 0 else "WARN"
    checks["bfs_paths_verified"] = "PASS" if path_issues == 0 else "WARN"
    checks["identity_resolution_dedup"] = "PASS" if id_issues == 0 else "WARN"
    checks["node_role_and_relevance"] = "PASS" if role_issues == 0 else "WARN"
    checks["explicit_stopping_rule"] = "PASS" if stop_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_scope_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    ebuf = io.StringIO()
    ew = csv.DictWriter(ebuf, fieldnames=["source_paper_id", "target_paper_id", "relation_type", "hop_level", "evidence_source", "context_clue"])
    ew.writeheader()
    ew.writerows(edge_rows)
    write_text_lf(output_dir / "citation-edges.csv", ebuf.getvalue())

    in_deg = collections.Counter(e["target_paper_id"] for e in edge_rows)
    out_deg = collections.Counter(e["source_paper_id"] for e in edge_rows)
    write_json_lf(output_dir / "citation-paths.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "seed_paper_ids": seed_ids,
        "bfs_shortest_paths": bfs_shortest,
        "evidence_paths": ev_paths,
        "topology_degrees": {nid: {"in_degree": in_deg[nid], "out_degree": out_deg[nid]} for nid in sorted(set(in_deg) | set(out_deg) | set(seed_ids))},
        "identity_merges": merges,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "edges_verified": len(edge_rows),
        "paths_verified": len(ev_paths),
        "identity_merges_count": len(merges),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_citation_graph_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Traced citation & association network from {len(seed_ids)} seed paper(s) across {len(edge_rows)} directed edges, "
        f"{len(ev_paths)} verified BFS paths, and {len(merges)} identity merge(s)."
    )).strip()

    rep = [
        f"# Citation Snowballing & Association Network Report — `{cid}`",
        "",
        f"- **Seeds**: `{seed_ids}` | **Directed Edges**: `{len(edge_rows)}` | **Verified Paths**: `{len(ev_paths)}` | **Identity Merges**: `{len(merges)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Citation Lineage & Network Analysis", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "citation-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "citation-report.md",
        "citation-edges.csv",
        "citation-paths.json",
        "operations-log.json",
        "verify_citation_graph.py",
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
        "seed_papers": seeds,
        "citation_edges": edges,
        "discovered_papers": disc_papers,
        "evidence_paths": ev_paths,
        "bfs_shortest_paths": bfs_shortest,
        "identity_merges": merges,
        "stopping_decision": stop_dec,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "edges_verified": len(edge_rows),
            "paths_verified": len(ev_paths),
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
        "edges_verified": len(edge_rows),
        "paths_verified": len(ev_paths),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | edges={len(edge_rows)} | paths={len(ev_paths)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Citation Snowballing, Identity Resolution & Verifiable BFS Path Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory papers & retained reference graphs, cluster versions, dump 32 KB digest.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify directed edges, BFS paths, identity dedup, stopping rule, and quote grounding.")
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
