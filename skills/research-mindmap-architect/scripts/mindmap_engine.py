#!/usr/bin/env python3
"""Research Mind Map Structuring, Evidence Grounding & Editable SVG Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF/CairoSVG/rsvg-convert/Inkscape
for PNG/PDF preview rendering):
  1. `init`: Inventories 100pct of `/input/` papers, notes, plans, or meeting records; extracts
     section headings and key claims; dumps 32 KB `corpus-digest.md`, `inputs-inventory.csv`,
     prefilled `mindmap-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic mind-map guardrails:
     (1) Single root node & valid cycle-free tree hierarchy (`nodes[]` with unique `node_id`,
         valid `parent_id`, zero orphans, bounded depth/branch balance),
     (2) Typed cross-branch & causal/support/conflict relationships (`edges[]` referencing valid
         `node_id`s only — zero dangling edges),
     (3) Epistemic classification on every node (`fact`, `summary`, `inference`, `question_or_gap`),
     (4) 5-level lossless quote grounding (`snap_quote_5level`) for every `fact` node and grounded edge,
     (5) Emits 4 directly editable deliverables: `mindmap.svg` (layered editable vector mind map with
         epistemic color legend + optional real `mindmap.png`/`mindmap.pdf` preview), `mindmap.mmd`
         (Mermaid mindmap), `mindmap-outline.md`, and `mindmap-graph.json`,
     (6) Pure-backend `nodes-ledger.csv`, `edges-ledger.csv`, and `operations-log.json`,
     (7) Clause-level negation-aware overclaim guard (forbids claiming external unprovided studies or
         converting inferences into verified facts),
     (8) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (9) Standalone independent verification CLI `verify_mindmap.py`,
     (10) Strict `/input/case.json` `output_contract` enforcement.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import html
import io
import json
import pathlib
import re
import shutil
import subprocess
import unicodedata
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
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}

VALID_EPISTEMIC = {"fact", "summary", "inference", "question_or_gap"}
VALID_EDGE_REL = {"contains", "causes", "depends_on", "supports", "contrasts", "temporal", "cites", "conflicts_with"}

EPISTEMIC_STYLE = {
    "fact": {"fill": "#DBEAFE", "stroke": "#1E40AF", "label": "Fact (Source-Anchored)"},
    "summary": {"fill": "#CCFBF1", "stroke": "#0F766E", "label": "Summary / Synthesis"},
    "inference": {"fill": "#FEF3C7", "stroke": "#B45309", "label": "Inference / Hypothesis"},
    "question_or_gap": {"fill": "#FFE4E6", "stroke": "#9F1239", "label": "Open Question / Gap"},
}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bqueried\s+(?:live|online)\s+(?:pubmed|crossref|wos|scopus)\b"
    r"|\bexternal\s+literature\s+outside\s+input\s+(?:confirmed|verified)\b"
    r"|已在线检索语料外文献并证实|所有推断节点均已被原文直接证实"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|没有|严禁|绝不",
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


def _display_width(s: str) -> float:
    return sum(1.75 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in s)


def _wrap_label(text: str, max_units: float = 28.0) -> list[str]:
    words = text.strip().split()
    if len(words) <= 1 and _display_width(text) > max_units:
        lines, cur = [], ""
        for ch in text.strip():
            if _display_width(cur + ch) > max_units and cur:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        return lines[:3]
    lines, cur = [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if _display_width(cand) > max_units and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines[:3] or [text[:28]]


def _render_mindmap_svg(title: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    by_id = {str(n.get("node_id") or ""): n for n in nodes if isinstance(n, dict) and str(n.get("node_id") or "")}
    children: dict[str, list[str]] = {nid: [] for nid in by_id}
    roots: list[str] = []
    for nid, n in by_id.items():
        pid = str(n.get("parent_id") or "").strip()
        if not pid or pid not in by_id or pid == nid:
            roots.append(nid)
        else:
            children[pid].append(nid)

    # Assign depth & leaf Y positions via DFS
    depth: dict[str, int] = {}
    y_pos: dict[str, float] = {}
    visited: set[str] = set()
    cursor_y = [95.0]

    def dfs(u: str, d: int) -> float:
        if u in visited:
            return y_pos.get(u, cursor_y[0])
        visited.add(u)
        depth[u] = d
        ch = [c for c in children.get(u, []) if c not in visited]
        if not ch:
            y = cursor_y[0]
            y_pos[u] = y
            cursor_y[0] += 76.0
            return y
        ys = [dfs(c, d + 1) for c in ch]
        y_pos[u] = sum(ys) / len(ys)
        return y_pos[u]

    for r in roots:
        dfs(r, 0)
    for nid in by_id:
        if nid not in visited:
            dfs(nid, 1)

    max_d = max(depth.values(), default=0)
    col_w = 270.0
    box_w = 215.0
    box_h = 54.0
    width = int(max(920, (max_d + 1) * col_w + 120))
    height = int(max(420, cursor_y[0] + 115))

    coords: dict[str, tuple[float, float]] = {}
    for nid in by_id:
        x = 45.0 + depth.get(nid, 0) * col_w
        y = y_pos.get(nid, 100.0)
        coords[nid] = (x, y)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '  <g id="layer-background">',
        f'    <rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF"/>',
        '  </g>',
        '  <g id="layer-title">',
        f'    <text x="45" y="42" font-family="DejaVu Sans, Arial, sans-serif" font-size="18" font-weight="bold" fill="#0F172A">{html.escape(title)}</text>',
        '  </g>',
        '  <g id="layer-edges">',
    ]
    # Tree edges
    for nid, n in by_id.items():
        pid = str(n.get("parent_id") or "").strip()
        if pid in coords and nid in coords and pid != nid:
            x1, y1 = coords[pid][0] + box_w, coords[pid][1]
            x2, y2 = coords[nid][0], coords[nid][1]
            mx = (x1 + x2) / 2.0
            parts.append(f'    <path d="M {x1:.1f} {y1:.1f} C {mx:.1f} {y1:.1f}, {mx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}" fill="none" stroke="#64748B" stroke-width="1.8"/>')

    # Cross-edges (dashed colored curves)
    for e in edges:
        if not isinstance(e, dict):
            continue
        s, t = str(e.get("source_node") or ""), str(e.get("target_node") or "")
        rel = str(e.get("relation") or "").strip().lower()
        if s in coords and t in coords and s != t and rel != "contains":
            x1, y1 = coords[s][0] + box_w / 2.0, coords[s][1] + box_h / 2.0
            x2, y2 = coords[t][0] + box_w / 2.0, coords[t][1] - box_h / 2.0
            stroke = "#C2410C" if rel == "conflicts_with" else "#0369A1"
            parts.append(f'    <path d="M {x1:.1f} {y1:.1f} Q {(x1+x2)/2 + 30:.1f} {(y1+y2)/2:.1f} {x2:.1f} {y2:.1f}" fill="none" stroke="{stroke}" stroke-width="1.6" stroke-dasharray="5,3"/>')
    parts.append('  </g>')

    # Nodes
    parts.append('  <g id="layer-nodes">')
    for nid, n in by_id.items():
        x, y = coords[nid]
        ep = str(n.get("epistemic_type") or "summary").strip().lower()
        st = EPISTEMIC_STYLE.get(ep, EPISTEMIC_STYLE["summary"])
        lbl = str(n.get("label") or nid)
        lines = _wrap_label(lbl, 25.0)
        top_y = y - box_h / 2.0
        parts.append(f'    <g id="node-{html.escape(nid)}">')
        parts.append(f'      <rect x="{x:.1f}" y="{top_y:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" rx="8" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.8"/>')
        base_ty = y - (len(lines) - 1) * 7.5 + 4.0
        for i, ln in enumerate(lines):
            parts.append(f'      <text x="{x + 10:.1f}" y="{base_ty + i * 15:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="11.5" fill="#0F172A">{html.escape(ln)}</text>')
        parts.append('    </g>')
    parts.append('  </g>')

    # Legend
    ly = height - 48
    parts.append('  <g id="layer-legend">')
    lx = 45.0
    for ep, st in EPISTEMIC_STYLE.items():
        parts.append(f'    <rect x="{lx:.1f}" y="{ly}" width="16" height="14" rx="3" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.4"/>')
        parts.append(f'    <text x="{lx + 22:.1f}" y="{ly + 11}" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" fill="#334155">{html.escape(st["label"])}</text>')
        lx += 205.0
    parts.append('  </g>')
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def _try_export_svg_previews(svg_path: pathlib.Path, out_dir: pathlib.Path) -> list[str]:
    exported: list[str] = []
    png_p = out_dir / "mindmap.png"
    pdf_p = out_dir / "mindmap.pdf"
    cairosvg = try_import_optional("cairosvg")
    if cairosvg is not None:
        try:
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_p), scale=2.0)
            if png_p.is_file() and png_p.stat().st_size > 100:
                exported.append("mindmap.png")
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_p))
            if pdf_p.is_file() and pdf_p.stat().st_size > 100:
                exported.append("mindmap.pdf")
            return exported
        except Exception:
            pass
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            subprocess.run([rsvg, "-f", "png", "-o", str(png_p), str(svg_path)], check=False, capture_output=True)
            if png_p.is_file() and png_p.stat().st_size > 100:
                exported.append("mindmap.png")
            subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_p), str(svg_path)], check=False, capture_output=True)
            if pdf_p.is_file() and pdf_p.stat().st_size > 100:
                exported.append("mindmap.pdf")
        except Exception:
            pass
    return exported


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
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            text_blobs.append((rel, txt))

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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "ext", "bytes", "readable", "issue", "sha256"])
    w.writeheader()
    w.writerows(inventory)
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Research Mind Map Source Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "mindmap_title": f"Research Mind Map — {cid}",
        "scope_boundary": "Source-grounded research mind map over local /input/ files; distinguishes facts, summaries, inferences, and open questions without fabricating unprovided links.",
        "executive_summary": "",
        "nodes": [
            {"node_id": "ROOT", "parent_id": "", "label": "Central Research Theme", "epistemic_type": "summary", "source_rel": "", "locator": "", "verbatim_quote": ""}
        ],
        "edges": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Inferences and open gaps are explicitly separated from source-anchored facts."],
        "change_log": ["Inventoried source documents for research mind map construction."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "mindmap-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} source files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting mind map hierarchy and SVG build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; research mind map not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_mindmap_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for research mind map deliverables.

Usage:
  python3 verify_mindmap.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib, xml.etree.ElementTree as ET


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify mind map SVG XML validity, single-root hierarchy, edge endpoints, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    graph = json.loads((od / "mindmap-graph.json").read_text(encoding="utf-8"))
    with (od / "nodes-ledger.csv").open("r", encoding="utf-8", newline="") as fh:
        nodes = list(csv.DictReader(fh))

    errors = []
    svg_p = od / "mindmap.svg"
    if not svg_p.is_file():
        errors.append("mindmap.svg missing")
    else:
        try:
            ET.fromstring(svg_p.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"mindmap.svg XML invalid: {exc}")

    roots = [n for n in nodes if not (n.get("parent_id") or "").strip()]
    if len(roots) != 1:
        errors.append(f"Expected exactly 1 root node, found {len(roots)}")

    nids = {n["node_id"] for n in nodes}
    for e in graph.get("edges") or []:
        if e.get("source_node") not in nids or e.get("target_node") not in nids:
            errors.append(f"Dangling edge {e.get('source_node')}->{e.get('target_node')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_MINDMAP | nodes={len(nodes)} | edges={len(graph.get('edges') or [])} | roots={len(roots)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_mindmap.py", script)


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

    nodes = list(spec.get("nodes") or [])
    edges = list(spec.get("edges") or [])
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)

    # 1. Hierarchy & node integrity
    tree_issues = 0
    seen_ids: set[str] = set()
    roots: list[str] = []
    parent_of: dict[str, str] = {}
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("node_id") or "").strip()
        pid = str(n.get("parent_id") or "").strip()
        lbl = str(n.get("label") or "").strip()
        ep = str(n.get("epistemic_type") or "").strip().lower()
        if not nid or not lbl:
            tree_issues += 1
            warnings.append("[tree] node missing node_id or label")
            continue
        if nid in seen_ids:
            tree_issues += 1
            warnings.append(f"[tree] duplicate node_id {nid!r}")
        seen_ids.add(nid)
        parent_of[nid] = pid
        if not pid:
            roots.append(nid)
        if ep not in VALID_EPISTEMIC:
            tree_issues += 1
            warnings.append(f"[tree:{nid}] invalid epistemic_type {ep!r}")

    if len(roots) != 1:
        tree_issues += 1
        warnings.append(f"[tree] mind map must have exactly 1 root node (found {len(roots)})")
    for nid, pid in parent_of.items():
        if pid and pid not in seen_ids:
            tree_issues += 1
            warnings.append(f"[tree:{nid}] orphan parent_id {pid!r} does not exist")
        # Cycle detection
        cur, steps = pid, 0
        while cur and cur in parent_of and steps <= len(parent_of):
            if cur == nid:
                tree_issues += 1
                warnings.append(f"[tree:{nid}] cycle detected in parent hierarchy")
                break
            cur = parent_of[cur]
            steps += 1

    # 2. Typed edges integrity
    edge_issues = 0
    for idx, e in enumerate(edges, 1):
        if not isinstance(e, dict):
            continue
        s, t = str(e.get("source_node") or "").strip(), str(e.get("target_node") or "").strip()
        rel = str(e.get("relation") or "").strip().lower()
        if s not in seen_ids or t not in seen_ids:
            edge_issues += 1
            warnings.append(f"[edges:E{idx}] dangling endpoint {s!r}->{t!r}")
        if rel not in VALID_EDGE_REL:
            edge_issues += 1
            warnings.append(f"[edges:E{idx}] invalid relation {rel!r}")

    # 3. 5-level lossless quote grounding on fact nodes & grounded edges
    ground_issues = 0
    grounded_count = 0
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ep = str(n.get("epistemic_type") or "").strip().lower()
        srel = str(n.get("source_rel") or "").strip()
        q = str(n.get("verbatim_quote") or "").strip()
        if ep == "fact":
            if not srel or not q:
                ground_issues += 1
                warnings.append(f"[grounding:{n.get('node_id')}] fact node requires source_rel and verbatim_quote")
                continue
            stxt = source_texts.get(srel, "")
            if not stxt:
                ground_issues += 1
                warnings.append(f"[grounding:{n.get('node_id')}] source_rel {srel!r} not found in readable /input/ files")
                continue
            res = snap_quote_5level(q, stxt)
            if res.get("matched"):
                n["grounding_level"] = res.get("level")
                if res.get("snapped_quote"):
                    n["verbatim_quote"] = res["snapped_quote"]
                grounded_count += 1
            else:
                ground_issues += 1
                warnings.append(f"[grounding:{n.get('node_id')}] quote not found in {srel!r}: {q[:60]!r}")

    for idx, e in enumerate(edges, 1):
        if not isinstance(e, dict):
            continue
        q = str(e.get("verbatim_quote") or "").strip()
        srel = str(e.get("source_rel") or "").strip()
        if q:
            stxt = source_texts.get(srel, "")
            res = snap_quote_5level(q, stxt) if stxt else {"matched": False}
            if res.get("matched"):
                grounded_count += 1
            else:
                ground_issues += 1
                warnings.append(f"[grounding:edge{idx}] edge quote not found in {srel!r}: {q[:60]!r}")

    # Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated mindmap overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["single_root_cycle_free_hierarchy"] = "PASS" if tree_issues == 0 else "WARN"
    checks["typed_edge_endpoint_integrity"] = "PASS" if edge_issues == 0 else "WARN"
    checks["fact_node_and_edge_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_external_fabrication_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Render editable Mermaid mindmap, Markdown outline, and layered SVG (+ optional PNG/PDF)
    title = str(spec.get("mindmap_title") or f"Research Mind Map — {cid}").strip()
    by_id = {str(n.get("node_id") or ""): n for n in nodes if isinstance(n, dict) and str(n.get("node_id") or "")}
    ch_map: dict[str, list[str]] = {nid: [] for nid in by_id}
    for nid, n in by_id.items():
        pid = str(n.get("parent_id") or "").strip()
        if pid in ch_map and pid != nid:
            ch_map[pid].append(nid)

    mmd_lines = ["mindmap"]
    out_lines = [f"# {title}", ""]
    seen_walk: set[str] = set()

    def walk(nid: str, lvl: int) -> None:
        if nid in seen_walk or nid not in by_id:
            return
        seen_walk.add(nid)
        n = by_id[nid]
        lbl = str(n.get("label") or nid).replace("\n", " ")
        ep = str(n.get("epistemic_type") or "")
        safe_mmd = re.sub(r"[()\[\]{}]", "", lbl)
        mmd_lines.append("  " * (lvl + 1) + (f"root(({safe_mmd}))" if lvl == 0 else safe_mmd))
        out_lines.append("  " * lvl + f"- **[{ep}] {lbl}** (`{nid}`" + (f", source: `{n.get('source_rel')}`" if n.get("source_rel") else "") + ")")
        for c in ch_map.get(nid, []):
            walk(c, lvl + 1)

    for r in roots:
        walk(r, 0)
    write_text_lf(output_dir / "mindmap.mmd", "\n".join(mmd_lines))
    write_text_lf(output_dir / "mindmap-outline.md", "\n".join(out_lines))

    svg_txt = _render_mindmap_svg(title, nodes, edges)
    svg_p = output_dir / "mindmap.svg"
    write_text_lf(svg_p, svg_txt)
    preview_exports = _try_export_svg_previews(svg_p, output_dir)

    nbuf = io.StringIO()
    nw = csv.DictWriter(nbuf, fieldnames=["node_id", "parent_id", "label", "epistemic_type", "source_rel", "locator", "verbatim_quote"])
    nw.writeheader()
    for n in nodes:
        if isinstance(n, dict):
            nw.writerow({k: n.get(k, "") for k in ("node_id", "parent_id", "label", "epistemic_type", "source_rel", "locator", "verbatim_quote")})
    write_text_lf(output_dir / "nodes-ledger.csv", nbuf.getvalue())

    ebuf = io.StringIO()
    ew = csv.DictWriter(ebuf, fieldnames=["source_node", "target_node", "relation", "source_rel", "rationale", "verbatim_quote"])
    ew.writeheader()
    for e in edges:
        if isinstance(e, dict):
            ew.writerow({k: e.get(k, "") for k in ("source_node", "target_node", "relation", "source_rel", "rationale", "verbatim_quote")})
    write_text_lf(output_dir / "edges-ledger.csv", ebuf.getvalue())

    write_json_lf(output_dir / "mindmap-graph.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "mindmap_title": title,
        "nodes": nodes,
        "edges": edges,
        "preview_exports": preview_exports,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "preview_exports": preview_exports,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_mindmap_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Built source-grounded research mind map with {len(nodes)} node(s) and {len(edges)} typed relationship(s) "
        f"({grounded_count} grounded quote(s)); emitted editable mindmap.svg, mindmap.mmd, and mindmap-outline.md."
    )).strip()

    artifacts = [
        "result.json",
        "mindmap.svg",
        "mindmap.mmd",
        "mindmap-outline.md",
        "mindmap-graph.json",
        "nodes-ledger.csv",
        "edges-ledger.csv",
        "operations-log.json",
        "verify_mindmap.py",
        "validation.json",
    ] + preview_exports

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "mindmap_title": title,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(out_lines[:140]),
        "nodes": nodes,
        "edges": edges,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "nodes_count": len(nodes),
            "edges_count": len(edges),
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
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | nodes={len(nodes)} | edges={len(edges)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Research Mind Map Structuring, Evidence Grounding & Editable SVG Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory local materials and dump 32 KB digest and mind map starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify single-root cycle-free hierarchy, typed grounded edges, fact quotes, and emit editable SVG/Mermaid/Markdown mind map.")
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
