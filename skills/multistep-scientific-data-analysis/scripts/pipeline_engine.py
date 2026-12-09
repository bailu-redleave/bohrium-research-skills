#!/usr/bin/env python3
"""Unified 5-stage deterministic engine for Multistep Scientific Data Analysis (v2.0.0).

Zero hard dependencies (pure Python 3.9+ stdlib core including sqlite3); upgrades p-values
(exact t/F/chi2/Shapiro/Levene) and 300 DPI PNG/PDF previews automatically when SciPy /
Matplotlib are installed (enforcing svg.fonttype='none' & pdf.fonttype=42).

Commands:
  1. init : Snapshot & profile CSV/TSV/JSON/SQLite tables (read-only URI, SHA-256, full column
            inventory without truncation, exact duplicate indices, CSV-vs-SQLite parity check,
            missing tokens, dtype, descriptive stats, skewness, IQR outlier counts);
            write data-inventory.json, data-dictionary.starter.csv, case-brief.md,
            pipeline-spec.starter.json, and early non-overwriting partial checkpoint.
  2. run  : Execute auditable 5-stage pipeline:
            (1) Read-only ingest (CSV/TSV/JSON/SQLite SELECT + optional multi-query SQL audit + safe join check)
            (2) Non-silent cleaning & AST-safe derive_column / z-score ledger (rows before/after + distribution delta)
            (3) Assumption-checked parametric + nonparametric stats (Welch t / MWU / ANOVA / KW + automatic
                Holm-adjusted pairwise post-hoc, corr_matrix with collinearity flags, OLS with SE/t/p/95%CI/
                standardized beta/VIF/Durbin-Watson/5-fold CV, chi_square + Cramer's V, outlier sensitivity)
            (4) Editable vector SVG charts (group bar, boxplot, scatter+trendline, correlation heatmap)
                + optional Matplotlib 300 DPI PNG/PDF previews
            (5) Single-source-of-truth {{metric_key}} / {{metric_key:.4f}} report backfill,
                reproduce_pipeline.py, stats-summary.csv, data-dictionary.csv, and contract-compliant result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import ast
import csv
import html
import json
import math
import operator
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

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "?", "missing", "--", "."}
SQLITE_EXTS = {".db", ".sqlite", ".sqlite3"}
UNSAFE_SQL_RE = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|REPLACE|TRUNCATE|ATTACH|DETACH|CREATE|VACUUM|PRAGMA\s+\w+\s*=)\b",
    re.I,
)
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#333333", "#882255"]
SAFE_FMT_RE = re.compile(r"^[0-9]*\.?[0-9]*[fegG%d]$")


def _is_missing(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and not math.isfinite(v):
        return True
    return str(v).strip().lower() in MISSING_TOKENS


def _to_float(v: Any) -> float | None:
    if _is_missing(v) or isinstance(v, bool):
        return None
    try:
        x = float(str(v).strip().replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _safe_eval_row_expr(expr: str, row_nums: dict[str, float]) -> float | None:
    """AST-whitelisted row expression evaluator for derive_column (zero eval(), bounded pow)."""
    funcs: dict[str, Any] = {
        "abs": abs, "sqrt": math.sqrt, "log": math.log, "ln": math.log,
        "log10": math.log10, "log1p": math.log1p, "log2": math.log2,
        "exp": lambda x: math.exp(x) if abs(x) <= 200 else float("nan"),
        "min": min, "max": max, "sin": math.sin, "cos": math.cos,
    }
    bops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
    tree = ast.parse(expr.strip().replace("^", "**"), mode="eval")

    def _ev(n: ast.AST) -> float:
        if isinstance(n, ast.Expression):
            return _ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id in row_nums:
                return row_nums[n.id]
            if n.id == "pi":
                return math.pi
            if n.id == "e":
                return math.e
            raise KeyError(n.id)
        if isinstance(n, ast.UnaryOp):
            v = _ev(n.operand)
            if isinstance(n.op, ast.UAdd):
                return +v
            if isinstance(n.op, ast.USub):
                return -v
            raise ValueError("unary")
        if isinstance(n, ast.BinOp):
            lv, rv = _ev(n.left), _ev(n.right)
            if type(n.op) in bops:
                if isinstance(n.op, ast.Div) and rv == 0.0:
                    raise ZeroDivisionError("div0")
                return float(bops[type(n.op)](lv, rv))
            if isinstance(n.op, ast.Pow) and abs(rv) <= 50.0:
                return float(math.pow(lv, rv))
            raise ValueError("binop")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in funcs and not n.keywords:
            return float(funcs[n.func.id](*[_ev(a) for a in n.args]))
        raise ValueError(type(n).__name__)

    try:
        out = _ev(tree)
        return out if math.isfinite(out) else None
    except Exception:
        return None


def _quantile(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def _describe_nums(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    sv = sorted(vals)
    mu = sum(sv) / n
    var = sum((x - mu) ** 2 for x in sv) / (n - 1) if n >= 2 else 0.0
    sd = math.sqrt(max(var, 0.0))
    q1, med, q3 = _quantile(sv, 0.25), _quantile(sv, 0.50), _quantile(sv, 0.75)
    iqr = q3 - q1
    skew = 0.0
    kurt_ex = 0.0
    if n >= 3 and sd > 1e-12:
        m3 = sum(((x - mu) / sd) ** 3 for x in sv) / n
        skew = m3 * math.sqrt(n * (n - 1)) / max(n - 2, 1)
    if n >= 4 and sd > 1e-12:
        m4 = sum(((x - mu) / sd) ** 4 for x in sv) / n
        kurt_ex = m4 - 3.0
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    n_out = sum(1 for x in sv if x < lo_f or x > hi_f) if iqr > 0 else 0
    return {
        "n": n, "mean": round(mu, 6), "sd": round(sd, 6), "sem": round(sd / math.sqrt(n), 6),
        "min": round(sv[0], 6), "q1": round(q1, 6), "median": round(med, 6), "q3": round(q3, 6),
        "max": round(sv[-1], 6), "iqr": round(iqr, 6), "skew": round(skew, 4),
        "kurt_excess": round(kurt_ex, 4), "iqr_outliers": n_out,
        "iqr_fence_lo": round(lo_f, 6), "iqr_fence_hi": round(hi_f, 6),
    }


def _read_text_fallback(path: pathlib.Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def _load_table_file(path: pathlib.Path) -> tuple[list[str], list[dict[str, Any]], str]:
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        txt, enc = _read_text_fallback(path)
        delim = "\t" if ext == ".tsv" else ","
        if ext == ".csv" and txt:
            first_ln = txt.splitlines()[0]
            if first_ln.count(";") > first_ln.count(",") and first_ln.count(";") >= 2:
                delim = ";"
        rows_raw = list(csv.reader(txt.splitlines(), delimiter=delim))
        if not rows_raw:
            return [], [], enc
        hdr = [h.strip() if h.strip() else f"col_{i}" for i, h in enumerate(rows_raw[0])]
        seen: dict[str, int] = {}
        uniq_hdr = []
        for h in hdr:
            if h in seen:
                seen[h] += 1
                uniq_hdr.append(f"{h}_{seen[h]}")
            else:
                seen[h] = 0
                uniq_hdr.append(h)
        recs = []
        for r in rows_raw[1:]:
            if not any(str(c).strip() for c in r):
                continue
            recs.append({uniq_hdr[i]: (r[i].strip() if i < len(r) else "") for i in range(len(uniq_hdr))})
        return uniq_hdr, recs, enc
    if ext == ".json":
        obj = read_json_strict(path)
        arr = obj if isinstance(obj, list) else (obj.get("rows") or obj.get("data") or obj.get("records") if isinstance(obj, dict) else None)
        if isinstance(arr, list) and arr and isinstance(arr[0], dict):
            hdr = list(dict.fromkeys(str(k) for r in arr for k in r.keys()))
            return hdr, [{k: r.get(k, "") for k in hdr} for r in arr], "utf-8"
    return [], [], "unknown"


def _open_sqlite_ro(db_path: pathlib.Path) -> sqlite3.Connection:
    uri = db_path.resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=10.0)


def _profile_records(hdr: list[str], recs: list[dict[str, Any]]) -> dict[str, Any]:
    seen_map: dict[tuple[str, ...], int] = {}
    dup_indices: list[int] = []
    for ri, r in enumerate(recs):
        t = tuple(str(r.get(h, "")).strip() for h in hdr)
        if t in seen_map:
            dup_indices.append(ri)
        else:
            seen_map[t] = ri
    cols = []
    for h in hdr:
        vals = [r.get(h, "") for r in recs]
        n_miss = sum(1 for v in vals if _is_missing(v))
        nums = [x for x in (_to_float(v) for v in vals) if x is not None]
        non_miss = len(vals) - n_miss
        is_num = non_miss > 0 and len(nums) >= max(1, int(0.85 * non_miss))
        uniq = list(dict.fromkeys(str(v).strip() for v in vals if not _is_missing(v)))
        c: dict[str, Any] = {
            "name": h, "dtype": "numeric" if is_num else "categorical",
            "missing": n_miss, "non_missing": non_miss, "unique_count": len(uniq),
        }
        if is_num:
            c["stats"] = _describe_nums(nums)
            if len(nums) < non_miss:
                c["type_anomaly_count"] = non_miss - len(nums)
        else:
            c["top_values"] = uniq[:8]
        cols.append(c)
    return {
        "n_rows": len(recs), "n_cols": len(hdr),
        "exact_duplicate_rows": len(dup_indices),
        "duplicate_row_indices_sample": dup_indices[:20],
        "columns": cols,
    }


def _compute_csv_sqlite_parity(tables: list[dict[str, Any]], sqlite_dbs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cross-check CSV/JSON snapshots against SQLite tables (row counts, column sets, exact duplicate counts, mean drift)."""
    parity: list[dict[str, Any]] = []
    for t in tables:
        t_cols = {c["name"]: c for c in t["columns"]}
        t_cset = set(t_cols.keys())
        for db in sqlite_dbs:
            for tb in db["tables"]:
                s_cols = {c["name"]: c for c in tb["columns"]}
                s_cset = set(s_cols.keys())
                common = sorted(t_cset & s_cset)
                if not common and t["n_rows"] != tb["n_rows_total_in_db"]:
                    continue
                if len(common) >= max(1, int(0.5 * min(len(t_cset), len(s_cset)))):
                    mean_diffs = {}
                    for cn in common:
                        tc_st = t_cols[cn].get("stats") or {}
                        sc_st = s_cols[cn].get("stats") or {}
                        if "mean" in tc_st and "mean" in sc_st:
                            d = abs(tc_st["mean"] - sc_st["mean"])
                            if d > 1e-6:
                                mean_diffs[cn] = round(d, 6)
                    parity.append({
                        "file": t["file"], "sqlite": f"{db['file']}::{tb['table']}",
                        "file_rows": t["n_rows"], "sqlite_rows": tb["n_rows_total_in_db"],
                        "row_count_match": t["n_rows"] == tb["n_rows_total_in_db"],
                        "only_in_file": sorted(t_cset - s_cset),
                        "only_in_sqlite": sorted(s_cset - t_cset),
                        "file_dups": t["exact_duplicate_rows"], "sqlite_dups": tb["exact_duplicate_rows"],
                        "mean_diffs_gt_1e6": mean_diffs,
                    })
    return parity


