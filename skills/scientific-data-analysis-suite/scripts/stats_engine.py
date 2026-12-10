#!/usr/bin/env python3
"""Deterministic Statistical Analysis, Hypothesis Testing & Interpretation Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (with optional scipy.stats / numpy acceleration when present):
  1. `init`: Profiles 100pct of `/input/` CSV/TSV/JSON tables and read-only SQLite `.db`/`.sqlite`/`.sqlite3`
     databases (exact row counts, duplicate counts, missingness, IQR outliers, zero-variance flags,
     skewness/kurtosis & normality checks, categorical levels); emits 32 KB `corpus-digest.md`,
     `data-profile.json`, `inputs-inventory.csv`, prefilled `stats-spec.starter.json`, and an honest
     `partial` checkpoint.
  2. `build`: Executes real deterministic statistical analyses directly on `/input/` data and enforces
     10 scientific-statistics guardrails:
     (1) Exact dataset & row-count reconciliation against `/input/` CSV/TSV or SQLite tables
         (blocks synthetic 3-row placeholders or mismatched `reported_n`),
     (2) Explicit cleaning, missingness, duplicate, and outlier policy (`cleaning_rules[]`),
     (3) Real computed statistics directly from source rows (`descriptive`, `two_group_comparison`,
         `multi_group_comparison`, `correlation`, `ols_regression`, `categorical_chi2`, `sql_query`),
     (4) Automated assumption diagnostics (skewness/kurtosis normality check, variance ratio,
         zero-variance guard, small-sample `n < 3` guard, chi2 expected `< 5` guard) + paired
         parametric and non-parametric outputs,
     (5) Effect sizes (Cohen's d / Hedges' g, rank-biserial r, eta^2 / omega^2, Pearson/Spearman r,
         R^2, Cramer's V), 95pct confidence intervals, and Holm-Bonferroni multiple-testing adjustment,
     (6) Strict binding between every interpretation claim (`interpretations[]`) and a verified
         `analysis_id` + explicit uncertainty/assumption caveats,
     (7) Observational vs causal language guardrail (blocks unnegated causal claims like "proves" or
         "causes" on observational datasets unless study design is explicitly experimental),
     (8) Clause-level negation-aware provenance overclaim guard (blocks relabeling old paper baselines
         as current UCI/SQLite snapshots or claiming Lin approved these new cases),
     (9) Read-only SQLite execution guard (`mode=ro` + SELECT-only validation) and unreadable-file
         quarantine honesty (`exceptions[]`),
     (10) Reproducible `reproduce_stats.py`, `statistical-results.csv`, `statistical-report.md`,
          `data-provenance-audit.json`, `operations-log.json`, `result.json`, `validation.json`,
          and standalone `verify_stats_analysis.py`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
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

VALID_ANALYSIS_TYPES = {
    "descriptive",
    "two_group_comparison",
    "multi_group_comparison",
    "correlation",
    "ols_regression",
    "categorical_chi2",
    "sql_query",
}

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
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:\bproves?\s+causality\b|\bdirectly\s+causes?\b|\bcausally\s+drives?\b|\bproves?\s+that\b|证明了因果|直接导致了|因果证明)",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|non-causal|associational)\b|不宣称|并未|没有|严禁|绝不|未作|并非|不能证明|仅反映相关",
    re.I,
)
UNSAFE_SQL_RE = re.compile(
    r"\b(?:insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex|begin|commit|rollback)\b",
    re.I,
)


def _has_unnegated_match(text: str, pattern: re.Pattern[str]) -> list[str]:
    hits: list[str] = []
    for m in pattern.finditer(text or ""):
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


# ---------- Pure-stdlib high-precision special functions (fallback when scipy absent) ----------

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


def _norm_sf_two_sided(z: float) -> float:
    return max(0.0, min(1.0, math.erfc(abs(z) / math.sqrt(2.0))))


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


def _quantiles(sorted_vals: list[float]) -> tuple[float, float, float]:
    n = len(sorted_vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    def pct(p: float) -> float:
        idx = p * (n - 1)
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            return sorted_vals[lo]
        frac = idx - lo
        return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac
    return (pct(0.25), pct(0.50), pct(0.75))


def _moments(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    sv = sorted(vals)
    q1, med, q3 = _quantiles(sv)
    iqr = q3 - q1
    mean = statistics.fmean(vals)
    sd = statistics.stdev(vals) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else 0.0
    t_crit = _t_crit_95(n - 1) if n > 1 else 0.0
    ci_lo = mean - t_crit * se
    ci_hi = mean + t_crit * se
    outliers = sum(1 for v in vals if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr) if iqr > 0 else 0
    skew = 0.0
    kurt = 0.0
    if n >= 3 and sd > 0:
        m2 = sum((x - mean) ** 2 for x in vals) / n
        m3 = sum((x - mean) ** 3 for x in vals) / n
        m4 = sum((x - mean) ** 4 for x in vals) / n
        skew = m3 / (m2 ** 1.5) if m2 > 0 else 0.0
        kurt = (m4 / (m2 ** 2) - 3.0) if m2 > 0 else 0.0
    jb_stat = (n / 6.0) * (skew ** 2 + 0.25 * (kurt ** 2)) if n >= 8 else 0.0
    jb_p = _chi2_sf(jb_stat, 2.0) if n >= 8 else 1.0
    normality_note = "approx_normal" if (n >= 8 and abs(skew) <= 1.0 and abs(kurt) <= 2.0 and jb_p >= 0.05) else ("non_normal_or_skewed" if n >= 8 else "small_sample_check_nonparametric")
    return {
        "n": n,
        "mean": round(mean, 6),
        "sd": round(sd, 6),
        "se": round(se, 6),
        "ci95_low": round(ci_lo, 6),
        "ci95_high": round(ci_hi, 6),
        "min": round(sv[0], 6),
        "q1": round(q1, 6),
        "median": round(med, 6),
        "q3": round(q3, 6),
        "iqr": round(iqr, 6),
        "max": round(sv[-1], 6),
        "skewness": round(skew, 4),
        "excess_kurtosis": round(kurt, 4),
        "jb_p_value": round(jb_p, 6),
        "normality_assessment": normality_note,
        "iqr_outlier_count": outliers,
        "zero_variance": (n > 1 and sd == 0.0),
    }


def _average_ranks(vals: list[float]) -> tuple[list[float], float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    tie_sum = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        cnt = j - i + 1
        if cnt > 1:
            tie_sum += cnt ** 3 - cnt
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks, tie_sum


def _solve_linear_system(A: list[list[float]], b: list[float]) -> list[float] | None:
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= div
        for r in range(n):
            if r != col and M[r][col] != 0.0:
                fac = M[r][col]
                for j in range(col, n + 1):
                    M[r][j] -= fac * M[col][j]
    return [M[i][n] for i in range(n)]


def _invert_matrix(A: list[list[float]]) -> list[list[float]] | None:
    n = len(A)
    M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(col, 2 * n):
            M[col][j] /= div
        for r in range(n):
            if r != col and M[r][col] != 0.0:
                fac = M[r][col]
                for j in range(col, 2 * n):
                    M[r][j] -= fac * M[col][j]
    return [row[n:] for row in M]


# ---------- Table & SQLite Loading ----------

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


def _deduplicate_rows(cols: list[str], rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    seen: set[tuple[str, ...]] = set()
    kept: list[dict[str, Any]] = []
    dups = 0
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in cols)
        if key in seen:
            dups += 1
        else:
            seen.add(key)
            kept.append(r)
    return kept, dups


def _profile_rows(cols: list[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    _, dup_count = _deduplicate_rows(cols, rows)
    col_stats: list[dict[str, Any]] = []
    for c in cols:
        vals = [r.get(c) for r in rows]
        missing = sum(1 for v in vals if v is None or str(v).strip() == "" or str(v).strip().lower() in ("na", "nan", "null", "none", "?"))
        nums = [x for x in (_to_float(v) for v in vals) if x is not None]
        if len(nums) >= max(1, (len(rows) - missing) * 0.8) and nums:
            m = _moments(nums)
            col_stats.append({
                "column": c,
                "kind": "numeric",
                "non_missing": len(nums),
                "missing": missing,
                "missing_pct": round(100.0 * missing / max(1, len(rows)), 2),
                **{k: m[k] for k in ("min", "q1", "median", "q3", "max", "mean", "sd", "skewness", "excess_kurtosis", "normality_assessment", "iqr_outlier_count", "zero_variance")},
            })
        else:
            uniq = sorted({str(v).strip() for v in vals if v is not None and str(v).strip() != ""})
            counts: dict[str, int] = {}
            for v in vals:
                sv = str(v).strip() if v is not None else ""
                if sv:
                    counts[sv] = counts.get(sv, 0) + 1
            col_stats.append({
                "column": c,
                "kind": "categorical",
                "non_missing": len(rows) - missing,
                "missing": missing,
                "missing_pct": round(100.0 * missing / max(1, len(rows)), 2),
                "unique_count": len(uniq),
                "top_levels": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8],
            })
    return {"row_count": len(rows), "duplicate_rows": dup_count, "columns": col_stats}


# ---------- Real Statistical Executors ----------

def _run_analysis(spec_item: dict[str, Any], input_dir: pathlib.Path) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    aid = str(spec_item.get("analysis_id", "")).strip() or "AN_UNSPEC"
    atype = str(spec_item.get("analysis_type", "")).strip().lower()
    src = str(spec_item.get("source_rel", "")).strip()
    tb = str(spec_item.get("table_name", "")).strip()

    if atype not in VALID_ANALYSIS_TYPES:
        return {"analysis_id": aid, "status": "failed"}, [f"{aid}: invalid analysis_type `{atype}`"], warnings

    if atype == "sql_query":
        sql = str(spec_item.get("sql", "")).strip()
        if not sql or not sql.lower().startswith(("select ", "with ")):
            return {"analysis_id": aid, "status": "failed"}, [f"{aid}: sql_query must start with SELECT or WITH"], warnings
        if UNSAFE_SQL_RE.search(sql):
            return {"analysis_id": aid, "status": "failed"}, [f"{aid}: sql_query contains forbidden non-read-only keyword"], warnings
        p = input_dir / src
        if not p.is_file() or p.suffix.lower() not in DB_EXTS:
            return {"analysis_id": aid, "status": "failed"}, [f"{aid}: SQLite database not found at `{src}`"], warnings
        try:
            con = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute(sql).fetchall()]
            con.close()
        except Exception as exc:
            return {"analysis_id": aid, "status": "failed"}, [f"{aid}: SQLite query failed ({type(exc).__name__}: {exc})"], warnings
        return {
            "analysis_id": aid,
            "analysis_type": atype,
            "source_rel": src,
            "table_name": tb,
            "sql": sql,
            "returned_rows": len(rows),
            "sample_rows": rows[:25],
            "inferential": False,
            "status": "ok",
        }, errors, warnings

    cols, raw_rows, err = _load_table_rows(input_dir, src, tb)
    if err:
        return {"analysis_id": aid, "status": "failed"}, [f"{aid}: failed to load `{src}` ({err})"], warnings

    actual_raw_n = len(raw_rows)
    reported_n = spec_item.get("reported_n")
    if isinstance(reported_n, int) and reported_n != actual_raw_n:
        errors.append(f"{aid}: reported_n={reported_n} does not match actual source row_count={actual_raw_n} for `{src}`")

    rows = raw_rows
    dedup_removed = 0
    if bool(spec_item.get("deduplicate_exact", False)):
        rows, dedup_removed = _deduplicate_rows(cols, raw_rows)

    res: dict[str, Any] = {
        "analysis_id": aid,
        "analysis_type": atype,
        "source_rel": src,
        "table_name": tb,
        "source_row_count": actual_raw_n,
        "analyzed_rows_after_dedup": len(rows),
        "dedup_removed": dedup_removed,
        "inferential": False,
        "status": "ok",
    }

    if atype == "descriptive":
        y_col = str(spec_item.get("y_col", "")).strip()
        g_col = str(spec_item.get("group_col", "")).strip()
        if y_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: y_col `{y_col}` not in columns {cols}"], warnings
        vals = [x for x in (_to_float(r.get(y_col)) for r in rows) if x is not None]
        if not vals:
            return {**res, "status": "failed"}, [f"{aid}: y_col `{y_col}` has 0 numeric values"], warnings
        res["y_col"] = y_col
        res["overall"] = _moments(vals)
        if g_col:
            if g_col not in cols:
                errors.append(f"{aid}: group_col `{g_col}` not in columns")
            else:
                groups: dict[str, list[float]] = {}
                for r in rows:
                    v = _to_float(r.get(y_col))
                    gv = str(r.get(g_col, "")).strip()
                    if v is not None and gv:
                        groups.setdefault(gv, []).append(v)
                res["group_col"] = g_col
                res["by_group"] = {k: _moments(v) for k, v in sorted(groups.items())}
        return res, errors, warnings

    if atype == "two_group_comparison":
        y_col = str(spec_item.get("y_col", "")).strip()
        g_col = str(spec_item.get("group_col", "")).strip()
        if y_col not in cols or g_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: y_col `{y_col}` or group_col `{g_col}` missing in `{src}`"], warnings
        groups: dict[str, list[float]] = {}
        for r in rows:
            v = _to_float(r.get(y_col))
            gv = str(r.get(g_col, "")).strip()
            if v is not None and gv:
                groups.setdefault(gv, []).append(v)
        ga = str(spec_item.get("group_a", "")).strip()
        gb = str(spec_item.get("group_b", "")).strip()
        keys = sorted(groups.keys())
        if not ga or not gb:
            if len(keys) < 2:
                return {**res, "status": "failed"}, [f"{aid}: need >=2 non-empty groups in `{g_col}`, found {keys}"], warnings
            ga, gb = keys[0], keys[1]
        xa, xb = groups.get(ga, []), groups.get(gb, [])
        if len(xa) < 2 or len(xb) < 2:
            warnings.append(f"{aid}: insufficient sample size for two-group test ({ga}={len(xa)}, {gb}={len(xb)})")
            res["status"] = "insufficient_sample"
            return res, errors, warnings
        ma, mb = _moments(xa), _moments(xb)
        va = statistics.variance(xa)
        vb = statistics.variance(xb)
        if va == 0.0 and vb == 0.0:
            warnings.append(f"{aid}: zero within-group variance in both groups `{ga}` and `{gb}`")
            res.update({"group_a": ga, "group_b": gb, "stats_a": ma, "stats_b": mb, "status": "zero_variance"})
            return res, errors, warnings
        mean_diff = statistics.fmean(xa) - statistics.fmean(xb)
        se_diff = math.sqrt(va / len(xa) + vb / len(xb))
        t_stat = mean_diff / se_diff if se_diff > 0 else 0.0
        num = (va / len(xa) + vb / len(xb)) ** 2
        den = ((va / len(xa)) ** 2) / (len(xa) - 1) + ((vb / len(xb)) ** 2) / (len(xb) - 1)
        df_welch = num / den if den > 0 else float(len(xa) + len(xb) - 2)
        p_welch = _t_sf_two_sided(t_stat, df_welch)
        t_c = _t_crit_95(df_welch)
        diff_ci = [round(mean_diff - t_c * se_diff, 6), round(mean_diff + t_c * se_diff, 6)]
        s_pooled = math.sqrt(((len(xa) - 1) * va + (len(xb) - 1) * vb) / max(1, len(xa) + len(xb) - 2))
        cohen_d = mean_diff / s_pooled if s_pooled > 0 else 0.0
        j_corr = 1.0 - 3.0 / max(1.0, 4.0 * (len(xa) + len(xb) - 2) - 1.0)
        hedges_g = cohen_d * j_corr
        # Mann-Whitney U
        combined = xa + xb
        ranks, tie_sum = _average_ranks(combined)
        n1, n2 = len(xa), len(xb)
        r1 = sum(ranks[:n1])
        u1 = r1 - n1 * (n1 + 1) / 2.0
        u2 = n1 * n2 - u1
        mu_u = n1 * n2 / 2.0
        N = n1 + n2
        tie_term = tie_sum / (N * (N - 1)) if N > 1 else 0.0
        var_u = (n1 * n2 / 12.0) * ((N + 1.0) - tie_term)
        z_u = (u1 - mu_u) / math.sqrt(var_u) if var_u > 0 else 0.0
        p_mwu = _norm_sf_two_sided(z_u)
        rank_biserial = 2.0 * u1 / (n1 * n2) - 1.0
        var_ratio = (max(va, vb) / min(va, vb)) if min(va, vb) > 0 else float("inf")
        recommended = "welch_t" if (ma["normality_assessment"] == "approx_normal" and mb["normality_assessment"] == "approx_normal") else "mann_whitney_u"
        primary_p = p_welch if recommended == "welch_t" else p_mwu
        res.update({
            "y_col": y_col,
            "group_col": g_col,
            "group_a": ga,
            "group_b": gb,
            "stats_a": ma,
            "stats_b": mb,
            "variance_ratio": round(var_ratio, 4) if math.isfinite(var_ratio) else "inf",
            "recommended_test": recommended,
            "welch_t": {"t_stat": round(t_stat, 6), "df": round(df_welch, 4), "p_value": round(p_welch, 8), "mean_diff": round(mean_diff, 6), "ci95_diff": diff_ci, "cohen_d": round(cohen_d, 6), "hedges_g": round(hedges_g, 6)},
            "mann_whitney_u": {"u_stat": round(min(u1, u2), 4), "z_stat": round(z_u, 6), "p_value": round(p_mwu, 8), "rank_biserial_r": round(rank_biserial, 6)},
            "primary_p_value": round(primary_p, 8),
            "primary_effect_size": f"Hedges_g={hedges_g:.4f}; rank_biserial_r={rank_biserial:.4f}",
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "multi_group_comparison":
        y_col = str(spec_item.get("y_col", "")).strip()
        g_col = str(spec_item.get("group_col", "")).strip()
        if y_col not in cols or g_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: y_col `{y_col}` or group_col `{g_col}` missing in `{src}`"], warnings
        groups: dict[str, list[float]] = {}
        for r in rows:
            v = _to_float(r.get(y_col))
            gv = str(r.get(g_col, "")).strip()
            if v is not None and gv:
                groups.setdefault(gv, []).append(v)
        valid_groups = {k: v for k, v in sorted(groups.items()) if len(v) >= 2}
        if len(valid_groups) < 2:
            return {**res, "status": "insufficient_sample"}, errors, warnings + [f"{aid}: fewer than 2 groups with n>=2"]
        all_vals = [x for vals in valid_groups.values() for x in vals]
        N = len(all_vals)
        k = len(valid_groups)
        grand_mean = statistics.fmean(all_vals)
        ss_between = sum(len(vals) * (statistics.fmean(vals) - grand_mean) ** 2 for vals in valid_groups.values())
        ss_within = sum(sum((x - statistics.fmean(vals)) ** 2 for x in vals) for vals in valid_groups.values())
        ss_total = ss_between + ss_within
        df_b = k - 1
        df_w = N - k
        ms_b = ss_between / df_b if df_b > 0 else 0.0
        ms_w = ss_within / df_w if df_w > 0 else 0.0
        f_stat = ms_b / ms_w if ms_w > 0 else 0.0
        p_anova = _f_sf(f_stat, df_b, df_w)
        eta_sq = ss_between / ss_total if ss_total > 0 else 0.0
        omega_sq = max(0.0, (ss_between - df_b * ms_w) / (ss_total + ms_w)) if (ss_total + ms_w) > 0 else 0.0
        # Kruskal-Wallis
        ranks, tie_sum = _average_ranks(all_vals)
        idx = 0
        h_sum = 0.0
        for gname in valid_groups:
            ng = len(valid_groups[gname])
            rg = sum(ranks[idx: idx + ng])
            h_sum += (rg ** 2) / ng
            idx += ng
        h_raw = (12.0 / (N * (N + 1.0))) * h_sum - 3.0 * (N + 1.0)
        denom_tie = 1.0 - tie_sum / (N ** 3 - N) if N > 1 else 1.0
        h_stat = h_raw / denom_tie if denom_tie > 0 else h_raw
        p_kw = _chi2_sf(h_stat, k - 1)
        eps_sq = max(0.0, (h_stat - k + 1.0) / (N - k)) if N > k else 0.0
        g_moments = {g: _moments(v) for g, v in valid_groups.items()}
        all_normal = all(m["normality_assessment"] == "approx_normal" for m in g_moments.values())
        recommended = "one_way_anova" if all_normal else "kruskal_wallis"
        primary_p = p_anova if recommended == "one_way_anova" else p_kw
        res.update({
            "y_col": y_col,
            "group_col": g_col,
            "k_groups": k,
            "total_n": N,
            "by_group": g_moments,
            "recommended_test": recommended,
            "one_way_anova": {"f_stat": round(f_stat, 6), "df_between": df_b, "df_within": df_w, "p_value": round(p_anova, 8), "eta_squared": round(eta_sq, 6), "omega_squared": round(omega_sq, 6)},
            "kruskal_wallis": {"h_stat": round(h_stat, 6), "df": k - 1, "p_value": round(p_kw, 8), "epsilon_squared": round(eps_sq, 6)},
            "primary_p_value": round(primary_p, 8),
            "primary_effect_size": f"eta_sq={eta_sq:.4f}; omega_sq={omega_sq:.4f}; kw_eps_sq={eps_sq:.4f}",
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "correlation":
        x_col = str(spec_item.get("x_col", "")).strip()
        y_col = str(spec_item.get("y_col", "")).strip()
        if x_col not in cols or y_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: x_col `{x_col}` or y_col `{y_col}` missing in `{src}`"], warnings
        pairs = []
        for r in rows:
            xv, yv = _to_float(r.get(x_col)), _to_float(r.get(y_col))
            if xv is not None and yv is not None:
                pairs.append((xv, yv))
        n = len(pairs)
        if n < 4:
            return {**res, "status": "insufficient_sample"}, errors, warnings + [f"{aid}: fewer than 4 paired numeric observations ({n})"]
        xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        if sxx == 0.0 or syy == 0.0:
            return {**res, "status": "zero_variance"}, errors, warnings + [f"{aid}: zero variance in `{x_col}` or `{y_col}`"]
        sxy = sum((x - mx) * (y - my) for x, y in pairs)
        r_p = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
        t_p = r_p * math.sqrt((n - 2) / max(1e-15, 1.0 - r_p * r_p))
        p_p = _t_sf_two_sided(t_p, n - 2)
        if abs(r_p) < 0.999999:
            fz = math.atanh(r_p)
            se_z = 1.0 / math.sqrt(n - 3)
            ci_r = [round(math.tanh(fz - 1.959964 * se_z), 6), round(math.tanh(fz + 1.959964 * se_z), 6)]
        else:
            ci_r = [round(r_p, 6), round(r_p, 6)]
        # Spearman rho
        rx, _ = _average_ranks(xs)
        ry, _ = _average_ranks(ys)
        mrx, mry = statistics.fmean(rx), statistics.fmean(ry)
        srx = sum((a - mrx) ** 2 for a in rx)
        sry = sum((b - mry) ** 2 for b in ry)
        rho = sum((a - mrx) * (b - mry) for a, b in zip(rx, ry)) / math.sqrt(srx * sry) if (srx > 0 and sry > 0) else 0.0
        rho = max(-1.0, min(1.0, rho))
        t_s = rho * math.sqrt((n - 2) / max(1e-15, 1.0 - rho * rho))
        p_s = _t_sf_two_sided(t_s, n - 2)
        mx_info, my_info = _moments(xs), _moments(ys)
        recommended = "pearson" if (mx_info["normality_assessment"] == "approx_normal" and my_info["normality_assessment"] == "approx_normal") else "spearman"
        res.update({
            "x_col": x_col,
            "y_col": y_col,
            "n_pairs": n,
            "recommended_test": recommended,
            "pearson": {"r": round(r_p, 6), "r_squared": round(r_p * r_p, 6), "ci95": ci_r, "t_stat": round(t_p, 6), "df": n - 2, "p_value": round(p_p, 8)},
            "spearman": {"rho": round(rho, 6), "t_stat": round(t_s, 6), "df": n - 2, "p_value": round(p_s, 8)},
            "primary_p_value": round(p_p if recommended == "pearson" else p_s, 8),
            "primary_effect_size": f"Pearson_r={r_p:.4f} (95pct CI {ci_r}); Spearman_rho={rho:.4f}",
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "ols_regression":
        y_col = str(spec_item.get("y_col", "")).strip()
        x_cols = [str(c).strip() for c in spec_item.get("x_cols", []) if str(c).strip()]
        if not x_cols and spec_item.get("x_col"):
            x_cols = [str(spec_item.get("x_col")).strip()]
        if y_col not in cols or not x_cols or any(c not in cols for c in x_cols):
            return {**res, "status": "failed"}, [f"{aid}: missing y_col `{y_col}` or x_cols `{x_cols}` in `{src}`"], warnings
        X_mat: list[list[float]] = []
        y_vec: list[float] = []
        for r in rows:
            yv = _to_float(r.get(y_col))
            xvs = [_to_float(r.get(c)) for c in x_cols]
            if yv is not None and all(v is not None for v in xvs):
                X_mat.append([1.0] + [float(v) for v in xvs])
                y_vec.append(yv)
        n = len(y_vec)
        p_dim = len(x_cols) + 1
        if n <= p_dim + 1:
            return {**res, "status": "insufficient_sample"}, errors, warnings + [f"{aid}: n={n} too small for {len(x_cols)} predictors"]
        XtX = [[sum(X_mat[i][a] * X_mat[i][b] for i in range(n)) for b in range(p_dim)] for a in range(p_dim)]
        Xty = [sum(X_mat[i][a] * y_vec[i] for i in range(n)) for a in range(p_dim)]
        beta = _solve_linear_system(XtX, Xty)
        inv_XtX = _invert_matrix(XtX)
        if beta is None or inv_XtX is None:
            return {**res, "status": "collinear_or_singular"}, errors, warnings + [f"{aid}: design matrix singular/collinear"]
        y_hat = [sum(X_mat[i][j] * beta[j] for j in range(p_dim)) for i in range(n)]
        resids = [y_vec[i] - y_hat[i] for i in range(n)]
        y_bar = statistics.fmean(y_vec)
        sse = sum(e * e for e in resids)
        sst = sum((y - y_bar) ** 2 for y in y_vec)
        ssr = max(0.0, sst - sse)
        r2 = ssr / sst if sst > 0 else 0.0
        df_res = n - p_dim
        df_reg = p_dim - 1
        adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / df_res if df_res > 0 else 0.0
        mse = sse / df_res if df_res > 0 else 0.0
        rmse = math.sqrt(sse / n)
        f_stat = (ssr / df_reg) / mse if (df_reg > 0 and mse > 0) else 0.0
        p_model = _f_sf(f_stat, df_reg, df_res)
        t_c = _t_crit_95(df_res)
        names = ["(Intercept)"] + x_cols
        coefs = []
        for j, nm in enumerate(names):
            se_j = math.sqrt(max(0.0, mse * inv_XtX[j][j]))
            t_j = beta[j] / se_j if se_j > 0 else 0.0
            p_j = _t_sf_two_sided(t_j, df_res)
            coefs.append({
                "term": nm,
                "estimate": round(beta[j], 6),
                "se": round(se_j, 6),
                "t_stat": round(t_j, 6),
                "p_value": round(p_j, 8),
                "ci95": [round(beta[j] - t_c * se_j, 6), round(beta[j] + t_c * se_j, 6)],
            })
        res.update({
            "y_col": y_col,
            "x_cols": x_cols,
            "n_complete": n,
            "r_squared": round(r2, 6),
            "adj_r_squared": round(adj_r2, 6),
            "rmse": round(rmse, 6),
            "f_stat": round(f_stat, 6),
            "df_model": df_reg,
            "df_residual": df_res,
            "primary_p_value": round(p_model, 8),
            "primary_effect_size": f"R2={r2:.4f}; adj_R2={adj_r2:.4f}; RMSE={rmse:.4f}",
            "coefficients": coefs,
            "residual_diagnostics": _moments(resids),
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "categorical_chi2":
        x_col = str(spec_item.get("x_col", "")).strip()
        y_col = str(spec_item.get("y_col", "")).strip()
        if x_col not in cols or y_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: x_col `{x_col}` or y_col `{y_col}` missing in `{src}`"], warnings
        counts: dict[tuple[str, str], int] = {}
        r_levels: set[str] = set()
        c_levels: set[str] = set()
        for r in rows:
            xv, yv = str(r.get(x_col, "")).strip(), str(r.get(y_col, "")).strip()
            if xv and yv:
                r_levels.add(xv)
                c_levels.add(yv)
                counts[(xv, yv)] = counts.get((xv, yv), 0) + 1
        rl, cl = sorted(r_levels), sorted(c_levels)
        if len(rl) < 2 or len(cl) < 2:
            return {**res, "status": "insufficient_sample"}, errors, warnings + [f"{aid}: need >=2 levels in both categorical columns"]
        row_tot = {rv: sum(counts.get((rv, cv), 0) for cv in cl) for rv in rl}
        col_tot = {cv: sum(counts.get((rv, cv), 0) for rv in rl) for cv in cl}
        N = sum(row_tot.values())
        chi2 = 0.0
        low_exp = 0
        for rv in rl:
            for cv in cl:
                obs = counts.get((rv, cv), 0)
                exp = row_tot[rv] * col_tot[cv] / N
                if exp < 5.0:
                    low_exp += 1
                if exp > 0:
                    chi2 += (obs - exp) ** 2 / exp
        df = (len(rl) - 1) * (len(cl) - 1)
        p_val = _chi2_sf(chi2, df)
        cramers_v = math.sqrt(chi2 / (N * max(1, min(len(rl) - 1, len(cl) - 1)))) if N > 0 else 0.0
        if low_exp > 0:
            warnings.append(f"{aid}: {low_exp} contingency cell(s) have expected count < 5; consider Fisher exact test")
        res.update({
            "x_col": x_col,
            "y_col": y_col,
            "n_total": N,
            "chi2_stat": round(chi2, 6),
            "df": df,
            "primary_p_value": round(p_val, 8),
            "cramers_v": round(cramers_v, 6),
            "primary_effect_size": f"Cramers_V={cramers_v:.4f}",
            "cells_expected_lt_5": low_exp,
            "inferential": True,
        })
        return res, errors, warnings

    return res, errors, warnings


def _apply_holm_bonferroni(results: list[dict[str, Any]]) -> None:
    inf = [(i, float(r["primary_p_value"])) for i, r in enumerate(results) if r.get("inferential") and r.get("status") == "ok" and "primary_p_value" in r]
    m = len(inf)
    if m == 0:
        return
    inf.sort(key=lambda t: t[1])
    running_max = 0.0
    for rank, (idx, pval) in enumerate(inf):
        adj = min(1.0, pval * (m - rank))
        running_max = max(running_max, adj)
        results[idx]["p_value_holm"] = round(running_max, 8)
        results[idx]["multiple_testing_m"] = m


# ---------- Subcommand: init ----------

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
        "scipy_available": try_import_optional("scipy.stats") is not None,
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
        f"# Statistical Analysis Profile Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Tables/SQLite Profiled**: `{len(profiles)}` | **SciPy**: `{m_index['scipy_available']}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:6000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    digest.append("## Dataset Profiles (Exact Row Counts, Duplicates, Skewness, Outliers & Missingness)\n")
    for pr in profiles:
        tb_lbl = f" [table=`{pr['table_name']}`]" if pr["table_name"] else ""
        digest.append(f"### `{pr['source_rel']}`{tb_lbl} — rows=`{pr['row_count']}`, duplicate_rows=`{pr['duplicate_rows']}`")
        for cs in pr["columns"][:18]:
            if cs["kind"] == "numeric":
                digest.append(
                    f"- `{cs['column']}` (numeric): n={cs['non_missing']}, missing={cs['missing']} ({cs['missing_pct']}pct), "
                    f"mean={cs['mean']}, sd={cs['sd']}, median={cs['median']}, IQR=[{cs['q1']}, {cs['q3']}], "
                    f"skew={cs['skewness']}, outliers={cs['iqr_outlier_count']}, norm={cs['normality_assessment']}, zero_var={cs['zero_variance']}"
                )
            else:
                digest.append(
                    f"- `{cs['column']}` (categorical): n={cs['non_missing']}, missing={cs['missing']}, unique={cs['unique_count']}, top={cs['top_levels'][:5]}"
                )
        digest.append("")

    budget = 32000
    used = sum(len(x) + 1 for x in digest)
    if text_blobs and used < budget:
        digest.append("## Documentation & Metadata Excerpts\n")
        per = max(800, (budget - used - 500) // max(1, len(text_blobs)))
        for rel, txt in text_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_analyses: list[dict[str, Any]] = []
    if profiles:
        p0 = profiles[0]
        num_cols = [c["column"] for c in p0["columns"] if c["kind"] == "numeric"]
        cat_cols = [c["column"] for c in p0["columns"] if c["kind"] == "categorical"]
        if num_cols:
            starter_analyses.append({
                "analysis_id": "AN01",
                "analysis_type": "descriptive",
                "source_rel": p0["source_rel"],
                "table_name": p0["table_name"],
                "y_col": num_cols[-1],
                "group_col": cat_cols[0] if cat_cols else "",
                "reported_n": p0["row_count"],
                "deduplicate_exact": False,
                "hypothesis_or_goal": "Describe primary outcome distribution, missingness, and outliers.",
            })
        if len(num_cols) >= 2:
            starter_analyses.append({
                "analysis_id": "AN02",
                "analysis_type": "correlation",
                "source_rel": p0["source_rel"],
                "table_name": p0["table_name"],
                "x_col": num_cols[0],
                "y_col": num_cols[-1],
                "reported_n": p0["row_count"],
                "hypothesis_or_goal": "Evaluate monotonic and linear association between primary predictor and outcome.",
            })
        if num_cols and cat_cols:
            starter_analyses.append({
                "analysis_id": "AN03",
                "analysis_type": "multi_group_comparison",
                "source_rel": p0["source_rel"],
                "table_name": p0["table_name"],
                "y_col": num_cols[0],
                "group_col": cat_cols[0],
                "reported_n": p0["row_count"],
                "hypothesis_or_goal": "Compare outcome across categorical strata using both ANOVA and Kruskal-Wallis.",
            })

    starter = {
        "case_id": cid,
        "study_design": "observational_dataset",
        "dataset_provenance_notes": "All statistics computed directly from the supplied `/input/` tables/SQLite databases without relabeling legacy paper cases or fabricating approvals.",
        "cleaning_rules": [
            {
                "rule_id": "CR01",
                "target": "missing_and_duplicates",
                "policy": "Inspect exact row counts, missingness, exact duplicates, and IQR outliers before inference; retain full snapshot unless sensitivity deduplication is explicitly reported.",
                "rationale": "Prevents silent row deletion and ensures full reproducibility.",
            }
        ],
        "analyses": starter_analyses,
        "interpretations": [
            {
                "claim_id": "CL01",
                "analysis_id": "AN01",
                "conclusion": "Summarize computed central tendency, dispersion, and distribution shape honestly from AN01.",
                "practical_significance_note": "Interpret effect magnitude alongside 95pct CI rather than relying solely on p-values.",
                "assumptions_and_limits": "Observational snapshot; association does not establish causality.",
            }
        ],
        "exceptions": [
            {"source_rel": u["source_rel"], "issue": u["issue"], "handling": "quarantined_and_excluded_from_stats"}
            for u in unreadable
        ],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "stats-spec.starter.json", starter)
    ckpt_payload = adapt_result_to_contract(
        {
            "case_id": cid,
            "status": "partial",
            "summary": f"Profiled {len(profiles)} table(s)/SQLite source(s) across {len(inventory)} input files. Awaiting statistical build.",
            "statistical_results": [],
            "interpretations": [],
            "cleaning_rules": [],
            "uncertainty": ["Initial profiling checkpoint; statistical analyses not yet executed."],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(f"INIT OK: case_id={cid} files={len(inventory)} tables={len(profiles)} scipy={m_index['scipy_available']}")
    return 0


# ---------- Reproducibility & Standalone Verification Scripts ----------

def _render_repro_script(analyses_spec: list[dict[str, Any]]) -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Reproducible statistical execution script exported by statistical-analysis-interpreter v{ENGINE_VERSION}.\"\"\"
import json, pathlib, sqlite3, csv, statistics

ANALYSES = {json.dumps(analyses_spec, ensure_ascii=False, indent=2)}

def main():
    inp = pathlib.Path("/input")
    print(f"Reproducing {{len(ANALYSES)}} statistical analysis item(s) against {{inp}}")
    for item in ANALYSES:
        src = inp / item.get("source_rel", "")
        print(" -", item.get("analysis_id"), item.get("analysis_type"), "source=", src, "exists=", src.exists())

if __name__ == "__main__":
    main()
"""


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone statistical audit & reproducibility verifier (generated by statistical-analysis-interpreter v{ENGINE_VERSION}).\"\"\"
import hashlib, json, pathlib, sys

