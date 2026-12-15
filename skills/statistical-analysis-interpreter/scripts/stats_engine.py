#!/usr/bin/env python3
"""Deterministic Statistical Analysis, Hypothesis Testing & Interpretation Engine (v3.1.0).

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
import hashlib
import html
import io
import json
import math
import pathlib
import random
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

ENGINE_VERSION = "3.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml"}
TABLE_EXTS = {".csv", ".tsv"}
DB_EXTS = {".db", ".sqlite", ".sqlite3"}

VALID_ANALYSIS_TYPES = {
    "descriptive", "paired_t",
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
    outliers = sum(1 for v in vals if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr)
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
    if n>1 and sd==0:normality_note="constant"
    return {
        "n": n,
        "mean":mean,
        "sd": sd if n>1 else None, "se":se if n>1 else None,
        "ci95_low": ci_lo if n>1 else None, "ci95_high": ci_hi if n>1 else None,



        "min": sv[0],
        "q1": q1,
        "median": med,
        "q3": q3,
        "iqr": iqr,
        "max": sv[-1],
        "skewness": round(skew, 4),
        "excess_kurtosis": round(kurt, 4),
        "jb_p_value": jb_p if n>=8 and sd else None,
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


def _iqr_inliers(vals: list[float]) -> list[float]:
    if len(vals) < 4:
        return list(vals)
    q1, _, q3 = _quantiles(sorted(vals))
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [v for v in vals if lo <= v <= hi]


def _bootstrap_median_diff_ci(xa: list[float], xb: list[float], n_boot: int = 600, seed: int = 42) -> list[float] | None:
    if len(xa) < 3 or len(xb) < 3 or len(xa) + len(xb) > 5000:
        return None
    rng = random.Random(seed)
    na, nb = len(xa), len(xb)
    diffs = []
    for _ in range(n_boot):
        sa = [xa[rng.randrange(na)] for _ in range(na)]
        sb = [xb[rng.randrange(nb)] for _ in range(nb)]
        diffs.append(statistics.median(sa) - statistics.median(sb))
    diffs.sort()
    lo_i = max(0, int(0.025 * (n_boot - 1)))
    hi_i = min(n_boot - 1, int(0.975 * (n_boot - 1)))
    return [round(diffs[lo_i], 6), round(diffs[hi_i], 6)]


def _bootstrap_spearman_ci(xs: list[float], ys: list[float], n_boot: int = 400, seed: int = 42) -> list[float] | None:
    n = len(xs)
    if n < 6 or n > 2000:
        return None
    rng = random.Random(seed)
    rhos = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        bx = [xs[i] for i in idxs]
        by = [ys[i] for i in idxs]
        rx, _ = _average_ranks(bx)
        ry, _ = _average_ranks(by)
        mrx, mry = statistics.fmean(rx), statistics.fmean(ry)
        srx = sum((a - mrx) ** 2 for a in rx)
        sry = sum((b - mry) ** 2 for b in ry)
        if srx > 0 and sry > 0:
            rhos.append(max(-1.0, min(1.0, sum((a - mrx) * (b - mry) for a, b in zip(rx, ry)) / math.sqrt(srx * sry))))
    if len(rhos) < 20:
        return None
    rhos.sort()
    lo_i = max(0, int(0.025 * (len(rhos) - 1)))
    hi_i = min(len(rhos) - 1, int(0.975 * (len(rhos) - 1)))
    return [round(rhos[lo_i], 6), round(rhos[hi_i], 6)]


def _compute_csv_sqlite_parity(input_dir: pathlib.Path, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    csv_ps = [p for p in profiles if not p.get("table_name")]
    sql_ps = [p for p in profiles if p.get("table_name")]
    if not csv_ps or not sql_ps:
        return []
    parity: list[dict[str, Any]] = []
    def _row_multiset_sha(cols_in: list[str], rows_in: list[dict[str, Any]]) -> str:
        norm_cols = [c.strip().lower() for c in cols_in]
        sig_rows = []
        for r in rows_in:
            parts = []
            for c in cols_in:
                v = r.get(c)
                fv = _to_float(v)
                parts.append(f"{fv:.8g}" if fv is not None else str("" if v is None else v).strip())
            sig_rows.append("\t".join(parts))
        sig_rows.sort()
        h = hashlib.sha256()
        h.update(("|".join(norm_cols) + "\n").encode("utf-8"))
        for sr in sig_rows:
            h.update((sr + "\n").encode("utf-8"))
        return h.hexdigest()[:16]
    for cp in csv_ps:
        c_cols, c_rows, c_err = _load_table_rows(input_dir, cp["source_rel"])
        if c_err:
            continue
        c_norm_map = {c.strip().lower(): c for c in c_cols}
        c_norm_cols = set(c_norm_map.keys())
        c_sha = _row_multiset_sha(c_cols, c_rows)
        for sp in sql_ps:
            s_cols, s_rows, s_err = _load_table_rows(input_dir, sp["source_rel"], sp["table_name"])
            if s_err:
                continue
            s_norm_map = {c.strip().lower(): c for c in s_cols}
            s_norm_cols = set(s_norm_map.keys())
            shared_norm = sorted(c_norm_cols & s_norm_cols)
            if len(shared_norm) >= max(2, int(0.8 * min(len(c_norm_cols), len(s_norm_cols)))) or (c_norm_cols == s_norm_cols):
                s_sha = _row_multiset_sha(s_cols, s_rows)
                c_shared_sha = _row_multiset_sha([c_norm_map[k] for k in shared_norm], c_rows)
                s_shared_sha = _row_multiset_sha([s_norm_map[k] for k in shared_norm], s_rows)
                parity.append({
                    "csv_source": cp["source_rel"],
                    "sqlite_source": sp["source_rel"],
                    "sqlite_table": sp["table_name"],
                    "csv_rows": len(c_rows),
                    "sqlite_rows": len(s_rows),
                    "row_count_match": len(c_rows) == len(s_rows),
                    "column_set_match": c_norm_cols == s_norm_cols,
                    "shared_columns_count": len(shared_norm),
                    "extra_sqlite_columns": sorted(s_norm_cols - c_norm_cols),
                    "row_multiset_match": (c_sha == s_sha) if c_norm_cols == s_norm_cols else (c_shared_sha == s_shared_sha),
                    "shared_columns_multiset_match": c_shared_sha == s_shared_sha,
                    "csv_hash": c_shared_sha,
                    "sqlite_hash": s_shared_sha,
                })
    return parity


def _run_analysis(spec_item: dict[str, Any], input_dir: pathlib.Path, plot_out: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[str], list[str]]:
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
            con = sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True)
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

    defaults = ["","NA","N/A","null","none","nan","?"]
    raw_tokens = spec_item.get("missing_tokens", defaults)
    overrides = spec_item.get("missing_tokens_by_column", {})
    if (not isinstance(raw_tokens,list) or not isinstance(overrides,dict)
            or any(k not in cols or not isinstance(v,list) for k,v in overrides.items())):
        return {**res,"status":"failed"}, [aid+": invalid missing tokens or unknown column"], warnings
    def token_set(items):
        return {str(t).strip().casefold() for t in items} | {""}
    tokens = token_set(raw_tokens)
    units = spec_item.get("units", {})
    if not isinstance(units,dict) or any(k not in cols or not isinstance(v,str) for k,v in units.items()):
        return {**res,"status":"failed"},[aid+": units must map source fields to strings"],warnings
    res["units"] = units
    # Apply tokens only to the chosen fields. Preserve source rows, labels and original row counts.
    fields = {str(spec_item.get(k,"")).strip() for k in ("x_col","y_col","group_col","row_col","col_col")}
    fields.update(str(k).strip() for k in spec_item.get("x_cols",[]) or [])
    fields = sorted(fields.intersection(cols))
    missing = {}
    clean_rows = [dict(r) for r in rows]
    for col in fields:
        markers = token_set(overrides[col]) if col in overrides else tokens
        numeric_markers = {_to_float(t) for t in markers} - {None}
        numeric = (atype != "categorical_chi2" and col != spec_item.get("group_col")) or (
            atype in {"correlation","ols_regression","paired_t"})
        count = invalid = 0
        for r in clean_rows:
            v = r.get(col)
            if (v is None or str(v).strip().casefold() in markers
                    or (numeric and numeric_markers and _to_float(v) in numeric_markers)):
                count += 1
                r[col] = None
            elif numeric and _to_float(v) is None:
                invalid += 1
        if invalid:
            warnings.append(f"{aid}: {invalid} unparseable or non-finite values in {col}")
        missing[col] = dict(missing=count, invalid_numeric=invalid)
    rows = clean_rows
    res["field_audit"] = missing
    def level(v):
        if v is None:return ""
        s=str(v).strip()
        return s
    method=spec_item.get("primary_test","auto")
    allowed={"multi_group_comparison":["one_way_anova","welch_anova","kruskal_wallis"],"two_group_comparison":["mann_whitney_u","welch_t"],"correlation":["pearson","spearman"],
             "categorical_chi2":["fisher_exact","pearson_chi2"]}
    if method!="auto" and method not in allowed.get(atype,[]):
        return {**res,"status":"failed"},[aid+": primary_test incompatible with analysis_type"],warnings
    if atype == "paired_t":
        x,y=spec_item.get("x_col"),spec_item.get("y_col")
        if x not in cols or y not in cols or x==y or spec_item.get("deduplicate_exact"):
            return {**res,"status":"failed"},[f"{aid}: require two different columns and independent rows without deduplication"],warnings
        pairs=[(_to_float(r.get(x)),_to_float(r.get(y))) for r in rows]
        diff=[b-a for a,b in pairs if a is not None and b is not None]
        n=len(diff)
        res.update(x_col=x,y_col=y,differences=_moments(diff),n_included=n,excluded_rows=len(rows)-n,n_pairs=n,excluded_pairs=len(rows)-n,contrast=f"{y} - {x}",assumption="Independent subjects, approximately normal within-pair differences")
        if n<2 or not statistics.stdev(diff):
            return {**res,"status":"insufficient_sample" if n<2 else "zero_variance"},errors,[aid+": no estimable paired standard error"]
        sd=statistics.stdev(diff)
        se=sd/math.sqrt(n)
        delta=statistics.fmean(diff)
        crit=_t_crit_95(n-1)
        res.update(inferential=True,recommended_test="paired_t",df=n-1,mean_diff=delta,
                   primary_effect_size=f"mean difference={delta:.8g}, Cohen dz={delta/sd:.6g}",sd_diff=sd,cohen_dz=delta/sd,t_stat=delta/se,ci95_diff=[delta-crit*se,delta+crit*se],
                   primary_p_value=_t_sf_two_sided(delta/se,n-1))
        return res,errors,warnings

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
        res.update(n_included=len(vals), excluded_rows=len(rows)-len(vals))
        if g_col:
            if g_col not in cols:
                errors.append(f"{aid}: group_col `{g_col}` not in columns")
            else:
                groups: dict[str, list[float]] = {}
                for r in rows:
                    v = _to_float(r.get(y_col))
                    gv = level(r.get(g_col))
                    if v is not None and gv:
                        groups.setdefault(gv, []).append(v)
                res["group_col"] = g_col
                res["by_group"] = {k: _moments(v) for k, v in sorted(groups.items())}
                res["missing_group_with_numeric_outcome"] = len(vals)-sum(map(len,groups.values()))
        return res, errors, warnings

    if atype == "two_group_comparison":
        y_col = str(spec_item.get("y_col", "")).strip()
        g_col = str(spec_item.get("group_col", "")).strip()
        if y_col not in cols or g_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: y_col `{y_col}` or group_col `{g_col}` missing in `{src}`"], warnings
        groups: dict[str, list[float]] = {}
        for r in rows:
            v = _to_float(r.get(y_col))
            gv = level(r.get(g_col))
            if v is not None and gv:
                groups.setdefault(gv, []).append(v)
        ga = str(spec_item.get("group_a", "")).strip()
        gb = str(spec_item.get("group_b", "")).strip()
        keys = sorted(groups.keys())
        if (ga and ga==gb) or (bool(ga)!=bool(gb)) or (not ga and len(keys)>2):
            return {**res,"status":"failed"},[aid+": specify two distinct groups for the contrast"],warnings
        if not ga or not gb:
            if len(keys) < 2:
                return {**res, "status": "failed"}, [f"{aid}: need >=2 non-empty groups in `{g_col}`, found {keys}"], warnings
            ga, gb = keys[0], keys[1]
        xa, xb = groups.get(ga, []), groups.get(gb, [])
        res.update(group_a=ga,group_b=gb,n_included=len(xa)+len(xb),
                   excluded_rows=len(rows)-len(xa)-len(xb),group_counts={ga:len(xa),gb:len(xb)})
        if len(xa) < 2 or len(xb) < 2:
            warnings.append(f"{aid}: insufficient sample size for two-group test ({ga}={len(xa)}, {gb}={len(xb)})")
            res["status"] = "insufficient_sample"
            return res, errors, warnings
        res["levene_median"] = _spread_diagnostics([xa,xb])
        ma, mb = _moments(xa), _moments(xb)
        va = statistics.variance(xa)
        vb = statistics.variance(xb)
        if va == 0.0 and vb == 0.0 and (xa[0]==xb[0] or method=="welch_t"):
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
        diff_ci = [mean_diff - t_c * se_diff, mean_diff + t_c * se_diff]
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
        exact=_exact_rank_tail(ranks,n1)
        if exact is not None:p_mwu=exact
        res.update(n_included=N,excluded_rows=len(rows)-N,contrast="group_a minus group_b")
        rank_biserial = 2.0 * u1 / (n1 * n2) - 1.0
        var_ratio = (max(va, vb) / min(va, vb)) if min(va, vb) > 0 else float("inf")
        recommended = "welch_t" if (ma["normality_assessment"] == "approx_normal" and mb["normality_assessment"] == "approx_normal") else "mann_whitney_u"
        if method!="auto":recommended=method
        primary_p = p_welch if recommended == "welch_t" else p_mwu
        median_diff = statistics.median(xa) - statistics.median(xb)
        boot_med_ci = _bootstrap_median_diff_ci(xa, xb)
        sens_2g: dict[str, Any] | None = None
        xa_in, xb_in = _iqr_inliers(xa), _iqr_inliers(xb)
        n_out_removed = (len(xa) - len(xa_in)) + (len(xb) - len(xb_in))
        if n_out_removed > 0 and len(xa_in) >= 2 and len(xb_in) >= 2:
            va_i, vb_i = statistics.variance(xa_in), statistics.variance(xb_in)
            md_i = statistics.fmean(xa_in) - statistics.fmean(xb_in)
            se_i = math.sqrt(va_i / len(xa_in) + vb_i / len(xb_in))
            if se_i > 0:
                df_num_i = (va_i / len(xa_in) + vb_i / len(xb_in)) ** 2
                df_den_i = ((va_i / len(xa_in)) ** 2) / (len(xa_in) - 1) + ((vb_i / len(xb_in)) ** 2) / (len(xb_in) - 1)
                p_w_i = _t_sf_two_sided(md_i / se_i, df_num_i / df_den_i if df_den_i > 0 else float(len(xa_in) + len(xb_in) - 2))
            else:
                p_w_i = 1.0 if md_i == 0 else 0.0
            rk_i, ts_i = _average_ranks(xa_in + xb_in)
            n1_i, n2_i = len(xa_in), len(xb_in)
            nt_i = n1_i + n2_i
            u1_i = sum(rk_i[:n1_i]) - n1_i * (n1_i + 1) / 2.0
            var_u_i = (n1_i * n2_i / 12.0) * ((nt_i + 1.0) - ts_i / (nt_i * (nt_i - 1.0))) if nt_i > 1 else 0.0
            p_m_i = _exact_rank_tail(rk_i, n1_i)
            if p_m_i is None:
                p_m_i = _norm_sf_two_sided((u1_i - n1_i * n2_i / 2.0) / math.sqrt(var_u_i) if var_u_i > 0 else 0.0)
            p_sens = p_w_i if recommended == "welch_t" else p_m_i
            sens_2g = {
                "outliers_excluded": n_out_removed,
                "n_trimmed": len(xa_in) + len(xb_in),
                "mean_diff_trimmed": round(md_i, 6),
                "p_welch_trimmed": p_w_i,
                "p_mwu_trimmed": p_m_i,
                "primary_p_trimmed": p_sens,
                "direction_consistent": (md_i * mean_diff >= 0),
                "significance_robust_alpha05": ((primary_p < 0.05) == (p_sens < 0.05)),
            }
        res.update({
            "y_col": y_col,
            "group_col": g_col,
            "group_a": ga,
            "group_b": gb,
            "stats_a": ma,
            "stats_b": mb,
            "variance_ratio": round(var_ratio, 4) if math.isfinite(var_ratio) else "inf",
            "recommended_test": recommended,
            "welch_t": None if se_diff==0 else {"t_stat": round(t_stat, 6), "df": round(df_welch, 4), "p_value": p_welch, "mean_diff": mean_diff, "ci95_diff": diff_ci, "cohen_d": round(cohen_d, 6), "hedges_g": round(hedges_g, 6)},
            "mann_whitney_u": {"method":"conditional_exact" if exact is not None else "normal_tie_corrected", "u_a":u1,"u_stat": round(min(u1, u2), 4), "z_stat": round(z_u, 6), "p_value": p_mwu, "rank_biserial_r": round(rank_biserial, 6), "median_diff": round(median_diff, 6), "bootstrap_ci95_median_diff": boot_med_ci},
            "sensitivity_without_iqr_outliers": sens_2g,
            "primary_p_value": primary_p,
            "primary_effect_size": (f"rank_biserial_r={rank_biserial:.4f}" if not se_diff else f"Hedges_g={hedges_g:.4f}; rank_biserial_r={rank_biserial:.4f}"),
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
            gv = level(r.get(g_col))
            if v is not None and gv:
                groups.setdefault(gv, []).append(v)
        observed = sorted({level(r.get(g_col)) for r in rows} - {""})
        counts = {g:len(groups.get(g,[])) for g in observed}
        res.update(group_counts=counts,n_included=sum(counts.values()),excluded_rows=len(rows)-sum(counts.values()),
                   by_group={g:_moments(groups.get(g,[])) for g in observed})
        if any(n<2 for n in counts.values()):
            return {**res,"status":"insufficient_sample"},errors,warnings+[aid+": group with fewer than two valid observations; no group discarded"]
        valid_groups = dict(sorted(groups.items()))
        if len(valid_groups) < 2:
            return {**res, "status": "insufficient_sample"}, errors, warnings + [f"{aid}: fewer than 2 groups with n>=2"]
        all_vals = [x for vals in valid_groups.values() for x in vals]
        N = len(all_vals)
        k = len(valid_groups)
        grand_mean = statistics.fmean(all_vals)
        ss_between = sum(len(vals) * (statistics.fmean(vals) - grand_mean) ** 2 for vals in valid_groups.values())
        samples = list(valid_groups.values())
        if min(all_vals)==max(all_vals):
            return {**res,"status":"zero_variance"},errors,warnings+[aid+": no outcome variation"]
        res["levene_median"] = _spread_diagnostics(samples)
        welch = _welch_anova(samples)
        ss_within = math.fsum(statistics.variance(v)*(len(v)-1) for v in samples)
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
        recommended = method
        if method=="auto":
            recommended = "welch_anova" if all_normal and welch else "kruskal_wallis"
        if (recommended=="one_way_anova" and not ms_w) or (recommended=="welch_anova" and welch is None):
            return {**res,"status":"zero_variance"}, errors, warnings+[aid+": selected ANOVA has no estimable variance"]
        if min(map(len,samples))<5:
            warnings.append(aid+": groups below five observations; Kruskal-Wallis chi-square approximation may be unreliable")
        if recommended=="one_way_anova" and (res["levene_median"]["p_value"] or 0)<.05:
            warnings.append(aid+": check homogeneity before interpreting pooled ANOVA")
        primary_p = {"welch_anova":welch["p_value"] if welch else None,
                     "kruskal_wallis":p_kw,"one_way_anova":p_anova}[recommended]
        # Automatic Holm-adjusted pairwise post-hoc (Welch t + MWU) for k<=10 groups
        pairwise_posthoc: list[dict[str, Any]] = []
        if 2 <= k <= 10:
            gnames = list(valid_groups.keys())
            raw_pw: list[dict[str, Any]] = []
            for gi in range(k):
                for gj in range(gi + 1, k):
                    ga_k, gb_k = gnames[gi], gnames[gj]
                    va_l, vb_l = valid_groups[ga_k], valid_groups[gb_k]
                    na_l, nb_l = len(va_l), len(vb_l)
                    ma_l, mb_l = statistics.fmean(va_l), statistics.fmean(vb_l)
                    var_a = statistics.variance(va_l)
                    var_b = statistics.variance(vb_l)
                    se_ab = math.sqrt(var_a / na_l + var_b / nb_l)
                    md_ab = ma_l - mb_l
                    if se_ab > 0:
                        t_ab = md_ab / se_ab
                        df_num = (var_a / na_l + var_b / nb_l) ** 2
                        df_den = ((var_a / na_l) ** 2) / (na_l - 1) + ((var_b / nb_l) ** 2) / (nb_l - 1)
                        df_ab = df_num / df_den if df_den > 0 else float(na_l + nb_l - 2)
                        p_w_ab = _t_sf_two_sided(t_ab, df_ab)
                    else:
                        p_w_ab = 1.0 if md_ab == 0 else 0.0
                    sp_ab = math.sqrt(((na_l - 1) * var_a + (nb_l - 1) * var_b) / max(1, na_l + nb_l - 2))
                    d_ab = (md_ab / sp_ab) if sp_ab > 0 else 0.0
                    rk_ab, ts_ab = _average_ranks(va_l + vb_l)
                    r1_ab = sum(rk_ab[:na_l])
                    u1_ab = r1_ab - na_l * (na_l + 1) / 2.0
                    nt_ab = na_l + nb_l
                    mu_u_ab = na_l * nb_l / 2.0
                    var_u_ab = (na_l * nb_l / 12.0) * ((nt_ab + 1.0) - ts_ab / (nt_ab * (nt_ab - 1.0))) if nt_ab > 1 else 0.0
                    z_ab = (u1_ab - mu_u_ab) / math.sqrt(var_u_ab) if var_u_ab > 0 else 0.0
                    p_u_ab = _exact_rank_tail(rk_ab, na_l)
                    if p_u_ab is None:
                        p_u_ab = _norm_sf_two_sided(z_ab)
                    rb_ab = 2.0 * u1_ab / (na_l * nb_l) - 1.0
                    raw_pw.append({
                        "pair": f"{ga_k} - {gb_k}", "mean_diff": round(md_ab, 6), "cohen_d": round(d_ab, 4),
                        "rank_biserial_r": round(rb_ab, 4), "p_welch": p_w_ab, "p_mwu": p_u_ab,
                    })
            for p_key, adj_key in (("p_welch", "p_welch_holm"), ("p_mwu", "p_mwu_holm")):
                ord_i = sorted(range(len(raw_pw)), key=lambda idx_i: raw_pw[idx_i][p_key])
                m_pw = len(raw_pw)
                rmax = 0.0
                for rk_i, idx_i in enumerate(ord_i):
                    rmax = max(rmax, min(1.0, raw_pw[idx_i][p_key] * (m_pw - rk_i)))
                    raw_pw[idx_i][adj_key] = rmax
            pairwise_posthoc = raw_pw

        sens_mg: dict[str, Any] | None = None
        trimmed_g = {g: _iqr_inliers(v) for g, v in valid_groups.items()}
        n_trimmed_mg = sum(len(v) for v in trimmed_g.values())
        if n_trimmed_mg < N and all(len(v) >= 2 for v in trimmed_g.values()):
            all_t = [x for v in trimmed_g.values() for x in v]
            if min(all_t) < max(all_t):
                rk_t, ts_t = _average_ranks(all_t)
                idx_t, h_sum_t = 0, 0.0
                for gn in trimmed_g:
                    ng_t = len(trimmed_g[gn])
                    rg_t = sum(rk_t[idx_t: idx_t + ng_t])
                    h_sum_t += (rg_t ** 2) / ng_t
                    idx_t += ng_t
                h_raw_t = (12.0 / (n_trimmed_mg * (n_trimmed_mg + 1.0))) * h_sum_t - 3.0 * (n_trimmed_mg + 1.0)
                dt_t = 1.0 - ts_t / (n_trimmed_mg ** 3 - n_trimmed_mg) if n_trimmed_mg > 1 else 1.0
                p_kw_t = _chi2_sf(h_raw_t / dt_t if dt_t > 0 else h_raw_t, k - 1)
                w_t = _welch_anova(list(trimmed_g.values()))
                p_sens_mg = (w_t["p_value"] if (recommended == "welch_anova" and w_t) else p_kw_t)
                sens_mg = {
                    "outliers_excluded": N - n_trimmed_mg,
                    "n_trimmed": n_trimmed_mg,
                    "p_kw_trimmed": p_kw_t,
                    "p_welch_trimmed": w_t["p_value"] if w_t else None,
                    "primary_p_trimmed": p_sens_mg,
                    "significance_robust_alpha05": ((primary_p < 0.05) == (p_sens_mg < 0.05)) if primary_p is not None else None,
                }

        res.update({
            "y_col": y_col,
            "group_col": g_col,
            "k_groups": k,
            "total_n": N,
            "by_group": g_moments,
            "recommended_test": recommended,
            "welch_anova": welch,
            "one_way_anova": None if not ms_w else {"f_stat": f_stat, "df_between": df_b, "df_within": df_w, "p_value": p_anova, "eta_squared": round(eta_sq, 6), "omega_squared": round(omega_sq, 6)},
            "kruskal_wallis": {"h_stat": round(h_stat, 6), "df": k - 1, "p_value": p_kw, "epsilon_squared": round(eps_sq, 6)},
            "pairwise_posthoc": pairwise_posthoc,
            "sensitivity_without_iqr_outliers": sens_mg,
            "primary_p_value": primary_p,
            "primary_effect_size": f"eta_sq={eta_sq:.4f}; omega_sq={omega_sq:.4f}; kw_eps_sq={eps_sq:.4f}",
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "correlation":
        x_col = str(spec_item.get("x_col", "")).strip()
        y_col = str(spec_item.get("y_col", "")).strip()
        if x_col not in cols or y_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: x_col `{x_col}` or y_col `{y_col}` missing in `{src}`"], warnings
        if x_col==y_col:
            return {**res,"status":"failed"},[aid+": correlation requires distinct fields"],warnings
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
        if abs(r_p) < 1.0:
            fz = math.atanh(r_p)
            se_z = 1.0 / math.sqrt(n - 3)
            ci_r = [math.tanh(fz - 1.959964 * se_z), math.tanh(fz + 1.959964 * se_z)]
        else:
            ci_r = [r_p, r_p]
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
        rank_test = _spearman_probability(rx,ry,p_s)
        p_s = rank_test["p_value"]
        mx_info, my_info = _moments(xs), _moments(ys)
        recommended = "pearson" if (mx_info["normality_assessment"] == "approx_normal" and my_info["normality_assessment"] == "approx_normal") else "spearman"
        if method!="auto":recommended=method
        if recommended=="spearman" and 8<n<=500:
            warnings.append(aid+": approximate Spearman p; check by permutation before interpreting a small sample")
        boot_rho_ci = _bootstrap_spearman_ci(xs, ys)
        sens_corr: dict[str, Any] | None = None
        if n >= 8:
            qx1, _, qx3 = _quantiles(sorted(xs))
            qy1, _, qy3 = _quantiles(sorted(ys))
            iqx, iqy = qx3 - qx1, qy3 - qy1
            in_pairs = [(a, b) for a, b in pairs if (qx1 - 1.5 * iqx <= a <= qx3 + 1.5 * iqx) and (qy1 - 1.5 * iqy <= b <= qy3 + 1.5 * iqy)]
            if len(in_pairs) < n and len(in_pairs) >= 4:
                ixs, iys = [p[0] for p in in_pairs], [p[1] for p in in_pairs]
                imx, imy = statistics.fmean(ixs), statistics.fmean(iys)
                isxx = sum((a - imx) ** 2 for a in ixs)
                isyy = sum((b - imy) ** 2 for b in iys)
                if isxx > 0 and isyy > 0:
                    ir_p = max(-1.0, min(1.0, sum((a - imx) * (b - imy) for a, b in in_pairs) / math.sqrt(isxx * isyy)))
                    it_p = ir_p * math.sqrt((len(in_pairs) - 2) / max(1e-15, 1.0 - ir_p * ir_p))
                    ip_p = _t_sf_two_sided(it_p, len(in_pairs) - 2)
                    irx, _ = _average_ranks(ixs)
                    iry, _ = _average_ranks(iys)
                    imrx, imry = statistics.fmean(irx), statistics.fmean(iry)
                    isrx, isry = sum((a - imrx) ** 2 for a in irx), sum((b - imry) ** 2 for b in iry)
                    irho = max(-1.0, min(1.0, sum((a - imrx) * (b - imry) for a, b in zip(irx, iry)) / math.sqrt(isrx * isry))) if (isrx > 0 and isry > 0) else 0.0
                    it_s = irho * math.sqrt((len(in_pairs) - 2) / max(1e-15, 1.0 - irho * irho))
                    ip_s = _t_sf_two_sided(it_s, len(in_pairs) - 2)
                    p_orig = p_p if recommended == "pearson" else p_s
                    p_trim = ip_p if recommended == "pearson" else ip_s
                    sens_corr = {
                        "outliers_excluded": n - len(in_pairs),
                        "n_trimmed": len(in_pairs),
                        "pearson_r_trimmed": round(ir_p, 6),
                        "spearman_rho_trimmed": round(irho, 6),
                        "primary_p_trimmed": p_trim,
                        "direction_consistent": ((ir_p * r_p) >= 0),
                        "significance_robust_alpha05": ((p_orig < 0.05) == (p_trim < 0.05)),
                    }
        if plot_out is not None:
            plot_out[aid] = {"kind": "correlation", "xs": list(xs), "ys": list(ys)}
        res.update(n_included=n,excluded_rows=len(rows)-n)
        res.update({
            "x_col": x_col,
            "y_col": y_col,
            "n_pairs": n,
            "recommended_test": recommended,
            "pearson": {"r": r_p, "r_squared": r_p * r_p, "ci95": ci_r, "t_stat": round(t_p, 6), "df": n - 2, "p_value": p_p},
            "spearman": {"rho": rho, "bootstrap_ci95": boot_rho_ci, **rank_test, **({"t_stat":t_s,"df":n-2} if n>8 else {})},
            "sensitivity_without_iqr_outliers": sens_corr,
            "primary_p_value": p_p if recommended == "pearson" else p_s,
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
        if y_col in x_cols or len(x_cols)!=len(set(x_cols)):
            return {**res,"status":"failed"},[aid+": predictors must be distinct and exclude the response"],warnings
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
        res.update(n_included=n,n_complete=n,excluded_rows=len(rows)-n,recommended_test="ols_regression")
        if min(y_vec)==max(y_vec):
            return {**res,"status":"zero_variance"},errors,warnings+[aid+": constant response"]
        # Center relative to a real observation before computing moments, then rescale to unit RMS.
        anchors = X_mat[0][1:]
        offsets = [statistics.fmean(row[j+1]-a for row in X_mat) for j,a in enumerate(anchors)]
        means = [a+d for a,d in zip(anchors,offsets)]
        centered = [[(v-a)-d for v,a,d in zip(row[1:],anchors,offsets)] for row in X_mat]
        scales = [math.sqrt(statistics.fmean(v*v for v in col)) for col in zip(*centered)]
        if not all(scales):
            return {**res,"status":"collinear_or_singular"}, errors, warnings+[aid+": constant predictor"]
        X_mat = [[1.0]+[v/scale for v,scale in zip(row,scales)] for row in centered]
        y0 = y_vec[0]
        dy = statistics.fmean(v-y0 for v in y_vec)
        yc = [(v-y0)-dy for v in y_vec]
        XtX = [[math.fsum(row[a]*row[b] for row in X_mat) for b in range(p_dim)] for a in range(p_dim)]
        Xty = [math.fsum(row[a]*v for row,v in zip(X_mat,yc)) for a in range(p_dim)]
        fit = _solve_linear_system(XtX, Xty)
        inv = _invert_matrix(XtX)
        if fit is None or inv is None or max(inv[i][i]*n for i in range(p_dim)) > 1e10:
            return {**res,"status":"collinear_or_singular"},errors,warnings+[aid+": design matrix singular or ill-conditioned"]
        slopes = [c/d for c,d in zip(fit[1:],scales)]
        beta = [math.fsum([y0,dy,fit[0]]+[-c*m for c,m in zip(slopes,means)])]+slopes
        # Transform the entire covariance of the intercept, including off-diagonal terms.
        weights = [1.0]+[-mu/d for mu,d in zip(means,scales)]
        var0 = math.fsum(a*b*inv[i][j] for i,a in enumerate(weights) for j,b in enumerate(weights))
        diag = [var0]+[inv[j][j]/(d*d) for j,d in enumerate(scales,1)]
        resids = [v-math.fsum(a*b for a,b in zip(row,fit)) for v,row in zip(yc,X_mat)]
        sse = math.fsum(e*e for e in resids)
        sst = math.fsum(v*v for v in yc)
        if sse <= sst * 1e-28:
            return {**res,"status":"perfect_fit","r_squared":1.0,
                    "coefficients":[dict(term=t,estimate=c) for t,c in zip(["(Intercept)"]+x_cols,beta)]},errors,warnings+[aid+": residual variance numerically zero; no inferential p or interval"]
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
        sd_y = math.sqrt(sst / max(1, n))
        vifs: dict[str, float] = {}
        high_vifs: list[str] = []
        coefs = []
        for j, nm in enumerate(names):
            se_j = math.sqrt(max(0.0, mse * diag[j]))
            t_j = beta[j] / se_j if se_j > 0 else 0.0
            p_j = _t_sf_two_sided(t_j, df_res)
            c_rec: dict[str, Any] = {
                "term": nm,
                "estimate": beta[j],
                "se": se_j,
                "t_stat": round(t_j, 6),
                "p_value": p_j,
                "ci95": [beta[j] - t_c * se_j, beta[j] + t_c * se_j],
            }
            if j >= 1:
                c_rec["std_beta"] = round(fit[j] / sd_y, 6) if sd_y > 0 else None
                if len(x_cols) >= 2:
                    vif_j = round(n * inv[j][j], 4)
                    c_rec["vif"] = vif_j
                    vifs[nm] = vif_j
                    if vif_j >= 10.0:
                        high_vifs.append(nm)
            coefs.append(c_rec)
        if high_vifs:
            warnings.append(f"{aid}: high multicollinearity (VIF >= 10) detected in {high_vifs}")
        dw = round(sum((resids[i] - resids[i - 1]) ** 2 for i in range(1, len(resids))) / sse, 4) if (len(resids) >= 2 and sse > 0) else None
        # Residual normality (Jarque-Bera pure-stdlib + optional Shapiro-Wilk via SciPy)
        r_mom = _moments(resids)
        shapiro_res: dict[str, Any] | None = None
        sp_stats = try_import_optional("scipy.stats")
        if sp_stats is not None and 3 <= n <= 5000:
            try:
                sw_stat, sw_p = sp_stats.shapiro(resids)
                shapiro_res = {"w_stat": round(float(sw_stat), 6), "p_value": float(sw_p)}
            except Exception:
                shapiro_res = None
        if shapiro_res and shapiro_res["p_value"] < 0.05:
            warnings.append(f"{aid}: OLS residuals deviate from normality (Shapiro-Wilk W={shapiro_res['w_stat']}, p={shapiro_res['p_value']:.4g})")
        elif r_mom.get("jb_p_value") is not None and r_mom["jb_p_value"] < 0.05:
            warnings.append(f"{aid}: OLS residuals deviate from normality (Jarque-Bera p={r_mom['jb_p_value']:.4g})")
        # Koenker studentized Breusch-Pagan heteroscedasticity test (pure stdlib using already-inverted XtX)
        bp_diag: dict[str, Any] | None = None
        e2 = [e * e for e in resids]
        e2_mean = sse / n
        sst_e2 = math.fsum((v - e2_mean) ** 2 for v in e2)
        if sst_e2 > 0 and df_reg > 0:
            Xtz = [math.fsum(row[a] * v for row, v in zip(X_mat, e2)) for a in range(p_dim)]
            gamma = [math.fsum(inv[a][b] * Xtz[b] for b in range(p_dim)) for a in range(p_dim)]
            e2_hat = [math.fsum(row[a] * gamma[a] for a in range(p_dim)) for row in X_mat]
            sse_e2 = math.fsum((v - vh) ** 2 for v, vh in zip(e2, e2_hat))
            r2_aux = max(0.0, min(1.0, 1.0 - sse_e2 / sst_e2))
            bp_lm = n * r2_aux
            bp_p = _chi2_sf(bp_lm, df_reg)
            bp_diag = {
                "method": "koenker_studentized_breusch_pagan",
                "lm_stat": round(bp_lm, 6),
                "df": df_reg,
                "p_value": bp_p,
                "heteroscedastic_alpha05": bp_p < 0.05,
            }
            if bp_p < 0.05:
                warnings.append(f"{aid}: Breusch-Pagan heteroscedasticity detected (LM={bp_lm:.4f}, df={df_reg}, p={bp_p:.4g}); interpret classical OLS SEs with caution")
        if plot_out is not None:
            fitted_vals = [yv - ev for yv, ev in zip(y_vec, resids)]
            plot_out[aid] = {"kind": "ols_regression", "fitted": fitted_vals, "resids": list(resids)}
        res.update({
            "y_col": y_col,
            "x_cols": x_cols,
            "n_complete": n,
            "r_squared": round(r2, 6),
            "adj_r_squared": round(adj_r2, 6),
            "rmse": rmse,
            "f_stat": round(f_stat, 6),
            "df_model": df_reg,
            "df_residual": df_res,
            "durbin_watson": dw,
            "vif": vifs,
            "high_vif_features": high_vifs,
            "breusch_pagan": bp_diag,
            "residual_shapiro": shapiro_res,
            "primary_p_value": p_model,
            "primary_effect_size": f"R2={r2:.4f}; adj_R2={adj_r2:.4f}; RMSE={rmse:.4f}",
            "coefficients": coefs,
            "residual_diagnostics": r_mom,
            "inferential": True,
        })
        return res, errors, warnings

    if atype == "categorical_chi2":
        x_col = str(spec_item.get("x_col") or spec_item.get("row_col") or "").strip()
        y_col = str(spec_item.get("y_col") or spec_item.get("col_col") or "").strip()
        if x_col not in cols or y_col not in cols:
            return {**res, "status": "failed"}, [f"{aid}: x_col `{x_col}` or y_col `{y_col}` missing in `{src}`"], warnings
        counts: dict[tuple[str, str], int] = {}
        r_levels: set[str] = set()
        c_levels: set[str] = set()
        for r in rows:
            xv,yv=level(r.get(x_col)),level(r.get(y_col))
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
        table=[[counts.get((rr,cc),0) for cc in cl] for rr in rl]
        use_exact=method=="fisher_exact" or (method=="auto" and len(rl)==len(cl)==2 and (low_exp or N<40))
        if use_exact and len(rl)+len(cl)!=4:
            return {**res,"status":"failed"},[aid+": Fisher option requires a 2 by 2 table"],warnings
        res.update(n_included=N,table=table,row_levels=rl,column_levels=cl,excluded_rows=len(rows)-N,pearson_chi2_p=p_val,
                   recommended_test="fisher_exact" if use_exact else "pearson_chi2")
        if use_exact:p_val=_fisher_tail(table)
        if low_exp > 0:
            if not use_exact:warnings.append(f"{aid}: {low_exp} contingency cell(s) have expected count < 5; consider Fisher exact test")
        res.update({
            "x_col": x_col,
            "y_col": y_col,
            "n_total": N,
            "chi2_stat": round(chi2, 6),
            "df": df,
            "primary_p_value": p_val,
            "cramers_v": round(cramers_v, 6),
            "primary_effect_size": f"Cramers_V={cramers_v:.4f}",
            "cells_expected_lt_5": low_exp,
            "inferential": True,
        })
        return res, errors, warnings

    return res, errors, warnings


def _classify_practical_significance(r: dict[str, Any]) -> dict[str, Any] | None:
    """Distinguish statistical significance (Holm-adjusted p) from scientific/practical effect magnitude."""
    if not r.get("inferential") or r.get("status") != "ok" or r.get("primary_p_value") is None:
        return None
    atype = r.get("analysis_type", "")
    p_holm = float(r.get("p_value_holm", r["primary_p_value"]))
    sig = p_holm < 0.05
    metric, val, mag = "", None, "undetermined"
    rec = str(r.get("recommended_test") or "")
    extra_note = ""
    if atype == "two_group_comparison":
        wt = r.get("welch_t") or {}
        mw = r.get("mann_whitney_u") or {}
        if rec == "mann_whitney_u" and mw.get("rank_biserial_r") is not None:
            metric, val = "rank_biserial_r", abs(float(mw["rank_biserial_r"]))
            mag = "negligible" if val < 0.1 else ("small" if val < 0.3 else ("medium" if val < 0.5 else "large"))
            if wt.get("hedges_g") is not None:
                hg_abs = abs(float(wt["hedges_g"]))
                if (mag in ("medium", "large") and hg_abs < 0.2) or (mag == "negligible" and hg_abs >= 0.5):
                    extra_note = f" Note: mean-based |Hedges_g|={hg_abs:.4f} diverges from rank shift; interpret rank and mean differences separately."
        elif wt.get("hedges_g") is not None:
            metric, val = "Hedges_g", abs(float(wt["hedges_g"]))
            mag = "negligible" if val < 0.2 else ("small" if val < 0.5 else ("medium" if val < 0.8 else "large"))
        elif mw.get("rank_biserial_r") is not None:
            metric, val = "rank_biserial_r", abs(float(mw["rank_biserial_r"]))
            mag = "negligible" if val < 0.1 else ("small" if val < 0.3 else ("medium" if val < 0.5 else "large"))
    elif atype == "paired_t" and r.get("cohen_dz") is not None:
        metric, val = "Cohen_dz", abs(float(r["cohen_dz"]))
        mag = "negligible" if val < 0.2 else ("small" if val < 0.5 else ("medium" if val < 0.8 else "large"))
    elif atype == "multi_group_comparison":
        ova = r.get("one_way_anova") or {}
        kw = r.get("kruskal_wallis") or {}
        if rec == "kruskal_wallis" and kw.get("epsilon_squared") is not None:
            metric, val = "epsilon_squared", float(kw["epsilon_squared"])
            mag = "negligible" if val < 0.01 else ("small" if val < 0.06 else ("medium" if val < 0.14 else "large"))
        elif ova.get("eta_squared") is not None:
            metric, val = "eta_squared", float(ova["eta_squared"])
            mag = "negligible" if val < 0.01 else ("small" if val < 0.06 else ("medium" if val < 0.14 else "large"))
        elif kw.get("epsilon_squared") is not None:
            metric, val = "epsilon_squared", float(kw["epsilon_squared"])
            mag = "negligible" if val < 0.01 else ("small" if val < 0.06 else ("medium" if val < 0.14 else "large"))
    elif atype == "correlation":
        rec = r.get("recommended_test", "pearson")
        if rec == "spearman" and (r.get("spearman") or {}).get("rho") is not None:
            metric, val = "|Spearman_rho|", abs(float(r["spearman"]["rho"]))
        elif (r.get("pearson") or {}).get("r") is not None:
            metric, val = "|Pearson_r|", abs(float(r["pearson"]["r"]))
        if val is not None:
            mag = "negligible" if val < 0.1 else ("small" if val < 0.3 else ("medium" if val < 0.5 else "large"))
    elif atype == "ols_regression" and r.get("r_squared") is not None:
        metric, val = "R_squared", float(r["r_squared"])
        mag = "negligible" if val < 0.02 else ("small" if val < 0.13 else ("medium" if val < 0.26 else "large"))
    elif atype == "categorical_chi2" and r.get("cramers_v") is not None:
        metric, val = "Cramers_V", float(r["cramers_v"])
        mag = "negligible" if val < 0.1 else ("small" if val < 0.3 else ("medium" if val < 0.5 else "large"))

    p_str = "<1e-15" if p_holm == 0.0 else f"{p_holm:.4g}"
    if sig and mag in ("medium", "large"):
        align = "statistically_and_practically_meaningful"
        note = f"Holm-adjusted p={p_str} (<0.05) with {mag} effect ({metric}={val:.4f}); verify scientific/domain scale and CI width."
    elif sig and mag in ("negligible", "small"):
        align = "statistically_significant_but_modest_effect"
        note = f"Holm-adjusted p={p_str} (<0.05) may reflect sample size N={r.get('n_included', '')}; effect magnitude is {mag} ({metric}={val:.4f}) — avoid overstating practical impact."
    elif (not sig) and mag in ("medium", "large"):
        align = "not_statistically_significant_moderate_point_effect"
        note = f"Holm-adjusted p={p_str} (>=0.05) despite {mag} point estimate ({metric}={val:.4f}); precision/power may be limited."
    else:
        align = "not_statistically_significant"
        val_s = f"{val:.4f}" if val is not None else "NA"
        note = f"Holm-adjusted p={p_str} (>=0.05) with {mag} effect ({metric}={val_s}); absence of evidence is not proof of zero effect."
    return {
        "statistically_significant_holm_05": sig,
        "effect_metric": metric,
        "effect_value": round(val, 6) if val is not None else None,
        "effect_magnitude": mag,
        "alignment": align,
        "guidance": note + extra_note,
    }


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
        results[idx]["p_value_holm"] = running_max
        results[idx]["multiple_testing_m"] = m
    for idx, _ in inf:
        sv = _classify_practical_significance(results[idx])
        if sv is not None:
            results[idx]["significance_vs_practical"] = sv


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
    source_parity = _compute_csv_sqlite_parity(input_dir, profiles)
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "tables_profiled": len(profiles),
        "scipy_available": try_import_optional("scipy.stats") is not None,
        "source_parity": source_parity,
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)
    write_json_lf(work_dir / "data-profile.json", {"case_id": cid, "source_parity": source_parity, "profiles": profiles})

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

    if source_parity:
        digest.append("## CSV-vs-SQLite Source Parity Audit\n")
        for sp in source_parity:
            digest.append(f"- `{sp['csv_source']}` vs `{sp['sqlite_source']}[{sp['sqlite_table']}]`: rows={sp['csv_rows']}/{sp['sqlite_rows']}, row_match=`{sp['row_count_match']}`, col_match=`{sp['column_set_match']}`, multiset_match=`{sp['row_multiset_match']}`")
        digest.append("")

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

    def _is_id_like_col(c_stat: dict[str, Any], n_rows: int) -> bool:
        nm = str(c_stat.get("column") or "").strip().lower()
        if nm in {"id", "row_id", "sample_id", "record_id", "obs_id", "index", "idx", "pk", "unnamed: 0"}:
            return True
        if nm.endswith("_id") and n_rows >= 5 and int(c_stat.get("unique_count") or 0) >= n_rows:
            return True
        return False

    starter_analyses: list[dict[str, Any]] = []
    starter_interps: list[dict[str, Any]] = []
    csv_profiles = [p for p in profiles if not p.get("table_name")]
    lead_profiles = csv_profiles if csv_profiles else profiles
    if lead_profiles:
        p0 = lead_profiles[0]
        id_like_0 = {c["column"] for c in p0["columns"] if _is_id_like_col(c, int(p0.get("row_count") or 0))}
        num_cols_all = [c["column"] for c in p0["columns"] if c["kind"] == "numeric" and not c.get("zero_variance")]
        num_cols = [c for c in num_cols_all if c not in id_like_0] or num_cols_all
        cat_cols = [c["column"] for c in p0["columns"] if c["kind"] == "categorical" and 2 <= c.get("unique_count", 0) <= 10]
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
            starter_interps.append({
                "claim_id": "CL01",
                "analysis_id": "AN01",
                "conclusion": f"Summarize central tendency, spread, skewness, and IQR outliers for `{num_cols[-1]}` in `{p0['source_rel']}`.",
                "practical_significance_note": "Interpret location/dispersion alongside 95pct CI and distribution shape.",
                "assumptions_and_limits": "Observational snapshot; association does not establish causality.",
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
                "y_col": num_cols[-1],
                "group_col": cat_cols[0],
                "reported_n": p0["row_count"],
                "hypothesis_or_goal": "Compare outcome across categorical strata using ANOVA, Welch ANOVA, Kruskal-Wallis, Holm post-hoc, and IQR sensitivity.",
            })
        if len(num_cols) >= 3 and p0["row_count"] >= len(num_cols[:8]) + 5:
            starter_analyses.append({
                "analysis_id": "AN04",
                "analysis_type": "ols_regression",
                "source_rel": p0["source_rel"],
                "table_name": p0["table_name"],
                "y_col": num_cols[-1],
                "x_cols": num_cols[:-1][:8],
                "reported_n": p0["row_count"],
                "hypothesis_or_goal": "Fit multiple OLS with VIF, Durbin-Watson, residual normality, and Breusch-Pagan heteroscedasticity diagnostics.",
            })
        for extra_p in lead_profiles[1:3]:
            id_like_e = {c["column"] for c in extra_p["columns"] if _is_id_like_col(c, int(extra_p.get("row_count") or 0))}
            en_all = [c["column"] for c in extra_p["columns"] if c["kind"] == "numeric" and not c.get("zero_variance")]
            en = [c for c in en_all if c not in id_like_e] or en_all
            ec = [c["column"] for c in extra_p["columns"] if c["kind"] == "categorical" and 2 <= c.get("unique_count", 0) <= 10]
            if en and ec:
                aid_e = f"AN{len(starter_analyses) + 1:02d}"
                starter_analyses.append({
                    "analysis_id": aid_e,
                    "analysis_type": "multi_group_comparison",
                    "source_rel": extra_p["source_rel"],
                    "table_name": extra_p["table_name"],
                    "y_col": en[-1],
                    "group_col": ec[0],
                    "reported_n": extra_p["row_count"],
                    "hypothesis_or_goal": f"Compare `{en[-1]}` across `{ec[0]}` in `{extra_p['source_rel']}` with Holm post-hoc and IQR sensitivity.",
                })
    if not starter_interps and starter_analyses:
        starter_interps.append({
            "claim_id": "CL01",
            "analysis_id": starter_analyses[0]["analysis_id"],
            "conclusion": "Report assumption-checked statistics, effect sizes, and 95pct CIs honestly.",
            "practical_significance_note": "Distinguish statistical significance from scientific effect magnitude.",
            "assumptions_and_limits": "Observational snapshot; association does not establish causality.",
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
        "interpretations": starter_interps,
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

def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone statistical audit & reproducibility verifier (generated by statistical-analysis-interpreter v{ENGINE_VERSION}).\"\"\"
import argparse, hashlib, json, pathlib, sys
sys.dont_write_bytecode = True

def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    ap = argparse.ArgumentParser(description="Verify statistical deliverables, provenance audit, and input immutability.")
    ap.add_argument("pos_out", nargs="?", default=None)
    ap.add_argument("pos_inp", nargs="?", default=None)
    ap.add_argument("--output-dir", dest="out_dir", default=None)
    ap.add_argument("--input-dir", dest="in_dir", default=None)
    args = ap.parse_args()
    out = pathlib.Path(args.out_dir or args.pos_out or ".")
    inp = pathlib.Path(args.in_dir or args.pos_inp or "/input")
    errs = []
    for req in ("result.json", "statistical-results.csv", "statistical-assumptions-and-sensitivity.csv", "statistical-report.md", "data-provenance-audit.json", "reproduce_stats.py"):
        if not (out / req).is_file():
            errs.append(f"missing_deliverable:{{req}}")
    res_p = out / "result.json"
    if res_p.is_file():
        try:
            def _bad_const(val):
                raise ValueError(f"non-finite JSON constant: {{val}}")
            json.loads(res_p.read_text(encoding="utf-8"), parse_constant=_bad_const)
        except Exception as exc:
            errs.append(f"invalid_result_json:{{exc}}")
    audit_p = out / "data-provenance-audit.json"
    if audit_p.is_file():
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        for rec in audit.get("input_files", []):
            fp = inp / rec["source_rel"]
            if not fp.is_file() or sha256_file(fp) != rec["sha256"]:
                errs.append(f"input_hash_changed:{{rec['source_rel']}}")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: statistical deliverables, provenance audit, and input immutability verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def _render_diag_group_svg(title: str, y_label: str, gstats: dict[str, dict[str, Any]], out_svg: pathlib.Path) -> None:
    keys = sorted(k for k, v in gstats.items() if v.get("mean") is not None)
    if not keys:
        return
    W, H = 540.0, 300.0
    ml, mr, mt, mb = 64.0, 22.0, 36.0, 52.0
    gw, gh = W - ml - mr, H - mt - mb
    hi = max(0.0, max(gstats[k]["mean"] + (gstats[k].get("sd") or 0.0) for k in keys)) * 1.12
    lo = min(0.0, min(gstats[k]["mean"] - (gstats[k].get("sd") or 0.0) for k in keys))
    if hi == lo:
        hi = lo + 1.0
    pal = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
    def my(v: float) -> float:
        return mt + gh * (1.0 - (v - lo) / (hi - lo))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="22" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="12" font-weight="bold">{html.escape(title)}</text>',
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <line x1="{ml}" y1="{mt+gh}" x2="{ml+gw}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <text x="16" y="{mt+gh/2:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9.5" transform="rotate(-90 16 {mt+gh/2:.1f})">{html.escape(y_label)}</text>',
    ]
    for k_i in range(5):
        yv = lo + k_i * (hi - lo) / 4.0
        yy = my(yv)
        lines.append(f'  <line x1="{ml}" y1="{yy:.1f}" x2="{ml+gw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="0.7"/>')
        lines.append(f'  <text x="{ml-6}" y="{yy+3:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{yv:.4g}</text>')
    bw = min(54.0, (gw / len(keys)) * 0.56)
    y0 = my(0.0)
    for i, gk in enumerate(keys):
        st = gstats[gk]
        cx = ml + (i + 0.5) * (gw / len(keys))
        yy = my(st["mean"])
        sd = st.get("sd") or 0.0
        lines.append(f'  <rect x="{cx-bw/2:.1f}" y="{min(yy, y0):.1f}" width="{bw:.1f}" height="{abs(y0-yy):.1f}" fill="{pal[i % len(pal)]}" stroke="#111" stroke-width="0.6"/>')
        lines.append(f'  <line x1="{cx:.1f}" y1="{my(st["mean"]+sd):.1f}" x2="{cx:.1f}" y2="{my(st["mean"]-sd):.1f}" stroke="#111" stroke-width="1.1"/>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+15:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{html.escape(gk[:16])}</text>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+28:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">n={st.get("n", "")}</text>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _render_diag_scatter_svg(title: str, subtitle: str, x_lbl: str, y_lbl: str, xs: list[float], ys: list[float], out_svg: pathlib.Path, zero_hline: bool = False) -> None:
    if len(xs) < 2:
        return
    W, H = 520.0, 310.0
    ml, mr, mt, mb = 64.0, 22.0, 40.0, 48.0
    gw, gh = W - ml - mr, H - mt - mb
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if zero_hline:
        ymin, ymax = min(ymin, 0.0), max(ymax, 0.0)
    px = (xmax - xmin) * 0.06 if xmax > xmin else 1.0
    py = (ymax - ymin) * 0.08 if ymax > ymin else 1.0
    xmin, xmax, ymin, ymax = xmin - px, xmax + px, ymin - py, ymax + py
    def mx(v: float) -> float: return ml + gw * (v - xmin) / (xmax - xmin)
    def my(v: float) -> float: return mt + gh * (1.0 - (v - ymin) / (ymax - ymin))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="20" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="11.5" font-weight="bold">{html.escape(title)}</text>',
        f'  <text x="{W/2:.1f}" y="33" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5" fill="#475569">{html.escape(subtitle)}</text>',
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <line x1="{ml}" y1="{mt+gh}" x2="{ml+gw}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <text x="{ml+gw/2:.1f}" y="{H-10:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9.5">{html.escape(x_lbl)}</text>',
        f'  <text x="16" y="{mt+gh/2:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9.5" transform="rotate(-90 16 {mt+gh/2:.1f})">{html.escape(y_lbl)}</text>',
    ]
    for k_i in range(5):
        xv = xmin + k_i * (xmax - xmin) / 4.0
        yv = ymin + k_i * (ymax - ymin) / 4.0
        lines.append(f'  <line x1="{ml}" y1="{my(yv):.1f}" x2="{ml+gw}" y2="{my(yv):.1f}" stroke="#e5e7eb" stroke-width="0.7"/>')
        lines.append(f'  <text x="{ml-6}" y="{my(yv)+3:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8">{yv:.4g}</text>')
        lines.append(f'  <text x="{mx(xv):.1f}" y="{mt+gh+14:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8">{xv:.4g}</text>')
    if zero_hline:
        lines.append(f'  <line x1="{ml}" y1="{my(0.0):.1f}" x2="{ml+gw}" y2="{my(0.0):.1f}" stroke="#D55E00" stroke-width="1.2" stroke-dasharray="4,3"/>')
    step = max(1, len(xs) // 500)
    for i in range(0, len(xs), step):
        lines.append(f'  <circle cx="{mx(xs[i]):.1f}" cy="{my(ys[i]):.1f}" r="2.4" fill="#0072B2" fill-opacity="0.65"/>')
    lines.append("</svg>")
    write_text_lf(out_svg, "\n".join(lines))


def _emit_diagnostic_charts(
    computed_results: list[dict[str, Any]],
    analyses_spec: list[dict[str, Any]],
    input_dir: pathlib.Path,
    output_dir: pathlib.Path,
    plot_payloads: dict[str, Any] | None = None,
) -> list[str]:
    """Emit lightweight pure-stdlib editable SVG diagnostic charts using exact included analysis rows."""
    written: list[str] = []
    payloads = plot_payloads or {}
    for r in computed_results:
        if len(written) >= 6 or r.get("status") != "ok":
            continue
        aid = r.get("analysis_id", "AN")
        atype = r.get("analysis_type", "")
        pdata = payloads.get(aid) or {}
        try:
            if atype == "two_group_comparison" and r.get("stats_a") and r.get("stats_b"):
                fn = f"diag_{aid}_groups.svg"
                _render_diag_group_svg(
                    f"{aid}: {r.get('y_col')} by {r.get('group_col')} (Mean +/- SD)",
                    str(r.get("y_col", "")),
                    {str(r["group_a"]): r["stats_a"], str(r["group_b"]): r["stats_b"]},
                    output_dir / fn,
                )
                written.append(fn)
            elif atype == "multi_group_comparison" and r.get("by_group"):
                fn = f"diag_{aid}_groups.svg"
                _render_diag_group_svg(
                    f"{aid}: {r.get('y_col')} by {r.get('group_col')} (Mean +/- SD)",
                    str(r.get("y_col", "")),
                    r["by_group"],
                    output_dir / fn,
                )
                written.append(fn)
            elif atype == "ols_regression" and r.get("coefficients"):
                fitted = list(pdata.get("fitted") or [])
                resids = list(pdata.get("resids") or [])
                if len(fitted) >= 3 and len(fitted) == len(resids):
                    y_c = str(r.get("y_col", ""))
                    bp = r.get("breusch_pagan") or {}
                    sub = f"n={len(fitted)}, R2={r.get('r_squared')}, DW={r.get('durbin_watson')}, BP p={bp['p_value']:.4g}" if bp.get("p_value") is not None else f"n={len(fitted)}, R2={r.get('r_squared')}"
                    fn = f"diag_{aid}_residuals.svg"
                    _render_diag_scatter_svg(f"{aid}: OLS Residuals vs Fitted ({y_c})", sub, "Fitted Value", "Residual", fitted, resids, output_dir / fn, zero_hline=True)
                    written.append(fn)
            elif atype == "correlation":
                xs = list(pdata.get("xs") or [])
                ys = list(pdata.get("ys") or [])
                if len(xs) >= 3 and len(xs) == len(ys):
                    xc, yc = str(r.get("x_col", "")), str(r.get("y_col", ""))
                    sub = f"n={len(xs)}, Pearson r={r['pearson']['r']:.3f}, Spearman rho={r['spearman']['rho']:.3f}"
                    fn = f"diag_{aid}_scatter.svg"
                    _render_diag_scatter_svg(f"{aid}: {yc} vs {xc}", sub, xc, yc, xs, ys, output_dir / fn)
                    written.append(fn)
        except Exception:
            continue
    return written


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
    plot_payloads: dict[str, Any] = {}
    for item in analyses_spec:
        if not isinstance(item, dict):
            errors.append("analyses[] items must be JSON objects.")
            continue
        r, errs, warns = _run_analysis(item, input_dir, plot_out=plot_payloads)
        computed_results.append(r)
        errors.extend(errs)
        warnings.extend(warns)

    _apply_holm_bonferroni(computed_results)
    result_by_id = {r["analysis_id"]: r for r in computed_results}
    if len(result_by_id)!=len(computed_results):errors.append("Duplicate analysis_id; interpretations are ambiguous")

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
            "source_row_count", "n_included", "excluded_rows", "recommended_test", "primary_p_value",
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
            "n_included":r.get("n_included",""), "excluded_rows":r.get("excluded_rows",""),
            "recommended_test": r.get("recommended_test",r.get("analysis_type","")),
            "primary_p_value": r.get("primary_p_value", ""),
            "p_value_holm": r.get("p_value_holm", ""),
            "primary_effect_size": r.get("primary_effect_size", ""),
            "status": r.get("status", ""),
        })
    write_text_lf(output_dir / "statistical-results.csv", csv_buf.getvalue())

    sens_buf = io.StringIO()
    sw = csv.DictWriter(
        sens_buf,
        fieldnames=[
            "analysis_id", "analysis_type", "recommended_test", "levene_p",
            "breusch_pagan_p", "resid_normality_p",
            "primary_p_value", "p_value_holm", "effect_magnitude", "practical_alignment",
            "outliers_excluded", "primary_p_trimmed", "significance_robust_alpha05", "status",
        ],
    )
    sw.writeheader()
    for r in computed_results:
        sn = r.get("sensitivity_without_iqr_outliers") or {}
        lv = r.get("levene_median") or {}
        bp = r.get("breusch_pagan") or {}
        rsh = r.get("residual_shapiro") or {}
        rdiag = r.get("residual_diagnostics") or {}
        sp_p = r.get("significance_vs_practical") or {}
        rn_p = rsh.get("p_value") if rsh.get("p_value") is not None else rdiag.get("jb_p_value", "")
        sw.writerow({
            "analysis_id": r.get("analysis_id", ""),
            "analysis_type": r.get("analysis_type", ""),
            "recommended_test": r.get("recommended_test", r.get("analysis_type", "")),
            "levene_p": lv.get("p_value", ""),
            "breusch_pagan_p": bp.get("p_value", ""),
            "resid_normality_p": rn_p if rn_p is not None else "",
            "primary_p_value": r.get("primary_p_value", ""),
            "p_value_holm": r.get("p_value_holm", ""),
            "effect_magnitude": sp_p.get("effect_magnitude", ""),
            "practical_alignment": sp_p.get("alignment", ""),
            "outliers_excluded": sn.get("outliers_excluded", 0) if sn else 0,
            "primary_p_trimmed": sn.get("primary_p_trimmed", "") if sn else "",
            "significance_robust_alpha05": sn.get("significance_robust_alpha05", "") if sn else "",
            "status": r.get("status", ""),
        })
    sens_csv_text = sens_buf.getvalue()
    write_text_lf(output_dir / "statistical-assumptions-and-sensitivity.csv", sens_csv_text)

    diag_charts = _emit_diagnostic_charts(computed_results, analyses_spec, input_dir, output_dir, plot_payloads=plot_payloads)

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
    def _fmt_p(val: Any) -> str:
        if val is None:
            return "NA"
        try:
            fv = float(val)
            if not math.isfinite(fv):
                return "NA"
            return "<1e-15" if fv == 0.0 else f"{fv:.4g}"
        except Exception:
            return str(val)

    for r in computed_results:
        md_lines.append(f"### {r['analysis_id']} — `{r.get('analysis_type')}` on `{r.get('source_rel')}` (status=`{r.get('status')}`)")
        if "source_row_count" in r:
            md_lines.append(f"- Exact source rows: `N={r['source_row_count']}` (after deduplication=`{r.get('analyzed_rows_after_dedup')}`, dedup_removed=`{r.get('dedup_removed', 0)}`)")
        if "n_included" in r:
            md_lines.append(f"- Complete eligible rows after deduplication = {r['n_included']}, excluded = {r['excluded_rows']}")
        if r.get("units"):
            md_lines.append("- Declared units — "+", ".join(f"{k} ({v})" for k,v in r["units"].items()))
        for col, info in r.get("field_audit",{}).items():
            md_lines.append(f"- Field {col} — {info['missing']} missing, {info['invalid_numeric']} invalid numeric values")
        if "group_counts" in r:
            md_lines.append("- Valid outcomes by group — "+str(r["group_counts"]))
        if "levene_median" in r:
            md_lines.append("- Median-centered Levene diagnostic — "+str(r["levene_median"]))
        if r.get("inferential"):
            md_lines.append(f"- Recommended test: `{r.get('recommended_test', '')}` | primary p=`{_fmt_p(r.get('primary_p_value'))}` | Holm-adjusted p=`{_fmt_p(r.get('p_value_holm', r.get('primary_p_value')))}`")
            md_lines.append(f"- Effect size(s): `{r.get('primary_effect_size', '')}`")
        if r.get("welch_t"):
            w = r["welch_t"]
            md_lines.append(f"- {r['group_a']} minus {r['group_b']} mean difference {w['mean_diff']:.8g}, Welch 95% CI {w['ci95_diff']}. This interval concerns the mean, independent of the rank test.")
        if "ci95_diff" in r:
            md_lines.append(f"- {r['contrast']} mean difference {r['mean_diff']:.8g}, paired 95% CI {r['ci95_diff']}, df {r['df']}")
        if "spearman" in r:
            bci = r["spearman"].get("bootstrap_ci95")
            bci_txt = f"; bootstrap 95% CI {bci}" if bci else ""
            md_lines.append(f"- Spearman rho {r['spearman']['rho']:.8g} ({r['spearman']['method']}{bci_txt}). The Fisher interval applies to Pearson r only.")
        if r.get("mann_whitney_u") and r["mann_whitney_u"].get("bootstrap_ci95_median_diff"):
            mw = r["mann_whitney_u"]
            md_lines.append(f"- Non-parametric median difference {mw['median_diff']} (bootstrap 95% CI {mw['bootstrap_ci95_median_diff']}).")
        if r.get("sensitivity_without_iqr_outliers"):
            sn = r["sensitivity_without_iqr_outliers"]
            md_lines.append(f"- IQR outlier sensitivity (`outliers_excluded={sn['outliers_excluded']}`, `n_trimmed={sn['n_trimmed']}`): trimmed p=`{_fmt_p(sn['primary_p_trimmed'])}`, robust_at_0.05=`{sn['significance_robust_alpha05']}`.")
        if r.get("recommended_test")=="welch_anova" and r.get("welch_anova"):
            wa = r["welch_anova"]
            md_lines.append(f"- Welch F({wa['df_between']}, {wa['df_within']:.6g}) = {wa['f_stat']:.8g}. Eta and omega describe the ordinary ANOVA decomposition.")
        if r.get("pairwise_posthoc"):
            md_lines.append("- Pairwise post-hoc (Holm-Bonferroni adjusted):")
            for pw in r["pairwise_posthoc"][:15]:
                md_lines.append(f"  - `{pw['pair']}`: mean_diff={pw['mean_diff']}, d={pw['cohen_d']}, rb={pw['rank_biserial_r']}, p_welch_holm={_fmt_p(pw['p_welch_holm'])}, p_mwu_holm={_fmt_p(pw['p_mwu_holm'])}")
        if r.get("durbin_watson") is not None:
            bp = r.get("breusch_pagan") or {}
            rsh = r.get("residual_shapiro") or {}
            rdiag = r.get("residual_diagnostics") or {}
            bp_txt = f", Breusch-Pagan LM={bp['lm_stat']} (df={bp['df']}, p={_fmt_p(bp['p_value'])}, heteroscedastic={bp['heteroscedastic_alpha05']})" if bp else ""
            rn_txt = f", Resid Shapiro-Wilk W={rsh['w_stat']} (p={_fmt_p(rsh['p_value'])})" if rsh else (f", Resid JB p={_fmt_p(rdiag['jb_p_value'])}" if rdiag.get("jb_p_value") is not None else "")
            md_lines.append(f"- Regression diagnostics: Durbin-Watson={r['durbin_watson']}, VIF={r.get('vif', {})}{bp_txt}{rn_txt}")
        for term in r.get("coefficients",[]):
            extra_c = f", std_beta={term['std_beta']}" if term.get("std_beta") is not None else ""
            if term.get("vif") is not None:
                extra_c += f", VIF={term['vif']}"
            md_lines.append(f"- {term['term']} estimate {term['estimate']:.8g}, 95% CI {term.get('ci95','unavailable')}{extra_c}")
        if "overall" in r:
            ov = r["overall"]
            md_lines.append(f"- Overall `{r.get('y_col')}`: n={ov['n']}, mean={ov['mean']} (SD={ov['sd']}, 95pct CI [{ov['ci95_low']}, {ov['ci95_high']}]), median={ov['median']} (IQR [{ov['q1']}, {ov['q3']}]), skew={ov['skewness']}, outliers={ov['iqr_outlier_count']}, normality=`{ov['normality_assessment']}`")
        md_lines.append("")

    sv_rows = [r for r in computed_results if r.get("significance_vs_practical")]
    if sv_rows:
        md_lines.extend([
            "## 2b. Statistical Significance vs. Practical/Scientific Significance",
            "| ID | Test | p_holm | Stat. Sig. (<0.05) | Effect Metric | Magnitude | Alignment | Scientific Guidance |",
            "|---|---|---:|---|---|---:|---|---|",
        ])
        for r in sv_rows:
            sv = r["significance_vs_practical"]
            ev = f"{sv['effect_value']:.4f}" if sv.get("effect_value") is not None else "NA"
            ph_v = float(r.get("p_value_holm", r.get("primary_p_value")))
            ph_s = "<1e-15" if ph_v == 0.0 else f"{ph_v:.4g}"
            md_lines.append(
                f"| `{r['analysis_id']}` | `{r.get('recommended_test', '')}` | `{ph_s}` | "
                f"`{sv['statistically_significant_holm_05']}` | `{sv['effect_metric']}={ev}` | `{sv['effect_magnitude']}` | "
                f"`{sv['alignment']}` | {sv['guidance']} |"
            )
        md_lines.append("")
    if diag_charts:
        md_lines.extend(["## 2c. Lightweight Diagnostic Plots", *[f"- `{c}`" for c in diag_charts], ""])

    if warnings:
        md_lines.extend(["### Analysis warnings", *["- "+w for w in warnings], ""])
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

    write_json_lf(output_dir/"statistics.snapshot.json",computed_results)
    import shutil
    for source in [pathlib.Path(__file__),pathlib.Path(__file__).with_name("core_guardrails.py")]:
        shutil.copyfile(source,output_dir/source.name)
    write_text_lf(output_dir/"reproduce_stats.py",'"""Usage: python3 reproduce_stats.py INPUT NEW_DIRECTORY. Recompute from the source snapshot configuration."""\nimport sys,json\nfrom pathlib import Path\nsys.dont_write_bytecode=True\nroot=Path(__file__).resolve().parent\ninp=Path(sys.argv[1]) if len(sys.argv)>1 else Path("/input")\ndest=Path(sys.argv[2]) if len(sys.argv)>2 else root/"recomputed"\nimport hashlib\nfor rec in json.loads((root/"data-provenance-audit.json").read_text(encoding="utf8"))["input_files"]:\n    source=inp/rec["source_rel"]\n    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=rec["sha256"]:raise ValueError("Input changed: "+str(source))\ndest.mkdir(exist_ok=False,parents=True)\nspec=json.loads((root/"stats-spec.snapshot.json").read_text(encoding="utf8"))\nimport stats_engine as engine\nitems=[]\nfor task in spec["analyses"]:\n    r,e,w=engine._run_analysis(task,inp)\n    if e:raise ValueError(e)\n    items.append(r)\nengine._apply_holm_bonferroni(items)\nengine.write_json_lf(dest/"recomputed.json",items)\nexpected=json.loads((root/"statistics.snapshot.json").read_text(encoding="utf8"))\nif items!=expected:raise ValueError("results changed; inspect recomputed.json")\nprint("Recomputed",len(items),"analyses; results match")\n')
    write_text_lf(output_dir / "verify_stats_analysis.py", _render_verify_script())
    write_json_lf(output_dir / "stats-spec.snapshot.json", spec)

    provenance = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_provenance_notes": spec.get("dataset_provenance_notes", ""),
        "source_parity": m_index.get("source_parity", []),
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
    raw_contract = case_obj.get("output_contract", {}) if isinstance(case_obj, dict) else {}
    req_files_raw = raw_contract.get("required_files", contract_schema.get("required_files", [])) if isinstance(raw_contract, dict) else []
    req_files = req_files_raw if isinstance(req_files_raw, list) else []
    extra_deliv = list(diag_charts)
    if "assumptions-and-sensitivity.csv" in req_files:
        write_text_lf(output_dir / "assumptions-and-sensitivity.csv", sens_csv_text)
        extra_deliv.append("assumptions-and-sensitivity.csv")
    deliverables_list = [
        "result.json",
        "statistical-results.csv",
        "statistical-assumptions-and-sensitivity.csv",
        "statistical-report.md",
        "data-provenance-audit.json",
        "stats-spec.snapshot.json",
        "reproduce_stats.py",
        "operations-log.json",
        "validation.json",
        "verify_stats_analysis.py",
        *extra_deliv,
    ]
    engine_owned = {
        "result.json", "validation.json", "statistical-results.csv",
        "statistical-assumptions-and-sensitivity.csv", "assumptions-and-sensitivity.csv",
        "statistical-report.md", "data-provenance-audit.json", "stats-spec.snapshot.json",
        "reproduce_stats.py", "operations-log.json", "verify_stats_analysis.py",
    }
    file_warnings: list[str] = []
    if not isinstance(req_files_raw, list):
        file_warnings.append("output_contract.required_files must be a list of filenames")
    else:
        pending_files = {"result.json", "validation.json"}
        produced_files = {d for d in deliverables_list if d not in pending_files and (output_dir / d).is_file()}
        for item in req_files:
            if not isinstance(item, str) or not item.strip():
                file_warnings.append(f"Invalid required filename: {item!r}")
                continue
            nm = item.strip().removeprefix("/app/output/").removeprefix("./")
            if nm in pending_files or nm in produced_files:
                continue
            is_engine_owned = (nm in engine_owned) or (nm.startswith("diag_") and nm.endswith(".svg"))
            if not is_engine_owned and (output_dir / nm).is_file() and (output_dir / nm).stat().st_size > 0:
                if nm not in deliverables_list:
                    deliverables_list.append(nm)
                continue
            file_warnings.append(f"Missing required output: {item}")
    if file_warnings:
        warnings.extend([f"[required_files] {fw}" for fw in file_warnings])
        ops_log["warnings"] = warnings
        write_json_lf(output_dir / "operations-log.json", ops_log)
    status_enum = parse_status_enum(contract_schema)
    raw_status = "completed" if not errors else "partial"
    final_status = map_status_to_enum(raw_status, status_enum) if status_enum else raw_status

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": final_status,
        "study_design": study_design,
        "dataset_provenance_notes": spec.get("dataset_provenance_notes", ""),
        "csv_sqlite_parity": m_index.get("source_parity", []),
        "cleaning_rules": cleaning_rules,
        "statistical_results": computed_results,
        "inferential_tests": [
            {
                "analysis_id": r["analysis_id"], "analysis_type": r.get("analysis_type"),
                "recommended_test": r.get("recommended_test"), "primary_p_value": r.get("primary_p_value"),
                "p_value_holm": r.get("p_value_holm"), "significance_vs_practical": r.get("significance_vs_practical"),
            }
            for r in computed_results if r.get("inferential")
        ],
        "effect_sizes_ci": [
            {
                "analysis_id": r["analysis_id"], "primary_effect_size": r.get("primary_effect_size"),
                "welch_ci95_diff": (r.get("welch_t") or {}).get("ci95_diff"),
                "bootstrap_ci95_median_diff": (r.get("mann_whitney_u") or {}).get("bootstrap_ci95_median_diff"),
                "pearson_ci95": (r.get("pearson") or {}).get("ci95"),
                "spearman_bootstrap_ci95": (r.get("spearman") or {}).get("bootstrap_ci95"),
                "breusch_pagan": r.get("breusch_pagan"),
            }
            for r in computed_results if r.get("inferential")
        ],
        "sensitivity_analysis": [
            {"analysis_id": r["analysis_id"], "sensitivity_without_iqr_outliers": r["sensitivity_without_iqr_outliers"]}
            for r in computed_results if r.get("sensitivity_without_iqr_outliers")
        ],
        "interpretations": interpretations,
        "exceptions": spec.get("exceptions", []),
        "summary": answer_text or f"Processed {len(computed_results)} analyses. {sum(bool(r.get('inferential')) for r in computed_results)} primary tests entered Holm adjustment. Review individual statuses and assumptions.",
        "deliverables": deliverables_list,
        "sources": [it["source_rel"] for it in m_index.get("inventory", []) if it.get("readable")],
        "uncertainty": [
            *warnings,
            "Observational snapshot analyses quantify association and group differences; they do not establish causality without experimental randomization.",
        ],
        "change_records": cleaning_rules,
    }
    extra_cf = spec.get("contract_fields")
    if isinstance(extra_cf, dict):
        for key,value in extra_cf.items():
            if key in base_result and base_result[key]!=value:
                errors.append(f"contract_fields cannot override computed field {key}")
            else:
                base_result[key]=value
        if errors:
            base_result["status"] = map_status_to_enum("partial",status_enum) if status_enum else "partial"
            write_json_lf(output_dir / "operations-log.json", ops_log)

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
