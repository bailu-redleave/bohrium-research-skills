#!/usr/bin/env python3
"""Unified 5-stage deterministic engine for Multistep Scientific Data Analysis (v3.1.1).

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
import difflib
import io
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


class _SecurityGuardError(ValueError):
    """Hard security policy violation (mutating SQL or path traversal); never soft-skipped."""


def _norm_col_key(name: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(name or "").strip().lower())


def _resolve_col(target: Any, hdr: list[str], warnings: list[str], ctx: str) -> str | None:
    """Fuzzy column resolver: exact -> casefold/strip -> alnum-normalized -> difflib (>=0.78)."""
    raw = str(target or "").strip()
    if not raw or not hdr:
        return None
    if raw in hdr:
        return raw
    low_map = {h.strip().lower(): h for h in hdr}
    if raw.lower() in low_map:
        matched = low_map[raw.lower()]
        warnings.append(f"{ctx}: column `{raw}` fuzzy-matched to `{matched}` (case/whitespace)")
        return matched
    nk = _norm_col_key(raw)
    if nk:
        norm_map: dict[str, str] = {}
        for h in hdr:
            nh = _norm_col_key(h)
            if nh and nh not in norm_map:
                norm_map[nh] = h
        if nk in norm_map:
            matched = norm_map[nk]
            warnings.append(f"{ctx}: column `{raw}` fuzzy-matched to `{matched}` (normalized)")
            return matched
        cands = difflib.get_close_matches(nk, list(norm_map.keys()), n=1, cutoff=0.78)
        if cands:
            matched = norm_map[cands[0]]
            warnings.append(f"{ctx}: column `{raw}` fuzzy-matched to `{matched}` (similarity)")
            return matched
    cands_l = difflib.get_close_matches(raw.lower(), list(low_map.keys()), n=1, cutoff=0.78)
    if cands_l:
        matched = low_map[cands_l[0]]
        warnings.append(f"{ctx}: column `{raw}` fuzzy-matched to `{matched}` (similarity)")
        return matched
    return None


def _resolve_cols(targets: list[Any], hdr: list[str], warnings: list[str], ctx: str) -> tuple[list[str], list[str]]:
    resolved: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()
    for t in targets:
        m = _resolve_col(t, hdr, warnings, ctx)
        if m is not None:
            if m not in seen:
                seen.add(m)
                resolved.append(m)
        else:
            missing.append(str(t))
    return resolved, missing


def _fmt_num(val: Any, spec: str = ".4g", na: str = "NA") -> str:
    if val is None or isinstance(val, bool):
        return na
    if isinstance(val, (int, float)):
        if not math.isfinite(val):
            return na
        try:
            s = format(val, spec)
            return "<1e-15" if s == "0" and val == 0 else s
        except Exception:
            return str(val)
    return str(val)


def _normalize_analysis_type(raw_kind: str) -> str:
    k = str(raw_kind or "").strip().lower().replace("-", "_")
    aliases = {
        "summary": "describe", "descriptive": "describe", "desc": "describe", "profile": "describe",
        "ttest": "group_compare", "t_test": "group_compare", "welch_t": "group_compare",
        "anova": "group_compare", "kruskal": "group_compare", "two_group": "group_compare",
        "multi_group": "group_compare", "group_comparison": "group_compare",
        "two_group_comparison": "group_compare", "multi_group_comparison": "group_compare",
        "corr": "correlation", "pearson": "correlation", "spearman": "correlation",
        "correlation_matrix": "corr_matrix", "heatmap": "corr_matrix", "corr_heatmap": "corr_matrix",
        "ols": "ols_regression", "regression": "ols_regression", "linear_regression": "ols_regression",
        "chi2": "chi_square", "categorical_chi2": "chi_square", "contingency": "chi_square", "fisher": "chi_square",
    }
    return aliases.get(k, k)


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
        if "," in str(v) and not re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?",str(v).strip()):return None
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
    mu=statistics.fmean(sv)
    sd=statistics.stdev(sv) if n>1 else None
    q1,med,q3=(_quantile(sv,q) for q in (.25,.50,.75))
    iqr=q3-q1
    lo,hi=q1-1.5*iqr,q3+1.5*iqr
    skew=kurt=None
    if sd and n>=3:
        z=[(v-mu)/sd for v in sv]
        skew=n*math.fsum(v**3 for v in z)/((n-1)*(n-2))
        if n>=4:
            kurt=(n*(n+1)*math.fsum(v**4 for v in z)/((n-1)*(n-2)*(n-3))
                  -3*(n-1)**2/((n-2)*(n-3)))
    return dict(n=n,mean=mu,sd=sd,sem=sd/math.sqrt(n) if n>1 else None,
                min=sv[0],q1=q1,median=med,q3=q3,max=sv[-1],iqr=iqr,skew=skew,
                kurt_excess=kurt,iqr_outliers=sum(x<lo or x>hi for x in sv),
                iqr_fence_lo=lo,iqr_fence_hi=hi)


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
            if first_ln.count(";") > first_ln.count(","):
                delim = ";"
        rows_raw = list(csv.reader(io.StringIO(txt,newline=""), delimiter=delim,strict=True))
        if not rows_raw:
            return [], [], enc
        hdr = [h.strip() if h.strip() else f"col_{i}" for i, h in enumerate(rows_raw[0])]
        if len(set(hdr))!=len(hdr):raise ValueError("Duplicate header. Resolve field identity before analysis.")
        uniq_hdr=hdr
        recs = []
        for r in rows_raw[1:]:
            if not any(str(c).strip() for c in r):
                continue
            if len(r)>len(uniq_hdr):raise ValueError("Extra fields in "+path.name)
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
    import hashlib
    ordered=sorted(hdr)
    def digest(row):
        values=[None if row.get(k) is None else str(row.get(k)) for k in ordered]
        return hashlib.sha256(json.dumps(values,ensure_ascii=False).encode()).digest()
    bag=hashlib.sha256(b"".join(sorted(digest(row) for row in recs))).hexdigest()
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
        "n_rows": len(recs), "n_cols": len(hdr), "row_bag_sha256": bag,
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
                        "row_multiset_match": None if tb.get("profiled_truncated") or t_cset!=s_cset else t["row_bag_sha256"]==tb["row_bag_sha256"],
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
                    try:
                        qname = '"' + tn.replace('"', '""') + '"'
                        crows = cur.execute(f"PRAGMA table_info({qname})").fetchall()
                        hdr = [str(cr[1]) for cr in crows]
                        if not hdr:
                            continue
                        cnt = int(cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0])
                        sample_lim = 10000
                        sample = cur.execute(f"SELECT * FROM {qname} LIMIT {sample_lim}").fetchall()
                        recs = [{hdr[i]: row[i] for i in range(len(hdr))} for row in sample]
                        prof = _profile_records(hdr, recs)
                        prof["n_rows_total_in_db"] = cnt
                        prof["profiled_truncated"] = cnt > sample_lim
                        prof["verified_readable"] = True
                        tinfos.append({"table": tn, **prof})
                    except Exception as tex:
                        parse_failures.append({"file": f"{rel}::{tn}", "error": str(tex)})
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
            brief.append(f"- `{pr['file']}` vs {pr['sqlite']}: multiset={pr['row_multiset_match']} rows=`{pr['file_rows']}/{pr['sqlite_rows']}` (match=`{pr['row_count_match']}`), dups=`{pr['file_dups']}/{pr['sqlite_dups']}`, mean_diffs=`{pr['mean_diffs_gt_1e6']}`")
    if docs:
        brief.append("\n## Auxiliary Docs / Dictionaries\n" + "\n".join(f"- `{d}`" for d in docs[:15]))
    task_md_p = input_dir / "task.md"
    if task_md_p.is_file():
        brief.append("\n## `/input/task.md` Excerpt\n" + task_md_p.read_text(encoding="utf-8", errors="replace").strip()[:1800])
    # Dataset-tailored 5-stage analysis blueprint
    t0 = tables[0] if tables else (sqlite_dbs[0]["tables"][0] if (sqlite_dbs and sqlite_dbs[0]["tables"]) else None)
    if t0:
        num_cs = [c["name"] for c in t0["columns"] if c["dtype"] == "numeric"]
        cat_cs = [c["name"] for c in t0["columns"] if c["dtype"] != "numeric" and 2 <= c.get("unique_count", 0) <= 10]
        brief.append("\n## Recommended 5-Stage Blueprint")
        brief.append(f"- Stage 1-2 (Ingest & Clean): verify CSV-vs-SQLite parity, flag IQR outliers on numeric fields (`{num_cs[:4]}`), preserve raw rows unless explicit cleaning rule applies.")
        if cat_cs and num_cs:
            brief.append(f"- Stage 3 (Stats): run `describe`, `group_compare` (`{num_cs[0]}` ~ `{cat_cs[0]}` with parametric+nonparametric + Holm post-hoc + outlier sensitivity), `corr_matrix` (`{num_cs[:8]}`), and `ols_regression` if predicting a target.")
        elif len(num_cs) >= 2:
            brief.append(f"- Stage 3 (Stats): run `describe`, `corr_matrix` (`{num_cs[:8]}`), and `ols_regression` (`{num_cs[-1]}` ~ `{num_cs[:-1][:8]}` with SE/CI/VIF/5-fold CV).")
        brief.append("- Stage 4-5 (Charts & Backfill): inspect `/app/work/pipeline_charts_overview.png` and fill `/app/work/report-template.starter.md` using `{{metric_key}}` placeholders.")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    src_cfg: dict[str, Any] = {"type": "file", "file": tables[0]["file"]} if tables else (
        {"type": "sqlite", "file": sqlite_dbs[0]["file"], "table": sqlite_dbs[0]["tables"][0]["table"], "sql": None}
        if (sqlite_dbs and sqlite_dbs[0]["tables"]) else {"type": "file", "file": None}
    )

    # Verified read-only SQLite audit queries (only for confirmed readable tables, parity-matched first)
    starter_sql: list[dict[str, Any]] = []
    seen_sql_pairs: set[tuple[str, str]] = set()
    parity_sql_order: list[tuple[str, str]] = []
    if tables:
        p0_file = tables[0]["file"]
        for pr in parity:
            if pr["file"] == p0_file and "::" in pr["sqlite"]:
                dbf, tbn = pr["sqlite"].split("::", 1)
                parity_sql_order.append((dbf, tbn))
    verified_db_tables: list[tuple[str, str]] = []
    for db in sqlite_dbs:
        for tb in db.get("tables") or []:
            if tb.get("verified_readable") and tb.get("table"):
                verified_db_tables.append((db["file"], tb["table"]))
    ordered_sql_targets = [x for x in parity_sql_order if x in verified_db_tables] + [
        x for x in verified_db_tables if x not in parity_sql_order
    ]
    for dbf, tbn in ordered_sql_targets[:3]:
        if (dbf, tbn) in seen_sql_pairs:
            continue
        seen_sql_pairs.add((dbf, tbn))
        q_tb = '"' + tbn.replace('"', '""') + '"'
        starter_sql.append({
            "id": f"SQL{len(starter_sql) + 1}",
            "file": dbf,
            "sql": f"SELECT COUNT(*) AS total_rows FROM {q_tb}",
        })

    # Smart 4-step out-of-the-box starter cleaning_steps + analyses[]
    starter_clean: list[dict[str, Any]] = []
    starter_analyses: list[dict[str, Any]] = []
    tpl_metric_lines: list[str] = []

    def _pick_valid_cat_col(tbl_prof: dict[str, Any], tbl_file: str | None) -> str | None:
        cand_cats = [c["name"] for c in tbl_prof["columns"] if c["dtype"] != "numeric" and 2 <= c.get("unique_count", 0) <= 10]
        if not cand_cats:
            return None
        if tbl_file:
            fp = input_dir / tbl_file
            if fp.is_file():
                try:
                    _, raw_r, _ = _load_table_file(fp)
                    for cc in cand_cats:
                        cnts: dict[str, int] = {}
                        for r in raw_r:
                            gv = r.get(cc)
                            if not _is_missing(gv):
                                s = str(gv).strip()
                                cnts[s] = cnts.get(s, 0) + 1
                        if len(cnts) >= 2 and all(v >= 2 for v in cnts.values()):
                            return cc
                except Exception:
                    pass
        return cand_cats[0]

    def _is_id_like_col(c_prof: dict[str, Any], n_rows: int) -> bool:
        nm = str(c_prof.get("name") or "").strip().lower()
        if nm in {"id", "row_id", "sample_id", "record_id", "obs_id", "index", "idx", "pk", "unnamed: 0"}:
            return True
        if nm.endswith("_id") and n_rows >= 5 and int(c_prof.get("n_unique") or 0) >= n_rows:
            return True
        return False

    if t0:
        n_t0_rows = int(t0.get("n_rows") or 0)
        num_cols_all = [
            c["name"] for c in t0["columns"]
            if c["dtype"] == "numeric" and (c.get("stats") or {}).get("n", 0) >= 3
        ]
        nonconst_all = [
            c["name"] for c in t0["columns"]
            if c["dtype"] == "numeric" and ((c.get("stats") or {}).get("sd") or 0.0) > 0.0
        ]
        id_like_t0 = {c["name"] for c in t0["columns"] if _is_id_like_col(c, n_t0_rows)}
        num_cols_t0 = [c for c in num_cols_all if c not in id_like_t0] or num_cols_all
        nonconst_num_t0 = [c for c in nonconst_all if c not in id_like_t0] or nonconst_all
        target_col = nonconst_num_t0[-1] if nonconst_num_t0 else (num_cols_t0[-1] if num_cols_t0 else None)
        # Pick 1-2 numeric columns for non-destructive IQR outlier flagging (prefer target or moderate outlier col)
        iqr_cols: list[str] = []
        if target_col:
            n_t0 = max(1, t0.get("n_rows", 1))
            for c in t0["columns"]:
                if c["name"] == target_col and ((c.get("stats") or {}).get("iqr_outliers", 0) > 0) and (c["stats"]["iqr_outliers"] / n_t0 <= 0.25):
                    iqr_cols.append(target_col)
                    break
            if not iqr_cols:
                for c in reversed(t0["columns"]):
                    if c["name"] in nonconst_num_t0:
                        oc = (c.get("stats") or {}).get("iqr_outliers", 0)
                        if 0 < oc <= 0.25 * n_t0:
                            iqr_cols.append(c["name"])
                            break
            if not iqr_cols:
                iqr_cols.append(target_col)
        starter_clean.append({
            "op": "flag_outliers_iqr",
            "columns": iqr_cols,
            "k": 1.5,
            "flag_col": "_is_outlier",
            "note": "Non-destructive IQR outlier flagging for sensitivity audit",
        })

        # Step 1/4 analysis: Describe all numeric columns
        if num_cols_t0:
            starter_analyses.append({"id": "A1", "type": "describe", "columns": num_cols_t0[:16]})
            if target_col:
                tpl_metric_lines.append(
                    f"- Primary outcome `{target_col}` (`A1`): n=`{{{{A1.{target_col}.n}}}}`, "
                    f"mean=`{{{{A1.{target_col}.mean:.4g}}}}` (SD=`{{{{A1.{target_col}.sd:.4g}}}}`), "
                    f"median=`{{{{A1.{target_col}.median:.4g}}}}` (IQR=`{{{{A1.{target_col}.iqr:.4g}}}}`)."
                )

        # Step 2/4 analysis: Group compare (if valid categorical strata) or primary correlation
        cat_col_t0 = _pick_valid_cat_col(t0, tables[0]["file"] if tables else None)
        if cat_col_t0 and target_col:
            starter_analyses.append({
                "id": "A2",
                "type": "group_compare",
                "group_col": cat_col_t0,
                "value_col": target_col,
            })
            tpl_metric_lines.append(
                f"- Group comparison `{target_col} ~ {cat_col_t0}` (`A2`): primary `p={{{{A2.p_primary:.4g}}}}`, "
                f"Holm-adjusted `p_adj={{{{A2.p_adj_holm:.4g}}}}`."
            )
        elif len(nonconst_num_t0) >= 2:
            starter_analyses.append({
                "id": "A2",
                "type": "correlation",
                "x_col": nonconst_num_t0[0],
                "y_col": target_col,
            })
            tpl_metric_lines.append(
                f"- Bivariate association `{nonconst_num_t0[0]} vs {target_col}` (`A2`): "
                f"Pearson `r={{{{A2.pearson_r:.4f}}}}`, Spearman `rho={{{{A2.spearman_rho:.4f}}}}`, "
                f"Holm `p_adj={{{{A2.p_adj_holm:.4g}}}}`."
            )

        # Step 3/4 analysis: Full numeric correlation matrix (up to 16 cols)
        if len(nonconst_num_t0) >= 2:
            starter_analyses.append({"id": "A3", "type": "corr_matrix", "columns": nonconst_num_t0[:16]})
            tpl_metric_lines.append(
                "- Correlation matrix (`A3`): max `|r|={{A3.max_abs_r:.4f}}`, collinear pairs=`{{A3.n_collinear_pairs}}`."
            )

        # Step 4/4 analysis: Multiple OLS regression with VIF, Breusch-Pagan, Durbin-Watson & 5-fold CV
        if len(nonconst_num_t0) >= 2 and target_col:
            preds = [c for c in nonconst_num_t0 if c != target_col][:10]
            if preds and t0.get("n_rows", 0) >= len(preds) + 5:
                starter_analyses.append({
                    "id": "A4",
                    "type": "ols_regression",
                    "y_col": target_col,
                    "x_cols": preds,
                })
                tpl_metric_lines.append(
                    f"- Multiple OLS `{target_col} ~ {len(preds)} predictor(s)` (`A4`): "
                    f"`R^2={{{{A4.r2:.4f}}}}`, `adj_R^2={{{{A4.adj_r2:.4f}}}}`, `RMSE={{{{A4.rmse:.4g}}}}`."
                )

        # Optional multi-dataset secondary analyses (when /input/ contains multiple CSVs like Concrete/Iris/Wine)
        for sec_t in tables[1:3]:
            sec_id_like = {c["name"] for c in sec_t["columns"] if _is_id_like_col(c, int(sec_t.get("n_rows") or 0))}
            sec_nums_all = [
                c["name"] for c in sec_t["columns"]
                if c["dtype"] == "numeric" and ((c.get("stats") or {}).get("sd") or 0.0) > 0.0
            ]
            sec_nums = [c for c in sec_nums_all if c not in sec_id_like] or sec_nums_all
            sec_cat = _pick_valid_cat_col(sec_t, sec_t["file"])
            if sec_cat and sec_nums:
                aid_s = f"A{len(starter_analyses) + 1}"
                starter_analyses.append({
                    "id": aid_s,
                    "type": "group_compare",
                    "source_file": sec_t["file"],
                    "group_col": sec_cat,
                    "value_col": sec_nums[-1],
                })
            elif len(sec_nums) >= 2:
                aid_s = f"A{len(starter_analyses) + 1}"
                starter_analyses.append({
                    "id": aid_s,
                    "type": "corr_matrix",
                    "source_file": sec_t["file"],
                    "columns": sec_nums[:16],
                })
    else:
        starter_clean.append({
            "op": "flag_outliers_iqr",
            "columns": [],
            "k": 1.5,
            "flag_col": "_is_outlier",
            "note": "Non-destructive IQR outlier flagging for sensitivity analysis",
        })

    tpl_starter = [
        f"# Executive Findings — {inv['case_id']}",
        "",
        "## 1. Data Integrity, SQLite Audit & Cleaning Summary",
        "- Raw records ingested: `{{n_rows_raw}}`; cleaned records retained: `{{n_rows_clean}}` (removed: `{{n_rows_removed}}`, IQR-flagged outliers retained for sensitivity: `{{n_outliers_flagged}}`).",
    ]
    if starter_sql:
        tpl_starter.append(
            "- Read-only SQLite audit (`SQL1`): `total_rows={{SQL1.total_rows}}` (CSV-vs-SQLite parity pairs checked: `{{parity.pairs_checked}}`)."
        )
    tpl_starter.extend([
        "",
        "## 2. Primary Statistical Results (Single-Source Backfilled)",
        *(tpl_metric_lines or ["- Extend with exact `{{A1.*}}` / `{{A2.*}}` keys from `metrics-registry.json`."]),
        "",
        "## 3. Limitations & Scope Boundaries",
        "- Observational snapshot; associations do not establish causality. All figures and summary numbers are recomputable via `reproduce_pipeline.py`.",
        "",
    ])
    write_text_lf(work_dir / "report-template.starter.md", "\n".join(tpl_starter))

    starter = {
        "case_id": inv["case_id"],
        "status": map_status_to_enum("answered" if (tables or sqlite_dbs) else "insufficient_evidence", status_enum),
        "primary_source": src_cfg,
        "sql_queries": starter_sql,
        "cleaning_steps": starter_clean,
        "analyses": starter_analyses,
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


def _betacf(a: float, b: float, x: float) -> float:
    max_iter = 200
    eps = 3.0e-12
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h

def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b

def _gammaincc(a: float, x: float) -> float:
    if x <= 0.0:
        return 1.0
    if a <= 0.0:
        return 0.0
    eps = 3.0e-12
    fpmin = 1.0e-300
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(200):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * eps:
                break
        p_low = total * math.exp(-x + a * math.log(x) - gln)
        return max(0.0, min(1.0, 1.0 - p_low))
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 201):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return max(0.0, min(1.0, math.exp(-x + a * math.log(x) - gln) * h))

def _t_sf_two_sided(t_val: float, df: float) -> float:
    if df <= 0 or not math.isfinite(t_val):
        return 1.0
    scipy_stats = try_import_optional("scipy.stats")
    if scipy_stats is not None:
        try:
            return float(2.0 * scipy_stats.t.sf(abs(t_val), df))
        except Exception:
            pass
    x = df / (df + t_val * t_val)
    return max(0.0, min(1.0, _betainc(df / 2.0, 0.5, x)))

def _t_crit_95(df: float) -> float:
    if df <= 0:
        return 1.959964
    scipy_stats = try_import_optional("scipy.stats")
    if scipy_stats is not None:
        try:
            return float(scipy_stats.t.ppf(0.975, df))
        except Exception:
            pass
    # Binary search on _t_sf_two_sided(t, df) == 0.05
    lo, hi = 1.95996, 65.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if _t_sf_two_sided(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)

def _f_sf(f_val: float, df1: float, df2: float) -> float:
    if f_val <= 0 or df1 <= 0 or df2 <= 0 or not math.isfinite(f_val):
        return 1.0
    scipy_stats = try_import_optional("scipy.stats")
    if scipy_stats is not None:
        try:
            return float(scipy_stats.f.sf(f_val, df1, df2))
        except Exception:
            pass
    x = df2 / (df2 + df1 * f_val)
    return max(0.0, min(1.0, _betainc(df2 / 2.0, df1 / 2.0, x)))

def _chi2_sf(chi2_val: float, df: float) -> float:
    if chi2_val <= 0 or df <= 0 or not math.isfinite(chi2_val):
        return 1.0
    scipy_stats = try_import_optional("scipy.stats")
    if scipy_stats is not None:
        try:
            return float(scipy_stats.chi2.sf(chi2_val, df))
        except Exception:
            pass
    return _gammaincc(df / 2.0, chi2_val / 2.0)

def _exact_rank_tail(ranks, n1):
    # Conditional on pooled ranks, every assignment of row indices is equally likely, including ties.
    n=len(ranks)
    k=min(n1,n-n1)
    if n>64 and k>1:return None
    observed=abs(round(2*sum(ranks[:n1]))-n1*(n+1))
    if not observed:return 1.0
    if k==1:return sum(abs(round(2*r)-n-1)>=observed for r in ranks)/n
    # Count subsets by cardinality and twice the midrank sum. Repeated ranks
    # are separate observations. Downward iteration prevents reusing a row.
    dist=[{0:1}]+[{} for _ in range(k)]
    for i,r in enumerate(ranks,1):
        step=int(2*r)-(n+1)
        for j in range(min(i,k),0,-1):
            dest=dist[j]
            for total,count in dist[j-1].items():
                key=total+step
                dest[key]=dest.get(key,0)+count
    return sum(c for t,c in dist[k].items() if abs(t)>=observed)/math.comb(n,k)

def _fisher_tail(table):
    (a,b),(c,d)=table
    k=a+c
    lo,hi=max(0,k-c-d),min(k,a+b)
    if a+b+c+d>5000:
        sp=try_import_optional("scipy.stats")
        if sp is None:raise ValueError("Install SciPy for large exact tables")
        return float(sp.fisher_exact(table)[1])
    def weight(x):return math.comb(a+b,x)*math.comb(c+d,k-x)
    ref=weight(a)
    return sum(w for x in range(lo,hi+1) if (w:=weight(x))<=ref)/math.comb(a+b+c+d,k)

def _spread_diagnostics(samples):
    """Brown-Forsythe variant of Levene using absolute deviations from group medians."""
    devs = []
    for group in samples:
        center = statistics.median(group)
        devs.append([abs(v-center) for v in group])
    sizes = list(map(len, devs))
    centers = list(map(statistics.fmean, devs))
    grand = statistics.fmean(v for group in devs for v in group)
    between = math.fsum(n*(m-grand)**2 for m,n in zip(centers, sizes))
    within = math.fsum((v-m)**2 for group,m in zip(devs, centers) for v in group)
    d1, d2 = len(samples)-1, sum(sizes)-len(samples)
    f = (between/d1)/(within/d2) if within and d1 and d2 else None
    return dict(center="median", f_stat=f, df_between=d1, df_within=d2,
                p_value=None if f is None else _f_sf(f, d1, d2))

def _welch_anova(samples):
    variances = [statistics.variance(v) for v in samples]
    if min(variances) <= 0:
        return None
    w = [len(g)/v for g,v in zip(samples, variances)]
    k, total = len(w), math.fsum(w)
    means = list(map(statistics.fmean, samples))
    center = math.fsum(a*m for a,m in zip(w,means))/total
    correction = math.fsum((1-a/total)**2/(len(g)-1) for a,g in zip(w, samples))
    numerator = math.fsum(a*(m-center)**2 for a,m in zip(w,means))/(k-1)
    f = numerator/(1 + 2*(k-2)*correction/(k*k-1))
    d2 = (k*k-1)/(3*correction)
    return dict(f_stat=f, df_between=k-1, df_within=d2, p_value=_f_sf(f,k-1,d2))

def _spearman_probability(rx, ry, asymptotic):
    """Use labeled permutations, including multiplicity of ties. Two-sided absolute tail."""
    from itertools import permutations
    n = len(rx)
    if n > 8:
        return dict(method="t_approximation", p_value=asymptotic)
    # Twice the centered midrank is integer even when observations tie.
    x = [int(2*r-n-1) for r in rx]
    y = [int(2*r-n-1) for r in ry]
    def score(perm):
        return abs(sum(a*b for a,b in zip(x,perm)))
    threshold = score(y)
    tail = sum(score(v) >= threshold for v in permutations(y))
    total = math.factorial(n)
    return dict(method="exact_absolute_permutation", p_value=tail/total,
                extreme_permutations=tail, permutations=total)


def _as_flag(value):
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    word = str(value).strip().casefold()
    if word in ("", "false", "no", "0", "0.0", "n", "f", "inlier", "normal"):
        return False
    if word in ("true", "yes", "1", "1.0", "y", "t", "flagged", "outlier"):
        return True
    return False


def _pearson(xs: list[float], ys: list[float]) -> tuple[float | None, float | None]:
    n = len(xs)
    if n < 3 or len(ys)!=n:
        return None,None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if len(ys)!=n or min(xs)==max(xs) or min(ys)==max(ys) or not sxx or not syy:
        return None,None

    r = max(-1.0, min(1.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (math.sqrt(sxx)*math.sqrt(syy))))
    if abs(r)>=1:return r,0.0
    return r,_t_sf_two_sided(r*math.sqrt((n-2)/(1-r*r)),n-2)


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


def _welch_t_and_mwu(a, b, method="auto"):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return dict(error="insufficient_group_size", n_a=na, n_b=nb)
    m_norm = str(method or "auto").strip().lower().replace("-", "_")
    m_alias = {
        "auto": "auto", "welch_t": "welch_t", "welch": "welch_t", "t_test": "welch_t", "ttest": "welch_t", "parametric": "welch_t",
        "mann_whitney_u": "mann_whitney_u", "mann_whitney": "mann_whitney_u", "mwu": "mann_whitney_u", "nonparametric": "mann_whitney_u", "wilcoxon": "mann_whitney_u",
    }
    method = m_alias.get(m_norm, "auto")
    ma,mb=statistics.fmean(a),statistics.fmean(b)
    va,vb=statistics.variance(a),statistics.variance(b)
    if not (va or vb) and (ma==mb or method=="welch_t"):
        return dict(error="zero_variance",n_a=na,n_b=nb,diff_mean=ma-mb)
    se=math.sqrt(va/na+vb/nb)
    t=pt=df=ci=d=None
    if se:
        df=(va/na+vb/nb)**2/((va/na)**2/(na-1)+(vb/nb)**2/(nb-1))
        t=(ma-mb)/se
        pt=_t_sf_two_sided(t,df)
        margin=_t_crit_95(df)*se
        ci=[ma-mb-margin,ma-mb+margin]
        d=(ma-mb)/math.sqrt(((na-1)*va+(nb-1)*vb)/(na+nb-2))
    ranks=_ranks(a+b)
    u=sum(ranks[:na])-na*(na+1)/2
    pu=_exact_rank_tail(ranks,na)
    exact=pu is not None
    if not exact:
        from collections import Counter
        n=na+nb
        ties=sum(c**3-c for c in Counter(ranks).values())
        var=na*nb/12*(n+1-ties/(n*(n-1)))
        pu=math.erfc(abs(u-na*nb/2)/math.sqrt(2*var))
    da,db=_describe_nums(a),_describe_nums(b)
    sa,sb=(_shapiro_p(v) if min(v)<max(v) else None for v in (a,b))
    ok=all(v["n"]>=8 and v["sd"] and abs(v["skew"])<1 and abs(v["kurt_excess"])<2
           and (p is None or p>=.05) for v,p in [(da,sa),(db,sb)])
    rec=method if method!="auto" else ("welch_t" if ok else "mann_whitney_u")
    return dict(n_a=na,n_b=nb,mean_a=ma,mean_b=mb,sd_a=da["sd"],sd_b=db["sd"],
                median_a=da["median"],median_b=db["median"],diff_mean=ma-mb,
                var_ratio=max(va,vb)/min(va,vb) if va and vb else None,
                levene_p=_spread_diagnostics([a,b])["p_value"],shapiro_p_a=sa,shapiro_p_b=sb,
                normality_heuristic_ok=bool(ok),recommended_test=rec,welch_t=t,welch_df=df,
                ci95_mean_difference=ci,p_welch=pt,cohens_d=d,mwu_u=u,p_mwu=pu,
                rank_biserial=2*u/(na*nb)-1,contrast="first group minus second group",
                p_primary=pt if rec=="welch_t" else pu,
                p_source="Welch t" if rec=="welch_t" else ("conditional permutation" if exact else "tie-corrected normal"),
                mwu_method="exact_absolute" if exact else "normal_with_ties")


def _anova_and_kw(groups: dict[str, list[float]], include_posthoc: bool = True, method="auto") -> dict[str, Any]:
    valid = {k: groups[k] for k in sorted(groups) if len(groups[k]) >= 2}
    m_norm = str(method or "auto").strip().lower().replace("-", "_")
    m_alias = {
        "auto": "auto", "welch_anova": "welch_anova", "welch": "welch_anova",
        "one_way_anova": "one_way_anova", "anova": "one_way_anova", "oneway": "one_way_anova", "f_test": "one_way_anova",
        "kruskal_wallis": "kruskal_wallis", "kruskal": "kruskal_wallis", "kw": "kruskal_wallis", "nonparametric": "kruskal_wallis",
    }
    method = m_alias.get(m_norm, "auto")
    if len(valid)!=len(groups):return dict(error="insufficient_group_size",group_counts={k:len(v) for k,v in groups.items()})
    if len(valid) < 2:
        return {"error": "fewer_than_2_valid_groups"}
    k_g = len(valid)
    all_v = [x for vs in valid.values() for x in vs]
    n_tot = len(all_v)
    gm = sum(all_v) / n_tot
    ss_b = sum(len(vs) * (sum(vs) / len(vs) - gm) ** 2 for vs in valid.values())
    ss_w=math.fsum(statistics.variance(v)*(len(v)-1) for v in valid.values())
    if not ss_w:return dict(error="zero_within_group_variance",group_counts={k:len(v) for k,v in groups.items()})
    eta2=ss_b/(ss_b+ss_w)
    f_stat=(ss_b/(k_g-1))/(ss_w/(n_tot-k_g))
    rk = _ranks(all_v)
    pos = 0
    sum_r2_n = 0.0
    for vs in valid.values():
        m = len(vs)
        sr = sum(rk[pos:pos + m])
        sum_r2_n += (sr * sr) / m
        pos += m
    h_stat = (12.0 / (n_tot * (n_tot + 1))) * sum_r2_n - 3.0 * (n_tot + 1)
    from collections import Counter
    tie_c=1-sum(v**3-v for v in Counter(all_v).values())/(n_tot**3-n_tot)
    h_stat=max(0,h_stat/tie_c)
    eps2=max(0,(h_stat-k_g+1)/(n_tot-k_g))
    samples=list(valid.values())
    p_lev=_spread_diagnostics(samples)["p_value"]
    p_f=_f_sf(f_stat,k_g-1,n_tot-k_g)
    p_kw=_chi2_sf(h_stat,k_g-1)
    wa=_welch_anova(samples)
    descs={name:_describe_nums(v) for name,v in valid.items()}
    shapiros={name:_shapiro_p(v) for name,v in valid.items() if min(v)<max(v)}
    norm_ok=all(d["n"]>=8 and d["sd"] and abs(d["skew"])<1 and abs(d["kurt_excess"])<2 for d in descs.values())
    if any(p is not None and p<.05 for p in shapiros.values()):norm_ok=False
    rec=method if method!="auto" else ("welch_anova" if norm_ok and wa else "kruskal_wallis")
    if rec=="welch_anova" and wa is None:return dict(error="zero_group_variance")
    primary={"welch_anova":wa["p_value"] if wa else None,"one_way_anova":p_f,"kruskal_wallis":p_kw}[rec]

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
                if pr.get("p_welch") is not None:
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
        "p_primary":primary,"welch_anova":wa,
        "pairwise_posthoc": posthoc,
        "p_source": "chi-square approximation" if rec=="kruskal_wallis" else "F distribution",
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
    centers=[statistics.fmean(col) for col in zip(*X_rows)]
    scales=[statistics.stdev(col) for col in zip(*X_rows)]
    if not all(scales):raise ValueError("Constant predictor")
    X=[[1.0]+[(v-m)/scale for v,m,scale in zip(row,centers,scales)] for row in X_rows]
    gram=[[math.fsum(row[j]*row[k] for row in X) for k in range(p)] for j in range(p)]
    inv=_invert_matrix(gram)
    if max(inv[j][j]*n for j in range(p))>1e10:
        raise ValueError("Ill-conditioned predictors")
    ym=statistics.fmean(y)
    xy=[math.fsum(row[j]*(v-ym) for row,v in zip(X,y)) for j in range(p)]
    coefs=[math.fsum(a*b for a,b in zip(row,xy)) for row in inv]
    transform=[[1.0]+[-m/d for m,d in zip(centers,scales)]]
    transform.extend([[float(i==j)/scale for j in range(p)] for i,scale in enumerate(scales,1)])
    def times_transpose(a,b):
        return [[math.fsum(x*y for x,y in zip(u,v)) for v in b] for u in a]
    beta=[math.fsum(x*y for x,y in zip(row,coefs)) for row in transform]
    beta[0]+=ym
    covariance=times_transpose(times_transpose(transform,inv),transform)
    return beta,covariance


def _fit_ols(X_rows: list[list[float]], y: list[float], feat_names: list[str]) -> tuple[dict[str, Any], list[float]]:
    """Multiple OLS with SE, t-stat, p-value, 95% CI, standardized beta, VIF, residual diagnostics & 5-fold CV."""
    n = len(y)
    k = len(feat_names)
    p = k + 1
    if n <= p or k == 0:
        return {"error": f"insufficient_rows_for_ols (n={n}, params={p})"}, []
    if min(y)==max(y):return {"error":"constant_response"},[]
    beta, inv_XtX = _fit_ols_core(X_rows, y)
    yhat = [beta[0] + sum(X_rows[i][j] * beta[j + 1] for j in range(k)) for i in range(n)]
    resid = [y[i] - yhat[i] for i in range(n)]
    sse = sum(r * r for r in resid)
    ym = sum(y) / n
    sst = sum((yi - ym) ** 2 for yi in y)
    r2 = 1.0 - sse / sst
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p)
    rmse = math.sqrt(sse / n)
    mae = sum(abs(r) for r in resid) / n
    df_res = max(1, n - p)
    s2 = sse / df_res
    sy = math.sqrt((sst/(n-1)))

    t_crit = _t_crit_95(df_res)
    perfect=sse<=sst*1e-28

    coef_table: dict[str, dict[str, Any]] = {}
    all_names = ["(intercept)"] + feat_names
    for j, nm in enumerate(all_names):
        se_j = math.sqrt(max(s2 * inv_XtX[j][j], 0.0))
        t_j = beta[j]/se_j if se_j and not perfect else None
        p_j = _t_sf_two_sided(t_j,df_res) if t_j is not None else None
        std_b = None
        if j >= 1:
            col_v = [X_rows[i][j - 1] for i in range(n)]
            cm = sum(col_v) / n
            sx = math.sqrt(sum((x - cm) ** 2 for x in col_v) / max(1, n - 1))
            std_b = round(beta[j] * sx / sy, 5)
        coef_table[nm] = {
            "coef": beta[j], "se": None if perfect else se_j, "t": t_j,
            "p":p_j,"ci95_lo":None if perfect else beta[j]-t_crit*se_j,"ci95_hi":None if perfect else beta[j]+t_crit*se_j,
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
                r2j = 1.0 - ssej / sstj
                vif_map[nm] = round(1.0 / max(1.0 - r2j, 1e-6), 3)
            except Exception:
                vif_map[nm] = None
    elif k == 1:
        vif_map[feat_names[0]] = 1.0

    # Residual diagnostics (Durbin-Watson + skew/kurt + Shapiro-Wilk + Breusch-Pagan heteroscedasticity)
    dw = sum((resid[i] - resid[i - 1]) ** 2 for i in range(1, n)) / sse if sse and not perfect else None
    r_desc = _describe_nums(resid)
    r_shapiro_p = _shapiro_p(resid) if (not perfect and n >= 3) else None
    bp_lm = bp_p = None
    if not perfect and n > p + 1:
        try:
            e2 = [r * r for r in resid]
            e2_m = statistics.fmean(e2)
            sst_e2 = math.fsum((v - e2_m) ** 2 for v in e2)
            if sst_e2 > 0:
                b_aux, _ = _fit_ols_core(X_rows, e2)
                e2_hat = [b_aux[0] + sum(X_rows[i][j] * b_aux[j + 1] for j in range(k)) for i in range(n)]
                sse_e2 = math.fsum((e2[i] - e2_hat[i]) ** 2 for i in range(n))
                r2_aux = max(0.0, min(1.0, 1.0 - sse_e2 / sst_e2))
                bp_lm = n * r2_aux
                bp_p = _chi2_sf(bp_lm, k)
        except Exception:
            bp_lm = bp_p = None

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
                "cv5_r2": round(1.0 - cv_sse / sst, 6),
                "cv5_rmse": math.sqrt(cv_sse / n),
                "cv5_mae": sum(abs(y[i] - oof_pred[i]) for i in range(n)) / n,
            }

    return {
        "n": n, "df_resid": df_res, "intercept": beta[0],
        "coefficients": {nm: beta[j + 1] for j, nm in enumerate(feat_names)},
        "coef_table": coef_table,
        "vif": vif_map,
        "high_vif_features": [nm for nm, v in vif_map.items() if v is not None and v >= 10.0],
        "r2": round(r2, 6), "adj_r2": round(adj_r2, 6),
        "rmse": rmse, "mae": mae,
        "residual_diag": {
            "skew": r_desc["skew"],
            "kurt_excess": r_desc["kurt_excess"],
            "durbin_watson": round(dw, 4) if dw is not None else None,
            "shapiro_p": r_shapiro_p,
            "breusch_pagan_lm": round(bp_lm, 5) if bp_lm is not None else None,
            "breusch_pagan_df": k if bp_lm is not None else None,
            "breusch_pagan_p": bp_p,
            "heteroscedastic_p05": (bp_p < 0.05) if bp_p is not None else None,
        },
        "p_source":"undefined_perfect_fit" if perfect else "Student t",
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
    pv=_chi2_sf(chi2,df)
    exact=min_exp<5 and len(rows_l)==len(cols_l)==2
    primary=_fisher_tail(mat) if exact else pv
    return {
        "n": n_tot, "df": df, "chi2": chi2, "p_chi2": pv, "p_primary": primary,
        "recommended_test":"fisher_exact" if exact else "pearson_chi2",
        "p_fisher":primary if exact else None,
        "cramers_v": round(cramers_v, 4), "min_expected_count": round(min_exp, 3),
        "low_expected_warning": min_exp < 5.0,
        "row_levels": rows_l, "col_levels": cols_l, "table": mat,
        "p_source": "exact two-sided" if exact else "chi-square approximation",
    }


def _configure_mpl_fonts(mpl_mod: Any, plt_mod: Any) -> None:
    plt_mod.rcParams["svg.fonttype"] = "none"
    plt_mod.rcParams["pdf.fonttype"] = 42
    plt_mod.rcParams["axes.unicode_minus"] = False
    try:
        from matplotlib import font_manager  # type: ignore
        avail = {f.name for f in font_manager.fontManager.ttflist}
        cjk_pref = [fn for fn in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "PingFang SC") if fn in avail]
        if cjk_pref:
            cur = list(plt_mod.rcParams.get("font.sans-serif") or [])
            plt_mod.rcParams["font.sans-serif"] = cjk_pref + [x for x in cur if x not in cjk_pref]
    except Exception:
        pass


def _try_mpl_group_and_box(title: str, y_label: str, raw_groups: dict[str, list[float]], out_dir: pathlib.Path, stem: str) -> list[str]:
    mpl = try_import_optional("matplotlib")
    if mpl is None:
        return []
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        _configure_mpl_fonts(mpl, plt)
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
        if sum(len(v) for v in data) <= 250:
            for j_i, vals_i in enumerate(data):
                sv = sorted(vals_i)
                ax2.scatter([j_i + 0.22 * ((z * 0.618034) % 1 - 0.5) for z in range(len(sv))], sv, s=13, facecolor="white", edgecolor="#1e293b", linewidth=0.6, alpha=0.75, zorder=4)
        ax2.set_xticks(xs)
        ax2.set_xticklabels([f"{k[:14]}\n(n={len(raw_groups[k])})" for k in keys], fontsize=8)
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


def _try_mpl_scatter(title: str, x_label: str, y_label: str, xs: list[float], ys: list[float], out_dir: pathlib.Path, stem: str, subtitle: str = "", diagonal: bool = False) -> list[str]:
    mpl = try_import_optional("matplotlib")
    if mpl is None or len(xs) < 2:
        return []
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        _configure_mpl_fonts(mpl, plt)
        fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=300)
        ax.scatter(xs, ys, color=PALETTE[0], s=22, alpha=0.72, edgecolors="white", linewidths=0.35)
        if diagonal:
            lo, hi = min(min(xs), min(ys)), max(max(xs), max(ys))
            ax.plot([lo, hi], [lo, hi], color=PALETTE[1], linestyle="--", linewidth=1.4, label="y = x")
            ax.legend(frameon=False, fontsize=8)
        else:
            xm, ym = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - xm) ** 2 for x in xs)
            if sxx > 0:
                sl = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / sxx
                ic = ym - sl * xm
                x0, x1 = min(xs), max(xs)
                grid_x = [x0 + (x1 - x0) * k / 40.0 for k in range(41)]
                grid_y = [sl * gx + ic for gx in grid_x]
                ax.plot(grid_x, grid_y, color=PALETTE[1], linewidth=1.5)
                if len(xs) >= 4:
                    sse = sum((y - (sl * x + ic)) ** 2 for x, y in zip(xs, ys))
                    s_err = math.sqrt(max(0.0, sse / (len(xs) - 2)))
                    tc = _t_crit_95(len(xs) - 2)
                    band = [tc * s_err * math.sqrt(1.0 / len(xs) + ((gx - xm) ** 2) / sxx) for gx in grid_x]
                    ax.fill_between(grid_x, [gy - bd for gy, bd in zip(grid_y, band)], [gy + bd for gy, bd in zip(grid_y, band)], color=PALETTE[1], alpha=0.14, linewidth=0)
        if subtitle:
            ax.text(0.02, 0.96, subtitle, transform=ax.transAxes, va="top", ha="left", fontsize=7.5,
                    bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "edgecolor": "#CBD5E1", "alpha": 0.9})
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.set_xlabel(x_label, fontsize=9)
        ax.set_ylabel(y_label, fontsize=9)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, color="#e5e7eb", linewidth=0.6)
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


def _try_mpl_heatmap(title: str, labels: list[str], mat: list[list[Any]], out_dir: pathlib.Path, stem: str) -> list[str]:
    mpl = try_import_optional("matplotlib")
    if mpl is None or len(labels) < 2:
        return []
    try:
        mpl.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        _configure_mpl_fonts(mpl, plt)
        m = len(labels)
        clean_mat = [[(float(v) if isinstance(v, (int, float)) and math.isfinite(v) else float("nan")) for v in row] for row in mat]
        fig, ax = plt.subplots(figsize=(max(5.5, 1.4 + m * 0.58), max(4.6, 1.4 + m * 0.52)), dpi=300)
        im = ax.imshow(clean_mat, cmap="cividis", vmin=-1, vmax=1)
        fig.colorbar(im, ax=ax, label="Pearson r")
        ax.set_xticks(range(m))
        ax.set_yticks(range(m))
        ax.set_xticklabels([s[:14] for s in labels], rotation=42, ha="right", fontsize=7.5)
        ax.set_yticklabels([s[:14] for s in labels], fontsize=7.5)
        if m <= 16:
            f_sz = 7.0 if m <= 12 else 5.8
            for i in range(m):
                for j in range(m):
                    v = clean_mat[i][j]
                    if math.isfinite(v):
                        ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=f_sz, color=("white" if v < 0.05 else "#101625"))
        ax.set_title(title, fontsize=10, fontweight="bold")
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


def _render_charts_overview(png_paths: list[pathlib.Path], dest: pathlib.Path) -> str | None:
    if not png_paths:
        return None
    try:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        thumbs = []
        for p in png_paths[:8]:
            if p.is_file():
                with Image.open(p) as raw:
                    rgb = raw.convert("RGB")
                    rgb.thumbnail((540, 380), resample=resamp)
                    thumbs.append((p.name, rgb))
        if not thumbs:
            return None
        cols = 2 if len(thumbs) > 1 else 1
        rows_n = (len(thumbs) + cols - 1) // cols
        pad, hdr = 12, 22
        cw = max(im.width for _, im in thumbs)
        ch = max(im.height for _, im in thumbs)
        sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows_n * (ch + hdr + pad) + pad), (245, 247, 250))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        for i, (nm, im) in enumerate(thumbs):
            r, c = divmod(i, cols)
            x, y = pad + c * (cw + pad), pad + r * (ch + hdr + pad)
            draw.text((x, y + 3), nm, fill=(15, 23, 42), font=font)
            sheet.paste(im, (x, y + hdr))
            draw.rectangle([x, y + hdr, x + im.width - 1, y + hdr + im.height - 1], outline=(148, 163, 184), width=1)
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        return dest.name
    except Exception:
        return None


def _render_group_svg(title: str, y_label: str, group_stats: dict[str, dict[str, Any]], out_svg: pathlib.Path) -> None:
    W, H = 560.0, 320.0
    ml, mr, mt, mb = 68.0, 24.0, 38.0, 56.0
    gw, gh = W - ml - mr, H - mt - mb
    keys = sorted(group_stats.keys())
    hi_vals = [group_stats[k]["mean"] + (group_stats[k].get("sd") or 0.0) for k in keys]
    lo_vals = [min(0.0, group_stats[k]["mean"] - (group_stats[k].get("sd") or 0.0)) for k in keys]
    ymin, ymax = min(lo_vals), max(0.0,max(hi_vals))*1.12
    if ymax==ymin:ymax=1.0
    def my(v: float) -> float:
        return mt + gh * (1.0 - (v - ymin) / (ymax-ymin if ymax>ymin else 1.0))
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
        sd_v = st.get("sd") or 0.0
        lines.append(f'  <rect x="{cx-bw/2:.1f}" y="{min(yy,y0):.1f}" width="{bw:.1f}" height="{abs(y0-yy):.1f}" fill="{col}" stroke="#111" stroke-width="0.6" data-group="{html.escape(gk)}" data-mean="{st["mean"]}" data-sd="{sd_v}" data-median="{st.get("median","")}" data-n="{st["n"]}"/>')
        yt, yb = my(st["mean"] + sd_v), my(st["mean"] - sd_v)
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
    pad_x = (xmax-xmin)*.06 if xmax>xmin else (abs(xmin) or 1)*.06
    pad_y = (ymax-ymin)*.06 if ymax>ymin else (abs(ymin) or 1)*.06
    xmin, xmax = xmin - pad_x, xmax + pad_x
    ymin, ymax = ymin - pad_y, ymax + pad_y
    def mx(v: float) -> float: return ml + gw * (v - xmin) / (xmax-xmin if xmax>xmin else 1.0)
    def my(v: float) -> float: return mt + gh * (1.0 - (v - ymin) / (ymax-ymin if ymax>ymin else 1.0))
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
        lines.append(f'  <circle cx="{mx(xs[i]):.1f}" cy="{my(ys[i]):.1f}" r="2.6" fill="#0072B2" fill-opacity="0.65" data-x="{xs[i]}" data-y="{ys[i]}"/>')
    if diagonal:
        lines.append(f'  <line x1="{mx(xmin):.1f}" y1="{my(ymin):.1f}" x2="{mx(xmax):.1f}" y2="{my(ymax):.1f}" stroke="#D55E00" stroke-width="1.4" stroke-dasharray="5,3"/>')
    else:
        xm, ym = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((x - xm) ** 2 for x in xs)
        if sxx > 0:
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
            if rv is None:
                cx,cy=ml+(j+.5)*cell,mt+(i+.5)*cell
                lines.append(f'<text x="{cx}" y="{cy}" text-anchor="middle" font-size="8">NA</text>')
                continue
            x0, y0 = ml + j * cell, mt + i * cell
            fg = "#ffffff" if abs(rv) > 0.65 else "#111111"
            lines.append(f'  <rect x="{x0:.1f}" y="{y0:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{_rgb(rv)}" stroke="#ffffff" stroke-width="0.6" data-row="{html.escape(labels[i])}" data-col="{html.escape(labels[j])}" data-r="{rv:.4f}"/>')
            if m <= 14:
                lines.append(f'  <text x="{x0+cell/2:.1f}" y="{y0+cell/2+3:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="{7.5 if m > 9 else 8.5}" fill="{fg}">{rv:.2f}</text>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _write_reproduce_pipeline_py(out_path: pathlib.Path, case_id: Any, src_sha: str) -> None:
    engine_self = pathlib.Path(__file__).resolve().as_posix()
    src = f'''#!/usr/bin/env python3
"""Standalone reproduction launcher for case {case_id!r} (source SHA-256 prefix: {src_sha[:16]})."""
from __future__ import annotations
import argparse, pathlib, subprocess, sys, json, hashlib

_DEFAULT_ENGINES = [
    {engine_self!r},
    "/skills/weekly-skill/scripts/pipeline_engine.py",
    "/skills/multistep-scientific-data-analysis/scripts/pipeline_engine.py",
]

def _resolve_engine(explicit: str | None) -> str:
    if explicit:
        return explicit
    for cand in _DEFAULT_ENGINES:
        if pathlib.Path(cand).is_file():
            return cand
    return _DEFAULT_ENGINES[0]

def main():
    p = argparse.ArgumentParser(description="Re-run the exact saved pipeline-spec.snapshot.json.")
    p.add_argument("--engine", default=None, help="Path to pipeline_engine.py (auto-detected if omitted)")
    p.add_argument("--input", default="/input", help="Path to read-only input directory")
    p.add_argument("--case", default="/input/case.json", help="Path to case.json")
    p.add_argument("--work", default="repro_work", help="Working directory")
    p.add_argument("--output", default="repro_output", help="Output directory")
    args = p.parse_args()
    here = pathlib.Path(__file__).resolve().parent
    spec = here / "pipeline-spec.snapshot.json"
    engine_path = _resolve_engine(args.engine)
    cmd = [sys.executable, "-B", engine_path, "run", "--spec", str(spec), "--input", args.input, "--work", args.work, "--output", args.output]
    for item in json.loads((here/"replay-inputs.json").read_text(encoding="utf8")):
        f=pathlib.Path(args.input)/item["path"]
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=item["sha256"]:
            raise ValueError("Input changed: "+item["path"])
    if (here/"report-template.snapshot.md").is_file():
        cmd.extend(["--report-template",str(here/"report-template.snapshot.md")])
    if pathlib.Path(args.case).is_file():
        cmd.extend(["--case", args.case])
    print("Running:", " ".join(cmd))
    rc=subprocess.run(cmd).returncode
    if rc:return rc
    for name in ["metrics-registry.json","cleaned_data.csv","analysis-report.md"]:
        if (here/name).is_file() and (here/name).read_bytes()!=(pathlib.Path(args.output)/name).read_bytes():
            raise ValueError("Replay differs from original: "+name)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(out_path, src)


def _load_table_safe(path: pathlib.Path, warnings: list[str], ctx: str) -> tuple[list[str], list[dict[str, Any]], str]:
    try:
        return _load_table_file(path)
    except Exception as exc:
        warnings.append(f"{ctx}: strict CSV parse fallback for `{path.name}` ({exc})")
        txt, enc = _read_text_fallback(path)
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        if path.suffix.lower() == ".csv" and txt:
            first_ln = txt.splitlines()[0]
            if first_ln.count(";") > first_ln.count(","):
                delim = ";"
        rows_raw = list(csv.reader(io.StringIO(txt, newline=""), delimiter=delim))
        if not rows_raw:
            return [], [], enc
        hdr: list[str] = []
        seen: dict[str, int] = {}
        for i, h in enumerate(rows_raw[0]):
            base = h.strip() or f"col_{i}"
            seen[base] = seen.get(base, 0) + 1
            hdr.append(base if seen[base] == 1 else f"{base}_{seen[base]}")
        recs = []
        for r in rows_raw[1:]:
            if not any(str(c).strip() for c in r):
                continue
            recs.append({hdr[i]: (r[i].strip() if i < len(r) else "") for i in range(len(hdr))})
        return hdr, recs, enc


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
    stage_checkpoints: list[dict[str, Any]] = []

    # Stage 1: Read-only Ingest (+ optional multi-query SQL audit + CSV-vs-SQLite parity)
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
                raise _SecurityGuardError("Read-only policy forbids mutating SQL statements")
            query = str(sql)
        else:
            tn = str(psrc.get("table") or "")
            query = 'SELECT * FROM "' + tn.replace('"', '""') + '"'
        try:
            conn = _open_sqlite_ro(src_path)
            cur = conn.cursor()
            rows_db = cur.execute(query).fetchall()
            raw_hdr = [d[0] for d in cur.description] if cur.description else []
            seen_h: dict[str, int] = {}
            hdr = []
            for h in raw_hdr:
                seen_h[h] = seen_h.get(h, 0) + 1
                if seen_h[h] > 1:
                    warnings.append(f"Stage 1 SQLite query returned duplicate column `{h}`; auto-aliased to `{h}_{seen_h[h]}`")
                    hdr.append(f"{h}_{seen_h[h]}")
                else:
                    hdr.append(h)
            recs = [{hdr[i]: r[i] for i in range(len(hdr))} for r in rows_db]
            conn.close()
        except _SecurityGuardError:
            raise
        except Exception as exc:
            errors.append(f"SQLite primary source load failed: {exc}")
    else:
        src_sha = sha256_file(src_path)
        hdr, recs, _ = _load_table_safe(src_path, warnings, "Stage 1 ingest")

    n_raw = len(recs)
    ledger: list[dict[str, Any]] = [{
        "step": 0, "op": "ingest_raw", "status": "ok" if not errors else "partial_warning",
        "rows_before": n_raw, "rows_after": n_raw, "rows_affected": 0,
        "detail": f"{src_path.name if src_path else 'missing'} sha256={src_sha[:12]}",
    }]

    # Load CSV-vs-SQLite parity from init inventory, or compute deterministically from input_dir for exact replay
    source_parity: list[dict[str, Any]] = []
    inv_path = work_dir / "data-inventory.json"
    if inv_path.is_file():
        try:
            inv_loaded = read_json_strict(inv_path)
            if isinstance(inv_loaded, dict) and isinstance(inv_loaded.get("source_parity"), list):
                source_parity = inv_loaded["source_parity"]
        except Exception:
            pass
    elif input_dir and input_dir.is_dir():
        try:
            p_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 4)
            has_db = any(p.suffix.lower() in SQLITE_EXTS for p in p_files)
            has_tb = any(p.suffix.lower() in (".csv", ".tsv", ".json") and p.name.lower() not in ("case.json", "task.md") for p in p_files)
            if has_db and has_tb:
                t_list, db_list = [], []
                for fp in p_files:
                    if fp.name.lower() in ("case.json", "task.md"):
                        continue
                    rel_f = fp.relative_to(input_dir).as_posix()
                    ext_f = fp.suffix.lower()
                    if ext_f in (".csv", ".tsv", ".json"):
                        th, tr, _ = _load_table_safe(fp, [], "parity")
                        if th:
                            t_list.append({"file": rel_f, **_profile_records(th, tr)})
                    elif ext_f in SQLITE_EXTS:
                        cn = _open_sqlite_ro(fp)
                        cr = cn.cursor()
                        tns = [r[0] for r in cr.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                        ti = []
                        for tn in tns:
                            try:
                                qn = '"' + tn.replace('"', '""') + '"'
                                ch = [str(x[1]) for x in cr.execute(f"PRAGMA table_info({qn})").fetchall()]
                                if not ch:
                                    continue
                                cnt_db = int(cr.execute(f"SELECT COUNT(*) FROM {qn}").fetchone()[0])
                                smpl = cr.execute(f"SELECT * FROM {qn} LIMIT 10000").fetchall()
                                pr_db = _profile_records(ch, [{ch[i]: rw[i] for i in range(len(ch))} for rw in smpl])
                                pr_db["n_rows_total_in_db"] = cnt_db
                                pr_db["profiled_truncated"] = cnt_db > 10000
                                ti.append({"table": tn, **pr_db})
                            except Exception:
                                continue
                        cn.close()
                        db_list.append({"file": rel_f, "tables": ti})
                source_parity = _compute_csv_sqlite_parity(t_list, db_list)
        except Exception:
            pass

    # Optional auxiliary read-only SQLite audit queries
    sql_audit_out: list[dict[str, Any]] = []
    for qi, qitem in enumerate(spec.get("sql_queries") or [], 1):
        qid = str(qitem.get("id") or f"SQL{qi}")
        qsql = str(qitem.get("sql") or "")
        if UNSAFE_SQL_RE.search(qsql):
            raise _SecurityGuardError(f"Read-only policy forbids mutating SQL in {qid}")
        qfile = qitem.get("file") or qitem.get("db") or qitem.get("db_file") or qitem.get("database")
        db_p = pathlib.Path(qitem["abs_path"]) if (qitem.get("abs_path") and pathlib.Path(qitem["abs_path"]).is_file()) else (
            input_dir / str(qfile) if (input_dir and qfile) else src_path
        )
        if db_p and db_p.is_file() and qsql.strip():
            try:
                cn = _open_sqlite_ro(db_p)
                cr = cn.cursor()
                rs = cr.execute(qsql).fetchall()
                qh = [d[0] for d in cr.description] if cr.description else []
                cn.close()
                sql_audit_out.append({
                    "id": qid, "file": db_p.name, "sql": qsql, "status": "ok",
                    "row_count": len(rs), "columns": qh, "sample_rows": [dict(zip(qh, r)) for r in rs[:20]],
                })
            except Exception as exc:
                sql_audit_out.append({"id": qid, "file": db_p.name, "sql": qsql, "status": "partial_warning", "error": str(exc)})
                warnings.append(f"sql_query {qid} failed (soft-skipped): {exc}")
        elif qsql.strip():
            sql_audit_out.append({"id": qid, "sql": qsql, "status": "partial_warning", "error": "sqlite_file_not_found"})
            warnings.append(f"sql_query {qid} skipped: SQLite file not found ({qfile})")
    if sql_audit_out:
        write_json_lf(output_dir / "sql-audit.json", {"queries": sql_audit_out})
        artifacts.append("sql-audit.json")
    stage_checkpoints.append({
        "stage": 1, "name": "ingest_and_sql_audit", "status": "ok" if not errors else "error",
        "rows": n_raw, "cols": len(hdr), "sql_queries": len(sql_audit_out), "parity_checks": len(source_parity),
    })

    # Stage 2: Auditable non-silent cleaning & derived transforms (non-blocking on non-security edge cases)
    for si, st in enumerate(spec.get("cleaning_steps") or [], 1):
        op = str(st.get("op") or "").strip().lower()
        before = len(recs)
        affected = 0
        detail = str(st.get("note") or "")
        step_status = "ok"
        ctx = f"cleaning step {si} ({op})"
        try:
            if op == "left_join":
                raw_on = st.get("on")
                if not isinstance(raw_on, list) or not raw_on:
                    step_status = "partial_warning"
                    detail = "soft-skipped: missing on[] join keys"
                    warnings.append(f"{ctx}: missing on[] join keys; step skipped")
                else:
                    on, miss_on = _resolve_cols(raw_on, hdr, warnings, ctx)
                    if miss_on or not on:
                        step_status = "partial_warning"
                        detail = f"soft-skipped: unresolved left join key(s) {miss_on}"
                        warnings.append(f"{ctx}: unresolved left join key(s) {miss_on}; step skipped")
                    elif not st.get("file") or input_dir is None:
                        step_status = "partial_warning"
                        detail = "soft-skipped: missing right-side join file"
                        warnings.append(f"{ctx}: missing right-side join file; step skipped")
                    else:
                        right = (input_dir / st["file"]).resolve()
                        if input_dir.resolve() not in right.parents:
                            raise _SecurityGuardError("Join file outside input")
                        if not right.is_file():
                            step_status = "partial_warning"
                            detail = f"soft-skipped: join file not found ({st['file']})"
                            warnings.append(f"{ctx}: join file `{st['file']}` not found; step skipped")
                        else:
                            rh, rr, _ = _load_table_safe(right, warnings, ctx)
                            r_on, miss_ron = _resolve_cols(on, rh, warnings, f"{ctx} right keys")
                            if miss_ron or len(r_on) != len(on):
                                step_status = "partial_warning"
                                detail = f"soft-skipped: unresolved right join key(s) {miss_ron}"
                                warnings.append(f"{ctx}: unresolved right join key(s) {miss_ron}; step skipped")
                            else:
                                raw_fields = st.get("columns") or [h for h in rh if h not in r_on]
                                fields, miss_rf = _resolve_cols(raw_fields, rh, warnings, f"{ctx} right fields")
                                if miss_rf:
                                    warnings.append(f"{ctx}: skipped unknown right-side field(s) {miss_rf}")
                                if not fields:
                                    step_status = "partial_warning"
                                    detail = "soft-skipped: no valid right-side fields"
                                    warnings.append(f"{ctx}: no valid right-side fields; step skipped")
                                else:
                                    mode = str(st.get("validate") or "many_to_one").lower()
                                    if mode not in ("one_to_one", "many_to_one"):
                                        warnings.append(f"{ctx}: unsupported join cardinality `{mode}`; defaulted to many_to_one")
                                        mode = "many_to_one"
                                    def _make_key(row: dict[str, Any], klist: list[str]) -> tuple[str, ...] | None:
                                        if any(_is_missing(row.get(k)) for k in klist):
                                            return None
                                        return tuple(str(row[k]).strip() for k in klist)
                                    lookup: dict[tuple[str, ...], dict[str, Any]] = {}
                                    dup_right = 0
                                    miss_right_k = 0
                                    for row in rr:
                                        key = _make_key(row, r_on)
                                        if key is None:
                                            miss_right_k += 1
                                        elif key in lookup:
                                            dup_right += 1
                                        else:
                                            lookup[key] = row
                                    if dup_right > 0 or miss_right_k > 0:
                                        step_status = "partial_warning"
                                        detail = f"soft-skipped to prevent join fanout (dup_right_keys={dup_right}, missing_right_keys={miss_right_k})"
                                        warnings.append(f"{ctx}: missing ({miss_right_k}) or repeated ({dup_right}) right key(s); join soft-skipped to preserve table integrity")
                                    else:
                                        # Validate left-side cardinality BEFORE mutating hdr/recs
                                        seen_pre: set[tuple[str, ...]] = set()
                                        dup_left = 0
                                        incomplete = 0
                                        for row in recs:
                                            key = _make_key(row, on)
                                            if key is None:
                                                incomplete += 1
                                            elif key in seen_pre:
                                                dup_left += 1
                                            else:
                                                seen_pre.add(key)
                                        if mode == "one_to_one" and dup_left > 0:
                                            step_status = "partial_warning"
                                            detail = f"soft-skipped one_to_one join due to {dup_left} repeated left key(s); left table preserved unmodified"
                                            warnings.append(f"{ctx}: {dup_left} repeated left key(s) violate validate=one_to_one; join soft-skipped to preserve table integrity")
                                        else:
                                            # Reserve all existing left columns and non-colliding incoming right fields
                                            # before assigning suffixed names so a renamed column never collides with another incoming column
                                            occupied = set(hdr)
                                            non_colliding = {c for c in fields if c not in occupied}
                                            occupied |= non_colliding
                                            seen_dst: set[str] = set(hdr)
                                            out_field_map: list[tuple[str, str]] = []
                                            for c in fields:
                                                if c in non_colliding and c not in seen_dst:
                                                    dst_c = c
                                                else:
                                                    dst_c = f"{c}_right"
                                                    idx_s = 2
                                                    while dst_c in occupied or dst_c in seen_dst:
                                                        dst_c = f"{c}_right_{idx_s}"
                                                        idx_s += 1
                                                    warnings.append(f"{ctx}: colliding right field `{c}` renamed to `{dst_c}`")
                                                occupied.add(dst_c)
                                                seen_dst.add(dst_c)
                                                out_field_map.append((c, dst_c))
                                            seen: set[tuple[str, ...]] = set()
                                            for row in recs:
                                                key = _make_key(row, on)
                                                if key is not None:
                                                    seen.add(key)
                                                hit = lookup.get(key) if key is not None else None
                                                if hit is not None:
                                                    affected += 1
                                                for src_c, dst_c in out_field_map:
                                                    row[dst_c] = hit[src_c] if hit is not None else ""
                                            if affected < before and not st.get("allow_unmatched", False):
                                                step_status = "partial_warning"
                                                warnings.append(f"{ctx}: {before - affected} unmatched left row(s) left blank (set allow_unmatched=true if expected)")
                                            hdr.extend(dst_c for _, dst_c in out_field_map)
                                            detail = f"{mode}, keys={on}, right={st['file']}, sha256={sha256_file(right)}, matched={affected}, unmatched={before - affected}, incomplete={incomplete}, unused_right={len(set(lookup) - seen)}"

            elif op == "rename_columns":
                raw_mp = st.get("mapping") or {}
                mp: dict[str, str] = {}
                target_set = set(hdr)
                for src_k, dst_v in raw_mp.items():
                    rk = _resolve_col(src_k, hdr, warnings, ctx)
                    dv = str(dst_v or "").strip()
                    if rk is None or not dv:
                        step_status = "partial_warning"
                        warnings.append(f"{ctx}: skipped invalid rename `{src_k}` -> `{dst_v}`")
                        continue
                    if dv != rk and dv in target_set:
                        step_status = "partial_warning"
                        warnings.append(f"{ctx}: skipped colliding rename `{rk}` -> `{dv}`")
                        continue
                    target_set.discard(rk)
                    target_set.add(dv)
                    mp[rk] = dv
                if mp:
                    hdr = [mp.get(h, h) for h in hdr]
                    recs = [{mp.get(k, k): v for k, v in r.items()} for r in recs]
                    affected = len(mp)
                    detail = f"renamed {len(mp)} col(s)"
                else:
                    step_status = "partial_warning"
                    detail = "soft-skipped: no valid column renames"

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
                kcols, miss_k = _resolve_cols(st.get("columns") or [], hdr, warnings, ctx)
                if miss_k:
                    step_status = "partial_warning"
                    warnings.append(f"{ctx}: unresolved key column(s) {miss_k}")
                if not kcols or miss_k:
                    step_status = "partial_warning"
                    detail = f"soft-skipped: incomplete/missing key columns (resolved={kcols}, missing={miss_k})"
                    warnings.append(f"{ctx}: soft-skipped because key columns were missing/incomplete")
                else:
                    incomplete = 0
                    conflicts = 0
                    prior: dict[tuple[str, ...], dict[str, Any]] = {}
                    seen_k: set[tuple[str, ...]] = set()
                    kept = []
                    for r in recs:
                        if any(_is_missing(r.get(c)) for c in kcols):
                            kept.append(r)
                            incomplete += 1
                            continue
                        t = tuple(str(r.get(c, "")).strip() for c in kcols)
                        if t in prior and prior[t] != r and st.get("keep") != "first":
                            conflicts += 1
                        prior.setdefault(t, r)
                        if t not in seen_k:
                            seen_k.add(t)
                            kept.append(r)
                    affected = before - len(kept)
                    recs = kept
                    if conflicts > 0:
                        step_status = "partial_warning"
                        warnings.append(f"{ctx}: {conflicts} duplicate key conflict(s) defaulted to keep=first")
                    detail = f"keys={kcols}, incomplete_retained={incomplete}, conflicts={conflicts}"

            elif op == "drop_missing":
                raw_cols = st.get("columns") or hdr
                cols, miss_c = _resolve_cols(raw_cols, hdr, warnings, ctx)
                if miss_c:
                    step_status = "partial_warning"
                    warnings.append(f"{ctx}: skipped unknown column(s) {miss_c}")
                if cols:
                    kept = [r for r in recs if not any(_is_missing(r.get(c)) for c in cols)]
                    affected = before - len(kept)
                    recs = kept
                    detail = f"cols={cols}"
                else:
                    step_status = "partial_warning"
                    detail = "soft-skipped: no matching columns"

            elif op in ("impute_median", "impute_mean"):
                cols, miss_c = _resolve_cols(st.get("columns") or [], hdr, warnings, ctx)
                if miss_c:
                    step_status = "partial_warning"
                    warnings.append(f"{ctx}: skipped unknown column(s) {miss_c}")
                fill_vals = {}
                for c in cols:
                    nums = [x for x in (_to_float(r.get(c)) for r in recs) if x is not None]
                    if not nums:
                        continue
                    fv = statistics.median(nums) if op == "impute_median" else statistics.mean(nums)
                    fill_vals[c] = fv
                    for r in recs:
                        if _is_missing(r.get(c)):
                            r[c] = fv
                            affected += 1
                detail = f"filled={fill_vals}"

            elif op == "flag_outliers_iqr":
                raw_cols = st.get("columns") or []
                cols, miss_c = _resolve_cols(raw_cols, hdr, warnings, ctx)
                if miss_c:
                    step_status = "partial_warning"
                    warnings.append(f"{ctx}: skipped unknown column(s) {miss_c}")
                try:
                    k_f = float(st.get("k", 1.5))
                    if not math.isfinite(k_f) or k_f < 0:
                        raise ValueError("negative")
                except Exception:
                    warnings.append(f"{ctx}: invalid IQR multiplier `{st.get('k')}`; defaulted to 1.5")
                    k_f = 1.5
                    step_status = "partial_warning"
                fcol = str(st.get("flag_col") or "_is_outlier").strip() or "_is_outlier"
                if fcol in hdr:
                    base_fc = fcol
                    idx_f = 2
                    while fcol in hdr:
                        fcol = f"{base_fc}_{idx_f}"
                        idx_f += 1
                    warnings.append(f"{ctx}: flag_col `{base_fc}` already exists; using `{fcol}`")
                    step_status = "partial_warning"
                hdr.append(fcol)
                bounds = {}
                for c in cols:
                    nums = sorted(x for x in (_to_float(r.get(c)) for r in recs) if x is not None)
                    if len(nums) >= 4:
                        q1, q3 = _quantile(nums, 0.25), _quantile(nums, 0.75)
                        iqr = q3 - q1
                        if iqr >= 0:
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
                detail = f"non-destructive k={k_f} flag_col={fcol} bounds_cols={list(bounds.keys())}"

            elif op == "drop_flagged_outliers":
                raw_fcol = str(st.get("flag_col") or "_is_outlier")
                fcol = _resolve_col(raw_fcol, hdr, warnings, ctx)
                if fcol is None:
                    step_status = "partial_warning"
                    detail = f"soft-skipped: missing flag column `{raw_fcol}`"
                    warnings.append(f"{ctx}: missing flag column `{raw_fcol}`; step skipped")
                else:
                    kept = [r for r in recs if not _as_flag(r.get(fcol))]
                    affected = before - len(kept)
                    recs = kept
                    detail = f"explicitly dropped rows where {fcol}=True"

            elif op == "filter_range":
                c = _resolve_col(st.get("column"), hdr, warnings, ctx)
                lo, hi = st.get("min"), st.get("max")
                if c is None:
                    step_status = "partial_warning"
                    detail = f"soft-skipped: unknown filter column `{st.get('column')}`"
                    warnings.append(f"{ctx}: unknown filter column `{st.get('column')}`; step skipped")
                else:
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
                c = _resolve_col(st.get("column"), hdr, warnings, ctx)
                inc = set(str(v) for v in (st.get("include") or []))
                exc = set(str(v) for v in (st.get("exclude") or []))
                if c is None:
                    step_status = "partial_warning"
                    detail = f"soft-skipped: unknown filter column `{st.get('column')}`"
                    warnings.append(f"{ctx}: unknown filter column `{st.get('column')}`; step skipped")
                else:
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
                expr = str(st.get("expr") or "").strip()
                if not new_col or not expr:
                    step_status = "partial_warning"
                    detail = "soft-skipped: missing output column name or expression"
                    warnings.append(f"{ctx}: missing column name or expr; step skipped")
                else:
                    if new_col in hdr:
                        orig_nc = new_col
                        new_col = f"{orig_nc}_derived"
                        idx_d = 2
                        while new_col in hdr:
                            new_col = f"{orig_nc}_derived_{idx_d}"
                            idx_d += 1
                        warnings.append(f"{ctx}: output column `{orig_nc}` exists; writing to `{new_col}`")
                        step_status = "partial_warning"
                    hdr.append(new_col)
                    n_null = 0
                    for r in recs:
                        rmap = {k: v for k in hdr for v in [_to_float(r.get(k))] if v is not None and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k)}
                        val = _safe_eval_row_expr(expr, rmap)
                        if val is None:
                            r[new_col] = ""
                            n_null += 1
                        else:
                            r[new_col] = val
                            affected += 1
                    detail = f"{new_col} = {expr} (computed={affected}, null={n_null})"

            elif op == "standardize_zscore":
                cols, miss_c = _resolve_cols(st.get("columns") or [], hdr, warnings, ctx)
                if miss_c:
                    step_status = "partial_warning"
                    warnings.append(f"{ctx}: skipped unknown column(s) {miss_c}")
                z_done: list[str] = []
                for c in cols:
                    nums = [x for x in (_to_float(r.get(c)) for r in recs) if x is not None]
                    if len(nums) >= 2:
                        mu = sum(nums) / len(nums)
                        sd = math.sqrt(sum((x - mu) ** 2 for x in nums) / (len(nums) - 1))
                        zc = f"{c}_z"
                        if zc in hdr:
                            warnings.append(f"{ctx}: column `{zc}` already exists; skipped duplicate z-score")
                            step_status = "partial_warning"
                            continue
                        hdr.append(zc)
                        for r in recs:
                            x = _to_float(r.get(c))
                            r[zc] = (x - mu) / sd if (x is not None and sd > 0) else ""
                        affected += len(nums)
                        z_done.append(c)
                detail = f"z-scored {z_done}"

            else:
                step_status = "partial_warning"
                detail = f"soft-skipped: unknown cleaning op `{op}`"
                warnings.append(f"{ctx}: unknown cleaning op `{op}`; step skipped")
        except _SecurityGuardError:
            raise
        except Exception as exc:
            step_status = "partial_warning"
            detail = f"soft-skipped after exception: {exc}"
            warnings.append(f"{ctx}: unexpected error soft-skipped ({exc})")

        ledger.append({
            "step": si, "op": op, "status": step_status,
            "rows_before": before, "rows_after": len(recs), "rows_affected": affected, "detail": detail,
        })

    # Stage 3: Assumption-checked analyses + flat metrics registry + Holm-Bonferroni
    clean_warns = sum(1 for row in ledger[1:] if row.get("status") != "ok")
    stage_checkpoints.append({
        "stage": 2, "name": "cleaning_and_transforms",
        "status": "ok" if clean_warns == 0 else "partial_warning",
        "rows_before": n_raw, "rows_after": len(recs), "steps_applied": len(ledger) - 1,
    })
    metrics_reg: dict[str, Any] = {
        "n_rows_raw": n_raw,
        "n_rows_clean": len(recs),
        "n_rows_removed": n_raw - len(recs),
        "n_cols": len(hdr),
        "n_outliers_flagged": sum(1 for r in recs if _as_flag(r.get("_is_outlier"))),
        "parity.pairs_checked": len(source_parity),
        "parity.all_row_counts_match": all(bool(p.get("row_count_match")) for p in source_parity) if source_parity else True,
    }
    for sq in sql_audit_out:
        sq_id = sq.get("id", "SQL")
        if "row_count" in sq:
            metrics_reg[f"{sq_id}.row_count"] = sq["row_count"]
        srows = sq.get("sample_rows") or []
        if srows and isinstance(srows[0], dict):
            for ck, cv in srows[0].items():
                if isinstance(cv, (int, float)) and not isinstance(cv, bool):
                    metrics_reg[f"{sq_id}.{ck}"] = cv

    secondary_cache: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
    secondary_files_used: list[pathlib.Path] = []

    def _get_analysis_table(an_item: dict[str, Any], aid_lbl: str) -> tuple[list[str], list[dict[str, Any]], str]:
        sf = str(an_item.get("source_file") or an_item.get("source_rel") or "").strip()
        if not sf:
            return hdr, recs, (src_path.name if src_path else "primary")
        if sf in secondary_cache:
            raw_sh, raw_sr = secondary_cache[sf]
        else:
            if input_dir is None:
                warnings.append(f"analysis {aid_lbl}: cannot resolve source_file `{sf}` without --input")
                return [], [], sf
            cand = (input_dir / sf).resolve()
            if input_dir.resolve() not in cand.parents:
                raise _SecurityGuardError(f"Analysis source_file outside input: {sf}")
            if not cand.is_file():
                warnings.append(f"analysis {aid_lbl}: secondary source_file `{sf}` not found")
                return [], [], sf
            raw_sh, raw_sr, _ = _load_table_safe(cand, warnings, f"analysis {aid_lbl}")
            secondary_cache[sf] = (list(raw_sh), [dict(r) for r in raw_sr])
            secondary_files_used.append(cand)
        # Always operate on an isolated per-analysis copy so outlier flags never leak across analyses
        sh = list(raw_sh)
        sr = [dict(r) for r in raw_sr]
        flag_name = str(an_item.get("flag_col") or "_is_outlier")
        vc_raw = an_item.get("value_col") or an_item.get("y_col")
        vc_m = _resolve_col(vc_raw, sh, [], aid_lbl) if vc_raw else None
        if vc_m and flag_name not in sh:
            nums = sorted(x for x in (_to_float(r.get(vc_m)) for r in sr) if x is not None)
            if len(nums) >= 4:
                q1, q3 = _quantile(nums, 0.25), _quantile(nums, 0.75)
                iqr = q3 - q1
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                sh.append(flag_name)
                for r in sr:
                    xv = _to_float(r.get(vc_m))
                    r[flag_name] = (xv is not None and (xv < lo or xv > hi))
        return sh, sr, sf

    analyses_out: list[dict[str, Any]] = []
    stats_rows: list[dict[str, Any]] = []
    hyp_pvals: list[tuple[str, float]] = []

    for ai, an in enumerate(spec.get("analyses") or [], 1):
        raw_aid = str(an.get("id") or f"A{ai}").strip() or f"A{ai}"
        aid = raw_aid
        if any(prev["id"] == aid for prev in analyses_out):
            aid = f"{raw_aid}_{ai}"
            warnings.append(f"Duplicate analysis id `{raw_aid}` auto-disambiguated to `{aid}`")
        raw_kind = str(an.get("type") or "")
        kind = _normalize_analysis_type(raw_kind)
        if kind != raw_kind.strip().lower() and kind in ("describe", "group_compare", "correlation", "corr_matrix", "ols_regression", "chi_square"):
            warnings.append(f"analysis {aid}: normalized type alias `{raw_kind}` -> `{kind}`")
        res_a: dict[str, Any] = {"id": aid, "type": kind, "status": "ok"}
        if kind not in ("describe", "group_compare", "correlation", "corr_matrix", "ols_regression", "chi_square"):
            res_a.update(status="partial_warning", error=f"unknown_analysis_type:{raw_kind}")
            warnings.append(f"analysis {aid}: unknown analysis type `{raw_kind}`; step soft-skipped")
            analyses_out.append(res_a)
            continue

        try:
            a_hdr, a_recs, a_src_label = _get_analysis_table(an, aid)
            if an.get("source_file") or an.get("source_rel"):
                res_a["source_file"] = a_src_label
            if not a_hdr or not a_recs:
                res_a.update(status="partial_warning", error="empty_or_missing_source_table")
                warnings.append(f"analysis {aid}: source table `{a_src_label}` is empty or missing; soft-skipped")
                analyses_out.append(res_a)
                continue

            flag = str(an.get("flag_col") or "_is_outlier")
            if an.get("exclude_flagged_outliers") and flag not in a_hdr:
                warnings.append(f"analysis {aid}: flag column `{flag}` not found; running on full rows instead")
                sub_recs = a_recs
            else:
                sub_recs = [r for r in a_recs if not _as_flag(r.get(flag))] if an.get("exclude_flagged_outliers") else a_recs

            if kind == "describe":
                raw_cols = an.get("columns") or a_hdr
                cols, miss_c = _resolve_cols(raw_cols, a_hdr, warnings, f"analysis {aid}")
                if miss_c:
                    warnings.append(f"analysis {aid}: skipped unresolved describe column(s) {miss_c}")
                dmap = {}
                for c in cols:
                    nums = [x for x in (_to_float(r.get(c)) for r in sub_recs) if x is not None]
                    if nums:
                        ds = _describe_nums(nums)
                        dmap[c] = ds
                        for sk in ("mean", "sd", "median", "iqr", "min", "max", "n", "iqr_outliers"):
                            metrics_reg[f"{aid}.{c}.{sk}"] = ds[sk]
                res_a["summary"] = dmap
                if not dmap:
                    res_a.update(status="partial_warning", error="no_numeric_columns_to_describe")
                    warnings.append(f"analysis {aid}: no numeric columns found to describe")

            elif kind == "group_compare":
                gcol = _resolve_col(an.get("group_col"), a_hdr, warnings, f"analysis {aid} group_col")
                vcol = _resolve_col(an.get("value_col"), a_hdr, warnings, f"analysis {aid} value_col")
                if gcol is None or vcol is None:
                    res_a.update(status="partial_warning", error=f"missing column(s): {an.get('group_col')}, {an.get('value_col')}")
                    warnings.append(f"analysis {aid}: missing column {an.get('group_col')}/{an.get('value_col')}; soft-skipped")
                else:
                    grps: dict[str, list[float]] = {}
                    for r in sub_recs:
                        gval, x = r.get(gcol), _to_float(r.get(vcol))
                        if not _is_missing(gval) and x is not None:
                            grps.setdefault(str(gval).strip(), []).append(x)
                    present = {str(r[gcol]).strip() for r in sub_recs if not _is_missing(r.get(gcol))}
                    res_a.update(
                        group_counts={g: len(grps.get(g, [])) for g in sorted(present)},
                        n_excluded=len(a_recs) - sum(map(len, grps.values())),
                    )
                    if len(present) < 2 or any(len(grps.get(g, [])) < 2 for g in present):
                        res_a.update(status="partial_warning", error="insufficient_group_size")
                        warnings.append(f"{aid}: no valid omnibus comparison; check group_counts")
                        analyses_out.append(res_a)
                        continue
                    primary = an.get("primary_test", "auto")
                    g_stats_map = {k: _describe_nums(v) for k, v in sorted(grps.items())}
                    for gi_idx, (gk, gs) in enumerate(g_stats_map.items(), 1):
                        safe_g = re.sub(r"[^\w]+", "_", gk) or f"g{gi_idx}"
                        if f"{aid}.group.{safe_g}.n" in metrics_reg:
                            safe_g = f"{safe_g}_{gi_idx}"
                            warnings.append(f"analysis {aid}: group metric name collision disambiguated to `{safe_g}`")
                        for sk in ("mean", "sd", "median", "n"):
                            metrics_reg[f"{aid}.group.{safe_g}.{sk}"] = gs[sk]
                    gkeys: list[str] = sorted(grps)
                    if len(grps) == 2:
                        req_order = an.get("group_order")
                        if req_order is not None:
                            if isinstance(req_order, list) and sorted(req_order) == sorted(grps):
                                gkeys = list(req_order)
                            else:
                                low_g = {k.lower(): k for k in grps}
                                mapped_o = [low_g[str(x).strip().lower()] for x in (req_order if isinstance(req_order, list) else []) if str(x).strip().lower() in low_g]
                                if len(mapped_o) == 2 and len(set(mapped_o)) == 2:
                                    gkeys = mapped_o
                                    warnings.append(f"analysis {aid}: group_order case-normalized to {gkeys}")
                                else:
                                    warnings.append(f"analysis {aid}: invalid group_order `{req_order}`; defaulted to {gkeys}")
                        st_res = _welch_t_and_mwu(grps[gkeys[0]], grps[gkeys[1]], primary)
                        st_res["groups"] = gkeys
                        st_res["group_stats"] = g_stats_map
                        res_a.update(st_res)
                        if "p_primary" in st_res and st_res["p_primary"] is not None:
                            hyp_pvals.append((aid, float(st_res["p_primary"])))
                            metrics_reg[f"{aid}.p_primary"] = float(st_res["p_primary"])
                            metrics_reg[f"{aid}.p_welch"] = st_res["p_welch"]
                            metrics_reg[f"{aid}.p_mwu"] = float(st_res["p_mwu"])
                            metrics_reg[f"{aid}.cohens_d"] = st_res["cohens_d"]
                            metrics_reg[f"{aid}.rank_biserial"] = st_res["rank_biserial"]
                            metrics_reg[f"{aid}.diff_mean"] = st_res["diff_mean"]
                            stat_s = (
                                f"U={_fmt_num(st_res['mwu_u'], '.6g')}"
                                if st_res["recommended_test"] == "mann_whitney_u" or st_res["welch_t"] is None
                                else f"t={_fmt_num(st_res['welch_t'], '.6g')}, df={_fmt_num(st_res['welch_df'], '.6g')}"
                            )
                            eff_s = (
                                f"rb={_fmt_num(st_res['rank_biserial'], '.6g')}"
                                if st_res["recommended_test"] == "mann_whitney_u" or st_res["cohens_d"] is None
                                else f"d={_fmt_num(st_res['cohens_d'], '.6g')}"
                            )
                            stats_rows.append({"id": aid, "type": "group_compare_2", "target": f"{vcol}~{gcol}", "recommended": st_res["recommended_test"], "stat": stat_s, "effect": eff_s, "p_primary": st_res["p_primary"]})
                        _render_group_svg(f"{vcol} by {gcol}", vcol, g_stats_map, output_dir / f"chart_{aid}.svg")
                        artifacts.append(f"chart_{aid}.svg")
                        artifacts.extend(_try_mpl_group_and_box(f"{vcol} by {gcol}", vcol, grps, output_dir, f"chart_{aid}"))
                    else:
                        st_res = _anova_and_kw(grps, include_posthoc=True, method=primary)
                        if min(map(len, grps.values())) < 5:
                            warnings.append(f"{aid}: small groups, interpret asymptotic Kruskal-Wallis with caution")
                        if st_res.get("welch_anova"):
                            metrics_reg[f"{aid}.p_welch_anova"] = st_res["welch_anova"]["p_value"]
                        res_a.update(st_res)
                        if "p_primary" in st_res and st_res["p_primary"] is not None:
                            hyp_pvals.append((aid, float(st_res["p_primary"])))
                            metrics_reg[f"{aid}.p_primary"] = float(st_res["p_primary"])
                            metrics_reg[f"{aid}.p_anova"] = float(st_res["p_anova"])
                            metrics_reg[f"{aid}.p_kruskal"] = float(st_res["p_kruskal"])
                            metrics_reg[f"{aid}.p_kw"] = float(st_res["p_kruskal"])
                            metrics_reg[f"{aid}.anova_f"] = st_res["anova_f"]
                            metrics_reg[f"{aid}.kruskal_h"] = st_res["kruskal_h"]
                            metrics_reg[f"{aid}.eta_squared"] = st_res["eta_squared"]
                            metrics_reg[f"{aid}.epsilon_squared"] = st_res["epsilon_squared"]
                            stats_rows.append({"id": aid, "type": f"group_compare_{st_res['k_groups']}", "target": f"{vcol}~{gcol}", "recommended": st_res["recommended_test"], "stat": f"pooled F={st_res['anova_f']}, H={st_res['kruskal_h']}, Welch F={(st_res.get('welch_anova') or {}).get('f_stat')}", "effect": f"eta2={st_res['eta_squared']}, eps2={st_res['epsilon_squared']}", "p_primary": st_res["p_primary"]})
                        if "group_stats" in st_res:
                            _render_group_svg(f"{vcol} by {gcol}", vcol, st_res["group_stats"], output_dir / f"chart_{aid}.svg")
                            artifacts.append(f"chart_{aid}.svg")
                            artifacts.extend(_try_mpl_group_and_box(f"{vcol} by {gcol}", vcol, {k: v for k, v in grps.items() if len(v) >= 2}, output_dir, f"chart_{aid}"))
                    # Automatic sensitivity check excluding IQR-flagged outliers
                    n_out_a = sum(1 for r in a_recs if _as_flag(r.get(flag)))
                    if not an.get("exclude_flagged_outliers") and n_out_a > 0:
                        grps_no: dict[str, list[float]] = {}
                        for r in a_recs:
                            if _as_flag(r.get(flag)):
                                continue
                            gv, xv = r.get(gcol), _to_float(r.get(vcol))
                            if not _is_missing(gv) and xv is not None:
                                grps_no.setdefault(str(gv).strip(), []).append(xv)
                        sp_p = None
                        if set(grps_no) != set(grps):
                            warnings.append(f"{aid}: sensitivity subset loses an entire group")
                        elif len(grps_no) == 2:
                            sp_p = _welch_t_and_mwu(grps_no[gkeys[0]], grps_no[gkeys[1]], st_res.get("recommended_test", primary)).get("p_primary")
                        elif len(grps_no) >= 3:
                            sp_p = _anova_and_kw(grps_no, include_posthoc=False, method=st_res.get("recommended_test", primary)).get("p_primary")
                        if sp_p is not None:
                            res_a["sensitivity_without_outliers_p"] = sp_p
                            res_a["n_outliers_in_source"] = n_out_a
                            metrics_reg[f"{aid}.sensitivity_without_outliers_p"] = float(sp_p)

            elif kind == "correlation":
                xcol = _resolve_col(an.get("x_col"), a_hdr, warnings, f"analysis {aid} x_col")
                ycol = _resolve_col(an.get("y_col"), a_hdr, warnings, f"analysis {aid} y_col")
                if xcol is None or ycol is None or xcol == ycol:
                    res_a.update(status="partial_warning", error=f"invalid_correlation_fields:{an.get('x_col')},{an.get('y_col')}")
                    warnings.append(f"analysis {aid}: correlation requires two distinct existing columns; soft-skipped")
                    analyses_out.append(res_a)
                    continue
                pairs = [(a, b) for r in sub_recs for a, b in [(_to_float(r.get(xcol)), _to_float(r.get(ycol)))] if a is not None and b is not None]
                xs, ys = [a for a, _ in pairs], [b for _, b in pairs]
                rp, pp = _pearson(xs, ys)
                if rp is None:
                    res_a.update(n=len(xs), x_col=xcol, y_col=ycol, pearson_r=None, spearman_rho=None,
                                 status="insufficient_pairs" if len(xs) < 3 else "constant_column")
                    warnings.append(f"{aid}: correlation undefined ({res_a['status']})")
                    analyses_out.append(res_a)
                    continue
                rs, ps = _pearson(_ranks(xs), _ranks(ys)) if len(xs) >= 3 else (0.0, None)
                spearman = _spearman_probability(_ranks(xs), _ranks(ys), ps)
                ps = spearman["p_value"]
                raw_test = str(an.get("primary_test") or "pearson").strip().lower()
                if raw_test not in {"pearson", "spearman"}:
                    warnings.append(f"analysis {aid}: unknown correlation primary_test `{raw_test}`; defaulted to pearson")
                    test = "pearson"
                else:
                    test = raw_test
                p_main = pp if test == "pearson" else ps
                res_a.update(recommended_test=test, p_primary=p_main, spearman_method=spearman["method"])
                res_a.update({"x_col": xcol, "y_col": ycol, "n": len(xs), "pearson_r": round(rp, 5), "p_pearson": pp, "spearman_rho": round(rs, 5), "p_spearman": ps})
                metrics_reg[f"{aid}.pearson_r"] = rp
                metrics_reg[f"{aid}.spearman_rho"] = rs
                metrics_reg[f"{aid}.n"] = len(xs)
                if pp is not None and p_main is not None:
                    hyp_pvals.append((aid, p_main))
                    metrics_reg[f"{aid}.p_pearson"] = pp
                    metrics_reg[f"{aid}.p_primary"] = p_main
                    stats_rows.append({"id": aid, "type": "correlation", "target": f"{xcol} vs {ycol}", "recommended": test, "stat": f"r={round(rp,4)}, rho={round(rs,4)}", "effect": f"r2={round(rp*rp,4)}", "p_primary": p_main})
                if ps is not None:
                    metrics_reg[f"{aid}.p_spearman"] = ps
                if len(xs) >= 3:
                    sub_s = f"n={len(xs)}, Pearson r={rp:.3f}, Spearman rho={rs:.3f}"
                    _render_scatter_svg(f"{ycol} vs {xcol}", xcol, ycol, xs, ys, output_dir / f"chart_{aid}_scatter.svg", subtitle=sub_s)
                    artifacts.append(f"chart_{aid}_scatter.svg")
                    artifacts.extend(_try_mpl_scatter(f"{ycol} vs {xcol}", xcol, ycol, xs, ys, output_dir, f"chart_{aid}_scatter", subtitle=sub_s))

            elif kind == "corr_matrix":
                raw_cols = an.get("columns") or [c for c in a_hdr if c != "_is_outlier"]
                req_cols, miss_c = _resolve_cols(raw_cols, a_hdr, warnings, f"analysis {aid}")
                if miss_c:
                    warnings.append(f"analysis {aid}: skipped unresolved corr_matrix column(s) {miss_c}")
                req_cols = [c for c in req_cols if c != "_is_outlier"]
                num_cols = [c for c in req_cols if sum(1 for r in sub_recs if _to_float(r.get(c)) is not None) >= 3]
                m = len(num_cols)
                if m < 2:
                    res_a.update(status="partial_warning", error="fewer_than_2_numeric_columns", columns=num_cols)
                    warnings.append(f"analysis {aid}: fewer than 2 valid numeric columns for corr_matrix; soft-skipped")
                    analyses_out.append(res_a)
                    continue
                rmat = [[1.0 if i == j and len(set(_to_float(r.get(num_cols[i])) for r in sub_recs if _to_float(r.get(num_cols[i])) is not None)) > 1 else None for j in range(m)] for i in range(m)]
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
                            if rp is None:
                                continue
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
                res_a["non_estimable_pairs"] = m * (m - 1) // 2 - len(pair_list)
                if collinear:
                    warnings.append(f"analysis {aid}: {len(collinear)} highly collinear pair(s) (|r| >= {col_thresh}): {[c['pair'] for c in collinear[:5]]}")
                res_a.update({"columns": num_cols, "n_pairs": len(pair_list), "top_pairs": pair_list[:15], "high_collinearity_pairs": collinear})
                metrics_reg[f"{aid}.n_collinear_pairs"] = len(collinear)
                if pair_list:
                    metrics_reg[f"{aid}.max_abs_r"] = abs(pair_list[0]["pearson_r"])
                with (output_dir / f"correlation-matrix_{aid}.csv").open("w", encoding="utf-8", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow(["column"] + num_cols)
                    for i, cn in enumerate(num_cols):
                        w.writerow([cn] + rmat[i])
                artifacts.append(f"correlation-matrix_{aid}.csv")
                _render_heatmap_svg(f"Pearson Correlation Matrix ({aid})", num_cols, rmat, output_dir / f"chart_{aid}_heatmap.svg")
                artifacts.append(f"chart_{aid}_heatmap.svg")
                artifacts.extend(_try_mpl_heatmap(f"Pearson Correlation Matrix ({aid})", num_cols, rmat, output_dir, f"chart_{aid}_heatmap"))

            elif kind == "ols_regression":
                ycol = _resolve_col(an.get("y_col"), a_hdr, warnings, f"analysis {aid} y_col")
                raw_xcols = an.get("x_cols") or ([an["x_col"]] if an.get("x_col") else [])
                xcols, miss_x = _resolve_cols(raw_xcols, a_hdr, warnings, f"analysis {aid} x_cols")
                if miss_x:
                    warnings.append(f"analysis {aid}: skipped unresolved OLS predictor(s) {miss_x}")
                if ycol and ycol in xcols:
                    warnings.append(f"analysis {aid}: removed response `{ycol}` from predictors")
                    xcols = [c for c in xcols if c != ycol]
                if ycol is None or not xcols:
                    res_a.update(status="partial_warning", error=f"invalid_ols_fields: y={an.get('y_col')}, x={raw_xcols}")
                    warnings.append(f"analysis {aid}: OLS missing valid response or predictors; soft-skipped")
                    analyses_out.append(res_a)
                    continue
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
                    if ores.get("error"):
                        res_a["status"] = "partial_warning"
                        warnings.append(f"analysis {aid}: OLS unavailable ({ores['error']})")
                    if ores.get("p_source") == "undefined_perfect_fit":
                        warnings.append(f"{aid}: residual variance numerically zero. No coefficient tests or intervals.")
                    if "r2" in ores:
                        for sk in ("r2", "adj_r2", "rmse", "mae", "n", "cv5_r2", "cv5_rmse", "cv5_mae"):
                            if sk in ores:
                                metrics_reg[f"{aid}.{sk}"] = ores[sk]
                        rdiag = ores.get("residual_diag") or {}
                        if rdiag.get("durbin_watson") is not None:
                            metrics_reg[f"{aid}.durbin_watson"] = rdiag["durbin_watson"]
                        if rdiag.get("breusch_pagan_p") is not None:
                            metrics_reg[f"{aid}.breusch_pagan_p"] = rdiag["breusch_pagan_p"]
                            if rdiag["breusch_pagan_p"] < 0.05:
                                warnings.append(f"analysis {aid}: Breusch-Pagan heteroscedasticity detected (p={rdiag['breusch_pagan_p']:.4g})")
                        if rdiag.get("shapiro_p") is not None:
                            metrics_reg[f"{aid}.resid_shapiro_p"] = rdiag["shapiro_p"]
                        for fn, cv in (ores.get("coefficients") or {}).items():
                            safe_f = re.sub(r"[^A-Za-z0-9_]+", "_", fn)
                            metrics_reg[f"{aid}.coef.{safe_f}"] = cv
                        for fn, vv in (ores.get("vif") or {}).items():
                            if vv is not None:
                                safe_f = re.sub(r"[^A-Za-z0-9_]+", "_", fn)
                                metrics_reg[f"{aid}.vif.{safe_f}"] = vv
                        if ores.get("high_vif_features"):
                            warnings.append(f"analysis {aid}: severe multicollinearity (VIF >= 10) in {ores['high_vif_features']}")
                        stats_rows.append({"id": aid, "type": "ols_regression", "target": f"{ycol}~{len(xcols)} vars", "recommended": "OLS+5foldCV", "stat": f"R2={ores['r2']}, adjR2={ores['adj_r2']}", "effect": f"RMSE={ores['rmse']:.4g}, CV5_R2={ores.get('cv5_r2','NA')}", "p_primary": ""})
                        sub_o = f"n={len(y_r)}, R2={ores['r2']:.4f}, RMSE={ores['rmse']:.4g}, CV5_R2={ores.get('cv5_r2','NA')}"
                        _render_scatter_svg(f"OLS Predicted vs Actual: {ycol}", f"Actual {ycol}", f"Predicted {ycol}", y_r, yhat, output_dir / f"chart_{aid}_pred_vs_actual.svg", subtitle=sub_o, diagonal=True)
                        artifacts.append(f"chart_{aid}_pred_vs_actual.svg")
                        artifacts.extend(_try_mpl_scatter(f"OLS Predicted vs Actual: {ycol}", f"Actual {ycol}", f"Predicted {ycol}", y_r, yhat, output_dir, f"chart_{aid}_pred_vs_actual", subtitle=sub_o, diagonal=True))
                except Exception as exc:
                    res_a.update(status="partial_warning", error=str(exc))
                    warnings.append(f"analysis {aid}: OLS failed ({exc}); soft-skipped")

            elif kind == "chi_square":
                ca = _resolve_col(an.get("col_a"), a_hdr, warnings, f"analysis {aid} col_a")
                cb = _resolve_col(an.get("col_b"), a_hdr, warnings, f"analysis {aid} col_b")
                if ca is None or cb is None or ca == cb:
                    res_a.update(status="partial_warning", error=f"invalid_chi_square_fields:{an.get('col_a')},{an.get('col_b')}")
                    warnings.append(f"analysis {aid}: chi_square requires two distinct existing categorical columns; soft-skipped")
                else:
                    cres = _chi_square_test(sub_recs, ca, cb)
                    res_a.update(cres)
                    if cres.get("error"):
                        res_a["status"] = "partial_warning"
                    if "p_chi2" in cres:
                        hyp_pvals.append((aid, cres["p_primary"]))
                        metrics_reg[f"{aid}.chi2"] = cres["chi2"]
                        metrics_reg[f"{aid}.p_chi2"] = float(cres["p_chi2"])
                        metrics_reg[f"{aid}.p_primary"] = cres["p_primary"]
                        metrics_reg[f"{aid}.cramers_v"] = cres["cramers_v"]
                        if cres.get("low_expected_warning") and cres["p_fisher"] is None:
                            warnings.append(f"analysis {aid}: chi-square min expected count {cres['min_expected_count']} < 5; consider Fisher exact test.")
                        stats_rows.append({"id": aid, "type": "chi_square", "target": f"{ca} x {cb}", "recommended": cres["recommended_test"], "stat": (f"counts={cres['table']}" if cres["p_fisher"] is not None else f"chi2={cres['chi2']:.6g} (df={cres['df']})"), "effect": f"V={cres['cramers_v']}", "p_primary": cres["p_primary"]})
        except _SecurityGuardError:
            raise
        except Exception as exc:
            res_a.update(status="partial_warning", error=str(exc))
            warnings.append(f"analysis {aid}: unexpected error soft-skipped ({exc})")

        analyses_out.append(res_a)

    # Apply Holm-Bonferroni across all primary hypothesis tests
    holm = _holm_bonferroni(hyp_pvals)
    for a in analyses_out:
        if a["id"] in holm:
            a["p_adj_holm"] = holm[a["id"]]
            metrics_reg[f"{a['id']}.p_adj_holm"] = holm[a["id"]]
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
        w = csv.DictWriter(fh, fieldnames=["step", "op", "status", "rows_before", "rows_after", "rows_affected", "detail"], extrasaction="ignore")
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

    # Export comprehensive sensitivity-summary.csv (full vs without-IQR-outliers)
    sens_rows: list[dict[str, Any]] = []
    for a in analyses_out:
        p_full = a.get("p_primary")
        p_sens = a.get("sensitivity_without_outliers_p")
        if p_full is not None and p_sens is not None:
            sens_rows.append({
                "id": a["id"],
                "type": a.get("type", ""),
                "p_full": p_full,
                "p_without_outliers": p_sens,
                "n_outliers_flagged": a.get("n_outliers_in_source", metrics_reg.get("n_outliers_flagged", 0)),
                "robust_alpha05": (float(p_full) < 0.05) == (float(p_sens) < 0.05),
            })
    with (output_dir / "sensitivity-summary.csv").open("w", encoding="utf-8", newline="") as fh:
        sw = csv.DictWriter(fh, fieldnames=["id", "type", "p_full", "p_without_outliers", "n_outliers_flagged", "robust_alpha05"])
        sw.writeheader()
        for srow in sens_rows:
            sw.writerow(srow)
    artifacts.append("sensitivity-summary.csv")

    write_json_lf(output_dir / "metrics-registry.json", metrics_reg)
    artifacts.append("metrics-registry.json")
    chart_pngs = [output_dir / a for a in artifacts if a.endswith(".png")]
    overview_png = _render_charts_overview(chart_pngs, work_dir / "pipeline_charts_overview.png")
    if len(chart_pngs) >= 1:
        pub_comp = _render_charts_overview(chart_pngs, output_dir / "summary_figure.png")
        if pub_comp and pub_comp not in artifacts:
            artifacts.append(pub_comp)
    an_warns = sum(1 for a in analyses_out if a.get("status") == "partial_warning" or a.get("error"))
    stage_checkpoints.append({
        "stage": 3, "name": "assumption_checked_statistics",
        "status": "ok" if an_warns == 0 else "partial_warning",
        "analyses_run": len(analyses_out), "holm_tests": len(holm), "metrics_registered": len(metrics_reg),
    })
    stage_checkpoints.append({
        "stage": 4, "name": "publication_charts_and_exports", "status": "ok",
        "chart_files": sum(1 for a in artifacts if a.startswith("chart_")),
        "summary_figure": "summary_figure.png" if "summary_figure.png" in artifacts else None,
        "overview_sheet": overview_png,
    })

    # Stage 5: Single-source-of-truth {{metric_key}} & {{metric_key:.4f}} report backfill
    tpl_text = ""
    tpl_exists = False
    if args.report_template:
        tp = pathlib.Path(args.report_template)
        if tp.is_file():
            tpl_text = tp.read_text(encoding="utf-8-sig")
            tpl_exists = True
        else:
            warnings.append(f"Report template file not found (`{args.report_template}`); fell back to auto-generated report")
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
                    shown = format(val, fmt_part)
                    if val and re.fullmatch(r"[-+]?0+(?:\.0*)?", shown):
                        return f"{val:.6g}"
                    if val == 0 and ".p_" in k_part:
                        return "<1e-15"
                    return shown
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
        "\n## Cleaning & Transform Ledger\n| Step | Operation | Status | Rows Before | Rows After | Affected | Detail |\n|---:|---|---|---:|---:|---:|---|",
    ]
    for row in ledger:
        rep.append(f"| {row['step']} | `{row['op']}` | `{row.get('status', 'ok')}` | {row['rows_before']} | {row['rows_after']} | {row['rows_affected']} | {row['detail']} |")
    if source_parity:
        rep.append("\n## CSV vs SQLite Parity Cross-Check\n| CSV File | SQLite Table | Rows (CSV/SQLite) | Row Match | Multiset Match | Extra SQLite Cols | Mean Drifts (>1e-6) |\n|---|---|---:|---|---|---|---|")
        for pr in source_parity:
            ex_s = ", ".join(pr.get("only_in_sqlite") or []) or "none"
            md_s = json.dumps(pr.get("mean_diffs_gt_1e6") or {}, ensure_ascii=False)
            rep.append(f"| `{pr['file']}` | `{pr['sqlite']}` | {pr['file_rows']}/{pr['sqlite_rows']} | `{pr['row_count_match']}` | `{pr['row_multiset_match']}` | `{ex_s}` | `{md_s}` |")
    if sql_audit_out:
        rep.append("\n## Read-Only SQLite Audit Queries\n| ID | Database | Status | Rows Returned | SQL |\n|---|---|---|---:|---|")
        for sq in sql_audit_out:
            rep.append(f"| `{sq['id']}` | `{sq.get('file', '')}` | `{sq.get('status', 'ok')}` | {sq.get('row_count', 0)} | `{sq.get('sql', '')}` |")
    if stats_rows:
        rep.append("\n## Statistical Summary (Holm-Bonferroni Adjusted)\n| ID | Type | Target | Recommended | Statistic | Effect Size | p_primary | p_adj_holm |\n|---|---|---|---|---|---|---:|---:|")
        for sr in stats_rows:
            pp_s = _fmt_num(sr["p_primary"], ".4g", na="")
            pa_s = _fmt_num(sr["p_adj_holm"], ".4g", na="")
            rep.append(f"| `{sr['id']}` | `{sr['type']}` | `{sr['target']}` | `{sr['recommended']}` | {sr['stat']} | {sr['effect']} | `{pp_s}` | `{pa_s}` |")
    for a in analyses_out:
        if a.get("error"):
            rep.append(f"- {a['id']} unavailable ({a['error']}). Eligible counts {a.get('group_counts', 'see result.json')}.")
        if a.get("type") == "group_compare" and a.get("groups") and a.get("p_primary") is not None:
            left, right = a["groups"]
            ci = a.get("ci95_mean_difference")
            interval = f"[{_fmt_num(ci[0], '.6g')}, {_fmt_num(ci[1], '.6g')}]" if ci else "unavailable"
            rep.append(f"- {a['id']} compares {left} (n={a['n_a']}) minus {right} (n={a['n_b']}). Mean difference {_fmt_num(a['diff_mean'], '.6g')}, Welch 95% CI {interval}. Primary probability uses {a['p_source']}. The interval applies to the mean difference.")
        if a.get("type") == "chi_square" and a.get("p_fisher") is not None:
            rep.append(f"- {a['id']} Fisher table rows {a['row_levels']}, columns {a['col_levels']}. The auxiliary Pearson test gives p={_fmt_num(a['p_chi2'], '.5g')}.")
        if a.get("pairwise_posthoc"):
            rep.append(f"\n### Pairwise Post-Hoc ({a['id']})\n| Pair | Diff Mean | Cohen's d | p_welch | p_welch_holm | p_mwu_holm |\n|---|---:|---:|---:|---:|---:|")
            for pw in a["pairwise_posthoc"]:
                rep.append(f"| {pw['pair']} | {_fmt_num(pw['diff_mean'], '.5g')} | {_fmt_num(pw['cohens_d'], '.4g')} | {_fmt_num(pw['p_welch'], '.4g')} | {_fmt_num(pw['p_welch_holm'], '.4g')} | {_fmt_num(pw['p_mwu_holm'], '.4g')} |")
        if a.get("coef_table"):
            rdiag = a.get("residual_diag") or {}
            rep.append(f"\n### OLS Coefficients, VIF & Residual Diagnostics ({a['id']})")
            rep.append(
                f"- Model fit: `R^2={_fmt_num(a.get('r2'), '.4f')}`, `adj_R^2={_fmt_num(a.get('adj_r2'), '.4f')}`, "
                f"`RMSE={_fmt_num(a.get('rmse'), '.4g')}`, `CV5_R^2={_fmt_num(a.get('cv5_r2'), '.4f')}`, "
                f"`Durbin-Watson={_fmt_num(rdiag.get('durbin_watson'), '.4f')}`, "
                f"`Breusch-Pagan p={_fmt_num(rdiag.get('breusch_pagan_p'), '.4g')}`, "
                f"`Resid Shapiro p={_fmt_num(rdiag.get('shapiro_p'), '.4g')}`"
            )
            rep.append("| Feature | Coef | SE | t | p | Std Beta | VIF |\n|---|---:|---:|---:|---:|---:|---:|")
            for fn, ct in a["coef_table"].items():
                vv = (a.get("vif") or {}).get(fn, "")
                rep.append(
                    f"| `{fn}` | {_fmt_num(ct.get('coef'), '.6g')} | {_fmt_num(ct.get('se'), '.5g')} | "
                    f"{_fmt_num(ct.get('t'), '.5g')} | {_fmt_num(ct.get('p'), '.4g')} | "
                    f"{_fmt_num(ct.get('std_beta'), '.5g', na='')} | {vv} |"
                )
    if sens_rows:
        rep.append("\n## Outlier Sensitivity Audit\n| ID | Type | p (Full) | p (Without IQR Outliers) | Flagged Outliers | Robust (alpha=0.05) |\n|---|---|---:|---:|---:|---|")
        for srow in sens_rows:
            rep.append(f"| `{srow['id']}` | `{srow['type']}` | `{_fmt_num(float(srow['p_full']), '.4g')}` | `{_fmt_num(float(srow['p_without_outliers']), '.4g')}` | {srow['n_outliers_flagged']} | `{srow['robust_alpha05']}` |")
    if rendered_narrative:
        rep.append("\n## Narrative Findings (Single-Source Backfilled)\n\n" + rendered_narrative)
    if warnings:
        rep.append("\n## Audit Warnings")
        for wm in warnings:
            rep.append(f"- {wm}")
    write_text_lf(output_dir / "analysis-report.md", "\n".join(rep))
    artifacts.append("analysis-report.md")

    if tpl_exists:
        write_text_lf(output_dir / "report-template.snapshot.md", tpl_text)
        artifacts.append("report-template.snapshot.md")
    snapshot = json.loads(json.dumps(spec))
    deps: list[dict[str, str]] = []
    seen_dep_paths: set[str] = set()
    for item in [snapshot.get("primary_source", {})] + list(snapshot.get("sql_queries", [])) + [v for v in snapshot.get("cleaning_steps", []) if v.get("op") == "left_join"]:
        item_file = item.get("file") or item.get("db") or item.get("db_file") or item.get("database") or ""
        candidate = pathlib.Path(item["abs_path"]) if (item.get("abs_path") and pathlib.Path(item["abs_path"]).is_file()) else ((input_dir or pathlib.Path(".")) / item_file if item_file else None)
        if candidate is None or not candidate.is_file():
            continue
        try:
            rel_p = candidate.resolve().relative_to(input_dir.resolve()).as_posix()
            item["file"] = rel_p
            item.pop("abs_path", None)
        except (AttributeError, ValueError):
            rel_p = str(candidate.resolve())
            item["file"] = rel_p
        if rel_p not in seen_dep_paths:
            seen_dep_paths.add(rel_p)
            deps.append(dict(path=rel_p, sha256=sha256_file(candidate)))
    for sec_p in secondary_files_used:
        if sec_p.is_file():
            try:
                rel_s = sec_p.resolve().relative_to(input_dir.resolve()).as_posix()
            except (AttributeError, ValueError):
                rel_s = str(sec_p.resolve())
            if rel_s not in seen_dep_paths:
                seen_dep_paths.add(rel_s)
                deps.append(dict(path=rel_s, sha256=sha256_file(sec_p)))
    write_json_lf(output_dir / "replay-inputs.json", deps)
    artifacts.append("replay-inputs.json")
    write_json_lf(output_dir / "pipeline-spec.snapshot.json", snapshot)
    _write_reproduce_pipeline_py(output_dir / "reproduce_pipeline.py", spec.get("case_id", "UNKNOWN"), src_sha)
    artifacts.extend(["pipeline-spec.snapshot.json", "reproduce_pipeline.py"])

    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    # Reject stale engine-owned leftovers while accepting non-empty custom files written by the agent;
    # keep missing required_files as non-blocking warnings in default mode (--strict escalates to rc=1).
    raw_contract = case_obj.get("output_contract", {}) if isinstance(case_obj, dict) else {}
    required = raw_contract.get("required_files", contract.get("required_files", [])) if isinstance(raw_contract, dict) else []
    engine_owned = {
        "result.json", "validation.json", "stage-checkpoints.json", "cleaned_data.csv",
        "cleaning-ledger.csv", "data-dictionary.csv", "stats-summary.csv", "sensitivity-summary.csv",
        "metrics-registry.json", "analysis-report.md", "summary_figure.png", "sql-audit.json",
        "pipeline-spec.snapshot.json", "replay-inputs.json", "reproduce_pipeline.py",
        "report-template.snapshot.md",
    }
    file_warnings: list[str] = []
    if not isinstance(required, list):
        file_warnings.append("output_contract.required_files must be a list of filenames")
    else:
        pending = {"result.json", "validation.json", "stage-checkpoints.json"}
        produced = {name for name in artifacts if (output_dir / name).is_file()}
        for item in required:
            if not isinstance(item, str) or not item.strip():
                file_warnings.append("Invalid required filename: " + repr(item))
                continue
            name = item.strip().removeprefix("/app/output/").removeprefix("./")
            if name in pending or name in produced:
                continue
            is_engine_owned = (name in engine_owned) or name.startswith("chart_") or name.startswith("correlation-matrix_")
            if not is_engine_owned and (output_dir / name).is_file() and (output_dir / name).stat().st_size > 0:
                if name not in artifacts:
                    artifacts.append(name)
                continue
            file_warnings.append("Missing required output: " + item)
    for fw in file_warnings:
        warnings.append(f"[required_files] {fw}")
    status_enum = parse_status_enum(contract)
    ok_analyses = sum(1 for a in analyses_out if not a.get("error") and a.get("status") not in ("partial_warning", "constant_column", "insufficient_pairs"))
    desired = "input_error" if (src_path is None or not src_path.is_file()) else str(spec.get("status") or ("answered" if recs else "partial"))
    if errors or unresolved_keys or (analyses_out and ok_analyses == 0):
        desired = "partial"
    final_status = map_status_to_enum(desired, status_enum)

    stage_checkpoints.append({"stage": 5, "name": "single_source_backfill_and_verification", "status": "warn" if (unresolved_keys or file_warnings) else "ok", "unresolved_backfill_keys": len(unresolved_keys)})
    write_json_lf(work_dir / "stage-checkpoints.json", {"case_id": spec.get("case_id", "UNKNOWN"), "stages": stage_checkpoints})
    write_json_lf(output_dir / "stage-checkpoints.json", {"case_id": spec.get("case_id", "UNKNOWN"), "stages": stage_checkpoints})
    artifacts.append("stage-checkpoints.json")

    artifacts = list(dict.fromkeys(["result.json", *artifacts, "validation.json"]))
    scorecard = {
        "n_rows_raw": n_raw, "n_rows_clean": len(recs), "cleaning_steps": len(ledger) - 1,
        "analyses_run": len(analyses_out), "analyses_succeeded": ok_analyses,
        "hypothesis_tests_holm_adjusted": len(holm),
        "sql_queries_run": len(sql_audit_out), "stages_completed": len(stage_checkpoints),
        "unresolved_backfill_keys": len(unresolved_keys), "warnings_count": len(warnings),
    }
    unc_obj = spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []}
    if isinstance(unc_obj, dict) and warnings:
        unc_obj = dict(unc_obj)
        unc_obj.setdefault("audit_warnings", warnings[:20])
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", "UNKNOWN"),
        "status": final_status,
        "result": {
            "source_sha256": src_sha,
            "source_parity": source_parity,
            "stage_checkpoints": stage_checkpoints,
            "cleaning_ledger": ledger,
            "sql_audit": sql_audit_out,
            "analyses": analyses_out,
            "metrics_registry": metrics_reg,
            "answer_markdown": rendered_narrative or "\n".join(rep),
            "quality_scorecard": scorecard,
            "artifacts": artifacts,
        },
        "claims": spec.get("claims") or [],
        "uncertainties": unc_obj,
    }, case_obj)

    res_path = output_dir / "result.json"
    write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if file_warnings:
        c_val.setdefault("warnings", []).extend(file_warnings)
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_obj = {"valid": not errors, "status": final_status, "scorecard": scorecard, "contract_check": c_val, "warnings": warnings, "errors": errors, "artifacts": artifacts}
    write_json_lf(output_dir / "validation.json", val_obj)
    write_json_lf(work_dir / "build-report.json", val_obj)

    print(f"=== DATA-ANALYSIS RUN {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Rows: {n_raw}->{len(recs)} | Steps={len(ledger)-1} | Analyses={len(analyses_out)} (ok={ok_analyses}) | HolmTests={len(holm)} | SQL={len(sql_audit_out)} | UnresolvedKeys={len(unresolved_keys)}")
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