def _write_data_dict_csv(path: pathlib.Path, source_label: str, prof: dict[str, Any]) -> None:
    cols = ["source", "column", "dtype", "non_missing", "missing", "unique_count", "mean", "sd", "median", "iqr", "min", "max", "skew", "iqr_outliers", "notes"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for c in prof.get("columns", []):
            st = c.get("stats") or {}
            note = f"type_anomalies={c['type_anomaly_count']}" if c.get("type_anomaly_count") else (
                f"top={c.get('top_values', [])[:4]}" if c["dtype"] == "categorical" else ""
            )
            w.writerow({
                "source": source_label, "column": c["name"], "dtype": c["dtype"],
                "non_missing": c["non_missing"], "missing": c["missing"], "unique_count": c.get("unique_count", ""),
                "mean": st.get("mean", ""), "sd": st.get("sd", ""), "median": st.get("median", ""),
                "iqr": st.get("iqr", ""), "min": st.get("min", ""), "max": st.get("max", ""),
                "skew": st.get("skew", ""), "iqr_outliers": st.get("iqr_outliers", ""), "notes": note,
            })


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else (input_dir / "case.json")
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    parse_failures: list[dict[str, str]] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            parse_failures.append({"file": case_path.name, "error": str(exc)})

    all_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 4) if input_dir.is_dir() else []
    tables: list[dict[str, Any]] = []
    sqlite_dbs: list[dict[str, Any]] = []
    docs: list[str] = []

    for p in all_files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        try:
            if ext in (".csv", ".tsv", ".json"):
                hdr, recs, enc = _load_table_file(p)
                if hdr:
                    prof = _profile_records(hdr, recs)
                    tables.append({"source_type": "file", "file": rel, "abs_path": p.as_posix(), "encoding": enc, "sha256": sha256_file(p), **prof})
                else:
                    docs.append(rel)
            elif ext in SQLITE_EXTS:
                conn = _open_sqlite_ro(p)
                cur = conn.cursor()
                tnames = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                tinfos = []
                for tn in tnames:
                    qname = '"' + tn.replace('"', '""') + '"'
                    crows = cur.execute(f"PRAGMA table_info({qname})").fetchall()
                    hdr = [str(cr[1]) for cr in crows]
                    cnt = int(cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0])
                    sample_lim = 10000
                    sample = cur.execute(f"SELECT * FROM {qname} LIMIT {sample_lim}").fetchall()
                    recs = [{hdr[i]: row[i] for i in range(len(hdr))} for row in sample]
                    prof = _profile_records(hdr, recs)
                    prof["n_rows_total_in_db"] = cnt
                    prof["profiled_truncated"] = cnt > sample_lim
                    tinfos.append({"table": tn, **prof})
                conn.close()
                sqlite_dbs.append({"file": rel, "abs_path": p.as_posix(), "sha256": sha256_file(p), "tables": tinfos})
            elif ext in (".md", ".txt", ".sql", ".xml"):
                docs.append(rel)
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

    parity = _compute_csv_sqlite_parity(tables, sqlite_dbs)
    env_info = {
        "sqlite3": True,
        "numpy": try_import_optional("numpy") is not None,
        "scipy": try_import_optional("scipy.stats") is not None,
        "pandas": try_import_optional("pandas") is not None,
        "matplotlib": try_import_optional("matplotlib") is not None,
    }
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)

    inv = {
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "tables": tables,
        "sqlite_databases": sqlite_dbs,
        "source_parity": parity,
        "docs": docs,
        "parse_failures": parse_failures,
        "env": env_info,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "data-inventory.json", inv)

    if tables:
        _write_data_dict_csv(work_dir / "data-dictionary.starter.csv", tables[0]["file"], tables[0])
    elif sqlite_dbs and sqlite_dbs[0]["tables"]:
        tb0 = sqlite_dbs[0]["tables"][0]
        _write_data_dict_csv(work_dir / "data-dictionary.starter.csv", f"{sqlite_dbs[0]['file']}::{tb0['table']}", tb0)

    brief = [
        f"# Data Analysis Case Brief — `{inv['case_id']}`",
        f"- **Tabular files**: {len(tables)} | **SQLite DBs**: {len(sqlite_dbs)} | **Docs/Dicts**: {len(docs)} | **Parity Checks**: {len(parity)}",
        f"- **Runtime stack**: `{env_info}`",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
    ]
    for t in tables:
        miss_tot = sum(c["missing"] for c in t["columns"])
        out_tot = sum((c.get("stats") or {}).get("iqr_outliers", 0) for c in t["columns"])
        # Show ALL columns without truncation (handles 14+ col datasets like UCI Wine cleanly!)
        cols_s = ", ".join(f"{c['name']}({c['dtype'][0]},m={c['missing']},u={c.get('unique_count','?')})" for c in t["columns"])
        dup_note = f", dup_idx_sample={t['duplicate_row_indices_sample'][:8]}" if t["exact_duplicate_rows"] else ""
        brief.append(f"\n## File `{t['file']}` ({t['n_rows']} rows x {t['n_cols']} cols, dups={t['exact_duplicate_rows']}{dup_note}, miss={miss_tot}, iqr_out={out_tot}, sha=`{t['sha256'][:10]}`)\n- Columns: {cols_s}")
    for db in sqlite_dbs:
        brief.append(f"\n## SQLite `{db['file']}` (sha=`{db['sha256'][:10]}`)")
        for tb in db["tables"]:
            trunc = " [sampled 10000]" if tb.get("profiled_truncated") else ""
            cnames = ", ".join(c["name"] for c in tb["columns"])
            brief.append(f"- table `{tb['table']}`: {tb['n_rows_total_in_db']} rows x {tb['n_cols']} cols (dups={tb['exact_duplicate_rows']}{trunc}) | cols: {cnames}")
    if parity:
        brief.append("\n## CSV vs SQLite Parity Cross-Check")
        for pr in parity:
            brief.append(f"- `{pr['file']}` vs `{pr['sqlite']}`: rows=`{pr['file_rows']}/{pr['sqlite_rows']}` (match=`{pr['row_count_match']}`), dups=`{pr['file_dups']}/{pr['sqlite_dups']}`, mean_diffs=`{pr['mean_diffs_gt_1e6']}`")
    if docs:
        brief.append("\n## Auxiliary Docs / Dictionaries\n" + "\n".join(f"- `{d}`" for d in docs[:15]))
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    src_cfg: dict[str, Any] = {"type": "file", "file": tables[0]["file"], "abs_path": tables[0]["abs_path"]} if tables else (
        {"type": "sqlite", "file": sqlite_dbs[0]["file"], "abs_path": sqlite_dbs[0]["abs_path"], "table": sqlite_dbs[0]["tables"][0]["table"], "sql": None}
        if (sqlite_dbs and sqlite_dbs[0]["tables"]) else {"type": "file", "file": None}
    )
    starter = {
        "case_id": inv["case_id"],
        "status": map_status_to_enum("answered" if (tables or sqlite_dbs) else "insufficient_evidence", status_enum),
        "primary_source": src_cfg,
        "sql_queries": [],
        "cleaning_steps": [
            {"op": "flag_outliers_iqr", "columns": [], "k": 1.5, "flag_col": "_is_outlier", "note": "Non-destructive outlier flagging for sensitivity analysis"}
        ],
        "analyses": [],
        "claims": [],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": [
            {"item": f["file"], "detail": f["error"]} for f in parse_failures
        ]},
    }
    write_json_lf(work_dir / "pipeline-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": inv["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {"stage": "early_checkpoint_after_init", "tables": [t["file"] for t in tables], "sqlite_dbs": [d["file"] for d in sqlite_dbs]},
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== DATA-ANALYSIS INIT OK | case_id={inv['case_id']} ===")
    print(f"Files: {len(tables)} | SQLite DBs: {len(sqlite_dbs)} | ParityChecks: {len(parity)} | Docs: {len(docs)} | Failures: {len(parse_failures)}")
    print(f"Libs: numpy={env_info['numpy']} scipy={env_info['scipy']} pandas={env_info['pandas']} matplotlib={env_info['matplotlib']}")
    print(f"Early checkpoint written: {wrote} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'case-brief.md'} & data-dictionary.starter.csv, draft pipeline-spec.json & report-template.md, then run `run`.")
    return 0


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _ranks(vals: list[float]) -> list[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    rk = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            rk[order[k]] = avg
        i = j + 1
    return rk


def _pearson(xs: list[float], ys: list[float]) -> tuple[float, float | None]:
    n = len(xs)
    if n < 3:
        return 0.0, None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 1e-18 or syy <= 1e-18:
        return 0.0, 1.0
    r = max(-1.0, min(1.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)))
    sp = try_import_optional("scipy.stats")
    if sp is not None:
        _, pv = sp.pearsonr(xs, ys)
        return r, float(pv)
    if abs(r) >= 1.0 - 1e-12:
        return r, 0.0
    z = 0.5 * math.log((1.0 + r) / (1.0 - r)) * math.sqrt(max(1, n - 3))
    return r, 2.0 * (1.0 - _norm_cdf(abs(z)))


def _holm_bonferroni(pvals: list[tuple[str, float]]) -> dict[str, float]:
    m = len(pvals)
    if m == 0:
        return {}
    order = sorted(range(m), key=lambda i: pvals[i][1])
    adj = [0.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, max(prev, pvals[idx][1] * (m - rank)))
        adj[idx] = val
        prev = val
    return {pvals[i][0]: adj[i] for i in range(m)}


def _shapiro_p(vals: list[float]) -> float | None:
    sp = try_import_optional("scipy.stats")
    if sp is None or len(vals) < 3 or len(vals) > 5000:
        return None
    if max(vals) == min(vals):
        return None
    try:
        return float(sp.shapiro(vals).pvalue)
    except Exception:
        return None


def _welch_t_and_mwu(a: list[float], b: list[float]) -> dict[str, Any]:
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return {"error": "insufficient_group_size", "n_a": na, "n_b": nb}
    ma, mb = sum(a) / na, sum(b) / nb
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se = math.sqrt(va / na + vb / nb)
    t_stat = (ma - mb) / se if se > 1e-15 else 0.0
    sp_pool = math.sqrt(((na - 1) * va + (nb - 1) * vb) / max(1, na + nb - 2))
    cohens_d = (ma - mb) / sp_pool if sp_pool > 1e-15 else 0.0
    rk = _ranks(a + b)
    r_a = sum(rk[:na])
    u_a = r_a - na * (na + 1) / 2.0
    rank_bis = 1.0 - (2.0 * u_a) / (na * nb)
    sp = try_import_optional("scipy.stats")
    p_lev = None
    if sp is not None:
        tres = sp.ttest_ind(a, b, equal_var=False)
        mres = sp.mannwhitneyu(a, b, alternative="two-sided")
        p_t, p_u = float(tres.pvalue), float(mres.pvalue)
        t_stat, u_a = float(tres.statistic), float(mres.statistic)
        try:
            p_lev = float(sp.levene(a, b, center="median").pvalue)
        except Exception:
            p_lev = None
    else:
        p_t = 2.0 * (1.0 - _norm_cdf(abs(t_stat)))
        mu_u = na * nb / 2.0
        sd_u = math.sqrt(na * nb * (na + nb + 1) / 12.0)
        z_u = (u_a - mu_u) / max(sd_u, 1e-12)
        p_u = 2.0 * (1.0 - _norm_cdf(abs(z_u)))
    da, db = _describe_nums(a), _describe_nums(b)
    sh_a, sh_b = _shapiro_p(a), _shapiro_p(b)
    norm_ok = (na >= 30 and nb >= 30) or (
        (sh_a is None or sh_a >= 0.05) and (sh_b is None or sh_b >= 0.05)
        and abs(da["skew"]) < 1.0 and abs(db["skew"]) < 1.0 and abs(da["kurt_excess"]) < 2.0 and abs(db["kurt_excess"]) < 2.0
    )
    var_ratio = max(va, vb) / max(min(va, vb), 1e-12) if (va > 0 or vb > 0) else 1.0
    rec = "welch_t" if norm_ok else "mann_whitney_u"
    return {
        "n_a": na, "n_b": nb, "mean_a": round(ma, 6), "mean_b": round(mb, 6),
        "sd_a": da["sd"], "sd_b": db["sd"],
        "median_a": da["median"], "median_b": db["median"], "diff_mean": round(ma - mb, 6),
        "var_ratio": round(var_ratio, 3), "levene_p": round(p_lev, 6) if p_lev is not None else None,
        "shapiro_p_a": round(sh_a, 6) if sh_a is not None else None,
        "shapiro_p_b": round(sh_b, 6) if sh_b is not None else None,
        "normality_heuristic_ok": norm_ok,
        "recommended_test": rec,
        "welch_t": round(t_stat, 5), "p_welch": p_t, "cohens_d": round(cohens_d, 4),
        "mwu_u": round(u_a, 3), "p_mwu": p_u, "rank_biserial": round(rank_bis, 4),
        "p_primary": p_t if rec == "welch_t" else p_u,
        "p_source": "scipy_exact" if sp is not None else "stdlib_normal_approx",
    }


def _anova_and_kw(groups: dict[str, list[float]], include_posthoc: bool = True) -> dict[str, Any]:
    valid = {k: groups[k] for k in sorted(groups) if len(groups[k]) >= 2}
    if len(valid) < 2:
        return {"error": "fewer_than_2_valid_groups"}
    k_g = len(valid)
    all_v = [x for vs in valid.values() for x in vs]
    n_tot = len(all_v)
    gm = sum(all_v) / n_tot
    ss_b = sum(len(vs) * (sum(vs) / len(vs) - gm) ** 2 for vs in valid.values())
    ss_w = sum((x - sum(vs) / len(vs)) ** 2 for vs in valid.values() for x in vs)
    eta2 = ss_b / max(ss_b + ss_w, 1e-18)
    f_stat = (ss_b / max(k_g - 1, 1)) / max(ss_w / max(n_tot - k_g, 1), 1e-18)
    rk = _ranks(all_v)
    pos = 0
    sum_r2_n = 0.0
    for vs in valid.values():
        m = len(vs)
        sr = sum(rk[pos:pos + m])
        sum_r2_n += (sr * sr) / m
        pos += m
    h_stat = (12.0 / (n_tot * (n_tot + 1))) * sum_r2_n - 3.0 * (n_tot + 1)
    eps2 = max(0.0, (h_stat - k_g + 1.0) / max(1.0, n_tot - k_g))
    sp = try_import_optional("scipy.stats")
    p_lev = None
    if sp is not None:
        arrs = list(valid.values())
        f_r = sp.f_oneway(*arrs)
        k_r = sp.kruskal(*arrs)
        p_f, p_kw = float(f_r.pvalue), float(k_r.pvalue)
        f_stat, h_stat = float(f_r.statistic), float(k_r.statistic)
        try:
            p_lev = float(sp.levene(*arrs, center="median").pvalue)
        except Exception:
            p_lev = None
    else:
        df = max(1, k_g - 1)
        z_wh = ((max(h_stat, 0.0) / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
        p_kw = max(0.0, min(1.0, 1.0 - _norm_cdf(z_wh)))
        p_f = p_kw
    descs = {k: _describe_nums(v) for k, v in valid.items()}
    shapiros = {k: round(pv, 6) for k, v in valid.items() for pv in [_shapiro_p(v)] if pv is not None}
    norm_ok = all(d["n"] >= 30 or (abs(d["skew"]) < 1.0 and abs(d["kurt_excess"]) < 2.0) for d in descs.values())
    if shapiros and any(v < 0.05 for v in shapiros.values()) and any(d["n"] < 30 for d in descs.values()):
        norm_ok = False
    rec = "one_way_anova" if norm_ok else "kruskal_wallis"

    posthoc: list[dict[str, Any]] = []
    if include_posthoc and 3 <= k_g <= 10:
        gkeys = list(valid.keys())
        raw_pw: list[tuple[str, float]] = []
        raw_mwu: list[tuple[str, float]] = []
        for i in range(k_g):
            for j in range(i + 1, k_g):
                ga, gb = gkeys[i], gkeys[j]
                tag = f"{ga} vs {gb}"
                pr = _welch_t_and_mwu(valid[ga], valid[gb])
                if "p_welch" in pr:
                    raw_pw.append((tag, float(pr["p_welch"])))
                    raw_mwu.append((tag, float(pr["p_mwu"])))
                    posthoc.append({
                        "pair": tag, "group_a": ga, "group_b": gb,
                        "diff_mean": pr["diff_mean"], "cohens_d": pr["cohens_d"],
                        "rank_biserial": pr["rank_biserial"],
                        "p_welch": pr["p_welch"], "p_mwu": pr["p_mwu"],
                    })
        h_w = _holm_bonferroni(raw_pw)
        h_u = _holm_bonferroni(raw_mwu)
        for row in posthoc:
            row["p_welch_holm"] = h_w.get(row["pair"])
            row["p_mwu_holm"] = h_u.get(row["pair"])

    return {
        "k_groups": k_g, "n_total": n_tot, "group_stats": descs,
        "levene_p": round(p_lev, 6) if p_lev is not None else None,
        "shapiro_p_by_group": shapiros,
        "recommended_test": rec, "normality_heuristic_ok": norm_ok,
        "anova_f": round(f_stat, 5), "p_anova": p_f, "eta_squared": round(eta2, 4),
        "kruskal_h": round(h_stat, 5), "p_kruskal": p_kw, "epsilon_squared": round(eps2, 4),
        "p_primary": p_f if rec == "one_way_anova" else p_kw,
        "pairwise_posthoc": posthoc,
        "p_source": "scipy_exact" if sp is not None else "stdlib_approx",
    }


def _invert_matrix(A: list[list[float]]) -> list[list[float]]:
    """Pure-stdlib Gauss-Jordan matrix inversion with partial pivoting."""
    n = len(A)
    M = [A[i][:] + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-14:
            raise ValueError("Singular/collinear design matrix")
        M[col], M[piv] = M[piv], M[col]
        dv = M[col][col]
        M[col] = [v / dv for v in M[col]]
        for r in range(n):
            if r != col:
                fac = M[r][col]
                M[r] = [M[r][c] - fac * M[col][c] for c in range(2 * n)]
    return [M[i][n:] for i in range(n)]


def _fit_ols_core(X_rows: list[list[float]], y: list[float]) -> tuple[list[float], list[list[float]]]:
    n = len(y)
    p = len(X_rows[0]) + 1
    X = [[1.0] + r for r in X_rows]
    XtX = [[sum(X[i][j] * X[i][k] for i in range(n)) for k in range(p)] for j in range(p)]
    for j in range(p):
        XtX[j][j] += 1e-11
    inv_XtX = _invert_matrix(XtX)
    Xty = [sum(X[i][j] * y[i] for i in range(n)) for j in range(p)]
    beta = [sum(inv_XtX[j][k] * Xty[k] for k in range(p)) for j in range(p)]
    return beta, inv_XtX


def _fit_ols(X_rows: list[list[float]], y: list[float], feat_names: list[str]) -> tuple[dict[str, Any], list[float]]:
    """Multiple OLS with SE, t-stat, p-value, 95% CI, standardized beta, VIF, residual diagnostics & 5-fold CV."""
    n = len(y)
    k = len(feat_names)
    p = k + 1
    if n <= p or k == 0:
        return {"error": f"insufficient_rows_for_ols (n={n}, params={p})"}, []
    beta, inv_XtX = _fit_ols_core(X_rows, y)
    yhat = [beta[0] + sum(X_rows[i][j] * beta[j + 1] for j in range(k)) for i in range(n)]
    resid = [y[i] - yhat[i] for i in range(n)]
    sse = sum(r * r for r in resid)
    ym = sum(y) / n
    sst = sum((yi - ym) ** 2 for yi in y)
    r2 = 1.0 - sse / max(sst, 1e-18)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p)
    rmse = math.sqrt(sse / n)
    mae = sum(abs(r) for r in resid) / n
    df_res = max(1, n - p)
    s2 = sse / df_res
    sy = math.sqrt(max(sst / max(1, n - 1), 1e-18))

    sp = try_import_optional("scipy.stats")
    t_crit = float(sp.t.ppf(0.975, df_res)) if sp is not None else 1.959964

    coef_table: dict[str, dict[str, Any]] = {}
    all_names = ["(intercept)"] + feat_names
    for j, nm in enumerate(all_names):
        se_j = math.sqrt(max(s2 * inv_XtX[j][j], 0.0))
        t_j = beta[j] / se_j if se_j > 1e-15 else 0.0
        p_j = float(2.0 * sp.t.sf(abs(t_j), df_res)) if sp is not None else 2.0 * (1.0 - _norm_cdf(abs(t_j)))
        std_b = None
        if j >= 1:
            col_v = [X_rows[i][j - 1] for i in range(n)]
            cm = sum(col_v) / n
            sx = math.sqrt(sum((x - cm) ** 2 for x in col_v) / max(1, n - 1))
            std_b = round(beta[j] * sx / sy, 5)
        coef_table[nm] = {
            "coef": round(beta[j], 6), "se": round(se_j, 6), "t": round(t_j, 4),
            "p": p_j, "ci95_lo": round(beta[j] - t_crit * se_j, 6), "ci95_hi": round(beta[j] + t_crit * se_j, 6),
            "std_beta": std_b,
        }

    # VIF for collinearity audit
    vif_map: dict[str, float | None] = {}
    if k >= 2 and n > k + 2:
        for j, nm in enumerate(feat_names):
            others = [[X_rows[i][m] for m in range(k) if m != j] for i in range(n)]
            yj = [X_rows[i][j] for i in range(n)]
            try:
                bj, _ = _fit_ols_core(others, yj)
                yjh = [bj[0] + sum(others[i][m] * bj[m + 1] for m in range(k - 1)) for i in range(n)]
                ssej = sum((yj[i] - yjh[i]) ** 2 for i in range(n))
                ymj = sum(yj) / n
                sstj = sum((v - ymj) ** 2 for v in yj)
                r2j = 1.0 - ssej / max(sstj, 1e-18)
                vif_map[nm] = round(1.0 / max(1.0 - r2j, 1e-6), 3)
            except Exception:
                vif_map[nm] = None
    elif k == 1:
        vif_map[feat_names[0]] = 1.0

    # Residual diagnostics (Durbin-Watson + skew/kurt)
    dw = sum((resid[i] - resid[i - 1]) ** 2 for i in range(1, n)) / max(sse, 1e-18) if n >= 2 else None
    r_desc = _describe_nums(resid)

    # Deterministic 5-fold CV (interleaved modulo folds -> zero RNG variance)
    cv_out: dict[str, Any] = {}
    if n >= max(15, 2 * p):
        k_f = 5
        oof_pred: list[float] = [0.0] * n
        cv_ok = True
        for f in range(k_f):
            tr_idx = [i for i in range(n) if i % k_f != f]
            te_idx = [i for i in range(n) if i % k_f == f]
            try:
                bf, _ = _fit_ols_core([X_rows[i] for i in tr_idx], [y[i] for i in tr_idx])
                for i in te_idx:
                    oof_pred[i] = bf[0] + sum(X_rows[i][j] * bf[j + 1] for j in range(k))
            except Exception:
                cv_ok = False
                break
        if cv_ok:
            cv_sse = sum((y[i] - oof_pred[i]) ** 2 for i in range(n))
            cv_out = {
                "cv5_r2": round(1.0 - cv_sse / max(sst, 1e-18), 6),
                "cv5_rmse": round(math.sqrt(cv_sse / n), 6),
                "cv5_mae": round(sum(abs(y[i] - oof_pred[i]) for i in range(n)) / n, 6),
            }

    return {
        "n": n, "df_resid": df_res, "intercept": round(beta[0], 6),
        "coefficients": {nm: round(beta[j + 1], 6) for j, nm in enumerate(feat_names)},
        "coef_table": coef_table,
        "vif": vif_map,
        "high_vif_features": [nm for nm, v in vif_map.items() if v is not None and v >= 10.0],
        "r2": round(r2, 6), "adj_r2": round(adj_r2, 6),
        "rmse": round(rmse, 6), "mae": round(mae, 6),
        "residual_diag": {"skew": r_desc["skew"], "kurt_excess": r_desc["kurt_excess"], "durbin_watson": round(dw, 4) if dw is not None else None},
        "p_source": "scipy_exact" if sp is not None else "stdlib_normal_approx",
        **cv_out,
    }, yhat


def _chi_square_test(recs: list[dict[str, Any]], col_a: str, col_b: str) -> dict[str, Any]:
    counts: dict[tuple[str, str], int] = {}
    ra_set, rb_set = set(), set()
    for r in recs:
        va, vb = r.get(col_a), r.get(col_b)
        if _is_missing(va) or _is_missing(vb):
            continue
        sa, sb = str(va).strip(), str(vb).strip()
        ra_set.add(sa)
        rb_set.add(sb)
        counts[(sa, sb)] = counts.get((sa, sb), 0) + 1
    rows_l, cols_l = sorted(ra_set), sorted(rb_set)
    if len(rows_l) < 2 or len(cols_l) < 2:
        return {"error": "fewer_than_2_levels"}
    mat = [[counts.get((a, b), 0) for b in cols_l] for a in rows_l]
    n_tot = sum(sum(r) for r in mat)
    rtot = [sum(r) for r in mat]
    ctot = [sum(mat[i][j] for i in range(len(rows_l))) for j in range(len(cols_l))]
    chi2 = 0.0
    min_exp = float("inf")
    for i in range(len(rows_l)):
        for j in range(len(cols_l)):
            exp = rtot[i] * ctot[j] / max(1, n_tot)
            min_exp = min(min_exp, exp)
            if exp > 0:
                chi2 += (mat[i][j] - exp) ** 2 / exp
    df = (len(rows_l) - 1) * (len(cols_l) - 1)
    cramers_v = math.sqrt(chi2 / max(1.0, n_tot * min(len(rows_l) - 1, len(cols_l) - 1)))
    sp = try_import_optional("scipy.stats")
    if sp is not None:
        pv = float(sp.chi2.sf(chi2, df))
    else:
        z_wh = ((max(chi2, 0.0) / max(1, df)) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * max(1, df)))) / math.sqrt(2.0 / (9.0 * max(1, df)))
        pv = max(0.0, min(1.0, 1.0 - _norm_cdf(z_wh)))
    return {
        "n": n_tot, "df": df, "chi2": round(chi2, 5), "p_chi2": pv, "p_primary": pv,
        "cramers_v": round(cramers_v, 4), "min_expected_count": round(min_exp, 3),
        "low_expected_warning": min_exp < 5.0,
        "row_levels": rows_l, "col_levels": cols_l, "table": mat,
        "p_source": "scipy_exact" if sp is not None else "stdlib_approx",
    }


def _try_mpl_group_and_box(title: str, y_label: str, raw_groups: dict[str, list[float]], out_dir: pathlib.Path, stem: str) -> list[str]:
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return []
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        plt.rcParams["svg.fonttype"] = "none"
        plt.rcParams["pdf.fonttype"] = 42
        keys = sorted(raw_groups.keys())
        data = [raw_groups[k] for k in keys]
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.8, 3.6))
        means = [sum(v) / len(v) for v in data]
        sds = [math.sqrt(sum((x - m) ** 2 for x in v) / max(1, len(v) - 1)) for v, m in zip(data, means)]
        xs = list(range(len(keys)))
        cols = [PALETTE[i % len(PALETTE)] for i in xs]
        ax1.bar(xs, means, yerr=sds, capsize=4, color=cols, edgecolor="#111", linewidth=0.7, alpha=0.88)
        ax1.set_xticks(xs)
        ax1.set_xticklabels([f"{k[:14]}\n(n={len(raw_groups[k])})" for k in keys], fontsize=8)
        ax1.set_ylabel(y_label, fontsize=9)
        ax1.set_title("Mean +/- SD", fontsize=10, fontweight="bold")
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)
        ax1.grid(axis="y", color="#e5e7eb", linewidth=0.6)
        ax1.set_axisbelow(True)

        bp = ax2.boxplot(data, positions=xs, widths=0.55, patch_artist=True, showfliers=True)
        for patch, col in zip(bp["boxes"], cols):
            patch.set_facecolor(col)
            patch.set_alpha(0.55)
        ax2.set_xticks(xs)
        ax2.set_xticklabels([k[:14] for k in keys], fontsize=8)
        ax2.set_title("Distribution (Boxplot)", fontsize=10, fontweight="bold")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)
        ax2.grid(axis="y", color="#e5e7eb", linewidth=0.6)
        ax2.set_axisbelow(True)
        fig.suptitle(title, fontsize=11, fontweight="bold")
        fig.tight_layout()
        written = []
        for ext in ("png", "pdf"):
            fp = out_dir / f"{stem}.{ext}"
            fig.savefig(fp, dpi=300, bbox_inches="tight")
            written.append(fp.name)
        plt.close(fig)
        return written
    except Exception:
        return []


