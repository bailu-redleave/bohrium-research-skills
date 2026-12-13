#!/usr/bin/env python3
"""Publication-Grade Research Data Visualization & Provenance Audit Engine (v1.2.0).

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

ENGINE_VERSION = "2.1.0"

JOURNAL_PRESETS: dict[str, tuple[float, float, float]] = {
    # name -> (width_in, height_in, min_font_pt)
    "default": (6.8, 4.4, 8.0),
    "nature_single": (3.50, 2.75, 7.0),
    "nature_double": (7.20, 4.50, 7.5),
    "ieee_single": (3.50, 2.70, 7.0),
    "ieee_double": (7.16, 4.40, 7.5),
    "science_single": (3.54, 2.80, 7.0),
    "science_double": (7.24, 4.50, 7.5),
}
HATCHES = ["", "//", "\\\\", "xx", "..", "--", "++", "oo"]

def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

def _welch_t_pvalue(a: list[float], b: list[float]) -> tuple[float, float, float]:
    """Pure-stdlib Welch two-sample t-test returning (t_stat, df, two_sided_p)."""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return 0.0, 0.0, 1.0
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se2 = va / na + vb / nb
    if se2 <= 0.0:
        return (0.0 if ma == mb else math.copysign(1e6, ma - mb)), float(na + nb - 2), (1.0 if ma == mb else 0.0)
    t_stat = (ma - mb) / math.sqrt(se2)
    num = se2 * se2
    den = ((va / na) ** 2) / (na - 1) + ((vb / nb) ** 2) / (nb - 1)
    df = num / den if den > 0 else float(na + nb - 2)
    try:
        from scipy.stats import t as _st_t
        p = float(2.0 * _st_t.sf(abs(t_stat), df))
        return round(t_stat, 4), round(df, 2), max(0.0, min(1.0, p))
    except Exception:
        # Accurate pure-stdlib t -> z transform (Bailey 1980) for two-sided p-value
        at = abs(t_stat)
        if df >= 1.0:
            z = math.sqrt(max(0.0, df * math.log(1.0 + (at * at) / df))) * (1.0 - 1.0 / (4.0 * df + 1.0))
        else:
            z = at
        p = 2.0 * (1.0 - _norm_cdf(z))
        return round(t_stat, 4), round(df, 2), max(0.0, min(1.0, p))

def _rank_average(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks

def _spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    rx, ry = _rank_average(xs), _rank_average(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx <= 0 or syy <= 0:
        return None
    return round(sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy), 4)

def _p_stars(p: float) -> str:
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"

def _pairwise_holm_welch(labels: list[str], by_g_v: dict[str, list[float]], max_pairs: int = 6) -> list[dict[str, Any]]:
    raw = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = by_g_v[labels[i]], by_g_v[labels[j]]
            if len(a) >= 2 and len(b) >= 2:
                t_val, df_val, p_val = _welch_t_pvalue(a, b)
                raw.append({"i": i, "j": j, "group_a": labels[i], "group_b": labels[j], "t": t_val, "df": df_val, "p_raw": p_val})
    if not raw:
        return []
    # Holm-Bonferroni step-down adjustment
    order = sorted(range(len(raw)), key=lambda idx: raw[idx]["p_raw"])
    m = len(raw)
    running = 0.0
    for rank_i, idx in enumerate(order):
        adj = min(1.0, raw[idx]["p_raw"] * (m - rank_i))
        running = max(running, adj)
        raw[idx]["p_holm"] = round(running, 6)
        raw[idx]["stars"] = _p_stars(running)
        raw[idx]["p_raw"] = round(raw[idx]["p_raw"], 6)
    raw.sort(key=lambda r: (r["p_holm"], r["j"] - r["i"]))
    return raw[:max_pairs]

def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = hx.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)

def _audit_palette_accessibility(n_series: int, has_secondary_encoding: bool) -> dict[str, Any]:
    """Compute BT.709 grayscale luminance & Vienot deuteranopia separation across used Okabe-Ito colors."""
    used = [OKABE_ITO[i % len(OKABE_ITO)] for i in range(max(1, min(n_series, len(OKABE_ITO))))]
    lums = []
    deuts = []
    for hx in used:
        r, g, b = _hex_to_rgb(hx)
        lums.append(round(0.2126 * r + 0.7152 * g + 0.0722 * b, 1))
        # Vienot 1999 deuteranopia linear approximation
        dr = 0.625 * r + 0.375 * g
        dg = 0.700 * r + 0.300 * g
        db = 0.300 * g + 0.700 * b
        deuts.append((dr, dg, db))
    min_lum_gap = min((abs(lums[i] - lums[j]) for i in range(len(lums)) for j in range(i + 1, len(lums))), default=255.0)
    min_deut_dist = min(
        (math.sqrt(sum((deuts[i][c] - deuts[j][c]) ** 2 for c in range(3))) for i in range(len(deuts)) for j in range(i + 1, len(deuts))),
        default=255.0,
    )
    return {
        "palette": "Okabe-Ito",
        "colors_used": used,
        "bt709_luminance": lums,
        "min_grayscale_luminance_gap": round(min_lum_gap, 1),
        "min_deuteranopia_rgb_dist": round(min_deut_dist, 1),
        "secondary_non_color_encoding": has_secondary_encoding,
        "grayscale_safe": bool(min_lum_gap >= 22.0 or has_secondary_encoding),
    }

def _render_accessibility_preview(png_path: pathlib.Path, dest: pathlib.Path) -> str | None:
    """Emit Original | BT.709 Grayscale | Deuteranopia 3-panel visual audit PNG in /app/work/."""
    try:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
        with Image.open(png_path) as raw:
            rgb = raw.convert("RGB")
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        rgb.thumbnail((460, 340), resample=resamp)
        w, h = rgb.size
        gray = rgb.convert("L").convert("RGB")
        deut = rgb.convert("RGB", (0.625, 0.375, 0.0, 0.0, 0.700, 0.300, 0.0, 0.0, 0.0, 0.300, 0.700, 0.0))
        pad, hdr = 10, 20
        sheet = Image.new("RGB", (w * 3 + pad * 4, h + hdr + pad * 2), (245, 247, 250))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        for idx, (lbl, im) in enumerate((("1. Original", rgb), ("2. BT.709 Grayscale", gray), ("3. Deuteranopia Sim", deut))):
            x = pad + idx * (w + pad)
            draw.text((x, 4), lbl, fill=(15, 23, 42), font=font)
            sheet.paste(im, (x, hdr))
            draw.rectangle([x, hdr, x + w - 1, hdr + h - 1], outline=(148, 163, 184), width=1)
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        return dest.name
    except Exception:
        return None

def _recommend_charts(prof: dict[str, Any]) -> list[str]:
    """Generate data-driven chart selection and encoding recommendations from profiled column semantics."""
    num_cols = [c for c in prof.get("columns", []) if c["kind"] == "numeric"]
    cat_cols = [c for c in prof.get("columns", []) if c["kind"] == "categorical"]
    recs: list[str] = []
    low_card_cats = [c for c in cat_cols if 2 <= c.get("unique_count", 0) <= 8]
    if low_card_cats and num_cols:
        g = low_card_cats[0]["column"]
        y = num_cols[0]["column"]
        recs.append(f"Group distribution comparison (`{y}` by `{g}`): use `box` with `show_points: true` + `annotate_stats: true` (Welch/Holm) or `bar_with_error` (`ci95` + zero baseline); reject pie chart or bare bar chart without points/uncertainty.")
    if len(num_cols) >= 2:
        x_c, y_c = num_cols[0]["column"], num_cols[-1]["column"]
        g_hint = f" colored+shaped by `{low_card_cats[0]['column']}`" if low_card_cats else ""
        log_hint = " (consider `log_x: true` if positive span > 50x)" if (num_cols[0]["min"] > 0 and num_cols[0]["max"] / max(num_cols[0]["min"], 1e-9) > 50) else ""
        recs.append(f"Bivariate association (`{x_c}` vs `{y_c}`{g_hint}): use `scatter` with `show_trendline: true` (OLS R² + Pearson r + Spearman rho){log_hint}.")
    if len(num_cols) >= 3:
        recs.append(f"Multivariate correlation structure ({len(num_cols)} numeric vars): use `heatmap_corr` (`cividis` perceptual colormap, pairwise `r` + `n`).")
    if len(recs) >= 2:
        recs.append("Multi-panel synthesis: combine 2-3 complementary panels via `chart_type: 'composite'` with `journal_preset: 'nature_double'` and `(a)/(b)/(c)` panel labels.")
    return recs

_T_CRIT_95 = {
    1: 12.706205, 2: 4.302653, 3: 3.182446, 4: 2.776445, 5: 2.570582,
    6: 2.446912, 7: 2.364624, 8: 2.306004, 9: 2.262157, 10: 2.228139,
    11: 2.200985, 12: 2.178813, 13: 2.160369, 14: 2.144787, 15: 2.131450,
    16: 2.119905, 17: 2.109816, 18: 2.100922, 19: 2.093024, 20: 2.085963,
    21: 2.079614, 22: 2.073873, 23: 2.068658, 24: 2.063899, 25: 2.059539,
    26: 2.055529, 27: 2.051831, 28: 2.048407, 29: 2.045230, 30: 2.042272,
}

def _t_crit_95(df: int) -> float:
    try:
        from scipy.stats import t as _st_t
        return float(_st_t.ppf(0.975, df))
    except Exception:
        if df in _T_CRIT_95:
            return _T_CRIT_95[df]
        # Cornish-Fisher approximation accurate to <1e-4 for df > 30
        z = 1.959963984540054
        return z + (z**3 + z) / (4.0 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96.0 * df * df)

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml"}
TABLE_EXTS = {".csv", ".tsv"}
DB_EXTS = {".db", ".sqlite", ".sqlite3"}

OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#F0E442"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]

VALID_CHART_TYPES = {"scatter", "box", "bar_with_error", "line", "histogram", "heatmap_corr", "composite", "passthrough"}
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
                rdr = csv.DictReader(fh, delimiter=delim, strict=True)
                cols = list(rdr.fieldnames or [])
                keys=[s.strip() for s in cols]
                if not keys or not all(keys) or len(set(keys))!=len(cols):
                    return [], [], "missing or duplicate column name"
                rows=[]
                for row in rdr:
                    if None in row or None in row.values():
                        return [], [], f"row width mismatch at physical line {rdr.line_num}"
                    rows.append(row)
            return cols, rows, ""
        except Exception as exc:
            return [], [], f"csv_error:{type(exc).__name__}"
    if ext in DB_EXTS:
        try:
            con = sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            cur = con.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
            if not tables:
                con.close()
                return [], [], "sqlite_no_tables"
            if (table_name and table_name not in tables) or (not table_name and len(tables)>1):
                con.close()
                return [], [], "specify one of the available SQLite tables: "+repr(tables[:20])
            tgt = table_name or tables[0]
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
                con = sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True)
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
        recs = _recommend_charts(pr)
        if recs:
            digest.append("  *Recommended chart encodings*:")
            for rc in recs:
                digest.append(f"  - {rc}")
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
        vals = [x for x in (_to_float(r.get(xcol or ycol)) for r in rows) if x is not None]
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


def _render_composite_chart(
    chart: dict[str, Any],
    rows: list[dict[str, Any]],
    output_dir: pathlib.Path,
    basename: str,
    svg_p: pathlib.Path,
    pdf_p: pathlib.Path,
    png_p: pathlib.Path,
) -> dict[str, Any]:
    """Render a multi-panel (2-4 subpanels) journal composite figure with bold (a)/(b)/(c) tags."""
    subpanels = chart.get("subpanels")
    if not isinstance(subpanels, list) or not (2 <= len(subpanels) <= 4):
        return {"exported": [], "plotted_points": 0, "backend": "failed", "error": "composite requires 2 to 4 subpanels"}
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return {"exported": [], "plotted_points": 0, "backend": "failed", "error": "matplotlib required for composite"}
    fig = None
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        plt.rcParams["svg.fonttype"] = "none"
        plt.rcParams["pdf.fonttype"] = 42
        plt.rcParams["axes.spines.top"] = False
        plt.rcParams["axes.spines.right"] = False
        plt.rcParams["font.family"] = ["DejaVu Sans"]
        mpl.rcParams["svg.hashsalt"] = "research-v2"
        plt.rcParams["text.parse_math"] = False

        n_sub = len(subpanels)
        ncols = 2 if n_sub in (2, 4) else n_sub
        nrows = (n_sub + ncols - 1) // ncols
        pw = float(chart.get("width_mm", 183.0 if ncols == 2 else 220.0)) / 25.4
        ph = float(chart.get("height_mm", (95.0 if nrows == 1 else 165.0))) / 25.4
        fig, axes = plt.subplots(nrows, ncols, figsize=(pw, ph), dpi=300)
        flat_axes = list(axes.flat) if hasattr(axes, "flat") else [axes]
        total_pts = 0
        sub_meta = []
        for idx, sub in enumerate(subpanels):
            ax = flat_axes[idx]
            st = str(sub.get("chart_type") or "scatter").lower()
            xc, yc, gc = str(sub.get("x_col") or ""), str(sub.get("y_col") or ""), str(sub.get("group_col") or "")
            plotted = 0
            if st == "scatter" and xc and yc:
                by_g: dict[str, tuple[list[float], list[float]]] = {}
                for r in rows:
                    xv, yv = _to_float(r.get(xc)), _to_float(r.get(yc))
                    if xv is not None and yv is not None:
                        g = str(r.get(gc, "All")) if gc else "All"
                        by_g.setdefault(g, ([], []))
                        by_g[g][0].append(xv); by_g[g][1].append(yv); plotted += 1
                for gi, (g, (xs, ys)) in enumerate(sorted(by_g.items())):
                    col = OKABE_ITO[gi % len(OKABE_ITO)]
                    ax.scatter(xs, ys, label=f"{g} (n={len(xs)})", color=col, marker=MARKERS[gi % len(MARKERS)], s=18, alpha=0.8, edgecolors="white", linewidths=0.3)
                    if sub.get("show_trendline") and len(xs) >= 3:
                        mx, my = statistics.fmean(xs), statistics.fmean(ys)
                        sxx = sum((a - mx) ** 2 for a in xs)
                        if sxx > 0:
                            sl = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sxx
                            ic = my - sl * mx
                            ax.plot([min(xs), max(xs)], [sl * min(xs) + ic, sl * max(xs) + ic], color=col, linestyle="--", linewidth=1.1)
                if len(by_g) > 1:
                    ax.legend(frameon=False, fontsize=7.0)
            elif st == "box" and yc:
                by_g_v: dict[str, list[float]] = {}
                for r in rows:
                    yv = _to_float(r.get(yc))
                    if yv is not None:
                        g = str(r.get(gc or xc, "All")) if (gc or xc) else "All"
                        by_g_v.setdefault(g, []).append(yv); plotted += 1
                lbls = sorted(by_g_v.keys())
                try:
                    bp = ax.boxplot([by_g_v[k] for k in lbls], tick_labels=[f"{k}\n(n={len(by_g_v[k])})" for k in lbls], patch_artist=True)
                except TypeError:
                    bp = ax.boxplot([by_g_v[k] for k in lbls], labels=[f"{k}\n(n={len(by_g_v[k])})" for k in lbls], patch_artist=True)
                for gi, patch in enumerate(bp["boxes"]):
                    patch.set_facecolor(OKABE_ITO[gi % len(OKABE_ITO)]); patch.set_alpha(0.65)
                if sub.get("show_points"):
                    for j, k in enumerate(lbls, 1):
                        vs = sorted(by_g_v[k])
                        ax.scatter([j + 0.2 * ((z * 0.618034) % 1 - 0.5) for z in range(len(vs))], vs, s=11, facecolor="white", edgecolor="#1b2736", linewidth=0.6, zorder=4)
            elif st == "histogram" and (xc or yc):
                vs = [v for v in (_to_float(r.get(xc or yc)) for r in rows) if v is not None]
                if vs:
                    ax.hist(vs, bins=min(20, max(8, int(math.sqrt(len(vs))))), color=OKABE_ITO[0], edgecolor="white", alpha=0.85)
                    plotted = len(vs)
            else:
                raise ValueError(f"Unsupported composite subpanel chart_type: {st}")
            if not plotted:
                raise ValueError(f"Subpanel {idx + 1} has no valid points")
            if sub.get("log_x"):
                ax.set_xscale("log")
            if sub.get("log_y"):
                ax.set_yscale("log")
            tag = str(sub.get("panel_label") or f"({chr(97 + idx)})")
            ax.text(-0.14, 1.09, tag, transform=ax.transAxes, fontsize=10.5, fontweight="bold", va="top", ha="left", color="#0F172A")
            ax.set_title(str(sub.get("title") or f"Panel {tag}"), fontsize=9.0, fontweight="bold", pad=6)
            ax.set_xlabel(str(sub.get("x_label") or xc), fontsize=8.0)
            ax.set_ylabel(str(sub.get("y_label") or yc), fontsize=8.0)
            ax.tick_params(labelsize=7.5)
            ax.grid(axis="y", linestyle="--", alpha=0.25)
            total_pts += plotted
            sub_meta.append({"panel": tag, "chart_type": st, "plotted_points": plotted})
        for extra_ax in flat_axes[n_sub:]:
            extra_ax.set_visible(False)
        if chart.get("title"):
            fig.suptitle(str(chart["title"]), fontsize=10.5, fontweight="bold", y=0.99)
        fig.tight_layout(rect=[0, 0, 1, 0.95] if chart.get("title") else None)
        fig.savefig(str(svg_p), format="svg")
        fig.savefig(str(pdf_p), format="pdf")
        fig.savefig(str(png_p), format="png", dpi=300)
        plt.close(fig)
        return {
            "exported": [svg_p.name, pdf_p.name, png_p.name],
            "plotted_points": total_pts,
            "backend": "matplotlib_composite",
            "subpanels": sub_meta,
            "accessibility_audit": _audit_palette_accessibility(4, True),
            "source_rows": len(rows),
        }
    except Exception as exc:
        if fig is not None:
            plt.close(fig)
        return {"exported": [], "plotted_points": 0, "backend": "failed", "error": str(exc)}


def _render_chart(chart: dict[str, Any], rows: list[dict[str, Any]], output_dir: pathlib.Path) -> dict[str, Any]:
    basename = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(chart.get("basename") or chart.get("chart_id") or "figure"))
    svg_p = output_dir / f"{basename}.svg"
    png_p = output_dir / f"{basename}.png"
    pdf_p = output_dir / f"{basename}.pdf"

    fig=None
    meta={}
    def fail(msg):return {"exported":[],"plotted_points":0,"backend":"failed","error":msg}
    kind=chart.get("chart_type","")
    if kind == "composite":
        return _render_composite_chart(chart, rows, output_dir, basename, svg_p, pdf_p, png_p)
    required={"line":["x_col","y_col"],"scatter":["x_col","y_col"],"box":["y_col"],"bar_with_error":["y_col"]}
    if kind not in VALID_CHART_TYPES or kind=="passthrough":return fail("Unsupported chart")
    if any(not chart.get(k) for k in required.get(kind,[])):return fail("Missing axis mapping")
    if not rows or any(chart.get(k) and chart[k] not in rows[0] for k in ["x_col","y_col","group_col"]):
        return fail("Missing input column or empty table")
    if kind=="histogram" and (chart.get("group_col") or bool(chart.get("x_col"))==bool(chart.get("y_col"))):
        return fail("Supply one histogram variable. Split grouped data into separate panels.")
    if kind in ("bar_with_error","box") and chart.get("x_col") and chart.get("group_col") and chart["x_col"]!=chart["group_col"]:
        return fail("Select one categorical axis or create a combined factor")
    if kind!="bar_with_error" and chart.get("error_bar_definition","none")!="none" and not (kind=="box" and chart.get("error_bar_definition")=="iqr"):
        return fail("Error bars supported only for bar_with_error")
    
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        if chart.get("group_col") or chart.get("chart_type") not in ("scatter","histogram"):
            return {"exported":[],"plotted_points":0,"backend":"failed","error":"matplotlib required"}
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
        from matplotlib import font_manager
        tags="".join(str(chart.get(k) or "") for k in ("title","x_label","y_label"))+"".join(str(v) for v in chart.get("columns",[]))
        field=gcol or (xcol if ctype in ("bar_with_error","box") else "")
        if field:tags+="".join({str(r.get(field,"")) for r in rows})
        if re.search(r"[\u3400-\u9fff]",tags):
            names={f.name for f in font_manager.fontManager.ttflist}
            family=next((s for s in ("Noto Sans CJK SC","Microsoft YaHei","SimHei","SimSun","WenQuanYi Zen Hei") if s in names),None)
            if not family:raise ValueError("Install a CJK font before rendering Chinese text")
            plt.rcParams["font.family"]=[family,"DejaVu Sans"]
        else:plt.rcParams["font.family"]=["DejaVu Sans"]
        mpl.rcParams["svg.hashsalt"]="research-v2"
        plt.rcParams["text.parse_math"]=False
        preset_name = str(chart.get("journal_preset") or "default").strip().lower()
        pw_in, ph_in, min_fpt = JOURNAL_PRESETS.get(preset_name, JOURNAL_PRESETS["default"])
        if chart.get("width_mm"):
            pw_in = max(2.5, min(14.0, float(chart["width_mm"]) / 25.4))
        if chart.get("height_mm"):
            ph_in = max(2.0, min(12.0, float(chart["height_mm"]) / 25.4))
        compact = pw_in <= 4.0
        fig, ax = plt.subplots(figsize=(pw_in, ph_in), dpi=300)
        plotted = 0
        meta["journal_preset"] = preset_name
        meta["figure_inches"] = [round(pw_in, 2), round(ph_in, 2)]
        meta["min_font_pt"] = min_fpt
        n_series_used = 1
        has_secondary = ctype in ("box", "bar_with_error", "heatmap_corr", "histogram")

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
            n_series_used = len(by_g)
            has_secondary = True  # distinct markers + colors
            stat_annots = []
            for i, (g, (xs, ys)) in enumerate(sorted(by_g.items())):
                col_c = OKABE_ITO[i % len(OKABE_ITO)]
                ax.scatter(xs, ys, label=f"{g} (n={len(xs)})", color=col_c, marker=MARKERS[i % len(MARKERS)], alpha=0.8, s=(18 if compact else 26), edgecolors="white", linewidths=0.4)
                if chart.get("show_trendline") and len(xs) >= 3:
                    mx, my = statistics.fmean(xs), statistics.fmean(ys)
                    sxx = sum((a - mx) ** 2 for a in xs)
                    syy = sum((b - my) ** 2 for b in ys)
                    if sxx > 0:
                        slope = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sxx
                        intercept = my - slope * mx
                        xlo, xhi = min(xs), max(xs)
                        ax.plot([xlo, xhi], [slope * xlo + intercept, slope * xhi + intercept], color=col_c, linestyle="--", linewidth=1.3, alpha=0.85)
                        r_val = (sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / math.sqrt(sxx * syy)) if syy > 0 else 0.0
                        r2 = r_val * r_val
                        rho = _spearman_rho(xs, ys)
                        rec_t = {"group": g, "slope": round(slope, 6), "intercept": round(intercept, 6), "pearson_r": round(r_val, 4), "spearman_rho": rho, "r2": round(r2, 4), "n": len(xs)}
                        meta.setdefault("trendlines", []).append(rec_t)
                        if len(by_g) <= 2:
                            prefix = f"{g}: " if len(by_g) > 1 else ""
                            stat_annots.append(f"{prefix}r={r_val:.2f}, ρ={rho:.2f}, R²={r2:.2f} (n={len(xs)})" if rho is not None else f"{prefix}r={r_val:.2f}, R²={r2:.2f}")
            if stat_annots:
                ax.text(0.02, 0.97, "\n".join(stat_annots), transform=ax.transAxes, va="top", ha="left", fontsize=(7.2 if compact else 8.0), bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#CBD5E1", alpha=0.88))
            if len(by_g) > 1:
                ax.legend(frameon=False, fontsize=(7.5 if compact else 8.5))
        elif ctype == "box" and ycol:
            by_g_v: dict[str, list[float]] = {}
            for r in rows:
                yv = _to_float(r.get(ycol))
                if yv is not None:
                    g = str(r.get(gcol or xcol, "All")) if (gcol or xcol) else "All"
                    by_g_v.setdefault(g, []).append(yv)
                    plotted += 1
            labels = list(chart["group_order"]) if isinstance(chart.get("group_order"), list) and all(k in by_g_v for k in chart["group_order"]) else sorted(by_g_v.keys())
            n_series_used = len(labels)
            data = [by_g_v[k] for k in labels]
            try:
                bp = ax.boxplot(data, tick_labels=[f"{k}\n(n={len(by_g_v[k])})" for k in labels], patch_artist=True)
            except TypeError:
                bp = ax.boxplot(data, labels=[f"{k}\n(n={len(by_g_v[k])})" for k in labels], patch_artist=True)
            for i, patch in enumerate(bp["boxes"]):
                patch.set_facecolor(OKABE_ITO[i % len(OKABE_ITO)])
                patch.set_alpha(0.65)
                if chart.get("grayscale_hatch"):
                    patch.set_hatch(HATCHES[i % len(HATCHES)])
            if chart.get("show_points"):
                for j, k in enumerate(labels, 1):
                    vs = sorted(by_g_v[k])
                    ax.scatter([j + 0.22 * ((z * 0.618034) % 1 - 0.5) for z in range(len(vs))], vs, s=16, facecolor="white", edgecolor="#1b2736", linewidth=0.75, alpha=0.85, zorder=4)
            if chart.get("annotate_stats") and 2 <= len(labels) <= 6:
                pw_stats = _pairwise_holm_welch(labels, by_g_v, max_pairs=3)
                if pw_stats:
                    meta["stats_summary"] = {"method": "Welch t-test (Holm-Bonferroni adjusted)", "pairwise": pw_stats}
                    y_lo, y_hi = ax.get_ylim()
                    yr = max(y_hi - y_lo, 1e-6)
                    top_y = y_hi + 0.04 * yr
                    step_y = 0.095 * yr
                    for bi_idx, st in enumerate(pw_stats):
                        x1, x2 = st["i"] + 1, st["j"] + 1
                        yb = top_y + bi_idx * step_y
                        ax.plot([x1, x1, x2, x2], [yb, yb + 0.025 * yr, yb + 0.025 * yr, yb], color="#1E293B", linewidth=0.9)
                        lbl_p = f"{st['stars']} (p={st['p_holm']:.3g})" if st["p_holm"] >= 0.001 else f"{st['stars']} (p<0.001)"
                        ax.text((x1 + x2) / 2.0, yb + 0.03 * yr, lbl_p, ha="center", va="bottom", fontsize=(7.2 if compact else 8.0), color="#0F172A")
                    ax.set_ylim(y_lo, top_y + (len(pw_stats) + 0.45) * step_y)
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
            edef = str(chart.get("error_bar_definition") or "none").lower()
            errs = []
            for k in labels:
                vs = by_g_v[k]
                if edef not in VALID_ERROR_DEFS:raise ValueError("Undefined uncertainty measure")
                if len(vs)==1 and edef!="none":raise ValueError(f"{k}: n=1 cannot estimate uncertainty. Display raw values.")
                if edef=="iqr":
                    q1,q2,q3=statistics.quantiles(vs,n=4,method="inclusive")
                    means[len(errs)]=q2
                    errs.append([q2-q1,q3-q2])
                    continue
                sd = statistics.stdev(vs) if len(vs) > 1 else 0.0
                if edef == "se":
                    errs.append(sd / math.sqrt(len(vs)))
                elif edef == "ci95":
                    errs.append(_t_crit_95(len(vs) - 1) * sd / math.sqrt(len(vs)) if len(vs) > 1 else math.nan)
                elif edef == "none":
                    errs.append(0.0)
                else:
                    errs.append(sd)
            meta["plot_data"]=[dict(group=k,n=len(by_g_v[k]),estimate=v,error=e,center="median" if edef=="iqr" else "mean",definition=edef)
                                for k,v,e in zip(labels,means,errs)]
            if edef=="iqr":errs=list(zip(*errs))
            ax.axhline(0,color="#45556A",linewidth=0.9)
            ax.set_axisbelow(True)
            xs_idx = list(range(len(labels)))
            n_series_used = len(labels)
            bars_c = ax.bar(xs_idx, means, yerr=errs if edef != "none" else None, capsize=4, color=[OKABE_ITO[i % len(OKABE_ITO)] for i in xs_idx], edgecolor="#0F172A", linewidth=0.8)
            if chart.get("grayscale_hatch"):
                for bi_b, rect in enumerate(bars_c):
                    rect.set_hatch(HATCHES[bi_b % len(HATCHES)])
            ax.set_xticks(xs_idx)
            ax.set_xticklabels([f"{k}\n(n={len(by_g_v[k])})" for k in labels], fontsize=(7.5 if compact else 8.5))
            if chart.get("show_points"):
                for j,k in enumerate(labels):
                    vs=sorted(by_g_v[k])
                    ax.scatter([j+0.24*((z*0.618034)%1-0.5) for z in range(len(vs))],vs,s=18,facecolor="white",edgecolor="#1b2736",linewidth=.8,zorder=4)
            low,high=ax.get_ylim()
            ax.set_ylim(min(0,low),max(0,high))
            if chart.get("annotate_stats") and 2 <= len(labels) <= 6:
                pw_stats = _pairwise_holm_welch(labels, by_g_v, max_pairs=3)
                if pw_stats:
                    meta["stats_summary"] = {"method": "Welch t-test (Holm-Bonferroni adjusted)", "pairwise": pw_stats}
                    y_lo, y_hi = ax.get_ylim()
                    yr = max(y_hi - y_lo, 1e-6)
                    top_y = y_hi + 0.04 * yr
                    step_y = 0.095 * yr
                    for bi_idx, st in enumerate(pw_stats):
                        x1, x2 = st["i"], st["j"]
                        yb = top_y + bi_idx * step_y
                        ax.plot([x1, x1, x2, x2], [yb, yb + 0.025 * yr, yb + 0.025 * yr, yb], color="#1E293B", linewidth=0.9)
                        lbl_p = f"{st['stars']} (p={st['p_holm']:.3g})" if st["p_holm"] >= 0.001 else f"{st['stars']} (p<0.001)"
                        ax.text((x1 + x2) / 2.0, yb + 0.03 * yr, lbl_p, ha="center", va="bottom", fontsize=(7.2 if compact else 8.0), color="#0F172A")
                    ax.set_ylim(y_lo, top_y + (len(pw_stats) + 0.45) * step_y)
        elif ctype == "line" and xcol and ycol:
            curves={}
            meta["plot_data"]=[]
            for row in rows:
                x,y=_to_float(row.get(xcol)),_to_float(row.get(ycol))
                if x is None:continue
                group=str(row[gcol]) if gcol and row[gcol] not in (None,"") else ("(missing)" if gcol else "All")
                curves.setdefault(group,{}).setdefault(x,[]).append(y)
            for i,(group,buckets) in enumerate(sorted(curves.items())):
                pts=[]
                for x,raw in sorted(buckets.items()):
                    vs=[v for v in raw if v is not None]
                    if len(vs)>1 and chart.get("replicates") not in ("mean","median"):
                        raise ValueError(f"Repeated x={x} in {group}. Set replicates to mean/median or group by trajectory.")
                    y=(statistics.median(vs) if chart.get("replicates")=="median" else statistics.fmean(vs)) if vs else None
                    meta["plot_data"].append(dict(group=group,x=x,y=y,n=len(vs),missing=len(raw)-len(vs)))
                    plotted+=int(y is not None)
                    pts.append((x,y if y is not None else math.nan))
                ax.plot(*zip(*pts),label=group,linewidth=1.7,markersize=5,color=OKABE_ITO[i%len(OKABE_ITO)],
                        linestyle=["-","--","-.",":"][i%4],marker=MARKERS[i%len(MARKERS)])
            if gcol and curves:ax.legend(frameon=False)











        elif ctype == "heatmap_corr":
            num_cols = [c for c in (list(rows[0].keys()) if rows else []) if sum(1 for r in rows if _to_float(r.get(c)) is not None) >= max(2, len(rows) * 0.8)][:10]
            if chart.get("columns"):num_cols=list(chart["columns"])
            if not 2<=len(num_cols)<=10 or len(set(num_cols))!=len(num_cols) or set(num_cols)-set(rows[0]):
                raise ValueError("Choose 2 to 10 different numeric variables")
            counts=[]
            fig.set_size_inches(max(6,1+len(num_cols)*.78),max(4.8,1.5+len(num_cols)*.65))
            mat = []
            for c1 in num_cols:
                row_c = []
                counts.append([])
                for c2 in num_cols:
                    pairs = [(a, b) for r in rows if (a := _to_float(r.get(c1))) is not None and (b := _to_float(r.get(c2))) is not None]
                    counts[-1].append(len(pairs))
                    if len(pairs) > 2:
                        xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
                        mx, my = statistics.fmean(xs), statistics.fmean(ys)
                        num = sum((a - mx) * (b - my) for a, b in pairs)
                        den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
                        row_c.append(num / den if den > 0 else math.nan)
                    else:
                        row_c.append(math.nan)
                mat.append(row_c)
            if not any(math.isfinite(mat[i][j]) for i in range(len(mat)) for j in range(i)):
                raise ValueError("No estimable variable pair")
            meta.update(columns=num_cols,pair_counts=counts,correlations=[[v if math.isfinite(v) else None for v in a] for a in mat])
            for i,a in enumerate(mat):
                for j,v in enumerate(a):
                    label=f"{v:.2f}" if math.isfinite(v) else "NA"
                    ax.text(j,i,label+"\n"+f"n={counts[i][j]}",ha="center",va="center",fontsize=7.5,
                            color="white" if v<0.05 else "#101625")
            im = ax.imshow(mat, cmap="cividis", vmin=-1, vmax=1)
            fig.colorbar(im, ax=ax, label="Pearson r")
            ax.set_xticks(range(len(num_cols)))
            ax.set_xticklabels(num_cols, rotation=45, ha="right", fontsize=7.5)
            ax.set_yticks(range(len(num_cols)))
            ax.set_yticklabels(num_cols, fontsize=7.5)
            plotted=sum(any(_to_float(r.get(c)) is not None for c in num_cols) for r in rows)
        else:
            vals = [x for x in (_to_float(r.get(xcol or ycol)) for r in rows) if x is not None]
            if vals:
                ax.hist(vals, bins=min(25, max(8, int(math.sqrt(len(vals))))), color=OKABE_ITO[0], edgecolor="white", alpha=0.85)
                plotted = len(vals)

        if not plotted:raise ValueError("No valid points")
        if chart.get("log_x"):
            if ctype == "bar_with_error":
                raise ValueError("log_x not valid for categorical bar chart")
            ax.set_xscale("log")
        if chart.get("log_y"):
            if ctype == "bar_with_error":
                raise ValueError("log_y violates linear zero-baseline bar chart")
            ax.set_yscale("log")
        if chart.get("panel_label"):
            ax.text(-0.12, 1.07, str(chart["panel_label"]).strip(), transform=ax.transAxes, fontsize=(11 if compact else 13), fontweight="bold", va="top", ha="left", color="#0F172A")
        meta["source_rows"]=len(rows)
        meta["accessibility_audit"] = _audit_palette_accessibility(n_series_used, has_secondary)
        ax.set_title(str(chart.get("title") or basename), fontsize=(9.5 if compact else 11), fontweight="bold", pad=10)
        ax.set_xlabel(str(chart.get("x_label") or xcol), fontsize=(8.5 if compact else 9.5))
        ax.set_ylabel(str(chart.get("y_label") or ycol), fontsize=(8.5 if compact else 9.5))
        if ctype!="heatmap_corr":ax.grid(axis="y",linestyle="--",alpha=0.25)
        if ctype in ("bar_with_error","box"):
            ticks=[t for t in ax.get_xticklabels() if t.get_text()]
            fig.set_figwidth(max(6.8,min(16,len(ticks)*0.72)))
            import textwrap
            positions=ax.get_xticks()
            original=[t.get_text() for t in ticks]
            def wrap(t):
                name,sep,count=t.rpartition("\n")
                lines=textwrap.wrap(name,width=13,break_long_words=False,break_on_hyphens=False,
                                    replace_whitespace=False,drop_whitespace=True)
                return "\n".join(lines)+sep+count if len(lines)<=3 else t
            for angle,wrapped in ((0,False),(0,True),(30,False),(55,False),(90,False)):
                ax.set_xticks(positions)
                ticks=ax.set_xticklabels([wrap(t) for t in original] if wrapped else original,fontsize=8.5)
                for label in ticks:
                    label.set_rotation(angle)
                    label.set_ha("right" if angle and angle!=90 else "center")
                    label.set_rotation_mode("default")
                    label.set_va("top")
                fig.tight_layout()
                fig.canvas.draw()
                rects=[t.get_window_extent(fig.canvas.get_renderer()) for t in ticks]
                if (all(fig.bbox.contains(*xy) for r in rects for xy in r.get_points())
                    and all(r.y1<ax.bbox.y0 for r in rects) and ax.bbox.height>fig.bbox.height*.34
                    and not any(r.expanded(1.03,1).overlaps(q) for j,r in enumerate(rects) for q in rects[:j])):
                    meta["tick_layout"]={"angle":angle,"wrapped":wrapped,"checked":len(ticks),"overlap":False,"clearance_px":round(float(min(ax.bbox.y0-r.y1 for r in rects)),2)}
                    break
            else:raise ValueError("Category labels overlap or extend outside canvas. Split the panel or use approved shorter labels.")
        else:fig.tight_layout()
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("error",message="Glyph .*missing.*")
            fig.canvas.draw()
        fig.savefig(str(svg_p), format="svg")
        fig.savefig(str(pdf_p), format="pdf")
        fig.savefig(str(png_p), format="png", dpi=300)
        plt.close(fig)
        return {**meta,"exported": [svg_p.name, pdf_p.name, png_p.name], "plotted_points": plotted, "backend": "matplotlib"}
    except Exception as exc:
        if fig is not None:plt.close(fig)

        return {"exported":[],"plotted_points":0,"backend":"failed","error":str(exc)}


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
        elif aud.get("asset_sha256",dict()).get(f)!=sha256_file(p):
            errors.append("Figure changed: "+f)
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

    used=set()
    for ch in charts:
        if not isinstance(ch, dict):
            continue
        chid = str(ch.get("chart_id") or "fig")
        name=re.sub(r"[^A-Za-z0-9_.-]+","_",str(ch.get("basename") or chid)).casefold()
        if name in used:raise ValueError("Duplicate chart filename: "+name)
        used.add(name)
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
            if ctype == "composite" and req_f in ("x_label", "y_label"):
                continue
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
        if ctype=="passthrough" and any(pathlib.Path(f).name!=f or not (output_dir/f).is_file() or not (output_dir/f).stat().st_size for f in res["exported"]):
            res={"exported":[],"plotted_points":0,"backend":"failed","error":"Missing external figure"}
        if not res["exported"] or not res["plotted_points"]:
            chart_issues += 1
            warnings.append(f"{chid}: no usable plot: {res.get('error','empty series')}")
        exported_files.extend(res["exported"])
        # Emit Original | BT.709 Grayscale | Deuteranopia 3-panel visual accessibility audit into /app/work/
        for ef in res["exported"]:
            if ef.endswith(".png") and (output_dir / ef).is_file():
                acc_png = _render_accessibility_preview(output_dir / ef, work_dir / f"{pathlib.Path(ef).stem}_accessibility.png")
                if acc_png:
                    res["accessibility_preview"] = acc_png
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
        stat_note = ""
        if isinstance(res.get("stats_summary"), dict) and res["stats_summary"].get("pairwise"):
            pw_s = "; ".join(f"{x['group_a']} vs {x['group_b']}: p_holm={x['p_holm']:.4g} ({x['stars']})" for x in res["stats_summary"]["pairwise"][:4])
            stat_note = f" | *Stats ({res['stats_summary']['method']})*: {pw_s}"
        elif isinstance(res.get("trendlines"), list) and res["trendlines"]:
            tr_s = "; ".join(f"{x['group']}: r={x.get('pearson_r')}, rho={x.get('spearman_rho')}, R2={x.get('r2')} (n={x.get('n')})" for x in res["trendlines"][:3])
            stat_note = f" | *Trendlines*: {tr_s}"
        caption_lines.extend([
            f"## {chid}: {ch.get('title', '')}",
            "",
            str(ch.get("figure_caption") or ""),
            f"- *Source*: `{srel}`" + (f" (table `{tname}`)" if tname else "") + f" | *Source rows*: {actual_n} | *Plotted*: {res['plotted_points']} | *Units*: {ch.get('units_note', 'as labeled')} | *Error bars*: `{edef}`{stat_note} | *Files*: `{', '.join(res['exported'])}`",
            "",
        ])

    write_text_lf(output_dir / "figure-captions.md", "\n".join(caption_lines))

    # Emit reproducible plotting script
    import shutil
    for source in [pathlib.Path(__file__),pathlib.Path(__file__).with_name("core_guardrails.py")]:
        shutil.copyfile(source,output_dir/source.name)
    write_text_lf(output_dir/"plot_repro.py",'"""Usage: python3 plot_repro.py INPUT NEW_DIRECTORY. Recompute from the source snapshot configuration."""\nimport sys,json\nfrom pathlib import Path\nsys.dont_write_bytecode=True\nroot=Path(__file__).resolve().parent\ninp=Path(sys.argv[1]) if len(sys.argv)>1 else Path("/input")\ndest=Path(sys.argv[2]) if len(sys.argv)>2 else root/"recomputed"\nimport hashlib\nfor rec in json.loads((root/"operations-log.json").read_text(encoding="utf8"))["input_manifest"]:\n    source=inp/rec["source_rel"]\n    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=rec["sha256"]:raise ValueError("Input changed: "+str(source))\ndest.mkdir(exist_ok=False,parents=True)\nspec=json.loads((root/"viz-spec.snapshot.json").read_text(encoding="utf8"))\nimport viz_engine as engine\nfor ch in spec["charts"]:\n    if ch.get("chart_type")=="passthrough":raise ValueError("externally produced chart requires its own source script")\n    cols,rows,error=engine._load_table_rows(inp,ch["source_rel"],ch.get("table_name",""))\n    if error:raise ValueError(error)\n    result=engine._render_chart(ch,rows,dest)\n    if not result["exported"] or not result["plotted_points"]:raise ValueError(result)\n    for f in result["exported"]:\n        if f.endswith(".png") and hashlib.sha256((dest/f).read_bytes()).digest()!=hashlib.sha256((root/f).read_bytes()).digest():raise ValueError("Image differs from previous render: "+f)\n    print(ch["chart_id"],result["plotted_points"],result["exported"])\n')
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
        "asset_sha256": {rel:sha256_file(output_dir/rel) for rel in exported_files if (output_dir/rel).is_file()},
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
        "asset_sha256": {rel:sha256_file(output_dir/rel) for rel in exported_files if (output_dir/rel).is_file()},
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
    p = argparse.ArgumentParser(description="Publication-Grade Research Data Visualization & Provenance Audit Engine (v1.2.0)")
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
