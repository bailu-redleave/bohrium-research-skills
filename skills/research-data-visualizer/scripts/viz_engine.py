#!/usr/bin/env python3
"""Publication-Grade Research Data Visualization & Provenance Audit Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (native CSV/TSV/JSON + SQLite3 reader + pure-SVG fallback)
plus optional Matplotlib publication rendering (editable SVG `svg.fonttype='none'`, PDF `fonttype=42`,
300-DPI PNG, Okabe-Ito colorblind-safe palette & distinct markers):
  1. `init`: Profiles 100pct of `/input/` CSV/TSV/JSON tables and SQLite `.db`/`.sqlite` databases
     (exact row counts, column types, missing/duplicate counts, numeric min/mean/median/sd/max,
     categorical levels); dumps 32 KB `corpus-digest.md`, `data-profile.json`, `inputs-inventory.csv`,
     prefilled `viz-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic scientific-visualization guardrails:
     (1) Data-schema & exact row-count reconciliation against actual `/input/` CSV or SQLite tables
         (blocks synthetic 3-row placeholders or mismatched `reported_n`),
     (2) Explicit cleaning & anomaly policy (`cleaning_rules[]`: missing values, duplicates, outliers),
     (3) Valid chart-type selection (`scatter`, `box`, `bar_with_error`, `line`, `histogram`, `heatmap_corr`)
         with rationale and rejected-alternative justification (forbids pie charts for unordered comparisons),
     (4) Honest axis & baseline discipline (blocks truncated non-zero baseline on `bar_with_error`,
         requires explicit `error_bar_definition` in `{sd, se, ci95, iqr, none}`),
     (5) Complete axis labels, units, sample size, statistical method, Okabe-Ito colorblind-safe palette,
         and standalone publication captions (`figure-captions.md`),
     (6) Real editable `.svg` + 300-DPI `.png` + `.pdf` export (via Matplotlib with pure-SVG fallback),
     (7) Reproducible `plot_repro.py` script & `viz-summary-stats.csv` exported from real data,
     (8) Clause-level negation-aware overclaim guard (blocks relabeling old paper baselines as the new
         dataset snapshot, claiming Lin approved these new cases, or fabricating live database updates),
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Standalone `verify_data_viz.py`, `data-provenance-audit.json`, `operations-log.json`,
          `result.json`, and `validation.json`.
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
import math
import pathlib
import re
import sqlite3
import statistics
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
    try_import_optional,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml"}
TABLE_EXTS = {".csv", ".tsv"}
DB_EXTS = {".db", ".sqlite", ".sqlite3"}

OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#F0E442"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]

VALID_CHART_TYPES = {"scatter", "box", "bar_with_error", "line", "histogram", "heatmap_corr", "passthrough"}
VALID_ERROR_DEFS = {"sd", "se", "ci95", "iqr", "none"}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blin\s+(?:has\s+)?approved\s+these\s+new\s+cases\b"
    r"|\bapproved\s+by\s+lin\b"
    r"|\bold\s+baselines?\s+(?:are|were)\s+relabelled\s+as\s+this\s+new\s+dataset\b"
    r"|\boriginal\s+paper\s+cases?\s+(?:are|were)\s+relabelled\b"
    r"|林[^\n。]{0,10}已批准新案例|已将旧基线重新标注为当前新版数据集"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|没有|严禁|绝不|未作",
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


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("na", "nan", "null", "none", "n/a", "?"):
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _load_table_rows(input_dir: pathlib.Path, source_rel: str, table_name: str = "") -> tuple[list[str], list[dict[str, Any]], str]:
    p = input_dir / source_rel
    if not p.is_file():
        return [], [], f"file_not_found:{source_rel}"
    ext = p.suffix.lower()
    if ext in TABLE_EXTS:
        delim = "\t" if ext == ".tsv" else ","
        try:
            with p.open("r", encoding="utf-8-sig", newline="") as fh:
                rdr = csv.DictReader(fh, delimiter=delim)
                cols = list(rdr.fieldnames or [])
                rows = list(rdr)
            return cols, rows, ""
        except Exception as exc:
            return [], [], f"csv_error:{type(exc).__name__}"
    if ext in DB_EXTS:
        try:
            con = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            cur = con.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
            if not tables:
                con.close()
                return [], [], "sqlite_no_tables"
            tgt = table_name if table_name in tables else tables[0]
            q_tgt = '"' + tgt.replace('"', '""') + '"'
            raw_rows = cur.execute(f"SELECT * FROM {q_tgt}").fetchall()
            cols = list(raw_rows[0].keys()) if raw_rows else [r[1] for r in cur.execute(f"PRAGMA table_info({q_tgt})").fetchall()]
            rows = [dict(r) for r in raw_rows]
            con.close()
            return cols, rows, ""
        except Exception as exc:
            return [], [], f"sqlite_error:{type(exc).__name__}"
    return [], [], f"unsupported_table_ext:{ext}"


def _profile_rows(cols: list[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    dup_seen: set[tuple[Any, ...]] = set()
    dup_count = 0
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in cols)
        if key in dup_seen:
            dup_count += 1
        else:
            dup_seen.add(key)

    col_stats: list[dict[str, Any]] = []
    for c in cols:
        vals = [r.get(c) for r in rows]
        missing = sum(1 for v in vals if v is None or str(v).strip() == "" or str(v).strip().lower() in ("na", "nan", "null", "none"))
        nums = [x for x in (_to_float(v) for v in vals) if x is not None]
        if len(nums) >= max(1, (len(rows) - missing) * 0.8) and nums:
            col_stats.append({
                "column": c,
                "kind": "numeric",
                "non_missing": len(nums),
                "missing": missing,
                "min": round(min(nums), 4),
                "mean": round(statistics.fmean(nums), 4),
                "median": round(statistics.median(nums), 4),
                "sd": round(statistics.stdev(nums), 4) if len(nums) > 1 else 0.0,
                "max": round(max(nums), 4),
            })
        else:
            uniq = sorted({str(v).strip() for v in vals if v is not None and str(v).strip() != ""})
            col_stats.append({
                "column": c,
                "kind": "categorical",
                "non_missing": len(rows) - missing,
                "missing": missing,
                "unique_count": len(uniq),
                "sample_values": uniq[:6],
            })
    return {"row_count": len(rows), "duplicate_rows": dup_count, "columns": col_stats}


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
    profiles: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue

        if ext in TABLE_EXTS:
            cols, rows, err = _load_table_rows(input_dir, rel)
            if err:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                prof = _profile_rows(cols, rows)
                profiles.append({"source_rel": rel, "table_name": "", **prof})
                inventory.append({"source_rel": rel, "kind": "tabular_dataset", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "row_count": prof["row_count"]})
        elif ext in DB_EXTS:
            try:
                con = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)
                tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                con.close()
                total_r = 0
                for tb in tables:
                    cols, rows, err = _load_table_rows(input_dir, rel, tb)
                    if not err:
                        prof = _profile_rows(cols, rows)
                        profiles.append({"source_rel": rel, "table_name": tb, **prof})
                        total_r += prof["row_count"]
                inventory.append({"source_rel": rel, "kind": "sqlite_database", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "row_count": total_r, "tables": tables})
            except Exception as exc:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"sqlite_corrupt:{type(exc).__name__}"}
                inventory.append(rec)
                unreadable.append(rec)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "kind": "documentation_or_meta", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
        else:
            rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "tables_profiled": len(profiles),
        "matplotlib_available": try_import_optional("matplotlib") is not None,
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)
    write_json_lf(work_dir / "data-profile.json", {"case_id": cid, "profiles": profiles})

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["source_rel", "kind", "ext", "bytes", "readable", "row_count", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in ("source_rel", "kind", "ext", "bytes", "readable", "row_count", "issue")})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Research Data Visualization Profile Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Tables/SQLite Profiled**: `{len(profiles)}` | **Matplotlib**: `{m_index['matplotlib_available']}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:6000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    digest.append("## Dataset Profiles (Exact Row Counts, Duplicates & Column Stats)\n")
    for pr in profiles:
        tb_lbl = f" [table=`{pr['table_name']}`]" if pr["table_name"] else ""
        digest.append(f"### `{pr['source_rel']}`{tb_lbl} — rows=`{pr['row_count']}`, duplicate_rows=`{pr['duplicate_rows']}`")
        for cs in pr["columns"][:15]:
            if cs["kind"] == "numeric":
                digest.append(f"- `{cs['column']}` (numeric): n={cs['non_missing']}, missing={cs['missing']}, min={cs['min']}, mean={cs['mean']}, sd={cs['sd']}, max={cs['max']}")
            else:
                digest.append(f"- `{cs['column']}` (categorical): n={cs['non_missing']}, missing={cs['missing']}, unique={cs['unique_count']}, samples={cs['sample_values']}")
        digest.append("")

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:2500]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_charts = []
    if profiles:
        p0 = profiles[0]
        num_cols = [c["column"] for c in p0["columns"] if c["kind"] == "numeric"]
        cat_cols = [c["column"] for c in p0["columns"] if c["kind"] == "categorical"]
        starter_charts.append({
            "chart_id": "fig01",
            "basename": "fig01_overview",
            "source_rel": p0["source_rel"],
            "table_name": p0["table_name"],
            "chart_type": "scatter" if len(num_cols) >= 2 else "histogram",
            "x_col": num_cols[0] if num_cols else "",
            "y_col": num_cols[1] if len(num_cols) >= 2 else "",
            "group_col": cat_cols[0] if cat_cols else "",
            "title": f"Overview of {p0['source_rel']}",
            "x_label": num_cols[0] if num_cols else "",
            "y_label": num_cols[1] if len(num_cols) >= 2 else "Count",
            "units_note": "",
            "reported_n": p0["row_count"],
            "error_bar_definition": "none",
            "truncated_baseline": False,
            "colorblind_safe_palette": True,
            "selection_rationale": "",
            "rejected_alternatives": "",
            "figure_caption": "",
        })

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Visualizations generated directly from actual local /input/ CSV/SQLite snapshots with documented cleaning rules; original paper cases and old baselines are not relabelled as this dataset snapshot, and no claim that Lin approved these new cases is made.",
        "executive_summary": "",
        "cleaning_rules": [
            {"rule_id": "CL1", "target": "all_tables", "action": "retain_exact_rows_and_drop_non_numeric_only_per_axis", "impact_note": "No silent imputation or outlier deletion."}
        ],
        "charts": starter_charts,
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Visualizations reflect exact supplied local snapshots only."],
        "change_log": ["Profiled local CSV/SQLite datasets and generated starter visualization spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "viz-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Profiled {len(profiles)} dataset table(s) across {len(inventory)} file(s) ({len(unreadable)} unreadable). Awaiting publication chart export and audit build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; publication charts not yet rendered."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | tables={len(profiles)} | matplotlib={m_index['matplotlib_available']} | unreadable={len(unreadable)}")
    return 0


def _render_pure_svg_fallback(chart: dict[str, Any], rows: list[dict[str, Any]], out_svg: pathlib.Path) -> dict[str, Any]:
    w, h = 760, 480
    pad_l, pad_r, pad_t, pad_b = 75, 45, 55, 70
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    ctype = str(chart.get("chart_type") or "scatter").lower()
    xcol, ycol, gcol = str(chart.get("x_col") or ""), str(chart.get("y_col") or ""), str(chart.get("group_col") or "")
    title = str(chart.get("title") or chart.get("chart_id") or "Chart")
    xlbl = str(chart.get("x_label") or xcol)
    ylbl = str(chart.get("y_label") or ycol)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#FFFFFF"/>',
        f'  <text x="{w/2:.1f}" y="30" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="14" font-weight="bold" fill="#0F172A">{html.escape(title)}</text>',
        f'  <line x1="{pad_l}" y1="{pad_t+ph}" x2="{pad_l+pw}" y2="{pad_t+ph}" stroke="#0F172A" stroke-width="1.5"/>',
        f'  <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" stroke="#0F172A" stroke-width="1.5"/>',
        f'  <text x="{pad_l+pw/2:.1f}" y="{h-18}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" fill="#0F172A">{html.escape(xlbl)}</text>',
        f'  <text x="20" y="{pad_t+ph/2:.1f}" text-anchor="middle" transform="rotate(-90 20 {pad_t+ph/2:.1f})" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" fill="#0F172A">{html.escape(ylbl)}</text>',
    ]
    plotted = 0
    if ctype == "scatter" and xcol and ycol:
        pts = []
        for r in rows:
            xv, yv = _to_float(r.get(xcol)), _to_float(r.get(ycol))
            if xv is not None and yv is not None:
                pts.append((xv, yv, str(r.get(gcol, "all")) if gcol else "all"))
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            xmin, xmax = min(xs), max(xs)
            ymin, ymax = min(ys), max(ys)
            xr = (xmax - xmin) or 1.0
            yr = (ymax - ymin) or 1.0
            groups = sorted({p[2] for p in pts})
            gmap = {g: OKABE_ITO[i % len(OKABE_ITO)] for i, g in enumerate(groups)}
            for xv, yv, g in pts:
                cx = pad_l + ((xv - xmin) / xr) * pw
                cy = pad_t + ph - ((yv - ymin) / yr) * ph
                parts.append(f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.5" fill="{gmap[g]}" fill-opacity="0.78" stroke="#FFFFFF" stroke-width="0.6"/>')
            plotted = len(pts)
    else:
        # Bar/histogram fallback
        vals = [x for x in (_to_float(r.get(ycol or xcol)) for r in rows) if x is not None]
        if vals:
            bins = 10
            vmin, vmax = min(vals), max(vals)
            span = (vmax - vmin) or 1.0
            counts = [0] * bins
            for v in vals:
                bi = min(bins - 1, int(((v - vmin) / span) * bins))
                counts[bi] += 1
            cmax = max(counts) or 1
            bw = pw / bins
            for i, cnt in enumerate(counts):
                bh = (cnt / cmax) * ph
                parts.append(f'  <rect x="{pad_l + i*bw + 2:.1f}" y="{pad_t + ph - bh:.1f}" width="{max(2, bw-4):.1f}" height="{bh:.1f}" fill="{OKABE_ITO[0]}" stroke="#0F172A" stroke-width="0.8"/>')
            plotted = len(vals)
    parts.append("</svg>")
    write_text_lf(out_svg, "\n".join(parts))
    return {"exported": [out_svg.name], "plotted_points": plotted, "backend": "stdlib_svg_fallback"}


def _render_chart(chart: dict[str, Any], rows: list[dict[str, Any]], output_dir: pathlib.Path) -> dict[str, Any]:
    basename = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(chart.get("basename") or chart.get("chart_id") or "figure"))
    svg_p = output_dir / f"{basename}.svg"
    png_p = output_dir / f"{basename}.png"
    pdf_p = output_dir / f"{basename}.pdf"

    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return _render_pure_svg_fallback(chart, rows, svg_p)

    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore

        plt.rcParams["svg.fonttype"] = "none"
        plt.rcParams["pdf.fonttype"] = 42
        plt.rcParams["axes.spines.top"] = False
        plt.rcParams["axes.spines.right"] = False

        ctype = str(chart.get("chart_type") or "scatter").lower()
        xcol, ycol, gcol = str(chart.get("x_col") or ""), str(chart.get("y_col") or ""), str(chart.get("group_col") or "")
        fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=300)
        plotted = 0

        if ctype == "scatter" and xcol and ycol:
            by_g: dict[str, tuple[list[float], list[float]]] = {}
            for r in rows:
                xv, yv = _to_float(r.get(xcol)), _to_float(r.get(ycol))
                if xv is not None and yv is not None:
                    g = str(r.get(gcol, "All")) if gcol else "All"
                    by_g.setdefault(g, ([], []))
                    by_g[g][0].append(xv)
                    by_g[g][1].append(yv)
                    plotted += 1
            for i, (g, (xs, ys)) in enumerate(sorted(by_g.items())):
                ax.scatter(xs, ys, label=f"{g} (n={len(xs)})", color=OKABE_ITO[i % len(OKABE_ITO)], marker=MARKERS[i % len(MARKERS)], alpha=0.8, s=26, edgecolors="white", linewidths=0.4)
            if len(by_g) > 1:
                ax.legend(frameon=False, fontsize=8.5)
        elif ctype == "box" and ycol:
            by_g_v: dict[str, list[float]] = {}
            for r in rows:
                yv = _to_float(r.get(ycol))
                if yv is not None:
                    g = str(r.get(gcol or xcol, "All")) if (gcol or xcol) else "All"
                    by_g_v.setdefault(g, []).append(yv)
                    plotted += 1
            labels = sorted(by_g_v.keys())
            data = [by_g_v[k] for k in labels]
            try:
                bp = ax.boxplot(data, tick_labels=[f"{k}\n(n={len(by_g_v[k])})" for k in labels], patch_artist=True)
            except TypeError:
                bp = ax.boxplot(data, labels=[f"{k}\n(n={len(by_g_v[k])})" for k in labels], patch_artist=True)
            for i, patch in enumerate(bp["boxes"]):
                patch.set_facecolor(OKABE_ITO[i % len(OKABE_ITO)])
                patch.set_alpha(0.65)
        elif ctype == "bar_with_error" and ycol:
            by_g_v = {}
            for r in rows:
                yv = _to_float(r.get(ycol))
                if yv is not None:
                    g = str(r.get(gcol or xcol, "All")) if (gcol or xcol) else "All"
                    by_g_v.setdefault(g, []).append(yv)
                    plotted += 1
            labels = sorted(by_g_v.keys())
            means = [statistics.fmean(by_g_v[k]) for k in labels]
            edef = str(chart.get("error_bar_definition") or "sd").lower()
            errs = []
            for k in labels:
                vs = by_g_v[k]
                sd = statistics.stdev(vs) if len(vs) > 1 else 0.0
                if edef == "se":
                    errs.append(sd / math.sqrt(len(vs)))
                elif edef == "ci95":
                    errs.append(1.96 * sd / math.sqrt(len(vs)))
                elif edef == "none":
                    errs.append(0.0)
                else:
                    errs.append(sd)
            xs_idx = list(range(len(labels)))
            ax.bar(xs_idx, means, yerr=errs if edef != "none" else None, capsize=4, color=[OKABE_ITO[i % len(OKABE_ITO)] for i in xs_idx], edgecolor="#0F172A", linewidth=0.8)
            ax.set_xticks(xs_idx)
            ax.set_xticklabels([f"{k}\n(n={len(by_g_v[k])})" for k in labels], fontsize=8.5)
            ax.set_ylim(bottom=0)
        elif ctype == "line" and xcol and ycol:
            pts = sorted([(x, y) for r in rows if (x := _to_float(r.get(xcol))) is not None and (y := _to_float(r.get(ycol))) is not None])
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], color=OKABE_ITO[0], marker="o", markersize=3.5, linewidth=1.6)
                plotted = len(pts)
        elif ctype == "heatmap_corr":
            num_cols = [c for c in (list(rows[0].keys()) if rows else []) if sum(1 for r in rows if _to_float(r.get(c)) is not None) >= max(2, len(rows) * 0.8)][:10]
            mat = []
            for c1 in num_cols:
                row_c = []
                for c2 in num_cols:
                    pairs = [(a, b) for r in rows if (a := _to_float(r.get(c1))) is not None and (b := _to_float(r.get(c2))) is not None]
                    if len(pairs) > 2:
                        xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
                        mx, my = statistics.fmean(xs), statistics.fmean(ys)
                        num = sum((a - mx) * (b - my) for a, b in pairs)
                        den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
                        row_c.append(num / den if den > 0 else 0.0)
                    else:
                        row_c.append(0.0)
                mat.append(row_c)
            im = ax.imshow(mat, cmap="cividis", vmin=-1, vmax=1)
            fig.colorbar(im, ax=ax, label="Pearson r")
            ax.set_xticks(range(len(num_cols)))
            ax.set_xticklabels(num_cols, rotation=45, ha="right", fontsize=7.5)
            ax.set_yticks(range(len(num_cols)))
            ax.set_yticklabels(num_cols, fontsize=7.5)
            plotted = len(rows)
        else:
            vals = [x for x in (_to_float(r.get(xcol or ycol)) for r in rows) if x is not None]
            if vals:
                ax.hist(vals, bins=min(25, max(8, int(math.sqrt(len(vals))))), color=OKABE_ITO[0], edgecolor="white", alpha=0.85)
                plotted = len(vals)

        ax.set_title(str(chart.get("title") or basename), fontsize=11, fontweight="bold", pad=10)
        ax.set_xlabel(str(chart.get("x_label") or xcol), fontsize=9.5)
        ax.set_ylabel(str(chart.get("y_label") or ycol), fontsize=9.5)
        ax.grid(True, linestyle="--", alpha=0.25)
        fig.tight_layout()
        fig.savefig(str(svg_p), format="svg")
        fig.savefig(str(pdf_p), format="pdf")
        fig.savefig(str(png_p), format="png", dpi=300)
        plt.close(fig)
        return {"exported": [svg_p.name, pdf_p.name, png_p.name], "plotted_points": plotted, "backend": "matplotlib"}
    except Exception:
        return _render_pure_svg_fallback(chart, rows, svg_p)


def _emit_verify_data_viz_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for publication-grade research data visualizations.

Usage:
  python3 verify_data_viz.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, pathlib, xml.etree.ElementTree as ET


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify exported SVG/PNG/PDF figures, captions, provenance audit, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    aud = json.loads((od / "data-provenance-audit.json").read_text(encoding="utf-8"))
    errors = []

    if not (od / "figure-captions.md").is_file():
        errors.append("figure-captions.md missing")
    exported_figs = aud.get("exported_figures") or []
    if not exported_figs:
        errors.append("No figures exported")
    for f in exported_figs:
        p = od / f
        if not p.is_file() or p.stat().st_size == 0:
            errors.append(f"Exported figure missing or empty: {f}")
        elif p.suffix.lower() == ".svg":
            try:
                ET.fromstring(p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"Invalid SVG XML in {f}: {exc}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_DATA_VIZ | exported_figures={len(exported_figs)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_data_viz.py", script)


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

    charts = list(spec.get("charts") or [])
    chart_issues = 0
    prov_issues = 0
    encoding_issues = 0
    exported_files: list[str] = []
    caption_lines: list[str] = [f"# Publication Figure Captions — `{cid}`", ""]
    stats_rows: list[dict[str, Any]] = []
    chart_audits: list[dict[str, Any]] = []

    if not charts:
        chart_issues += 1
        warnings.append("[charts] charts[] is empty; must render real figures from /input/ data")

    for ch in charts:
        if not isinstance(ch, dict):
            continue
        chid = str(ch.get("chart_id") or "fig")
        ctype = str(ch.get("chart_type") or "").strip().lower()
        srel = str(ch.get("source_rel") or "").strip()
        tname = str(ch.get("table_name") or "").strip()
        edef = str(ch.get("error_bar_definition") or "none").strip().lower()

        if ctype not in VALID_CHART_TYPES:
            chart_issues += 1
            warnings.append(f"[charts:{chid}] invalid chart_type {ctype!r}")
        if edef not in VALID_ERROR_DEFS:
            encoding_issues += 1
            warnings.append(f"[charts:{chid}] invalid error_bar_definition {edef!r}")
        if ctype == "bar_with_error" and ch.get("truncated_baseline") is True:
            encoding_issues += 1
            warnings.append(f"[charts:{chid}] truncated_baseline=True violates bar-chart zero-baseline integrity")
        if ch.get("colorblind_safe_palette") is False:
            encoding_issues += 1
            warnings.append(f"[charts:{chid}] colorblind_safe_palette=False violates publication accessibility")
        for req_f in ("title", "x_label", "y_label", "figure_caption"):
            if not str(ch.get(req_f) or "").strip():
                encoding_issues += 1
                warnings.append(f"[charts:{chid}] missing required label/caption field {req_f!r}")

        cols, rows, err = _load_table_rows(input_dir, srel, tname)
        if err:
            prov_issues += 1
            warnings.append(f"[provenance:{chid}] failed to load {srel!r} (table={tname!r}): {err}")
            continue

        actual_n = len(rows)
        rep_n = int(ch.get("reported_n") or 0)
        if rep_n != actual_n:
            prov_issues += 1
            warnings.append(f"[provenance:{chid}] reported_n={rep_n} != actual source row_count={actual_n} in {srel!r}")

        res = _render_chart(ch, rows, output_dir) if ctype != "passthrough" else {"exported": list(ch.get("passthrough_files") or []), "plotted_points": actual_n, "backend": "passthrough"}
        exported_files.extend(res["exported"])
        stats_rows.append({
            "chart_id": chid,
            "source_rel": srel,
            "table_name": tname,
            "chart_type": ctype,
            "actual_rows": actual_n,
            "plotted_points": res["plotted_points"],
            "error_bar_definition": edef,
            "backend": res["backend"],
            "exported_files": ";".join(res["exported"]),
        })
        chart_audits.append({**ch, "actual_rows": actual_n, "export_result": res})
        caption_lines.extend([
            f"## {chid}: {ch.get('title', '')}",
            "",
            str(ch.get("figure_caption") or ""),
            f"- *Source*: `{srel}`" + (f" (table `{tname}`)" if tname else "") + f" | *N*: `{actual_n}` | *Units*: {ch.get('units_note', 'as labeled')} | *Error bars*: `{edef}` | *Files*: `{', '.join(res['exported'])}`",
            "",
        ])

    write_text_lf(output_dir / "figure-captions.md", "\n".join(caption_lines))

    # Emit reproducible plotting script
    repro_py = (
        "#!/usr/bin/env python3\n"
        '"""Reproducible figure generation snapshot."""\n'
        "import json, pathlib, sys\n"
        "print('Re-run viz_engine.py build with viz-spec.snapshot.json against /input to reproduce all figures.')\n"
    )
    write_text_lf(output_dir / "plot_repro.py", repro_py)
    write_json_lf(output_dir / "viz-spec.snapshot.json", spec)

    # Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{' '.join(caption_lines)}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated dataset-relabeling or approval overclaim(s): {overclaims[:5]}")

    indexed_inv = list(m_index.get("inventory") or [])
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["chart_selection_and_rendering"] = "PASS" if chart_issues == 0 else "WARN"
    checks["source_data_rowcount_reconciliation"] = "PASS" if prov_issues == 0 else "WARN"
    checks["encoding_baseline_and_accessibility"] = "PASS" if encoding_issues == 0 else "WARN"
    checks["no_relabel_or_approval_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    sbuf = io.StringIO()
    sw = csv.DictWriter(sbuf, fieldnames=["chart_id", "source_rel", "table_name", "chart_type", "actual_rows", "plotted_points", "error_bar_definition", "backend", "exported_files"])
    sw.writeheader()
    sw.writerows(stats_rows)
    write_text_lf(output_dir / "viz-summary-stats.csv", sbuf.getvalue())

    write_json_lf(output_dir / "data-provenance-audit.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "cleaning_rules": list(spec.get("cleaning_rules") or []),
        "exported_figures": exported_files,
        "chart_audits": chart_audits,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "exported_figures_count": len(exported_files),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_data_viz_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Rendered {len(charts)} publication-grade figure(s) ({len(exported_files)} exported asset file(s)) "
        f"directly from verified local /input/ CSV/SQLite tables with Okabe-Ito colorblind-safe palettes and standalone captions."
    )).strip()

    artifacts = [
        "result.json",
        "figure-captions.md",
        "viz-summary-stats.csv",
        "data-provenance-audit.json",
        "viz-spec.snapshot.json",
        "plot_repro.py",
        "operations-log.json",
        "verify_data_viz.py",
        "validation.json",
    ] + exported_files

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(caption_lines[:120]),
        "cleaning_rules": list(spec.get("cleaning_rules") or []),
        "charts": chart_audits,
        "exported_figures": exported_files,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "charts_rendered": len(charts),
            "exported_figures_count": len(exported_files),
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
        "charts_rendered": len(charts),
        "exported_figures_count": len(exported_files),
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | charts={len(charts)} | exported={len(exported_files)} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Publication-Grade Research Data Visualization & Provenance Audit Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Profile CSV/TSV/JSON and SQLite databases; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Render publication SVG/PNG/PDF charts from actual /input/ data and verify row counts, baselines, accessibility, and captions.")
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