def _render_group_svg(title: str, y_label: str, group_stats: dict[str, dict[str, Any]], out_svg: pathlib.Path) -> None:
    W, H = 560.0, 320.0
    ml, mr, mt, mb = 68.0, 24.0, 38.0, 56.0
    gw, gh = W - ml - mr, H - mt - mb
    keys = sorted(group_stats.keys())
    hi_vals = [group_stats[k]["mean"] + group_stats[k]["sd"] for k in keys]
    lo_vals = [min(0.0, group_stats[k]["mean"] - group_stats[k]["sd"]) for k in keys]
    ymin, ymax = min(lo_vals), max(hi_vals) * 1.12 if max(hi_vals) > 0 else 1.0
    def my(v: float) -> float:
        return mt + gh * (1.0 - (v - ymin) / max(ymax - ymin, 1e-9))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="24" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="13" font-weight="bold">{html.escape(title)}</text>',
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <line x1="{ml}" y1="{mt+gh}" x2="{ml+gw}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <text x="18" y="{mt+gh/2:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" transform="rotate(-90 18 {mt+gh/2:.1f})">{html.escape(y_label)}</text>',
    ]
    for k in range(5):
        yv = ymin + k * (ymax - ymin) / 4.0
        yy = my(yv)
        lines.append(f'  <line x1="{ml}" y1="{yy:.1f}" x2="{ml+gw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="0.8"/>')
        lines.append(f'  <text x="{ml-6}" y="{yy+3.5:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="9">{yv:.4g}</text>')
    bw = min(56.0, (gw / max(1, len(keys))) * 0.6)
    y0 = my(0.0)
    for i, gk in enumerate(keys):
        st = group_stats[gk]
        cx = ml + (i + 0.5) * (gw / len(keys))
        yy = my(st["mean"])
        col = PALETTE[i % len(PALETTE)]
        lines.append(f'  <rect x="{cx-bw/2:.1f}" y="{min(yy,y0):.1f}" width="{bw:.1f}" height="{max(1.0,abs(y0-yy)):.1f}" fill="{col}" stroke="#111" stroke-width="0.6" data-group="{html.escape(gk)}" data-mean="{st["mean"]}" data-sd="{st["sd"]}" data-median="{st.get("median","")}" data-n="{st["n"]}"/>')
        yt, yb = my(st["mean"] + st["sd"]), my(st["mean"] - st["sd"])
        lines.append(f'  <line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#111" stroke-width="1.1"/>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+16:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9">{html.escape(gk[:16])}</text>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+29:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">n={st["n"]}</text>')
    lines.append('  <text x="68" y="312" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">Bars show mean +/- SD computed from cleaned analysis table (y=0 baseline preserved).</text>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _render_scatter_svg(title: str, x_label: str, y_label: str, xs: list[float], ys: list[float], out_svg: pathlib.Path, subtitle: str = "", diagonal: bool = False) -> None:
    if len(xs) < 2:
        return
    W, H = 520.0, 340.0
    ml, mr, mt, mb = 66.0, 24.0, 42.0, 52.0
    gw, gh = W - ml - mr, H - mt - mb
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if diagonal:
        lo, hi = min(xmin, ymin), max(xmax, ymax)
        xmin = ymin = lo
        xmax = ymax = hi
    pad_x = max((xmax - xmin) * 0.06, 1e-6)
    pad_y = max((ymax - ymin) * 0.06, 1e-6)
    xmin, xmax = xmin - pad_x, xmax + pad_x
    ymin, ymax = ymin - pad_y, ymax + pad_y
    def mx(v: float) -> float: return ml + gw * (v - xmin) / max(xmax - xmin, 1e-9)
    def my(v: float) -> float: return mt + gh * (1.0 - (v - ymin) / max(ymax - ymin, 1e-9))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="22" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="12" font-weight="bold">{html.escape(title)}</text>',
        f'  <text x="{W/2:.1f}" y="35" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9" fill="#4b5563">{html.escape(subtitle)}</text>',
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <line x1="{ml}" y1="{mt+gh}" x2="{ml+gw}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <text x="{ml+gw/2:.1f}" y="{H-12:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="10">{html.escape(x_label)}</text>',
        f'  <text x="18" y="{mt+gh/2:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="10" transform="rotate(-90 18 {mt+gh/2:.1f})">{html.escape(y_label)}</text>',
    ]
    for k in range(5):
        xv = xmin + k * (xmax - xmin) / 4.0
        yv = ymin + k * (ymax - ymin) / 4.0
        lines.append(f'  <line x1="{ml}" y1="{my(yv):.1f}" x2="{ml+gw}" y2="{my(yv):.1f}" stroke="#e5e7eb" stroke-width="0.7"/>')
        lines.append(f'  <text x="{ml-6}" y="{my(yv)+3:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{yv:.4g}</text>')
        lines.append(f'  <text x="{mx(xv):.1f}" y="{mt+gh+14:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{xv:.4g}</text>')
    # Downsample drawn SVG circles only if huge (> 600 points) to keep editable SVG crisp
    step = max(1, len(xs) // 600)
    for i in range(0, len(xs), step):
        lines.append(f'  <circle cx="{mx(xs[i]):.1f}" cy="{my(ys[i]):.1f}" r="2.6" fill="#0072B2" fill-opacity="0.65" data-x="{xs[i]:.5g}" data-y="{ys[i]:.5g}"/>')
    if diagonal:
        lines.append(f'  <line x1="{mx(xmin):.1f}" y1="{my(ymin):.1f}" x2="{mx(xmax):.1f}" y2="{my(ymax):.1f}" stroke="#D55E00" stroke-width="1.4" stroke-dasharray="5,3"/>')
    else:
        xm, ym = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((x - xm) ** 2 for x in xs)
        if sxx > 1e-12:
            sl = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / sxx
            ic = ym - sl * xm
            x0, x1 = min(xs), max(xs)
            lines.append(f'  <line x1="{mx(x0):.1f}" y1="{my(ic+sl*x0):.1f}" x2="{mx(x1):.1f}" y2="{my(ic+sl*x1):.1f}" stroke="#D55E00" stroke-width="1.5"/>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _render_heatmap_svg(title: str, labels: list[str], mat: list[list[float]], out_svg: pathlib.Path) -> None:
    m = len(labels)
    if m < 2:
        return
    cell = max(24.0, min(46.0, 380.0 / m))
    ml, mt, mr, mb = 115.0, 44.0, 24.0, 96.0
    W, H = ml + m * cell + mr, mt + m * cell + mb
    def _rgb(r: float) -> str:
        r = max(-1.0, min(1.0, r))
        if r >= 0:
            rv, gv, bv = 213 + int(42 * (1 - r)), int(255 - 161 * r), int(255 - 255 * r)
        else:
            t = -r
            rv, gv, bv = int(255 - 255 * t), int(255 - 141 * t), int(255 - 77 * t)
        return f"#{rv:02x}{gv:02x}{bv:02x}"
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="24" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="12" font-weight="bold">{html.escape(title)}</text>',
    ]
    for i in range(m):
        ly = mt + (i + 0.5) * cell + 3
        lines.append(f'  <text x="{ml-6:.1f}" y="{ly:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{html.escape(labels[i][:16])}</text>')
        lx = ml + (i + 0.5) * cell
        lines.append(f'  <text x="{lx:.1f}" y="{mt+m*cell+10:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5" transform="rotate(-40 {lx:.1f} {mt+m*cell+10:.1f})">{html.escape(labels[i][:16])}</text>')
        for j in range(m):
            rv = mat[i][j]
            x0, y0 = ml + j * cell, mt + i * cell
            fg = "#ffffff" if abs(rv) > 0.65 else "#111111"
            lines.append(f'  <rect x="{x0:.1f}" y="{y0:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{_rgb(rv)}" stroke="#ffffff" stroke-width="0.6" data-row="{html.escape(labels[i])}" data-col="{html.escape(labels[j])}" data-r="{rv:.4f}"/>')
            if m <= 14:
                lines.append(f'  <text x="{x0+cell/2:.1f}" y="{y0+cell/2+3:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="{7.5 if m > 9 else 8.5}" fill="{fg}">{rv:.2f}</text>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _write_reproduce_pipeline_py(out_path: pathlib.Path, case_id: Any, src_sha: str) -> None:
    src = f'''#!/usr/bin/env python3
"""Standalone reproduction launcher for case {case_id!r} (source SHA-256 prefix: {src_sha[:16]})."""
import argparse, pathlib, subprocess, sys

def main():
    p = argparse.ArgumentParser(description="Re-run the exact saved pipeline-spec.snapshot.json.")
    p.add_argument("--engine", default="/skills/weekly-skill/scripts/pipeline_engine.py", help="Path to pipeline_engine.py")
    p.add_argument("--input", default="/input", help="Path to read-only input directory")
    p.add_argument("--case", default="/input/case.json", help="Path to case.json")
    p.add_argument("--work", default="repro_work", help="Working directory")
    p.add_argument("--output", default="repro_output", help="Output directory")
    args = p.parse_args()
    here = pathlib.Path(__file__).resolve().parent
    spec = here / "pipeline-spec.snapshot.json"
    cmd = [sys.executable, "-B", args.engine, "run", "--spec", str(spec), "--input", args.input, "--work", args.work, "--output", args.output]
    if pathlib.Path(args.case).is_file():
        cmd.extend(["--case", args.case])
    print("Running:", " ".join(cmd))
    return subprocess.run(cmd).returncode

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(out_path, src)


def cmd_run(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec).resolve())
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else None
    input_dir = pathlib.Path(args.input).resolve() if args.input else (case_path.parent if case_path else None)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if (case_path and case_path.is_file()) else None
    warnings: list[str] = []
    errors: list[str] = []
    artifacts: list[str] = []

    # Stage 1: Read-only Ingest (+ optional multi-query SQL audit + safe join)
    psrc = spec.get("primary_source") or {}
    stype = str(psrc.get("type", "file")).lower()
    src_path = pathlib.Path(psrc["abs_path"]) if (psrc.get("abs_path") and pathlib.Path(psrc["abs_path"]).is_file()) else (
        input_dir / psrc["file"] if (input_dir and psrc.get("file")) else None
    )
    hdr: list[str] = []
    recs: list[dict[str, Any]] = []
    src_sha = ""
    if src_path is None or not src_path.is_file():
        errors.append(f"Primary source file not found: {psrc}")
    elif stype == "sqlite":
        src_sha = sha256_file(src_path)
        sql = psrc.get("sql")
        if sql:
            if UNSAFE_SQL_RE.search(str(sql)):
                raise ValueError("Read-only policy forbids mutating SQL statements")
            query = str(sql)
        else:
            tn = str(psrc["table"])
            query = 'SELECT * FROM "' + tn.replace('"', '""') + '"'
        conn = _open_sqlite_ro(src_path)
        cur = conn.cursor()
        rows_db = cur.execute(query).fetchall()
        hdr = [d[0] for d in cur.description] if cur.description else []
        recs = [{hdr[i]: r[i] for i in range(len(hdr))} for r in rows_db]
        conn.close()
    else:
        src_sha = sha256_file(src_path)
        hdr, recs, _ = _load_table_file(src_path)

    n_raw = len(recs)
    ledger: list[dict[str, Any]] = [{
        "step": 0, "op": "ingest_raw", "rows_before": n_raw, "rows_after": n_raw, "rows_affected": 0,
        "detail": f"{src_path.name if src_path else 'missing'} sha256={src_sha[:12]}",
    }]

    # Optional auxiliary read-only SQLite audit queries
    sql_audit_out: list[dict[str, Any]] = []
    for qi, qitem in enumerate(spec.get("sql_queries") or [], 1):
        qid = str(qitem.get("id") or f"SQL{qi}")
        qsql = str(qitem.get("sql") or "")
        if UNSAFE_SQL_RE.search(qsql):
            raise ValueError(f"Read-only policy forbids mutating SQL in {qid}")
        db_p = pathlib.Path(qitem["abs_path"]) if qitem.get("abs_path") else (input_dir / qitem["file"] if (input_dir and qitem.get("file")) else src_path)
        if db_p and db_p.is_file() and qsql.strip():
            try:
                cn = _open_sqlite_ro(db_p)
                cr = cn.cursor()
                rs = cr.execute(qsql).fetchall()
                qh = [d[0] for d in cr.description] if cr.description else []
                cn.close()
                sql_audit_out.append({"id": qid, "file": db_p.name, "sql": qsql, "row_count": len(rs), "columns": qh, "sample_rows": [dict(zip(qh, r)) for r in rs[:20]]})
            except Exception as exc:
                sql_audit_out.append({"id": qid, "sql": qsql, "error": str(exc)})
                warnings.append(f"sql_query {qid} failed: {exc}")
    if sql_audit_out:
        write_json_lf(output_dir / "sql-audit.json", {"queries": sql_audit_out})
        artifacts.append("sql-audit.json")

    # Stage 2: Auditable non-silent cleaning & derived transforms
    for si, st in enumerate(spec.get("cleaning_steps") or [], 1):
        op = str(st.get("op") or "").lower()
        before = len(recs)
        affected = 0
        detail = str(st.get("note") or "")
        if op == "rename_columns":
            mp = st.get("mapping") or {}
            hdr = [mp.get(h, h) for h in hdr]
            recs = [{mp.get(k, k): v for k, v in r.items()} for r in recs]
            detail = f"renamed {len(mp)} col(s)"
        elif op == "drop_exact_duplicates":
            seen_t: set[tuple] = set()
            kept = []
            for r in recs:
                t = tuple(str(r.get(h, "")).strip() for h in hdr)
                if t not in seen_t:
                    seen_t.add(t)
                    kept.append(r)
            affected = before - len(kept)
            recs = kept
        elif op == "drop_key_duplicates":
            kcols = [str(c) for c in (st.get("columns") or []) if c in hdr]
            seen_k: set[tuple] = set()
            kept = []
            for r in recs:
                t = tuple(str(r.get(c, "")).strip() for c in kcols)
                if t not in seen_k:
                    seen_k.add(t)
                    kept.append(r)
            affected = before - len(kept)
            recs = kept
            detail = f"keys={kcols}"
        elif op == "drop_missing":
            cols = [str(c) for c in (st.get("columns") or hdr) if c in hdr]
            kept = [r for r in recs if not any(_is_missing(r.get(c)) for c in cols)]
            affected = before - len(kept)
            recs = kept
            detail = f"cols={cols}"
        elif op in ("impute_median", "impute_mean"):
            cols = [str(c) for c in (st.get("columns") or []) if c in hdr]
            fill_vals = {}
            for c in cols:
                nums = [x for x in (_to_float(r.get(c)) for r in recs) if x is not None]
                if not nums:
                    continue
                fv = statistics.median(nums) if op == "impute_median" else statistics.mean(nums)
                fill_vals[c] = round(fv, 6)
                for r in recs:
                    if _is_missing(r.get(c)):
                        r[c] = fv
                        affected += 1
            detail = f"filled={fill_vals}"
        elif op == "flag_outliers_iqr":
            cols = [str(c) for c in (st.get("columns") or []) if c in hdr]
            k_f = float(st.get("k", 1.5))
            fcol = str(st.get("flag_col") or "_is_outlier")
            if fcol not in hdr:
                hdr.append(fcol)
            bounds = {}
            for c in cols:
                nums = sorted(x for x in (_to_float(r.get(c)) for r in recs) if x is not None)
                if len(nums) >= 4:
                    q1, q3 = _quantile(nums, 0.25), _quantile(nums, 0.75)
                    iqr = q3 - q1
                    if iqr > 0:
                        bounds[c] = (q1 - k_f * iqr, q3 + k_f * iqr)
            for r in recs:
                flagged = any(
                    (x is not None and (x < lo or x > hi))
                    for c, (lo, hi) in bounds.items()
                    for x in [_to_float(r.get(c))]
                )
                r[fcol] = flagged
                if flagged:
                    affected += 1
            detail = f"non-destructive k={k_f} bounds_cols={list(bounds.keys())}"
        elif op == "drop_flagged_outliers":
            fcol = str(st.get("flag_col") or "_is_outlier")
            kept = [r for r in recs if not r.get(fcol)]
            affected = before - len(kept)
            recs = kept
            detail = f"explicitly dropped rows where {fcol}=True"
        elif op == "filter_range":
            c = str(st.get("column") or "")
            lo, hi = st.get("min"), st.get("max")
            if c in hdr:
                kept = []
                for r in recs:
                    x = _to_float(r.get(c))
                    if x is None or (lo is not None and x < float(lo)) or (hi is not None and x > float(hi)):
                        continue
                    kept.append(r)
                affected = before - len(kept)
                recs = kept
                detail = f"{c} in [{lo}, {hi}]"
        elif op == "filter_category":
            c = str(st.get("column") or "")
            inc = set(str(v) for v in (st.get("include") or []))
            exc = set(str(v) for v in (st.get("exclude") or []))
            if c in hdr:
                kept = []
                for r in recs:
                    sv = str(r.get(c, "")).strip()
                    if inc and sv not in inc:
                        continue
                    if exc and sv in exc:
                        continue
                    kept.append(r)
                affected = before - len(kept)
                recs = kept
                detail = f"{c} include={sorted(inc)[:5]} exclude={sorted(exc)[:5]}"
        elif op == "derive_column":
            new_col = str(st.get("column") or st.get("name") or "").strip()
            expr = str(st.get("expr") or "")
            if new_col and expr:
                if new_col not in hdr:
                    hdr.append(new_col)
                n_null = 0
                for r in recs:
                    rmap = {k: v for k in hdr for v in [_to_float(r.get(k))] if v is not None and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k)}
                    val = _safe_eval_row_expr(expr, rmap)
                    if val is None:
                        r[new_col] = ""
                        n_null += 1
                    else:
                        r[new_col] = round(val, 6)
                        affected += 1
                detail = f"{new_col} = {expr} (computed={affected}, null={n_null})"
        elif op == "standardize_zscore":
            cols = [str(c) for c in (st.get("columns") or []) if c in hdr]
            for c in cols:
                nums = [x for x in (_to_float(r.get(c)) for r in recs) if x is not None]
                if len(nums) >= 2:
                    mu = sum(nums) / len(nums)
                    sd = math.sqrt(sum((x - mu) ** 2 for x in nums) / (len(nums) - 1))
                    zc = f"{c}_z"
                    if zc not in hdr:
                        hdr.append(zc)
                    for r in recs:
                        x = _to_float(r.get(c))
                        r[zc] = round((x - mu) / sd, 6) if (x is not None and sd > 1e-12) else ""
                    affected += len(nums)
            detail = f"z-scored {cols}"
        ledger.append({"step": si, "op": op, "rows_before": before, "rows_after": len(recs), "rows_affected": affected, "detail": detail})

    # Stage 3: Assumption-checked analyses + flat metrics registry + Holm-Bonferroni
    metrics_reg: dict[str, Any] = {
        "n_rows_raw": n_raw,
        "n_rows_clean": len(recs),
        "n_rows_removed": n_raw - len(recs),
        "n_cols": len(hdr),
        "n_outliers_flagged": sum(1 for r in recs if r.get("_is_outlier")),
    }
    analyses_out: list[dict[str, Any]] = []
    stats_rows: list[dict[str, Any]] = []
    hyp_pvals: list[tuple[str, float]] = []

    for ai, an in enumerate(spec.get("analyses") or [], 1):
        aid = str(an.get("id") or f"A{ai}")
        kind = str(an.get("type") or "").lower()
        res_a: dict[str, Any] = {"id": aid, "type": kind}
        sub_recs = [r for r in recs if not r.get("_is_outlier")] if an.get("exclude_flagged_outliers") else recs

        if kind == "describe":
            cols = [c for c in (an.get("columns") or hdr) if c in hdr]
            dmap = {}
            for c in cols:
                nums = [x for x in (_to_float(r.get(c)) for r in sub_recs) if x is not None]
                if nums:
                    ds = _describe_nums(nums)
                    dmap[c] = ds
                    for sk in ("mean", "sd", "median", "iqr", "min", "max", "n", "iqr_outliers"):
                        metrics_reg[f"{aid}.{c}.{sk}"] = ds[sk]
            res_a["summary"] = dmap

        elif kind == "group_compare":
            gcol = str(an.get("group_col") or "")
            vcol = str(an.get("value_col") or "")
            if gcol not in hdr or vcol not in hdr:
                res_a["error"] = f"missing column(s): {gcol}, {vcol}"
                warnings.append(f"analysis {aid}: missing column {gcol}/{vcol}")
            else:
                grps: dict[str, list[float]] = {}
                for r in sub_recs:
                    gval, x = r.get(gcol), _to_float(r.get(vcol))
                    if not _is_missing(gval) and x is not None:
                        grps.setdefault(str(gval).strip(), []).append(x)
                g_stats_map = {k: _describe_nums(v) for k, v in sorted(grps.items())}
                for gk, gs in g_stats_map.items():
                    safe_g = re.sub(r"[^A-Za-z0-9_]+", "_", gk)
                    for sk in ("mean", "sd", "median", "n"):
                        metrics_reg[f"{aid}.group.{safe_g}.{sk}"] = gs[sk]
                if len(grps) == 2:
                    gkeys = sorted(grps.keys())
                    st_res = _welch_t_and_mwu(grps[gkeys[0]], grps[gkeys[1]])
                    st_res["groups"] = gkeys
                    st_res["group_stats"] = g_stats_map
                    res_a.update(st_res)
                    if "p_primary" in st_res:
                        hyp_pvals.append((aid, float(st_res["p_primary"])))
                        metrics_reg[f"{aid}.p_primary"] = round(float(st_res["p_primary"]), 6)
                        metrics_reg[f"{aid}.p_welch"] = round(float(st_res["p_welch"]), 6)
                        metrics_reg[f"{aid}.p_mwu"] = round(float(st_res["p_mwu"]), 6)
                        metrics_reg[f"{aid}.cohens_d"] = st_res["cohens_d"]
                        metrics_reg[f"{aid}.rank_biserial"] = st_res["rank_biserial"]
                        metrics_reg[f"{aid}.diff_mean"] = st_res["diff_mean"]
                        stats_rows.append({"id": aid, "type": "group_compare_2", "target": f"{vcol}~{gcol}", "recommended": st_res["recommended_test"], "stat": f"t={st_res['welch_t']}, U={st_res['mwu_u']}", "effect": f"d={st_res['cohens_d']}, rb={st_res['rank_biserial']}", "p_primary": st_res["p_primary"]})
                    _render_group_svg(f"{vcol} by {gcol}", vcol, g_stats_map, output_dir / f"chart_{aid}.svg")
                    artifacts.append(f"chart_{aid}.svg")
                    artifacts.extend(_try_mpl_group_and_box(f"{vcol} by {gcol}", vcol, grps, output_dir, f"chart_{aid}"))
                else:
                    st_res = _anova_and_kw(grps, include_posthoc=True)
                    res_a.update(st_res)
                    if "p_primary" in st_res:
                        hyp_pvals.append((aid, float(st_res["p_primary"])))
                        metrics_reg[f"{aid}.p_primary"] = round(float(st_res["p_primary"]), 6)
                        metrics_reg[f"{aid}.p_anova"] = round(float(st_res["p_anova"]), 6)
                        metrics_reg[f"{aid}.p_kruskal"] = round(float(st_res["p_kruskal"]), 6)
                        metrics_reg[f"{aid}.p_kw"] = round(float(st_res["p_kruskal"]), 6)
                        metrics_reg[f"{aid}.anova_f"] = st_res["anova_f"]
                        metrics_reg[f"{aid}.kruskal_h"] = st_res["kruskal_h"]
                        metrics_reg[f"{aid}.eta_squared"] = st_res["eta_squared"]
                        metrics_reg[f"{aid}.epsilon_squared"] = st_res["epsilon_squared"]
                        stats_rows.append({"id": aid, "type": f"group_compare_{st_res['k_groups']}", "target": f"{vcol}~{gcol}", "recommended": st_res["recommended_test"], "stat": f"F={st_res['anova_f']}, H={st_res['kruskal_h']}", "effect": f"eta2={st_res['eta_squared']}, eps2={st_res['epsilon_squared']}", "p_primary": st_res["p_primary"]})
                    if "group_stats" in st_res:
                        _render_group_svg(f"{vcol} by {gcol}", vcol, st_res["group_stats"], output_dir / f"chart_{aid}.svg")
                        artifacts.append(f"chart_{aid}.svg")
                        artifacts.extend(_try_mpl_group_and_box(f"{vcol} by {gcol}", vcol, {k: v for k, v in grps.items() if len(v) >= 2}, output_dir, f"chart_{aid}"))
                # Automatic sensitivity check excluding IQR-flagged outliers
                if not an.get("exclude_flagged_outliers") and any(r.get("_is_outlier") for r in recs):
                    grps_no: dict[str, list[float]] = {}
                    for r in recs:
                        if r.get("_is_outlier"):
                            continue
                        gv, xv = r.get(gcol), _to_float(r.get(vcol))
                        if not _is_missing(gv) and xv is not None:
                            grps_no.setdefault(str(gv).strip(), []).append(xv)
                    sp_p = None
                    if len(grps_no) == 2:
                        gk2 = sorted(grps_no.keys())
                        sp_p = _welch_t_and_mwu(grps_no[gk2[0]], grps_no[gk2[1]]).get("p_primary")
                    elif len(grps_no) >= 3:
                        sp_p = _anova_and_kw(grps_no, include_posthoc=False).get("p_primary")
                    if sp_p is not None:
                        res_a["sensitivity_without_outliers_p"] = sp_p
                        metrics_reg[f"{aid}.sensitivity_without_outliers_p"] = round(float(sp_p), 6)

        elif kind == "correlation":
            xcol, ycol = str(an.get("x_col") or ""), str(an.get("y_col") or "")
            pairs = [(a, b) for r in sub_recs for a, b in [(_to_float(r.get(xcol)), _to_float(r.get(ycol)))] if a is not None and b is not None]
            xs, ys = [a for a, _ in pairs], [b for _, b in pairs]
            rp, pp = _pearson(xs, ys)
            rs, ps = _pearson(_ranks(xs), _ranks(ys)) if len(xs) >= 3 else (0.0, None)
            res_a.update({"x_col": xcol, "y_col": ycol, "n": len(xs), "pearson_r": round(rp, 5), "p_pearson": pp, "spearman_rho": round(rs, 5), "p_spearman": ps})
            metrics_reg[f"{aid}.pearson_r"] = round(rp, 5)
            metrics_reg[f"{aid}.spearman_rho"] = round(rs, 5)
            metrics_reg[f"{aid}.n"] = len(xs)
            if pp is not None:
                hyp_pvals.append((aid, pp))
                metrics_reg[f"{aid}.p_pearson"] = round(pp, 6)
                metrics_reg[f"{aid}.p_primary"] = round(pp, 6)
                stats_rows.append({"id": aid, "type": "correlation", "target": f"{xcol} vs {ycol}", "recommended": "pearson+spearman", "stat": f"r={round(rp,4)}, rho={round(rs,4)}", "effect": f"r2={round(rp*rp,4)}", "p_primary": pp})
            if ps is not None:
                metrics_reg[f"{aid}.p_spearman"] = round(ps, 6)
            if len(xs) >= 3:
                _render_scatter_svg(f"{ycol} vs {xcol}", xcol, ycol, xs, ys, output_dir / f"chart_{aid}_scatter.svg", subtitle=f"n={len(xs)}, Pearson r={rp:.3f}, Spearman rho={rs:.3f}")
                artifacts.append(f"chart_{aid}_scatter.svg")

        elif kind == "corr_matrix":
            req_cols = [str(c) for c in (an.get("columns") or hdr) if c in hdr and c != "_is_outlier"]
            num_cols = [c for c in req_cols if sum(1 for r in sub_recs if _to_float(r.get(c)) is not None) >= 3]
            m = len(num_cols)
            rmat = [[1.0 if i == j else 0.0 for j in range(m)] for i in range(m)]
            pair_list: list[dict[str, Any]] = []
            raw_ps: list[tuple[str, float]] = []
            col_thresh = float(an.get("collinearity_threshold", 0.85))
            for i in range(m):
                for j in range(i + 1, m):
                    ca, cb = num_cols[i], num_cols[j]
                    pts = [(a, b) for r in sub_recs for a, b in [(_to_float(r.get(ca)), _to_float(r.get(cb)))] if a is not None and b is not None]
                    if len(pts) >= 3:
                        xs, ys = [u for u, _ in pts], [v for _, v in pts]
                        rp, pp = _pearson(xs, ys)
                        rs, _ = _pearson(_ranks(xs), _ranks(ys))
                        rmat[i][j] = rmat[j][i] = round(rp, 5)
                        tag = f"{ca}~{cb}"
                        if pp is not None:
                            raw_ps.append((tag, pp))
                        pair_list.append({"pair": tag, "col_a": ca, "col_b": cb, "n": len(pts), "pearson_r": round(rp, 5), "spearman_rho": round(rs, 5), "p_pearson": pp})
            hp = _holm_bonferroni(raw_ps)
            for row in pair_list:
                row["p_adj_holm"] = hp.get(row["pair"])
            pair_list.sort(key=lambda d: abs(d["pearson_r"]), reverse=True)
            collinear = [d for d in pair_list if abs(d["pearson_r"]) >= col_thresh]
            if collinear:
                warnings.append(f"analysis {aid}: {len(collinear)} highly collinear pair(s) (|r| >= {col_thresh}): {[c['pair'] for c in collinear[:5]]}")
            res_a.update({"columns": num_cols, "n_pairs": len(pair_list), "top_pairs": pair_list[:15], "high_collinearity_pairs": collinear})
            metrics_reg[f"{aid}.n_collinear_pairs"] = len(collinear)
            if pair_list:
                metrics_reg[f"{aid}.max_abs_r"] = round(abs(pair_list[0]["pearson_r"]), 5)
            with (output_dir / f"correlation-matrix_{aid}.csv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["column"] + num_cols)
                for i, cn in enumerate(num_cols):
                    w.writerow([cn] + rmat[i])
            artifacts.append(f"correlation-matrix_{aid}.csv")
            if m >= 2:
                _render_heatmap_svg(f"Pearson Correlation Matrix ({aid})", num_cols, rmat, output_dir / f"chart_{aid}_heatmap.svg")
                artifacts.append(f"chart_{aid}_heatmap.svg")

        elif kind == "ols_regression":
            ycol = str(an.get("y_col") or "")
            xcols = [str(c) for c in (an.get("x_cols") or []) if c in hdr]
            X_r, y_r = [], []
            for r in sub_recs:
                yv = _to_float(r.get(ycol))
                xvs = [_to_float(r.get(c)) for c in xcols]
                if yv is not None and all(v is not None for v in xvs):
                    X_r.append([float(v) for v in xvs])  # type: ignore
                    y_r.append(yv)
            try:
                ores, yhat = _fit_ols(X_r, y_r, xcols)
                res_a.update(ores)
                if "r2" in ores:
                    for sk in ("r2", "adj_r2", "rmse", "mae", "n", "cv5_r2", "cv5_rmse", "cv5_mae"):
                        if sk in ores:
                            metrics_reg[f"{aid}.{sk}"] = ores[sk]
                    for fn, cv in (ores.get("coefficients") or {}).items():
                        safe_f = re.sub(r"[^A-Za-z0-9_]+", "_", fn)
                        metrics_reg[f"{aid}.coef.{safe_f}"] = cv
                    for fn, vv in (ores.get("vif") or {}).items():
                        if vv is not None:
                            safe_f = re.sub(r"[^A-Za-z0-9_]+", "_", fn)
                            metrics_reg[f"{aid}.vif.{safe_f}"] = vv
                    if ores.get("high_vif_features"):
                        warnings.append(f"analysis {aid}: severe multicollinearity (VIF >= 10) in {ores['high_vif_features']}")
                    stats_rows.append({"id": aid, "type": "ols_regression", "target": f"{ycol}~{len(xcols)} vars", "recommended": "OLS+5foldCV", "stat": f"R2={ores['r2']}, adjR2={ores['adj_r2']}", "effect": f"RMSE={ores['rmse']}, CV5_R2={ores.get('cv5_r2','NA')}", "p_primary": ""})
                    _render_scatter_svg(f"OLS Predicted vs Actual: {ycol}", f"Actual {ycol}", f"Predicted {ycol}", y_r, yhat, output_dir / f"chart_{aid}_pred_vs_actual.svg", subtitle=f"n={len(y_r)}, R2={ores['r2']:.4f}, RMSE={ores['rmse']:.4g}, CV5_R2={ores.get('cv5_r2','NA')}", diagonal=True)
                    artifacts.append(f"chart_{aid}_pred_vs_actual.svg")
            except Exception as exc:
                res_a["error"] = str(exc)
                warnings.append(f"analysis {aid}: OLS failed ({exc})")

        elif kind == "chi_square":
            ca, cb = str(an.get("col_a") or ""), str(an.get("col_b") or "")
            if ca not in hdr or cb not in hdr:
                res_a["error"] = f"missing column(s): {ca}, {cb}"
                warnings.append(f"analysis {aid}: missing column {ca}/{cb}")
            else:
                cres = _chi_square_test(sub_recs, ca, cb)
                res_a.update(cres)
                if "p_chi2" in cres:
                    hyp_pvals.append((aid, float(cres["p_chi2"])))
                    metrics_reg[f"{aid}.chi2"] = cres["chi2"]
                    metrics_reg[f"{aid}.p_chi2"] = round(float(cres["p_chi2"]), 6)
                    metrics_reg[f"{aid}.p_primary"] = round(float(cres["p_chi2"]), 6)
                    metrics_reg[f"{aid}.cramers_v"] = cres["cramers_v"]
                    if cres.get("low_expected_warning"):
                        warnings.append(f"analysis {aid}: chi-square min expected count {cres['min_expected_count']} < 5; consider Fisher exact test.")
                    stats_rows.append({"id": aid, "type": "chi_square", "target": f"{ca} x {cb}", "recommended": "chi2" if not cres.get("low_expected_warning") else "fisher_exact", "stat": f"chi2={cres['chi2']} (df={cres['df']})", "effect": f"V={cres['cramers_v']}", "p_primary": cres["p_chi2"]})

        analyses_out.append(res_a)

    # Apply Holm-Bonferroni across all primary hypothesis tests
    holm = _holm_bonferroni(hyp_pvals)
    for a in analyses_out:
        if a["id"] in holm:
            a["p_adj_holm"] = holm[a["id"]]
            metrics_reg[f"{a['id']}.p_adj_holm"] = round(holm[a["id"]], 6)
    for sr in stats_rows:
        sr["p_adj_holm"] = holm.get(sr["id"], "")

    # Stage 4: Export CSVs, metrics registry & standalone reproduce_pipeline.py
    if hdr:
        with (output_dir / "cleaned_data.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=hdr, extrasaction="ignore")
            w.writeheader()
            for r in recs:
                w.writerow(r)
        artifacts.append("cleaned_data.csv")
        _write_data_dict_csv(output_dir / "data-dictionary.csv", src_path.name if src_path else "cleaned", _profile_records(hdr, recs))
        artifacts.append("data-dictionary.csv")

    with (output_dir / "cleaning-ledger.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["step", "op", "rows_before", "rows_after", "rows_affected", "detail"])
        w.writeheader()
        for row in ledger:
            w.writerow(row)
    artifacts.append("cleaning-ledger.csv")

    with (output_dir / "stats-summary.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "type", "target", "recommended", "stat", "effect", "p_primary", "p_adj_holm"])
        w.writeheader()
        for row in stats_rows:
            w.writerow(row)
    artifacts.append("stats-summary.csv")

    write_json_lf(output_dir / "metrics-registry.json", metrics_reg)
    artifacts.append("metrics-registry.json")

    # Stage 5: Single-source-of-truth {{metric_key}} & {{metric_key:.4f}} report backfill
    tpl_text = ""
    if args.report_template and pathlib.Path(args.report_template).is_file():
        tpl_text = pathlib.Path(args.report_template).read_text(encoding="utf-8-sig")
    unresolved_keys: list[str] = []

    def _sub_key(m: re.Match) -> str:
        raw_expr = m.group(1).strip()
        if ":" in raw_expr:
            k_part, fmt_part = raw_expr.split(":", 1)
            k_part, fmt_part = k_part.strip(), fmt_part.strip()
        else:
            k_part, fmt_part = raw_expr, ""
        if k_part in metrics_reg:
            val = metrics_reg[k_part]
            if fmt_part and SAFE_FMT_RE.match(fmt_part) and isinstance(val, (int, float)) and not isinstance(val, bool):
                try:
                    return format(val, fmt_part)
                except Exception:
                    return str(val)
            return str(val)
        unresolved_keys.append(k_part)
        return m.group(0)

    rendered_narrative = re.sub(r"\{\{([^{}]+)\}\}", _sub_key, tpl_text) if tpl_text else ""
    if unresolved_keys:
        warnings.append(f"Unresolved report backfill placeholder(s): {sorted(set(unresolved_keys))}")

    rep = [
        f"# Multistep Scientific Data Analysis Report — `{spec.get('case_id', 'UNKNOWN')}`",
        f"- **Rows**: raw=`{n_raw}` -> clean=`{len(recs)}` (removed=`{n_raw - len(recs)}`, IQR flagged=`{metrics_reg['n_outliers_flagged']}`) | **Source SHA-256**: `{src_sha[:16]}`",
        "\n## Cleaning & Transform Ledger\n| Step | Operation | Rows Before | Rows After | Affected | Detail |\n|---:|---|---:|---:|---:|---|",
    ]
    for row in ledger:
        rep.append(f"| {row['step']} | `{row['op']}` | {row['rows_before']} | {row['rows_after']} | {row['rows_affected']} | {row['detail']} |")
    if stats_rows:
        rep.append("\n## Statistical Summary (Holm-Bonferroni Adjusted)\n| ID | Type | Target | Recommended | Statistic | Effect Size | p_primary | p_adj_holm |\n|---|---|---|---|---|---|---:|---:|")
        for sr in stats_rows:
            pp_s = f"{sr['p_primary']:.4g}" if isinstance(sr["p_primary"], (int, float)) else ""
            pa_s = f"{sr['p_adj_holm']:.4g}" if isinstance(sr["p_adj_holm"], (int, float)) else ""
            rep.append(f"| `{sr['id']}` | `{sr['type']}` | `{sr['target']}` | `{sr['recommended']}` | {sr['stat']} | {sr['effect']} | `{pp_s}` | `{pa_s}` |")
    for a in analyses_out:
        if a.get("pairwise_posthoc"):
            rep.append(f"\n### Pairwise Post-Hoc ({a['id']})\n| Pair | Diff Mean | Cohen's d | p_welch | p_welch_holm | p_mwu_holm |\n|---|---:|---:|---:|---:|---:|")
            for pw in a["pairwise_posthoc"]:
                rep.append(f"| {pw['pair']} | {pw['diff_mean']} | {pw['cohens_d']} | {pw['p_welch']:.4g} | {pw['p_welch_holm']:.4g} | {pw['p_mwu_holm']:.4g} |")
        if a.get("coef_table"):
            rep.append(f"\n### OLS Coefficients & VIF ({a['id']})\n| Feature | Coef | SE | t | p | Std Beta | VIF |\n|---|---:|---:|---:|---:|---:|---:|")
            for fn, ct in a["coef_table"].items():
                vv = (a.get("vif") or {}).get(fn, "")
                rep.append(f"| `{fn}` | {ct['coef']} | {ct['se']} | {ct['t']} | {ct['p']:.4g} | {ct['std_beta'] if ct['std_beta'] is not None else ''} | {vv} |")
    if rendered_narrative:
        rep.append("\n## Narrative Findings (Single-Source Backfilled)\n\n" + rendered_narrative)
    if warnings:
        rep.append("\n## Audit Warnings")
        for wm in warnings:
            rep.append(f"- {wm}")
    write_text_lf(output_dir / "analysis-report.md", "\n".join(rep))
    artifacts.append("analysis-report.md")

    write_json_lf(output_dir / "pipeline-spec.snapshot.json", spec)
    _write_reproduce_pipeline_py(output_dir / "reproduce_pipeline.py", spec.get("case_id", "UNKNOWN"), src_sha)
    artifacts.extend(["pipeline-spec.snapshot.json", "reproduce_pipeline.py"])

    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    status_enum = parse_status_enum(contract)
    desired = "input_error" if (src_path is None or not src_path.is_file()) else str(spec.get("status") or ("answered" if recs else "partial"))
    final_status = map_status_to_enum(desired, status_enum)

    artifacts = list(dict.fromkeys(["result.json", *artifacts, "validation.json"]))
    scorecard = {
        "n_rows_raw": n_raw, "n_rows_clean": len(recs), "cleaning_steps": len(ledger) - 1,
        "analyses_run": len(analyses_out), "hypothesis_tests_holm_adjusted": len(holm),
        "sql_queries_run": len(sql_audit_out),
        "unresolved_backfill_keys": len(unresolved_keys), "warnings_count": len(warnings),
    }
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", "UNKNOWN"),
        "status": final_status,
        "result": {
            "source_sha256": src_sha,
            "cleaning_ledger": ledger,
            "sql_audit": sql_audit_out,
            "analyses": analyses_out,
            "metrics_registry": metrics_reg,
            "answer_markdown": rendered_narrative,
            "quality_scorecard": scorecard,
            "artifacts": artifacts,
        },
        "claims": spec.get("claims") or [],
        "uncertainties": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
    }, case_obj)

    res_path = output_dir / "result.json"
    write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_obj = {"valid": not errors, "status": final_status, "scorecard": scorecard, "contract_check": c_val, "warnings": warnings, "errors": errors, "artifacts": artifacts}
    write_json_lf(output_dir / "validation.json", val_obj)
    write_json_lf(work_dir / "build-report.json", val_obj)

    print(f"=== DATA-ANALYSIS RUN {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Rows: {n_raw}->{len(recs)} | Steps={len(ledger)-1} | Analyses={len(analyses_out)} | HolmTests={len(holm)} | SQL={len(sql_audit_out)} | UnresolvedKeys={len(unresolved_keys)}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)} | Artifacts ({len(artifacts)}): {', '.join(artifacts[:10])}")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="5-stage auditable engine for Multistep Scientific Data Analysis.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Snapshot & profile CSV/TSV/JSON/SQLite tables (read-only) with CSV-vs-SQLite parity check.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pr = sub.add_parser("run", help="Execute 5-stage pipeline: ingest, cleaning ledger, stats, SVG/PNG charts, and {{key}} backfill.")
    pr.add_argument("--spec", required=True, help="Path to pipeline-spec.json")
    pr.add_argument("--report-template", default=None, help="Markdown template using {{metric_key}} or {{metric_key:.4f}} placeholders")
    pr.add_argument("--case", default=None, help="Path to case.json")
    pr.add_argument("--input", default=None, help="Path to input directory")
    pr.add_argument("--work", required=True, help="Path to scratch work directory")
    pr.add_argument("--output", required=True, help="Path to final output directory")
    pr.add_argument("--strict", action="store_true", help="Treat warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    return cmd_init(args) if args.cmd == "init" else cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
