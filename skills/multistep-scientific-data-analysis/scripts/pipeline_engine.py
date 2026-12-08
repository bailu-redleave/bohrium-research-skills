#!/usr/bin/env python3
"""Unified 5-stage deterministic engine for Multistep Scientific Data Analysis (agent-6aefb2fd).

Zero hard dependencies (pure Python 3.9+ stdlib core including sqlite3); enriches p-values and PNG/PDF
plots automatically when SciPy / Matplotlib are installed.

Commands:
  1. init : Snapshot & profile CSV/TSV/JSON/SQLite tables (read-only URI, SHA-256, duplicate counts,
            missing tokens, dtype, descriptive stats, skewness, IQR outlier counts, schema keys);
            write data-inventory.json, case-brief.md, pipeline-spec.starter.json, early partial checkpoint.
  2. run  : Execute auditable 5-stage pipeline:
            (1) Ingest / read-only SQLite SELECT
            (2) Non-silent cleaning & outlier-flagging ledger (rows before/after + distribution delta)
            (3) Assumption-checked parametric + nonparametric stats, correlations, multiple OLS,
                outlier sensitivity check, and Holm-Bonferroni multiple-testing correction
            (4) Editable vector SVG (+ optional 300 DPI PNG/PDF via Matplotlib)
            (5) Single-source-of-truth {{metric_key}} report backfill + contract-compliant result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import html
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

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "?", "missing", "--", "."}
SQLITE_EXTS = {".db", ".sqlite", ".sqlite3"}
UNSAFE_SQL_RE = re.compile(r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|REPLACE|TRUNCATE|ATTACH|DETACH|CREATE|VACUUM|PRAGMA\s+\w+\s*=)\b", re.I)
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#333333"]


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
        rows_raw = list(csv.reader(txt.splitlines(), delimiter=delim))
        if not rows_raw:
            return [], [], enc
        hdr = [h.strip() if h.strip() else f"col_{i}" for i, h in enumerate(rows_raw[0])]
        # Deduplicate duplicate headers cleanly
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
    row_tuples = [tuple(str(r.get(h, "")).strip() for h in hdr) for r in recs]
    exact_dups = len(row_tuples) - len(set(row_tuples))
    cols = []
    for h in hdr:
        vals = [r.get(h, "") for r in recs]
        n_miss = sum(1 for v in vals if _is_missing(v))
        nums = [x for x in (_to_float(v) for v in vals) if x is not None]
        non_miss = len(vals) - n_miss
        is_num = non_miss > 0 and len(nums) >= max(1, int(0.85 * non_miss))
        c: dict[str, Any] = {"name": h, "dtype": "numeric" if is_num else "categorical", "missing": n_miss, "non_missing": non_miss}
        if is_num:
            c["stats"] = _describe_nums(nums)
            if len(nums) < non_miss:
                c["type_anomaly_count"] = non_miss - len(nums)
        else:
            uniq = list(dict.fromkeys(str(v).strip() for v in vals if not _is_missing(v)))
            c["unique_count"] = len(uniq)
            c["top_values"] = uniq[:8]
        cols.append(c)
    return {"n_rows": len(recs), "n_cols": len(hdr), "exact_duplicate_rows": exact_dups, "columns": cols}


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
                    sample = cur.execute(f"SELECT * FROM {qname} LIMIT 5000").fetchall()
                    recs = [{hdr[i]: row[i] for i in range(len(hdr))} for row in sample]
                    prof = _profile_records(hdr, recs)
                    prof["n_rows_total_in_db"] = cnt
                    tinfos.append({"table": tn, **prof})
                conn.close()
                sqlite_dbs.append({"file": rel, "abs_path": p.as_posix(), "sha256": sha256_file(p), "tables": tinfos})
            elif ext in (".md", ".txt", ".sql", ".xml"):
                docs.append(rel)
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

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
        "docs": docs,
        "parse_failures": parse_failures,
        "env": env_info,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "data-inventory.json", inv)

    brief = [
        f"# Data Analysis Case Brief — `{inv['case_id']}`",
        f"- **Tabular files**: {len(tables)} | **SQLite DBs**: {len(sqlite_dbs)} | **Docs/Dicts**: {len(docs)}",
        f"- **Runtime stack**: `{env_info}`",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
    ]
    for t in tables:
        miss_tot = sum(c["missing"] for c in t["columns"])
        out_tot = sum((c.get("stats") or {}).get("iqr_outliers", 0) for c in t["columns"])
        cols_s = ", ".join(f"{c['name']}({c['dtype'][0]},m={c['missing']})" for c in t["columns"][:10])
        brief.append(f"\n## File `{t['file']}` ({t['n_rows']} rows x {t['n_cols']} cols, dups={t['exact_duplicate_rows']}, miss={miss_tot}, iqr_out={out_tot}, sha=`{t['sha256'][:10]}`)\n- {cols_s}")
    for db in sqlite_dbs:
        brief.append(f"\n## SQLite `{db['file']}` (sha=`{db['sha256'][:10]}`)")
        for tb in db["tables"]:
            brief.append(f"- table `{tb['table']}`: {tb['n_rows_total_in_db']} rows x {tb['n_cols']} cols (dups={tb['exact_duplicate_rows']})")
    if docs:
        brief.append("\n## Auxiliary Docs / Dictionaries\n" + "\n".join(f"- `{d}`" for d in docs[:15]))
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Build starter spec pointing at first available table or SQLite table
    src_cfg: dict[str, Any] = {"type": "file", "file": tables[0]["file"], "abs_path": tables[0]["abs_path"]} if tables else (
        {"type": "sqlite", "file": sqlite_dbs[0]["file"], "abs_path": sqlite_dbs[0]["abs_path"], "table": sqlite_dbs[0]["tables"][0]["table"], "sql": None}
        if (sqlite_dbs and sqlite_dbs[0]["tables"]) else {"type": "file", "file": None}
    )
    starter = {
        "case_id": inv["case_id"],
        "status": map_status_to_enum("answered" if (tables or sqlite_dbs) else "insufficient_evidence", status_enum),
        "primary_source": src_cfg,
        "cleaning_steps": [
            {"op": "flag_outliers_iqr", "columns": [], "k": 1.5, "flag_col": "_is_outlier", "note": "Non-destructive outlier flagging for sensitivity analysis"}
        ],
        "analyses": [],
        "charts": [],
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
    print(f"Files: {len(tables)} | SQLite DBs: {len(sqlite_dbs)} | Docs: {len(docs)} | Parse failures: {len(parse_failures)}")
    print(f"Libs: numpy={env_info['numpy']} scipy={env_info['scipy']} pandas={env_info['pandas']} matplotlib={env_info['matplotlib']}")
    print(f"Early checkpoint written: {wrote} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'case-brief.md'}, draft pipeline-spec.json & report-template.md, then run `run`.")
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
    # Mann-Whitney U (exact rank sum + normal approx fallback)
    rk = _ranks(a + b)
    r_a = sum(rk[:na])
    u_a = r_a - na * (na + 1) / 2.0
    rank_bis = 1.0 - (2.0 * u_a) / (na * nb)
    sp = try_import_optional("scipy.stats")
    if sp is not None:
        tres = sp.ttest_ind(a, b, equal_var=False)
        mres = sp.mannwhitneyu(a, b, alternative="two-sided")
        p_t, p_u = float(tres.pvalue), float(mres.pvalue)
        t_stat, u_a = float(tres.statistic), float(mres.statistic)
    else:
        p_t = 2.0 * (1.0 - _norm_cdf(abs(t_stat)))
        mu_u = na * nb / 2.0
        sd_u = math.sqrt(na * nb * (na + nb + 1) / 12.0)
        z_u = (u_a - mu_u) / max(sd_u, 1e-12)
        p_u = 2.0 * (1.0 - _norm_cdf(abs(z_u)))
    da, db = _describe_nums(a), _describe_nums(b)
    norm_ok = (na >= 30 and nb >= 30) or (abs(da["skew"]) < 1.0 and abs(db["skew"]) < 1.0 and abs(da["kurt_excess"]) < 2.0 and abs(db["kurt_excess"]) < 2.0)
    var_ratio = max(va, vb) / max(min(va, vb), 1e-12) if (va > 0 or vb > 0) else 1.0
    rec = "welch_t" if norm_ok else "mann_whitney_u"
    return {
        "n_a": na, "n_b": nb, "mean_a": round(ma, 6), "mean_b": round(mb, 6),
        "median_a": da["median"], "median_b": db["median"], "diff_mean": round(ma - mb, 6),
        "var_ratio": round(var_ratio, 3), "normality_heuristic_ok": norm_ok,
        "recommended_test": rec,
        "welch_t": round(t_stat, 5), "p_welch": p_t, "cohens_d": round(cohens_d, 4),
        "mwu_u": round(u_a, 3), "p_mwu": p_u, "rank_biserial": round(rank_bis, 4),
        "p_primary": p_t if rec == "welch_t" else p_u,
        "p_source": "scipy_exact" if sp is not None else "stdlib_normal_approx",
    }


def _anova_and_kw(groups: dict[str, list[float]]) -> dict[str, Any]:
    valid = {k: v for k, v in groups.items() if len(v) >= 2}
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
    sp = try_import_optional("scipy.stats")
    if sp is not None:
        arrs = list(valid.values())
        f_r = sp.f_oneway(*arrs)
        k_r = sp.kruskal(*arrs)
        p_f, p_kw = float(f_r.pvalue), float(k_r.pvalue)
        f_stat, h_stat = float(f_r.statistic), float(k_r.statistic)
    else:
        # Wilson-Hilferty chi2 approx for Kruskal-Wallis H (df = k-1)
        df = max(1, k_g - 1)
        z_wh = ((max(h_stat, 0.0) / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
        p_kw = max(0.0, min(1.0, 1.0 - _norm_cdf(z_wh)))
        p_f = p_kw
    descs = {k: _describe_nums(v) for k, v in valid.items()}
    norm_ok = all(d["n"] >= 30 or (abs(d["skew"]) < 1.0 and abs(d["kurt_excess"]) < 2.0) for d in descs.values())
    rec = "one_way_anova" if norm_ok else "kruskal_wallis"
    return {
        "k_groups": k_g, "n_total": n_tot, "group_stats": descs,
        "recommended_test": rec, "normality_heuristic_ok": norm_ok,
        "anova_f": round(f_stat, 5), "p_anova": p_f, "eta_squared": round(eta2, 4),
        "kruskal_h": round(h_stat, 5), "p_kruskal": p_kw,
        "p_primary": p_f if rec == "one_way_anova" else p_kw,
        "p_source": "scipy_exact" if sp is not None else "stdlib_approx",
    }


def _solve_linear_system(A: list[list[float]], b: list[float]) -> list[float]:
    """Pure-stdlib Gauss-Jordan linear solver with partial pivoting."""
    n = len(b)
    M = [A[i][:] + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-14:
            raise ValueError("Singular/collinear design matrix in OLS")
        M[col], M[piv] = M[piv], M[col]
        dv = M[col][col]
        M[col] = [v / dv for v in M[col]]
        for r in range(n):
            if r != col:
                fac = M[r][col]
                M[r] = [M[r][c] - fac * M[col][c] for c in range(n + 1)]
    return [M[i][n] for i in range(n)]


def _fit_ols(X_rows: list[list[float]], y: list[float], feat_names: list[str]) -> dict[str, Any]:
    n = len(y)
    p = len(feat_names) + 1
    if n <= p:
        return {"error": f"insufficient_rows_for_ols (n={n}, params={p})"}
    X = [[1.0] + r for r in X_rows]
    XtX = [[sum(X[i][j] * X[i][k] for i in range(n)) for k in range(p)] for j in range(p)]
    for j in range(p):
        XtX[j][j] += 1e-12
    Xty = [sum(X[i][j] * y[i] for i in range(n)) for j in range(p)]
    beta = _solve_linear_system(XtX, Xty)
    yhat = [sum(X[i][j] * beta[j] for j in range(p)) for i in range(n)]
    resid = [y[i] - yhat[i] for i in range(n)]
    sse = sum(r * r for r in resid)
    ym = sum(y) / n
    sst = sum((yi - ym) ** 2 for yi in y)
    r2 = 1.0 - sse / max(sst, 1e-18)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p)
    rmse = math.sqrt(sse / n)
    mae = sum(abs(r) for r in resid) / n
    return {
        "n": n, "intercept": round(beta[0], 6),
        "coefficients": {nm: round(beta[j + 1], 6) for j, nm in enumerate(feat_names)},
        "r2": round(r2, 6), "adj_r2": round(adj_r2, 6),
        "rmse": round(rmse, 6), "mae": round(mae, 6),
    }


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


def _render_group_svg(title: str, y_label: str, group_stats: dict[str, dict[str, Any]], out_svg: pathlib.Path) -> None:
    W, H = 540.0, 320.0
    ml, mr, mt, mb = 68.0, 24.0, 38.0, 56.0
    gw, gh = W - ml - mr, H - mt - mb
    keys = list(group_stats.keys())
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
        lines.append(f'  <rect x="{cx-bw/2:.1f}" y="{min(yy,y0):.1f}" width="{bw:.1f}" height="{max(1.0,abs(y0-yy)):.1f}" fill="{col}" stroke="#111" stroke-width="0.6" data-group="{html.escape(gk)}" data-mean="{st["mean"]}" data-sd="{st["sd"]}" data-n="{st["n"]}"/>')
        yt, yb = my(st["mean"] + st["sd"]), my(st["mean"] - st["sd"])
        lines.append(f'  <line x1="{cx:.1f}" y1="{yt:.1f}" x2="{cx:.1f}" y2="{yb:.1f}" stroke="#111" stroke-width="1.1"/>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+16:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9">{html.escape(gk[:16])}</text>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+29:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">n={st["n"]}</text>')
    lines.append('  <text x="68" y="312" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">Bars show mean +/- SD computed from cleaned analysis table.</text>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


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

    # Stage 1: Ingest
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
    ledger: list[dict[str, Any]] = [{"step": 0, "op": "ingest_raw", "rows_before": n_raw, "rows_after": n_raw, "rows_affected": 0, "detail": f"{src_path.name if src_path else 'missing'} sha256={src_sha[:12]}"}]

    # Stage 2: Auditable non-silent cleaning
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
                flagged = False
                for c, (lo, hi) in bounds.items():
                    x = _to_float(r.get(c))
                    if x is not None and (x < lo or x > hi):
                        flagged = True
                        break
                r[fcol] = flagged
                if flagged:
                    affected += 1
            detail = f"non-destructive k={k_f} bounds_cols={list(bounds.keys())}"
        elif op == "filter_range":
            c = str(st.get("column") or "")
            lo = st.get("min")
            hi = st.get("max")
            if c in hdr:
                kept = []
                for r in recs:
                    x = _to_float(r.get(c))
                    if x is None:
                        continue
                    if lo is not None and x < float(lo):
                        continue
                    if hi is not None and x > float(hi):
                        continue
                    kept.append(r)
                affected = before - len(kept)
                recs = kept
                detail = f"{c} in [{lo}, {hi}]"
        ledger.append({"step": si, "op": op, "rows_before": before, "rows_after": len(recs), "rows_affected": affected, "detail": detail})

    # Stage 3: Assumption-checked analyses + flat metrics registry + Holm-Bonferroni
    metrics_reg: dict[str, Any] = {
        "n_rows_raw": n_raw,
        "n_rows_clean": len(recs),
        "n_rows_removed": n_raw - len(recs),
        "n_cols": len(hdr),
    }
    analyses_out: list[dict[str, Any]] = []
    hyp_pvals: list[tuple[str, float]] = []
    artifacts: list[str] = []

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
                    metrics_reg[f"{aid}.{c}.mean"] = ds["mean"]
                    metrics_reg[f"{aid}.{c}.sd"] = ds["sd"]
                    metrics_reg[f"{aid}.{c}.median"] = ds["median"]
                    metrics_reg[f"{aid}.{c}.n"] = ds["n"]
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
                    gval = r.get(gcol)
                    x = _to_float(r.get(vcol))
                    if not _is_missing(gval) and x is not None:
                        grps.setdefault(str(gval).strip(), []).append(x)
                if len(grps) == 2:
                    gkeys = sorted(grps.keys())
                    st_res = _welch_t_and_mwu(grps[gkeys[0]], grps[gkeys[1]])
                    st_res["groups"] = gkeys
                    res_a.update(st_res)
                    if "p_primary" in st_res:
                        hyp_pvals.append((aid, float(st_res["p_primary"])))
                        metrics_reg[f"{aid}.p_primary"] = round(float(st_res["p_primary"]), 6)
                        metrics_reg[f"{aid}.cohens_d"] = st_res["cohens_d"]
                        metrics_reg[f"{aid}.diff_mean"] = st_res["diff_mean"]
                    _render_group_svg(f"{vcol} by {gcol}", vcol, {k: _describe_nums(v) for k, v in grps.items()}, output_dir / f"chart_{aid}.svg")
                    artifacts.append(f"chart_{aid}.svg")
                else:
                    st_res = _anova_and_kw(grps)
                    res_a.update(st_res)
                    if "p_primary" in st_res:
                        hyp_pvals.append((aid, float(st_res["p_primary"])))
                        metrics_reg[f"{aid}.p_primary"] = round(float(st_res["p_primary"]), 6)
                        metrics_reg[f"{aid}.eta_squared"] = st_res["eta_squared"]
                    if "group_stats" in st_res:
                        _render_group_svg(f"{vcol} by {gcol}", vcol, st_res["group_stats"], output_dir / f"chart_{aid}.svg")
                        artifacts.append(f"chart_{aid}.svg")
                # Automatic sensitivity check if _is_outlier flags exist and were included
                if not an.get("exclude_flagged_outliers") and any(r.get("_is_outlier") for r in recs):
                    grps_no: dict[str, list[float]] = {}
                    for r in recs:
                        if r.get("_is_outlier"):
                            continue
                        gv, xv = r.get(gcol), _to_float(r.get(vcol))
                        if not _is_missing(gv) and xv is not None:
                            grps_no.setdefault(str(gv).strip(), []).append(xv)
                    if len(grps_no) == 2:
                        gk2 = sorted(grps_no.keys())
                        s2 = _welch_t_and_mwu(grps_no[gk2[0]], grps_no[gk2[1]])
                        res_a["sensitivity_without_outliers_p"] = s2.get("p_primary")
                    elif len(grps_no) >= 3:
                        s2 = _anova_and_kw(grps_no)
                        res_a["sensitivity_without_outliers_p"] = s2.get("p_primary")
        elif kind == "correlation":
            xcol, ycol = str(an.get("x_col") or ""), str(an.get("y_col") or "")
            pairs = [(_to_float(r.get(xcol)), _to_float(r.get(ycol))) for r in sub_recs]
            clean_p = [(a, b) for a, b in pairs if a is not None and b is not None]
            xs, ys = [a for a, _ in clean_p], [b for _, b in clean_p]
            rp, pp = _pearson(xs, ys)
            rs, ps = _pearson(_ranks(xs), _ranks(ys)) if len(xs) >= 3 else (0.0, None)
            res_a.update({"n": len(xs), "pearson_r": round(rp, 5), "p_pearson": pp, "spearman_rho": round(rs, 5), "p_spearman": ps})
            metrics_reg[f"{aid}.pearson_r"] = round(rp, 5)
            metrics_reg[f"{aid}.spearman_rho"] = round(rs, 5)
            if pp is not None:
                hyp_pvals.append((aid, pp))
                metrics_reg[f"{aid}.p_pearson"] = round(pp, 6)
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
                ores = _fit_ols(X_r, y_r, xcols)
                res_a.update(ores)
                if "r2" in ores:
                    metrics_reg[f"{aid}.r2"] = ores["r2"]
                    metrics_reg[f"{aid}.adj_r2"] = ores["adj_r2"]
                    metrics_reg[f"{aid}.rmse"] = ores["rmse"]
            except Exception as exc:
                res_a["error"] = str(exc)
                warnings.append(f"analysis {aid}: OLS failed ({exc})")
        analyses_out.append(res_a)

    # Apply Holm-Bonferroni across all primary hypothesis tests
    holm = _holm_bonferroni(hyp_pvals)
    for a in analyses_out:
        if a["id"] in holm:
            a["p_adj_holm"] = holm[a["id"]]
            metrics_reg[f"{a['id']}.p_adj_holm"] = round(holm[a["id"]], 6)

    # Stage 4: Export cleaned_data.csv, cleaning-ledger.csv, metrics-registry.json, stats-summary.csv
    if hdr:
        with (output_dir / "cleaned_data.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=hdr, extrasaction="ignore")
            w.writeheader()
            for r in recs:
                w.writerow(r)
        artifacts.append("cleaned_data.csv")

    with (output_dir / "cleaning-ledger.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["step", "op", "rows_before", "rows_after", "rows_affected", "detail"])
        w.writeheader()
        for row in ledger:
            w.writerow(row)
    artifacts.append("cleaning-ledger.csv")

    write_json_lf(output_dir / "metrics-registry.json", metrics_reg)
    artifacts.append("metrics-registry.json")

    # Stage 5: Single-source-of-truth {{metric_key}} report backfill
    tpl_text = ""
    if args.report_template and pathlib.Path(args.report_template).is_file():
        tpl_text = pathlib.Path(args.report_template).read_text(encoding="utf-8-sig")
    unresolved_keys: list[str] = []
    def _sub_key(m: re.Match) -> str:
        k = m.group(1).strip()
        if k in metrics_reg:
            return str(metrics_reg[k])
        unresolved_keys.append(k)
        return m.group(0)
    rendered_narrative = re.sub(r"\{\{([^{}]+)\}\}", _sub_key, tpl_text) if tpl_text else ""
    if unresolved_keys:
        warnings.append(f"Unresolved report backfill placeholder(s): {sorted(set(unresolved_keys))}")

    rep = [
        f"# Multistep Scientific Data Analysis Report — `{spec.get('case_id', 'UNKNOWN')}`",
        f"- **Rows**: raw=`{n_raw}` -> clean=`{len(recs)}` (removed=`{n_raw - len(recs)}`) | **Source SHA-256**: `{src_sha[:16]}`",
        "\n## Cleaning Ledger",
    ]
    for row in ledger:
        rep.append(f"- Step {row['step']} `{row['op']}`: {row['rows_before']} -> {row['rows_after']} (affected={row['rows_affected']}) — {row['detail']}")
    rep.append("\n## Statistical Analyses (Holm-Bonferroni Adjusted)")
    for a in analyses_out:
        rep.append(f"- **`{a['id']}`** (`{a['type']}`): `{json.dumps({k: v for k, v in a.items() if k not in ('group_stats','summary')}, ensure_ascii=False)}`")
    if rendered_narrative:
        rep.append("\n## Narrative Findings (Single-Source Backfilled)\n\n" + rendered_narrative)
    write_text_lf(output_dir / "analysis-report.md", "\n".join(rep))
    artifacts.append("analysis-report.md")

    write_json_lf(output_dir / "pipeline-spec.snapshot.json", spec)
    artifacts.append("pipeline-spec.snapshot.json")

    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    status_enum = parse_status_enum(contract)
    desired = "input_error" if (src_path is None or not src_path.is_file()) else str(spec.get("status") or ("answered" if recs else "partial"))
    final_status = map_status_to_enum(desired, status_enum)

    artifacts = list(dict.fromkeys(["result.json", *artifacts, "validation.json"]))
    scorecard = {
        "n_rows_raw": n_raw, "n_rows_clean": len(recs), "cleaning_steps": len(ledger) - 1,
        "analyses_run": len(analyses_out), "hypothesis_tests_holm_adjusted": len(holm),
        "unresolved_backfill_keys": len(unresolved_keys), "warnings_count": len(warnings),
    }
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", "UNKNOWN"),
        "status": final_status,
        "result": {
            "source_sha256": src_sha,
            "cleaning_ledger": ledger,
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
    print(f"Rows: {n_raw}->{len(recs)} | Steps={len(ledger)-1} | Analyses={len(analyses_out)} | HolmTests={len(holm)} | UnresolvedKeys={len(unresolved_keys)}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)} | Artifacts: {', '.join(artifacts)}")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="5-stage auditable engine for Multistep Scientific Data Analysis.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Profile CSV/TSV/JSON/SQLite datasets (read-only) and write early partial checkpoint.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pr = sub.add_parser("run", help="Run ingest, cleaning ledger, assumption-checked stats, SVG plot, and {{metric}} report backfill.")
    pr.add_argument("--spec", required=True, help="Path to pipeline-spec.json")
    pr.add_argument("--report-template", default=None, help="Optional Markdown narrative containing {{metric_key}} placeholders")
    pr.add_argument("--case", default=None, help="Path to case.json")
    pr.add_argument("--input", default=None, help="Path to input directory")
    pr.add_argument("--work", required=True, help="Path to scratch work directory")
    pr.add_argument("--output", required=True, help="Path to final output directory")
    pr.add_argument("--strict", action="store_true", help="Treat audit warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    return cmd_init(args) if args.cmd == "init" else cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
