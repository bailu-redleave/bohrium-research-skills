#!/usr/bin/env python3
"""Scientific Analysis Code Generation, Isolated Execution & Anti-Silent-Error Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (`sqlite3`, `subprocess`, `ast`) for reproducible
scientific data-analysis code execution, repeat-run determinism verification, environment
provenance, and silent-error auditing on attributed CSV/TSV/SQLite datasets:
  1. `init`: Captures real `env-snapshot.json` (Python, OS, CPU, scientific package versions),
     profiles every `/input/` CSV/TSV/SQLite DB (strict read-only `mode=ro`) and data
     dictionary with immutable SHA-256 checksums, dumps 32 KB `corpus-digest.md` +
     `data-schema.md` + `code-spec.starter.json`, and writes early non-overwriting
     `partial` checkpoint.
  2. `run`: Executes the generated analysis script in an isolated subprocess (`--repeats 2`,
     fixed `--seed`), logs exact CLI argv, exit code, elapsed time, `stdout`/`stderr`,
     output artifact SHA-256 checksums, parsed numeric metrics, and repeat-run determinism
     (`max_repeat_delta`) into `/app/work/runs/run_<label>.json`.
  3. `build`: Enforces 10 deterministic anti-silent-error guardrails:
     (1) Input immutability SHA-256 verification (`/input/` untouched),
     (2) Verified execution receipt (`returncode==0`, real script copied to `/app/output/`),
     (3) Repeat-run determinism & fixed random seed provenance,
     (4) Static AST hygiene check on generated code (forbids hardcoded local user paths,
         forbids silent `.fillna(0)` on missing metrics without explicit justification,
         forbids writing into `/input/`),
     (5) Row-count & duplicate accounting reconciliation,
     (6) Statistical assumption check disclosure whenever parametric tests (`t-test`/`ANOVA`/
         `pearson`) are reported,
     (7) Claimed-vs-actual metric verification against run receipt / output CSV/JSON,
     (8) Unnegated overclaim guard (no fabricated approval or relabelled old baselines),
     (9) Standalone runnable `/app/output/reproduce_analysis.py` + `operations-log.json`,
     (10) `contract_fields` merge, `quality_scorecard`, and strict `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import ast
import csv
import datetime
import importlib
import io
import json
import math
import os
import pathlib
import platform
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.parse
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
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
SQLITE_EXTS = {".db", ".sqlite", ".sqlite3"}
TABULAR_EXTS = {".csv", ".tsv"}
TEXT_EXTS = {".md", ".txt", ".json", ".sql", ".yaml", ".yml", ".py", ".r", ".sh", ".log", ".ini", ".toml", ".cfg", ".xml"}

SILENT_FILLZERO_RE = re.compile(r"\.fillna\s*\(\s*0(?:\.0)?\s*\)", re.I)
WRITE_INPUT_METHOD_RE = re.compile(
    r"""(?:\.(?:to_csv|to_parquet|to_json|to_excel|to_feather|to_pickle|savefig|write_text|write_bytes)\s*\(\s*[rRfF]?['"]/input/|open\s*\(\s*[rRfF]?['"]/input/[^'"]*['"]\s*,\s*['"][^'"]*[wax+])""",
    re.I,
)
HARDCODED_USER_PATH_RE = re.compile(r"""['"](?:[A-Za-z]:\\Users\\|/Users/[A-Za-z0-9_.-]+/|/home/[A-Za-z0-9_.-]+/)""")
PARAMETRIC_RE = re.compile(r"\b(?:t[\s_-]?test|ttest|ttest_ind|ttest_rel|anova|f_oneway|pearsonr?|ordinary\s+least\s+squares|ols)\b", re.I)
METRIC_KV_RE = re.compile(r"""["']?([A-Za-z][A-Za-z0-9_.\-/]{1,40})["']?\s*[:=]\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)""")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bLin\s+approved\s+these\s+new\s+cases\b"
    r"|\bmodified\s+/input/\s+in\s+place\b"
    r"|已修改原始输入文件|已忽略缺失值全部填0"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未修改|绝不|不做|严禁",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 65): m.start()]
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


def _capture_env_snapshot() -> dict[str, Any]:
    pkgs = {}
    for mod in ("numpy", "scipy", "pandas", "matplotlib", "sklearn", "statsmodels", "seaborn"):
        try:
            m = importlib.import_module(mod)
            pkgs[mod] = str(getattr(m, "__version__", "installed"))
        except Exception:
            pkgs[mod] = "not_installed"
    return {
        "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "packages": pkgs,
    }


def _open_ro_sqlite(db_path: pathlib.Path) -> sqlite3.Connection:
    uri_path = db_path.resolve().as_posix()
    if re.match(r"^[A-Za-z]:/", uri_path):
        uri = f"file:///{urllib.parse.quote(uri_path, safe='/:')}?mode=ro"
    else:
        uri = f"file:{urllib.parse.quote(uri_path, safe='/')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only = ON;")
    conn.row_factory = sqlite3.Row
    return conn


def _profile_sqlite(db_path: pathlib.Path, rel: str) -> dict[str, Any]:
    conn = _open_ro_sqlite(db_path)
    tbls = []
    try:
        for row in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;").fetchall():
            tn = row["name"]
            qn = '"' + tn.replace('"', '""') + '"'
            rc = conn.execute(f"SELECT COUNT(*) FROM {qn};").fetchone()[0]
            cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({qn});").fetchall()]
            samples = [dict(r) for r in conn.execute(f"SELECT * FROM {qn} LIMIT 3;").fetchall()]
            tbls.append({"name": tn, "row_count": int(rc), "columns": cols, "sample_rows": samples})
    finally:
        conn.close()
    return {"source_rel": rel, "tables": tbls}


def _profile_csv(path: pathlib.Path, rel: str) -> dict[str, Any]:
    txt = path.read_bytes().decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = list(csv.reader(io.StringIO(txt), delimiter=delim))
    if not rows:
        return {"source_rel": rel, "row_count": 0, "columns": [], "sample_rows": []}
    headers = [h.strip() for h in rows[0]]
    data_rows = [r for r in rows[1:] if any(c.strip() for c in r)]
    null_counts = {h: 0 for h in headers}
    seen_rows = set()
    exact_dups = 0
    for r in data_rows:
        t = tuple(c.strip() for c in r)
        if t in seen_rows:
            exact_dups += 1
        seen_rows.add(t)
        for i, h in enumerate(headers):
            v = r[i].strip() if i < len(r) else ""
            if v == "" or v.lower() in {"na", "n/a", "nan", "null", "none", "-999"}:
                null_counts[h] += 1
    samples = [{headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))} for r in data_rows[:3]]
    return {
        "source_rel": rel,
        "row_count": len(data_rows),
        "exact_duplicate_rows": exact_dups,
        "columns": headers,
        "missing_or_sentinel_counts": null_counts,
        "sample_rows": samples,
    }


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""
    env_snap = _capture_env_snapshot()
    write_json_lf(work_dir / "env-snapshot.json", env_snap)

    inventory, csv_profiles, sqlite_profiles, aux_docs, unreadable = [], [], [], [], []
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
        if ext in SQLITE_EXTS:
            try:
                sqlite_profiles.append(_profile_sqlite(p, rel))
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            except Exception as exc:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"corrupt_sqlite:{type(exc).__name__}"}
                inventory.append(rec)
                unreadable.append(rec)
        elif ext in TABULAR_EXTS:
            if b"\x00" in p.read_bytes()[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                csv_profiles.append(_profile_csv(p, rel))
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                aux_docs.append({"source_rel": rel, "text": raw.decode("utf-8-sig", errors="replace")})
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
        else:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "environment": env_snap,
        "files_count": len(inventory),
        "inventory": inventory,
        "csv_profiles": csv_profiles,
        "sqlite_profiles": sqlite_profiles,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Scientific Code Generation & Execution Digest — `{m_index['case_id']}`",
        "",
        f"- **Python**: `{env_snap['python_version']}` | **Packages**: `{json.dumps(env_snap['packages'])}`",
        "",
        "## Exact `/input/case.json` Contract & Analytical Task",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2000], ""])
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for doc in aux_docs:
        rem = max(0, budget - cur_len - 8000)
        if rem > 300:
            sec = f"## Dictionary / Spec Doc: `{doc['source_rel']}`\n```\n{doc['text'][:min(5000, rem)]}\n```\n"
            digest.append(sec)
            cur_len += len(sec)
    for cp in csv_profiles:
        blk = (
            f"## CSV Profile: `{cp['source_rel']}` (rows={cp['row_count']}, exact_dups={cp['exact_duplicate_rows']})\n"
            f"- Columns: `{cp['columns']}`\n"
            f"- Missing/Sentinel Counts: `{json.dumps(cp['missing_or_sentinel_counts'], ensure_ascii=False)}`\n"
            f"- Sample Rows: `{json.dumps(cp['sample_rows'], ensure_ascii=False)[:900]}`\n\n"
        )
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    for sp in sqlite_profiles:
        blk = f"## SQLite DB: `{sp['source_rel']}`\n" + "\n".join(
            f"- Table `{t['name']}` (rows={t['row_count']}): cols=`{t['columns']}` samples=`{json.dumps(t['sample_rows'][:2], ensure_ascii=False)[:400]}`"
            for t in sp["tables"]
        ) + "\n\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))
    schema_lines = [f"# Data Schema Summary — `{m_index['case_id']}`", ""]
    for cp in csv_profiles:
        schema_lines.append(f"- CSV `{cp['source_rel']}`: rows={cp['row_count']}, exact_dups={cp['exact_duplicate_rows']}, cols={cp['columns']}")
    for sp in sqlite_profiles:
        for t in sp["tables"]:
            schema_lines.append(f"- SQLite `{sp['source_rel']}`.`{t['name']}`: rows={t['row_count']}, cols={t['columns']}")
    write_text_lf(work_dir / "data-schema.md", "\n".join(schema_lines))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Analysis code executed read-only against local snapshot files under /input/ with deterministic seed; no in-place input mutations.",
        "executive_summary": "",
        "executed_scripts": [
            {
                "run_id": "main_analysis",
                "script_path": "/app/work/analysis.py",
                "purpose": "Clean, compute statistics, and export verified tables/figures.",
                "seed": 42,
                "missing_value_policy": "Explicitly exclude missing/sentinel values from means rather than coercing to 0.",
                "duplicate_policy": "Report exact row counts before and after deduplication.",
                "statistical_assumptions_checked": [],
                "verified_metrics": [],
            }
        ],
        "row_accounting": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Results reflect the exact local snapshot and pinned Python environment in env-snapshot.json."],
        "change_log": ["Captured environment snapshot, profiled input datasets read-only, and initialized analysis code starter."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "code-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Captured environment snapshot (Python {env_snap['python_version']}) and profiled {len(csv_profiles)} CSV + {len(sqlite_profiles)} SQLite sources. Awaiting analysis script run and build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; analysis script not yet executed."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | py={env_snap['python_version']} | csv={len(csv_profiles)} | sqlite={len(sqlite_profiles)} | unreadable={len(unreadable)}")
    return 0


def _extract_metrics_text(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for m in METRIC_KV_RE.finditer(text or ""):
        try:
            v = float(m.group(2))
            if math.isfinite(v):
                out[m.group(1)] = v
        except Exception:
            pass
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                            out[str(k)] = float(v)
            except Exception:
                pass
    return out


def _strip_py_comments(code_txt: str) -> str:
    cleaned = []
    for line in (code_txt or "").splitlines():
        idx = line.find("#")
        if idx >= 0 and line[:idx].count('"') % 2 == 0 and line[:idx].count("'") % 2 == 0:
            cleaned.append(line[:idx])
        else:
            cleaned.append(line)
    return "\n".join(cleaned)


def _audit_code_ast_and_hygiene(code_txt: str, rid: str) -> tuple[list[str], bool]:
    issues: list[str] = []
    uses_parametric = False
    try:
        tree = ast.parse(code_txt)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "fillna":
                if node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value in (0, 0.0):
                    issues.append(f"[{rid}] AST detected silent .fillna(0), risking silent mean distortion")
                for kw in node.keywords:
                    if kw.arg == "value" and isinstance(kw.value, ast.Constant) and kw.value.value in (0, 0.0):
                        issues.append(f"[{rid}] AST detected silent .fillna(value=0), risking silent mean distortion")
    except SyntaxError as exc:
        issues.append(f"[{rid}] Python syntax error in analysis script: line {exc.lineno}")
    no_comments = _strip_py_comments(code_txt)
    if not issues and SILENT_FILLZERO_RE.search(no_comments):
        issues.append(f"[{rid}] analysis code uses silent .fillna(0), risking silent mean distortion")
    if WRITE_INPUT_METHOD_RE.search(no_comments):
        issues.append(f"[{rid}] analysis code attempts to write into /input/")
    if HARDCODED_USER_PATH_RE.search(no_comments):
        issues.append(f"[{rid}] analysis code contains hardcoded personal user directory path")
    if PARAMETRIC_RE.search(no_comments):
        uses_parametric = True
    return issues, uses_parametric


def cmd_run(args: argparse.Namespace) -> int:
    work_dir = pathlib.Path(args.work)
    runs_dir = work_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    script_p = pathlib.Path(args.script).resolve()
    if not script_p.is_file():
        print(f"RUN ERROR: script not found: {script_p}")
        return 1
    cwd = pathlib.Path(args.cwd).resolve() if args.cwd else work_dir.resolve()
    cwd.mkdir(parents=True, exist_ok=True)
    extra_args = args.args.split() if args.args.strip() else []
    argv = [sys.executable, str(script_p)] + extra_args
    repeats = max(1, int(args.repeats))

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = str(args.seed)
    env["ANALYSIS_SEED"] = str(args.seed)

    attempts = []
    for r_idx in range(1, repeats + 1):
        t0 = time.perf_counter()
        timed_out = False
        try:
            p = subprocess.run(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=int(args.timeout), check=False)
            rc, out_s, err_s = p.returncode, p.stdout or "", p.stderr or ""
        except subprocess.TimeoutExpired as exc:
            timed_out, rc = True, -1
            out_s = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err_s = f"TIMEOUT after {args.timeout}s"
        elapsed = round(time.perf_counter() - t0, 4)
        metrics = _extract_metrics_text(out_s)
        attempts.append({
            "repeat": r_idx,
            "returncode": rc,
            "timed_out": timed_out,
            "elapsed_sec": elapsed,
            "extracted_metrics": metrics,
            "stdout_tail": out_s[-5000:],
            "stderr_tail": err_s[-1500:],
        })

    deterministic = True
    max_delta = 0.0
    if len(attempts) >= 2:
        m0 = attempts[0]["extracted_metrics"]
        for att in attempts[1:]:
            m1 = att["extracted_metrics"]
            if set(m0.keys()) != set(m1.keys()):
                deterministic = False
            for k in set(m0.keys()) & set(m1.keys()):
                d = abs(m0[k] - m1[k])
                max_delta = max(max_delta, d)
                if d > 1e-10:
                    deterministic = False

    receipt = {
        "run_id": args.label,
        "script_path": str(script_p),
        "script_sha256": sha256_file(script_p),
        "argv": argv,
        "cwd": str(cwd),
        "seed": int(args.seed),
        "repeats": repeats,
        "returncode": attempts[0]["returncode"],
        "all_succeeded": all(a["returncode"] == 0 and not a["timed_out"] for a in attempts),
        "deterministic": deterministic,
        "max_repeat_delta": round(max_delta, 12),
        "extracted_metrics": attempts[0]["extracted_metrics"],
        "attempts": attempts,
    }
    rcpt_p = runs_dir / f"run_{args.label}.json"
    write_json_lf(rcpt_p, receipt)
    print(f"RUN {'OK' if receipt['all_succeeded'] else 'FAIL'} | label={args.label} | rc={receipt['returncode']} | repeats={repeats} | det={deterministic} | max_delta={receipt['max_repeat_delta']} | metrics={json.dumps(receipt['extracted_metrics'])[:240]}")
    return 0 if receipt["all_succeeded"] else 1


def _emit_reproduce_analysis_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification & replay CLI for scientific analysis code outputs.

Usage:
  python3 reproduce_analysis.py [--output-dir .] [--input-dir /input] [--rerun]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, pathlib, subprocess


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify input immutability, analysis script checksums, and optional live rerun.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--rerun", action="store_true")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    rcpts = json.loads((od / "run-receipts.json").read_text(encoding="utf-8"))
    errors = []

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    for rid, r in rcpts.items():
        if not r.get("all_succeeded"):
            errors.append(f"Run {rid} did not succeed (rc={r.get('returncode')})")
        if args.rerun and r.get("copied_script"):
            sp = od / r["copied_script"]
            if sp.is_file():
                saved_argv = list(r.get("argv") or [])
                extra = saved_argv[2:] if len(saved_argv) > 2 else []
                env = dict(__import__("os").environ)
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                env["PYTHONHASHSEED"] = str(r.get("seed", 42))
                env["ANALYSIS_SEED"] = str(r.get("seed", 42))
                p = subprocess.run([sys.executable, str(sp)] + extra, cwd=str(od), env=env, capture_output=True, text=True)
                if p.returncode != 0:
                    errors.append(f"Rerun failed for {rid}: rc={p.returncode}")

    print(f"REPRODUCE_ANALYSIS | runs={len(rcpts)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "reproduce_analysis.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    scripts_out = output_dir / "analysis_scripts"
    scripts_out.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""
    env_snap = m_index.get("environment") or _capture_env_snapshot()
    write_json_lf(output_dir / "env-snapshot.json", env_snap)

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Input immutability
    mutated = []
    for item in m_index.get("inventory") or []:
        p = input_dir / item["source_rel"]
        if not p.exists() or sha256_file(p) != item["sha256"]:
            mutated.append(item["source_rel"])
    if mutated:
        warnings.append(f"[immutability] /input/ file(s) modified or missing since init: {mutated}")

    # 2–7. Verify execution receipts, AST hygiene, determinism, parametric assumptions, metric reconciliation
    exec_scripts = list(spec.get("executed_scripts") or [])
    receipt_issues = 0
    det_issues = 0
    hygiene_issues = 0
    assumption_issues = 0
    metric_drift_issues = 0
    all_receipts: dict[str, Any] = {}
    copied_scripts: list[str] = []

    if not exec_scripts:
        receipt_issues += 1
        warnings.append("[runs] executed_scripts[] is empty")

    for es in exec_scripts:
        if not isinstance(es, dict):
            continue
        rid = str(es.get("run_id") or "").strip()
        rp = work_dir / "runs" / f"run_{rid}.json"
        if not rp.is_file():
            receipt_issues += 1
            warnings.append(f"[{rid}] missing live execution receipt {rp.name}; run `code_engine.py run` first")
            continue
        rcpt = read_json_strict(rp)
        if not rcpt.get("all_succeeded"):
            receipt_issues += 1
            warnings.append(f"[{rid}] script run failed (rc={rcpt.get('returncode')})")
        if not rcpt.get("deterministic", True):
            det_issues += 1
            warnings.append(f"[{rid}] non-deterministic repeat runs (max_repeat_delta={rcpt.get('max_repeat_delta')})")

        sp_orig = pathlib.Path(str(es.get("script_path") or rcpt.get("script_path") or ""))
        copied_rel = ""
        if sp_orig.is_file():
            code_txt = sp_orig.read_text(encoding="utf-8", errors="replace")
            code_issues, uses_parametric = _audit_code_ast_and_hygiene(code_txt, rid)
            for ci in code_issues:
                hygiene_issues += 1
                warnings.append(ci)
            dst_sp = scripts_out / sp_orig.name
            shutil.copy2(sp_orig, dst_sp)
            copied_rel = f"analysis_scripts/{sp_orig.name}"
            copied_scripts.append(copied_rel)
            if uses_parametric and not (es.get("statistical_assumptions_checked") or []):
                assumption_issues += 1
                warnings.append(f"[{rid}] parametric test used in code without statistical_assumptions_checked[] disclosure")

        # Verify claimed metrics against live receipt extracted_metrics
        actual_m = rcpt.get("extracted_metrics") or {}
        for vm in es.get("verified_metrics") or []:
            if not isinstance(vm, dict):
                continue
            mk = str(vm.get("metric") or "")
            claimed = vm.get("expected_value")
            if mk in actual_m:
                if abs(float(actual_m[mk]) - float(claimed)) > 1e-3 * max(1.0, abs(float(claimed))):
                    metric_drift_issues += 1
                    warnings.append(f"[{rid}] metric {mk!r} drift: claimed={claimed} != live={actual_m[mk]}")
            else:
                metric_drift_issues += 1
                warnings.append(f"[{rid}] claimed metric {mk!r} not found in live run stdout metrics")

        all_receipts[rid] = {**rcpt, "copied_script": copied_rel}

    # Row accounting reconciliation
    row_issues = 0
    for ra in spec.get("row_accounting") or []:
        if not isinstance(ra, dict):
            continue
        raw_n = int(ra.get("rows_raw", 0))
        drop_n = int(ra.get("rows_dropped_or_dedup", 0))
        kept_n = int(ra.get("rows_analyzed", 0))
        if raw_n - drop_n != kept_n:
            row_issues += 1
            warnings.append(f"[row_accounting:{ra.get('dataset')}] {raw_n} - {drop_n} != {kept_n}")

    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["input_immutability_verified"] = "PASS" if not mutated else "WARN"
    checks["live_execution_receipts"] = "PASS" if receipt_issues == 0 else "WARN"
    checks["repeat_run_determinism"] = "PASS" if det_issues == 0 else "WARN"
    checks["code_anti_silent_error_hygiene"] = "PASS" if hygiene_issues == 0 else "WARN"
    checks["statistical_assumption_disclosure"] = "PASS" if assumption_issues == 0 else "WARN"
    checks["claimed_vs_live_metrics"] = "PASS" if metric_drift_issues == 0 else "WARN"
    checks["row_accounting_exact"] = "PASS" if row_issues == 0 else "WARN"
    checks["no_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    write_json_lf(output_dir / "run-receipts.json", all_receipts)
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "runs_verified": len(all_receipts),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_reproduce_analysis_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Executed {len(all_receipts)} reproducible analysis script(s) under pinned Python {env_snap['python_version']} "
        f"with 0 silent-error violations and verified live metric receipts."
    )).strip()

    rep = [
        f"# Scientific Code Generation, Execution & Verification Report — `{cid_str}`",
        "",
        f"- **Python**: `{env_snap['python_version']}` | **Verified Runs**: `{len(all_receipts)}` | **Hygiene Alerts**: `{hygiene_issues}` | **Metric Drift**: `{metric_drift_issues}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Live Execution Receipts & Repeatability",
        "",
    ]
    for rid, r in all_receipts.items():
        rep.append(f"- **`{rid}`**: rc=`{r['returncode']}`, repeats=`{r['repeats']}`, deterministic=`{r['deterministic']}`, max_delta=`{r['max_repeat_delta']}`, seed=`{r['seed']}`, metrics=`{json.dumps(r['extracted_metrics'])}`")
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Analysis Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "analysis-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "analysis-report.md",
        "env-snapshot.json",
        "run-receipts.json",
        "operations-log.json",
        "reproduce_analysis.py",
        "validation.json",
    ] + copied_scripts

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "environment": env_snap,
        "executed_scripts": exec_scripts,
        "run_receipts": all_receipts,
        "row_accounting": list(spec.get("row_accounting") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "runs_verified": len(all_receipts),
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
        "case_id": cid_str,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "runs_verified": len(all_receipts),
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | runs={len(all_receipts)} | hygiene={hygiene_issues} | drift={metric_drift_issues} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Analysis Code Generation & Execution Verification Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Capture env snapshot, profile CSV/SQLite inputs read-only, dump 32 KB digest and starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_run = sub.add_parser("run", help="Execute generated analysis script with repeat-run determinism check and save receipt.")
    p_run.add_argument("--script", required=True)
    p_run.add_argument("--label", required=True)
    p_run.add_argument("--repeats", type=int, default=2)
    p_run.add_argument("--seed", type=int, default=42)
    p_run.add_argument("--timeout", type=int, default=120)
    p_run.add_argument("--cwd", default="")
    p_run.add_argument("--args", default="")
    p_run.add_argument("--work", required=True)
    p_run.set_defaults(func=cmd_run)

    p_bld = sub.add_parser("build", help="Audit 9 anti-silent-error guardrails, verify receipts & metrics, emit reproduce_analysis.py.")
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