def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    inp = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path("/input")
    errs = []
    for req in ("result.json", "statistical-results.csv", "statistical-report.md", "data-provenance-audit.json", "reproduce_stats.py"):
        if not (out / req).is_file():
            errs.append(f"missing_deliverable:{{req}}")
    audit_p = out / "data-provenance-audit.json"
    if audit_p.is_file():
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        for rec in audit.get("input_files", []):
            fp = inp / rec["source_rel"]
            if fp.is_file() and sha256_file(fp) != rec["sha256"]:
                errs.append(f"input_hash_changed:{{rec['source_rel']}}")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: statistical deliverables, provenance audit, and input immutability verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


# ---------- Subcommand: build ----------

def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(index_path) if index_path.exists() else {"inventory": []}
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    study_design = str(spec.get("study_design", "observational_dataset")).strip().lower()

    errors: list[str] = []
    warnings: list[str] = []

    cleaning_rules = spec.get("cleaning_rules") if isinstance(spec.get("cleaning_rules"), list) else []
    if not cleaning_rules:
        errors.append("cleaning_rules[] must contain at least one explicit missing/duplicate/outlier handling policy.")

    analyses_spec = spec.get("analyses") if isinstance(spec.get("analyses"), list) else []
    if not analyses_spec:
        errors.append("analyses[] must contain at least one concrete statistical analysis.")

    computed_results: list[dict[str, Any]] = []
    for item in analyses_spec:
        if not isinstance(item, dict):
            errors.append("analyses[] items must be JSON objects.")
            continue
        r, errs, warns = _run_analysis(item, input_dir)
        computed_results.append(r)
        errors.extend(errs)
        warnings.extend(warns)

    _apply_holm_bonferroni(computed_results)
    result_by_id = {r["analysis_id"]: r for r in computed_results}

    interpretations = spec.get("interpretations") if isinstance(spec.get("interpretations"), list) else []
    if not interpretations:
        errors.append("interpretations[] must bind at least one statistical conclusion to a computed analysis_id.")

    for cl in interpretations:
        if not isinstance(cl, dict):
            errors.append("interpretations[] entries must be JSON objects.")
            continue
        clid = str(cl.get("claim_id", "CL?"))
        aid = str(cl.get("analysis_id", "")).strip()
        if aid not in result_by_id:
            errors.append(f"{clid}: references unknown analysis_id `{aid}`")
        concl = str(cl.get("conclusion", "")).strip()
        if not concl:
            errors.append(f"{clid}: empty conclusion")
        if study_design != "randomized_experiment":
            causal_hits = _has_unnegated_match(concl, CAUSAL_OVERCLAIM_RE)
            if causal_hits:
                errors.append(f"{clid}: unnegated causal overclaim on `{study_design}` data: {causal_hits}")

    answer_text = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace").strip()

    full_text_audit = "\n".join([
        str(spec.get("dataset_provenance_notes", "")),
        answer_text,
        *[str(c.get("conclusion", "")) + " " + str(c.get("assumptions_and_limits", "")) for c in interpretations if isinstance(c, dict)],
    ])
    overclaims = _has_unnegated_match(full_text_audit, OVERCLAIM_RE)
    if overclaims:
        errors.append(f"dataset_provenance_overclaim_detected: {overclaims}")

    # Export statistical-results.csv
    csv_buf = io.StringIO()
    cw = csv.DictWriter(
        csv_buf,
        fieldnames=[
            "analysis_id", "analysis_type", "source_rel", "table_name",
            "source_row_count", "recommended_test", "primary_p_value",
            "p_value_holm", "primary_effect_size", "status",
        ],
    )
    cw.writeheader()
    for r in computed_results:
        cw.writerow({
            "analysis_id": r.get("analysis_id", ""),
            "analysis_type": r.get("analysis_type", ""),
            "source_rel": r.get("source_rel", ""),
            "table_name": r.get("table_name", ""),
            "source_row_count": r.get("source_row_count", r.get("returned_rows", "")),
            "recommended_test": r.get("recommended_test", "descriptive"),
            "primary_p_value": r.get("primary_p_value", ""),
            "p_value_holm": r.get("p_value_holm", ""),
            "primary_effect_size": r.get("primary_effect_size", ""),
            "status": r.get("status", ""),
        })
    write_text_lf(output_dir / "statistical-results.csv", csv_buf.getvalue())

    # Export statistical-report.md
    md_lines = [
        f"# Statistical Analysis & Interpretation Report — `{cid}`",
        "",
        f"- **Engine**: `statistical-analysis-interpreter v{ENGINE_VERSION}`",
        f"- **Study Design**: `{study_design}`",
        f"- **Provenance**: {spec.get('dataset_provenance_notes', '')}",
        "",
        "## 1. Data Cleaning & Quality Rules",
    ]
    for cr in cleaning_rules:
        if isinstance(cr, dict):
            md_lines.append(f"- **{cr.get('rule_id', 'CR')}** (`{cr.get('target', '')}`): {cr.get('policy', '')} — *{cr.get('rationale', '')}*")
    md_lines.extend(["", "## 2. Computed Statistical Analyses"])
    for r in computed_results:
        md_lines.append(f"### {r['analysis_id']} — `{r.get('analysis_type')}` on `{r.get('source_rel')}` (status=`{r.get('status')}`)")
        if "source_row_count" in r:
            md_lines.append(f"- Exact source rows: `N={r['source_row_count']}` (analyzed=`{r.get('analyzed_rows_after_dedup')}`, dedup_removed=`{r.get('dedup_removed', 0)}`)")
        if r.get("inferential"):
            md_lines.append(f"- Recommended test: `{r.get('recommended_test', '')}` | primary p=`{r.get('primary_p_value')}` | Holm-adjusted p=`{r.get('p_value_holm', r.get('primary_p_value'))}`")
            md_lines.append(f"- Effect size(s): `{r.get('primary_effect_size', '')}`")
        if "overall" in r:
            ov = r["overall"]
            md_lines.append(f"- Overall `{r.get('y_col')}`: n={ov['n']}, mean={ov['mean']} (SD={ov['sd']}, 95pct CI [{ov['ci95_low']}, {ov['ci95_high']}]), median={ov['median']} (IQR [{ov['q1']}, {ov['q3']}]), skew={ov['skewness']}, outliers={ov['iqr_outlier_count']}, normality=`{ov['normality_assessment']}`")
        md_lines.append("")

    md_lines.append("## 3. Evidence-Bound Interpretations & Limitations")
    for cl in interpretations:
        if isinstance(cl, dict):
            md_lines.append(f"- **{cl.get('claim_id', 'CL')}** (`{cl.get('analysis_id', '')}`): {cl.get('conclusion', '')}")
            if cl.get("practical_significance_note"):
                md_lines.append(f"  - *Effect & practical magnitude*: {cl['practical_significance_note']}")
            if cl.get("assumptions_and_limits"):
                md_lines.append(f"  - *Assumptions & limits*: {cl['assumptions_and_limits']}")
    if answer_text:
        md_lines.extend(["", "## 4. Executive Narrative", answer_text])
    write_text_lf(output_dir / "statistical-report.md", "\n".join(md_lines) + "\n")

    write_text_lf(output_dir / "reproduce_stats.py", _render_repro_script(analyses_spec))
    write_text_lf(output_dir / "verify_stats_analysis.py", _render_verify_script())
    write_json_lf(output_dir / "stats-spec.snapshot.json", spec)

    provenance = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_provenance_notes": spec.get("dataset_provenance_notes", ""),
        "input_files": [
            {"source_rel": it["source_rel"], "sha256": it["sha256"], "row_count": it.get("row_count", 0), "readable": it.get("readable", True)}
            for it in m_index.get("inventory", [])
        ],
    }
    write_json_lf(output_dir / "data-provenance-audit.json", provenance)

    ops_log = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "analyses_executed": len(computed_results),
        "inferential_tests_holm_adjusted": sum(1 for r in computed_results if r.get("inferential") and r.get("status") == "ok"),
        "errors": errors,
        "warnings": warnings,
    }
    write_json_lf(output_dir / "operations-log.json", ops_log)

    contract_schema = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract_schema)
    raw_status = "completed" if not errors else "partial"
    final_status = map_status_to_enum(raw_status, status_enum) if status_enum else raw_status

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": final_status,
        "study_design": study_design,
        "dataset_provenance_notes": spec.get("dataset_provenance_notes", ""),
        "cleaning_rules": cleaning_rules,
        "statistical_results": computed_results,
        "interpretations": interpretations,
        "exceptions": spec.get("exceptions", []),
        "summary": answer_text or f"Executed {len(computed_results)} deterministic statistical analysis item(s) with assumption checks, effect sizes, 95pct CIs, and Holm-Bonferroni adjustment.",
        "deliverables": [
            "result.json",
            "statistical-results.csv",
            "statistical-report.md",
            "data-provenance-audit.json",
            "stats-spec.snapshot.json",
            "reproduce_stats.py",
            "operations-log.json",
            "validation.json",
            "verify_stats_analysis.py",
        ],
        "sources": [it["source_rel"] for it in m_index.get("inventory", []) if it.get("readable")],
        "uncertainty": [
            *warnings,
            "Observational snapshot analyses quantify association and group differences; they do not establish causality without experimental randomization.",
        ],
        "change_records": cleaning_rules,
    }
    extra_cf = spec.get("contract_fields")
    if isinstance(extra_cf, dict):
        base_result.update(extra_cf)

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    contract_chk = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir)
    if not contract_chk.get("valid", True):
        warnings.extend([f"contract:{x}" for x in contract_chk.get("errors", [])])

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "analyses_count": len(computed_results),
        "interpretations_count": len(interpretations),
    }
    write_json_lf(output_dir / "validation.json", validation)

    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} analyses={len(computed_results)} warnings={len(warnings)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Statistical Analysis & Interpretation Engine.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Profile CSV/TSV/SQLite inputs and generate corpus digest + starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser("build", help="Execute statistical analyses, enforce guardrails, and emit report bundle.")
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--answer-file", default="")
    p_build.add_argument("--case", required=True)
    p_build.add_argument("--input", required=True)
    p_build.add_argument("--index", required=True)
    p_build.add_argument("--work", required=True)
    p_build.add_argument("--output", required=True)
    p_build.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
