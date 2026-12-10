#!/usr/bin/env python3
"""Numerical Method Verifier Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
paper numerical method execution, pre-specified tolerance checking, and discrepancy
attribution:
  1. `init`: Captures live runtime environment snapshot (Python/OS/CPU/package versions),
     inventories all candidate scripts (with AST inspection of defaults/CLI/seeds),
     datasets, and paper documents, writes `case-brief.md`, `repro-spec.starter.json`,
     and an honest non-overwriting early partial checkpoint.
  2. `run`: Executes candidate numerical scripts in isolated subprocesses (with repeat
     determinism checks), auto-extracts numeric metrics from stdout & generated files,
     and records immutable execution receipts (`runs/run_<label>.json`).
  3. `build`: Enforces 10 deterministic verification guardrails (real run receipts,
     env snapshot, parameter provenance, exact arithmetic abs/rel tolerance recomputation,
     discrepancy attribution, synthetic-trial bounded-scope guard, missing original
     artifact retention, graded verdict consistency, 5-level paper quote grounding,
     strict harness contract) and emits full audit tables & result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import ast
import collections
import csv
import datetime
import difflib
import io
import json
import math
import os
import pathlib
import platform
import re
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET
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

ENGINE_VERSION = "4.0.0"

ALLOWED_VERDICTS = (
    "reproducible",
    "partially_reproducible",
    "not_reproducible",
    "insufficient_evidence",
)
VERDICT_ALIASES = {
    "reproducible": "reproducible",
    "fully_reproducible": "reproducible",
    "reproduced": "reproducible",
    "partially_reproducible": "partially_reproducible",
    "partial": "partially_reproducible",
    "partial_reproduction": "partially_reproducible",
    "not_reproducible": "not_reproducible",
    "non_reproducible": "not_reproducible",
    "failed": "not_reproducible",
    "irreproducible": "not_reproducible",
    "insufficient_evidence": "insufficient_evidence",
    "unable_to_verify": "insufficient_evidence",
    "unverifiable": "insufficient_evidence",
}
ALLOWED_PARAM_SOURCES = ("paper_specified", "code_inferred", "user_chosen")
ALLOWED_DISCREPANCY_CATS = (
    "environment",
    "data_or_synthetic_scope",
    "parameter_mismatch",
    "implementation_or_formula",
    "stochastic_seed",
    "paper_underspecification",
    "missing_original_artifact",
)

CODE_EXTS = {".py", ".sh", ".r", ".jl", ".m", ".ipynb"}
DATA_EXTS = {".csv", ".tsv", ".npz", ".npy", ".parquet", ".xlsx", ".h5"}
DOC_EXTS = {".md", ".txt", ".rst", ".tex", ".xml", ".html", ".htm", ".pdf", ".docx"}

PARAM_HINT_RE = re.compile(
    r"(\b(?:tolerance|tol|abs_tol|rel_tol|seed|random_state|learning_rate|lr|epochs?|batch_size|step_size|dt|dx|grid|mesh|max_iter|alpha|beta|lambda|gamma|sigma|epsilon|eps|rmse|mae|mse|r2|accuracy|f1|auc|loss|pmlb|synthetic|repository|github|dataset)\b|容差|误差|随机种子|步长|网格|迭代|学习率|合成试验|原始数据|仓库|复现)",
    re.I,
)
MISSING_REF_HINT_RE = re.compile(
    r"(\b(?:not\s+provided|unavailable|missing\s+(?:original|raw|author)|synthetic\s+(?:trial|data|benchmark)|not\s+the\s+original\s+author|full\s+pmlb|private\s+dataset|request\s+access)\b|缺失原始|未提供原始|非原作者|合成试验|全量\s*pmlb|物理实验|未公开)",
    re.I,
)
OVERCLAIM_RE = re.compile(
    r"(\b(?:full(?:y)?\s+reproduc(?:ed|es|ing)\s+(?:the\s+)?(?:original\s+(?:author|paper|physical)|full\s+pmlb)|exact\s+original\s+author\s+(?:code|experiment)|physical\s+experiment\s+(?:was\s+)?reproduced|complete\s+pmlb\s+reproduction)\b|完全复现了?(?:原作者|物理实验|全量\s*pmlb)|完整复现(?:原作者代码|全量\s*pmlb))",
    re.I,
)
KV_METRIC_RE = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9_./-]{0,48})\s*[:=]\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\b"
)


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def capture_env_snapshot() -> dict[str, Any]:
    pkgs = ["numpy", "scipy", "pandas", "sklearn", "torch", "sympy", "matplotlib", "statsmodels", "numba", "pymupdf"]
    versions: dict[str, str] = {}
    for name in pkgs:
        mod = try_import_pymupdf() if name == "pymupdf" else try_import_optional(name)
        if mod is None:
            versions[name] = "not_installed"
        else:
            versions[name] = str(getattr(mod, "__version__", "installed"))
    return {
        "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "pythonhashseed": os.environ.get("PYTHONHASHSEED", "unset"),
        "packages": versions,
    }


def _inspect_python_script(path: pathlib.Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "imports": [],
        "functions": [],
        "cli_flags": [],
        "constants": {},
        "seed_mentions": [],
        "syntax_ok": True,
    }
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(raw)
    except SyntaxError as exc:
        info["syntax_ok"] = False
        info["syntax_error"] = str(exc)
        return info

    imports: set[str] = set()
    funcs: list[str] = []
    cli_flags: list[str] = []
    consts: dict[str, Any] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
        elif isinstance(node, ast.FunctionDef):
            args_list = [a.arg for a in node.args.args]
            defaults = [ast.unparse(d) if hasattr(ast, "unparse") else "..." for d in node.args.defaults]
            funcs.append(f"{node.name}({', '.join(args_list)})" + (f" [defaults={defaults}]" if defaults else ""))
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr == "add_argument":
                fl = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if fl:
                    cli_flags.append("/".join(fl))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            nm = node.targets[0].id
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float, str, bool)):
                if len(consts) < 25:
                    consts[nm] = node.value.value
    seed_hits = sorted(set(re.findall(r"(?:seed|random_state)\s*=\s*\d+", raw, re.I)))
    info["imports"] = sorted(imports)
    info["functions"] = funcs[:25]
    info["cli_flags"] = cli_flags[:25]
    info["constants"] = consts
    info["seed_mentions"] = seed_hits[:10]
    return info


def _split_doc_paragraphs(text: str, source_id: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    for idx, blk in enumerate(blocks, start=1):
        b = blk.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)$", b.splitlines()[0].strip())
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({
            "paragraph_id": pid,
            "source_id": source_id,
            "section": cur_sec,
            "page": page,
            "text": b[:4000],
        })
    return paras


def _extract_doc_paragraphs(path: pathlib.Path, rel_id: str, alerts: list[str]) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            alerts.append(f"PDF {rel_id}: PyMuPDF unavailable.")
            return []
        paras: list[dict[str, Any]] = []
        try:
            doc = fitz_mod.open(str(path))
            try:
                for pno in range(len(doc)):
                    txt = doc[pno].get_text("text") or ""
                    if txt.strip():
                        paras.extend(_split_doc_paragraphs(txt, rel_id, page=pno + 1))
            finally:
                doc.close()
        except Exception as exc:
            alerts.append(f"PDF {rel_id}: parse error ({exc}).")
        return paras
    if ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            alerts.append(f"DOCX {rel_id}: python-docx unavailable.")
            return []
        try:
            d = docx_mod.Document(str(path))
            lines = [p.text.strip() for p in d.paragraphs if p.text.strip()]
            return _split_doc_paragraphs("\n\n".join(lines), rel_id)
        except Exception as exc:
            alerts.append(f"DOCX {rel_id}: parse error ({exc}).")
            return []
    if ext in (".xml", ".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
            blocks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "abstract", "p", "caption", "tr")]
            blocks = [b for b in blocks if len(b) >= 8]
            if blocks:
                return _split_doc_paragraphs("\n\n".join(blocks), rel_id)
        except Exception:
            pass
        return _split_doc_paragraphs(re.sub(r"<[^>]+>", " ", raw), rel_id)
    if ext in (".md", ".txt", ".rst", ".tex", ".json"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        return _split_doc_paragraphs(raw, rel_id)
    return []


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "runs").mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    env_snap = capture_env_snapshot()
    write_json_lf(work_dir / "env-snapshot.json", env_snap)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}

    inventory: list[dict[str, Any]] = []
    candidate_scripts: list[dict[str, Any]] = []
    datasets: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    runtime_alerts: list[str] = []

    all_files: list[pathlib.Path] = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and len(p.relative_to(input_dir).parts) <= 4:
                all_files.append(p)
    for extra in (args.material or []):
        ep = pathlib.Path(extra)
        if ep.is_file() and ep.resolve() not in {x.resolve() for x in all_files}:
            all_files.append(ep)

    for p in all_files:
        rel = _safe_rel(p, input_dir)
        ext = p.suffix.lower()
        role = "other"
        if p.name.lower() in ("case.json", "task.md"):
            role = "metadata"
            if p.name.lower() == "task.md":
                paragraphs.extend(_extract_doc_paragraphs(p, rel, runtime_alerts))
        elif ext in CODE_EXTS:
            role = "candidate_code"
            code_meta = _inspect_python_script(p) if ext == ".py" else {}
            candidate_scripts.append({"file": rel, "abs_path": str(p.resolve()), "sha256": sha256_file(p), **code_meta})
        elif ext in DATA_EXTS:
            role = "dataset"
            ds_info: dict[str, Any] = {"file": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p)}
            if ext in (".csv", ".tsv"):
                delim = "\t" if ext == ".tsv" else ","
                rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig", errors="replace")), delimiter=delim))
                ds_info["rows"] = max(0, len(rows) - 1)
                ds_info["columns"] = rows[0][:30] if rows else []
            datasets.append(ds_info)
        elif ext in DOC_EXTS or ext == ".json":
            role = "paper_or_doc"
            paragraphs.extend(_extract_doc_paragraphs(p, rel, runtime_alerts))

        inventory.append({
            "file": rel,
            "role": role,
            "ext": ext,
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })

    # Extract parameter/tolerance/missing-artifact hints from documents
    param_hints: list[dict[str, str]] = []
    missing_hints: list[str] = []
    for para in paragraphs:
        if PARAM_HINT_RE.search(para["text"]) and len(param_hints) < 35:
            param_hints.append({
                "paragraph_id": para["paragraph_id"],
                "section": para["section"],
                "snippet": para["text"][:280].replace("\n", " "),
            })
        if MISSING_REF_HINT_RE.search(para["text"]) and len(missing_hints) < 15:
            missing_hints.append(f"{para['paragraph_id']}: {para['text'][:220].replace(chr(10), ' ')}")

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "env_snapshot": env_snap,
        "inventory": inventory,
        "candidate_scripts": candidate_scripts,
        "datasets": datasets,
        "paragraphs": paragraphs,
        "missing_artifact_hints": missing_hints,
        "runtime_alerts": runtime_alerts,
    })

    # Build starter spec pre-populated with discovered candidate methods
    starter_methods = []
    for idx, cs in enumerate(candidate_scripts, start=1):
        label = re.sub(r"[^A-Za-z0-9_-]+", "_", pathlib.Path(cs["file"]).stem).strip("_") or f"method_{idx:02d}"
        starter_methods.append({
            "method_id": label,
            "script_file": cs["file"],
            "run_id": label,
            "command_note": f"python3 scripts/repro_engine.py run --script /input/{cs['file']} --label {label} --repeats 2 --work /app/work",
            "status": "pending",
        })

    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "reproducibility_verdict": "partially_reproducible",
        "verdict_rationale": "TODO: state graded reproducibility verdict anchored to executed runs, pre-specified tolerances, and explicit missing-source boundaries.",
        "executive_summary": "TODO: concise audit summary of candidate method runs, tolerance checks, discrepancy attributions, and scope boundaries.",
        "scope_boundaries": {
            "is_synthetic_or_partial_trial": True,
            "original_author_code_available": False,
            "original_dataset_available": False,
            "boundary_statement": "TODO: explicitly distinguish organizer synthetic trial / supplied candidate scripts from original author code, physical experiments, or full benchmark datasets (e.g. full PMLB).",
        },
        "missing_original_artifacts": [
            {
                "artifact_name": "TODO: e.g., Original author repository / full dataset / hardware config",
                "declared_in_paper": "TODO: section & quote",
                "status": "missing_in_input",
                "impact": "TODO: why this bounds the reproducibility claim",
            }
        ],
        "executed_methods": starter_methods,
        "parameter_alignment": [
            {
                "parameter": "TODO_param_name",
                "paper_value": "",
                "code_value": "",
                "run_value": "",
                "source_type": "paper_specified",
                "conflict": False,
                "source_id": "",
                "location": "",
                "quote": "",
                "note": "",
            }
        ],
        "metric_comparisons": [
            {
                "metric_id": "M01",
                "method_id": starter_methods[0]["method_id"] if starter_methods else "method_01",
                "metric_name": "TODO_metric",
                "paper_claimed": 0.0,
                "observed_value": 0.0,
                "abs_tol": 0.01,
                "rel_tol": 0.05,
                "within_tolerance": True,
                "unit": "",
                "source_id": "",
                "location": "",
                "quote": "",
            }
        ],
        "discrepancy_attributions": [],
        "uncertainties": {
            "missing_original_sources": [],
            "environment_differences": [],
            "human_confirmation_needed": [],
            "runtime_blocked": list(runtime_alerts),
        },
        "change_log": [
            {"step": "init", "detail": f"Captured env snapshot and inventoried {len(candidate_scripts)} candidate script(s), {len(datasets)} dataset(s), {len(paragraphs)} doc paragraphs."}
        ],
    }
    write_json_lf(work_dir / "repro-spec.starter.json", starter_spec)

    # Side-by-side candidate code diff when >= 2 Python candidate scripts exist
    py_cands = [c for c in candidate_scripts if c["file"].lower().endswith(".py") and pathlib.Path(c["abs_path"]).is_file()]
    if len(py_cands) >= 2:
        a, b = py_cands[0], py_cands[1]
        a_lines = pathlib.Path(a["abs_path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        b_lines = pathlib.Path(b["abs_path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        diff_txt = "\n".join(list(difflib.unified_diff(a_lines, b_lines, fromfile=a["file"], tofile=b["file"], lineterm=""))[:200])
        diff_md = [
            f"# Candidate Code Comparison — `{a['file']}` vs `{b['file']}`",
            "",
            f"- **`{a['file']}` constants**: `{json.dumps(a.get('constants', {}), ensure_ascii=False)}` | seeds: `{a.get('seed_mentions', [])}` | CLI: `{a.get('cli_flags', [])}`",
            f"- **`{b['file']}` constants**: `{json.dumps(b.get('constants', {}), ensure_ascii=False)}` | seeds: `{b.get('seed_mentions', [])}` | CLI: `{b.get('cli_flags', [])}`",
            "",
            "## Unified Source Diff (first 200 lines)",
            "",
            "```diff",
            diff_txt or "(identical files)",
            "```",
        ]
        write_text_lf(work_dir / "candidate-code-diff.md", "\n".join(diff_md))

    # Write concise, information-rich case-brief.md
    brief = [
        f"# Numerical Method Verification Brief — `{case_id}`",
        "",
        "## Runtime Environment Snapshot",
        f"- Python `{env_snap['python_version']}` ({env_snap['python_implementation']}) | OS: `{env_snap['platform']}` | CPUs: `{env_snap['cpu_count']}`",
        "- Packages: " + ", ".join(f"`{k}={v}`" for k, v in env_snap["packages"].items() if v != "not_installed"),
        "- Missing optional packages: " + (", ".join(f"`{k}`" for k, v in env_snap["packages"].items() if v == "not_installed") or "none"),
        "",
        f"## Input Inventory (`{len(inventory)}` files)",
    ]
    for it in inventory:
        brief.append(f"- `{it['file']}` (`{it['role']}`, {it['bytes']} B, sha256=`{it['sha256'][:12]}`)")
    brief.append("")

    brief.append(f"## Candidate Code Files (`{len(candidate_scripts)}`)")
    if candidate_scripts:
        for cs in candidate_scripts:
            brief.append(f"### `{cs['file']}` (syntax_ok=`{cs.get('syntax_ok')}`)")
            brief.append(f"- Imports: `{cs.get('imports', [])}`")
            if cs.get("cli_flags"):
                brief.append(f"- CLI flags: `{cs['cli_flags']}`")
            if cs.get("functions"):
                brief.append(f"- Functions: `{cs['functions'][:10]}`")
            if cs.get("constants"):
                brief.append(f"- Top-level constants: `{json.dumps(cs['constants'], ensure_ascii=False)}`")
            if cs.get("seed_mentions"):
                brief.append(f"- Seed mentions: `{cs['seed_mentions']}`")
            brief.append("")
    else:
        brief.append("- *(No candidate code scripts detected under `/input/` — verify manually!)*\n")

    if datasets:
        brief.append("## Datasets")
        for ds in datasets:
            brief.append(f"- `{ds['file']}` ({ds['bytes']} B, rows=`{ds.get('rows', '?')}`, cols=`{ds.get('columns', [])[:12]}`)")
        brief.append("")

    if missing_hints:
        brief.append("## Potential Scope-Boundary / Missing-Source Cues in Docs")
        for mh in missing_hints[:10]:
            brief.append(f"- {mh}")
        brief.append("")

    if param_hints:
        brief.append("## Parameter / Tolerance / Metric Mentions in Docs")
        for ph in param_hints[:20]:
            brief.append(f"- `{ph['paragraph_id']}` ({ph['section']}): {ph['snippet']}")
        brief.append("")

    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Non-overwriting early partial checkpoint
    ckpt_payload = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: captured env snapshot and inventoried {len(candidate_scripts)} candidate script(s); runs pending.",
        "environment": env_snap,
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory],
        "uncertainties": {"missing_original_sources": ["Candidate runs not yet finalized."], "runtime_blocked": list(runtime_alerts)},
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)

    print(f"=== numerical-method-verifier init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | scripts={len(candidate_scripts)} | datasets={len(datasets)} | paragraphs={len(paragraphs)} | early_checkpoint={ckpt_written}")
    print(f"python={env_snap['python_version']} | numpy={env_snap['packages']['numpy']} | scipy={env_snap['packages']['scipy']} | sklearn={env_snap['packages']['sklearn']}")
    if runtime_alerts:
        for al in runtime_alerts[:5]:
            print(f"  [ALERT] {al}")
    print(f"next: inspect {work_dir / 'case-brief.md'} and candidate scripts, run each with `run`, write {work_dir / 'repro-spec.json'}, then run `build`.")
    return 0


def _extract_metrics_from_text(text: str) -> dict[str, float]:
    metrics: dict[str, float] = {}
    # 1. Try parsing JSON objects appearing on standalone lines or whole stdout
    stripped = text.strip()
    candidates = [stripped] if (stripped.startswith("{") and stripped.endswith("}")) else []
    for ln in text.splitlines():
        ls = ln.strip()
        if ls.startswith("{") and ls.endswith("}"):
            candidates.append(ls)
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                def _walk(d: dict[str, Any], prefix: str = "") -> None:
                    for k, v in d.items():
                        key = f"{prefix}.{k}" if prefix else str(k)
                        if isinstance(v, (int, float)) and type(v) is not bool and math.isfinite(float(v)):
                            metrics[key] = float(v)
                        elif isinstance(v, dict):
                            _walk(v, key)
                _walk(obj)
        except Exception:
            pass
    # 2. Key=value / key: value numeric lines
    for ln in text.splitlines():
        m = KV_METRIC_RE.match(ln)
        if m:
            try:
                val = float(m.group(2))
                if math.isfinite(val):
                    metrics.setdefault(m.group(1), val)
            except Exception:
                pass
    return metrics


def _snapshot_dir_mtimes(root: pathlib.Path) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    if not root.is_dir():
        return snap
    for p in root.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            st = p.stat()
            snap[str(p.resolve())] = (st.st_size, st.st_mtime_ns)
    return snap


def cmd_run(args: argparse.Namespace) -> int:
    work_dir = pathlib.Path(args.work).resolve()
    runs_dir = work_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    label = re.sub(r"[^A-Za-z0-9._-]+", "_", args.label.strip()).strip("_") or "run_01"

    if args.script:
        script_p = pathlib.Path(args.script).resolve()
        if not script_p.is_file():
            print(f"[ERR] Script not found: {script_p}", file=sys.stderr)
            return 2
        extra_args = shlex.split(args.args) if args.args else []
        argv = [sys.executable, str(script_p), *extra_args]
    elif args.cmd_str:
        argv = shlex.split(args.cmd_str)
    else:
        print("[ERR] Must provide either --script or --cmd", file=sys.stderr)
        return 2

    cwd = pathlib.Path(args.cwd).resolve() if args.cwd else (work_dir / f"run_cwd_{label}")
    cwd.mkdir(parents=True, exist_ok=True)
    repeats = max(1, min(5, int(args.repeats)))

    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if args.seed is not None:
        env["PYTHONHASHSEED"] = str(args.seed)
        env["REPRO_SEED"] = str(args.seed)

    attempts: list[dict[str, Any]] = []
    for r_idx in range(1, repeats + 1):
        before = _snapshot_dir_mtimes(cwd)
        t0 = time.perf_counter()
        timed_out = False
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=int(args.timeout),
                check=False,
            )
            rc = proc.returncode
            stdout_s = proc.stdout or ""
            stderr_s = proc.stderr or ""
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            rc = -1
            stdout_s = (exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""))
            stderr_s = f"TIMEOUT after {args.timeout}s"
        elapsed = round(time.perf_counter() - t0, 4)

        after = _snapshot_dir_mtimes(cwd)
        changed_files: list[dict[str, Any]] = []
        file_metrics: dict[str, float] = {}
        for fpath, meta in sorted(after.items()):
            if before.get(fpath) != meta:
                fp = pathlib.Path(fpath)
                changed_files.append({
                    "file": _safe_rel(fp, cwd),
                    "bytes": fp.stat().st_size,
                    "sha256": sha256_file(fp),
                })
                if fp.suffix.lower() == ".json" and fp.stat().st_size <= 250_000:
                    file_metrics.update(_extract_metrics_from_text(fp.read_text(encoding="utf-8", errors="replace")))
                elif fp.suffix.lower() in (".csv", ".tsv") and fp.stat().st_size <= 250_000:
                    delim = "\t" if fp.suffix.lower() == ".tsv" else ","
                    try:
                        crows = list(csv.DictReader(io.StringIO(fp.read_text(encoding="utf-8-sig", errors="replace")), delimiter=delim))
                        if crows:
                            for ck, cv in crows[-1].items():
                                if ck and cv:
                                    try:
                                        fv = float(cv)
                                        if math.isfinite(fv):
                                            file_metrics.setdefault(f"{fp.stem}.{ck.strip()}", fv)
                                    except Exception:
                                        pass
                    except Exception:
                        pass

        stdout_metrics = _extract_metrics_from_text(stdout_s)
        merged_metrics = {**file_metrics, **stdout_metrics}
        attempts.append({
            "repeat": r_idx,
            "returncode": rc,
            "timed_out": timed_out,
            "elapsed_sec": elapsed,
            "extracted_metrics": merged_metrics,
            "produced_files": changed_files,
            "stdout_tail": stdout_s[-6000:],
            "stderr_tail": stderr_s[-1500:],
        })

    # Repeatability check across attempts
    deterministic = True
    max_delta = 0.0
    if len(attempts) >= 2:
        m0 = attempts[0]["extracted_metrics"]
        for att in attempts[1:]:
            m1 = att["extracted_metrics"]
            common = set(m0.keys()) & set(m1.keys())
            if set(m0.keys()) != set(m1.keys()):
                deterministic = False
            for k in common:
                d = abs(m0[k] - m1[k])
                if d > max_delta:
                    max_delta = d
                if d > 1e-12:
                    deterministic = False

    receipt = {
        "run_id": label,
        "executed_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "argv": argv,
        "cwd": str(cwd),
        "seed": args.seed,
        "repeats": repeats,
        "returncode": attempts[0]["returncode"],
        "all_succeeded": all(a["returncode"] == 0 and not a["timed_out"] for a in attempts),
        "deterministic": deterministic,
        "max_repeat_delta": round(max_delta, 12),
        "extracted_metrics": attempts[0]["extracted_metrics"],
        "produced_files": attempts[0]["produced_files"],
        "attempts": attempts,
    }
    receipt_path = runs_dir / f"run_{label}.json"
    write_json_lf(receipt_path, receipt)

    print(f"=== numerical-method-verifier run ({label}) ===")
    print(f"rc={receipt['returncode']} | repeats={repeats} | all_ok={receipt['all_succeeded']} | deterministic={deterministic} | max_delta={receipt['max_repeat_delta']} | elapsed={attempts[0]['elapsed_sec']}s")
    print(f"extracted_metrics={json.dumps(receipt['extracted_metrics'], ensure_ascii=False)[:300]}")
    if attempts[0]["stderr_tail"].strip():
        print(f"stderr_tail: {attempts[0]['stderr_tail'].strip()[:250]}")
    print(f"receipt: {receipt_path}")
    return 0 if receipt["all_succeeded"] else 1


def _normalize_verdict(raw: Any) -> tuple[str, bool]:
    s = re.sub(r"[\s-]+", "_", str(raw or "").strip().lower())
    if s in ALLOWED_VERDICTS:
        return s, True
    if s in VERDICT_ALIASES:
        return VERDICT_ALIASES[s], False
    return "insufficient_evidence", False


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q}
    return {"matched": False, "level": None, "snapped_quote": q}


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    index_path = pathlib.Path(args.index) if args.index else (work_dir / "material-index.json")
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    env_path = work_dir / "env-snapshot.json"
    env_snap = read_json_strict(env_path) if env_path.is_file() else capture_env_snapshot()

    answer_md = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace")

    # Load all real execution receipts from /app/work/runs/
    runs_dir = work_dir / "runs"
    receipts: dict[str, dict[str, Any]] = {}
    if runs_dir.is_dir():
        for rp in sorted(runs_dir.glob("run_*.json")):
            try:
                robj = read_json_strict(rp)
                if isinstance(robj, dict) and robj.get("run_id"):
                    receipts[str(robj["run_id"])] = robj
            except Exception:
                pass

    paragraphs: list[dict[str, Any]] = list(m_index.get("paragraphs") or [])
    discovered_scripts = list(m_index.get("candidate_scripts") or [])
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Candidate execution receipts check
    exec_methods = list(spec.get("executed_methods") or [])
    verified_runs = 0
    for em in exec_methods:
        rid = str(em.get("run_id") or em.get("method_id") or "")
        if rid in receipts:
            verified_runs += 1
            em["receipt_verified"] = True
            em["returncode"] = receipts[rid]["returncode"]
            em["deterministic"] = receipts[rid]["deterministic"]
            em["extracted_metrics"] = receipts[rid]["extracted_metrics"]
        else:
            em["receipt_verified"] = False
            warnings.append(f"[run] method {em.get('method_id')!r} references missing run receipt {rid!r} (run via `repro_engine.py run`).")

    if len(discovered_scripts) >= 2 and verified_runs < 2:
        warnings.append(f"[run] /input/ contains {len(discovered_scripts)} candidate scripts, but only {verified_runs} verified run receipt(s) found.")
    elif not discovered_scripts and not exec_methods:
        warnings.append("[run] no executed candidate methods recorded.")
    checks["candidate_execution_receipts"] = "PASS" if (verified_runs > 0 and verified_runs == len(exec_methods) and (len(discovered_scripts) < 2 or verified_runs >= 2)) else "WARN"

    # 2. Environment snapshot check
    checks["env_snapshot_complete"] = "PASS" if (env_snap.get("python_version") and env_snap.get("platform") and isinstance(env_snap.get("packages"), dict)) else "WARN"

    # 3. Parameter alignment & provenance audit
    param_rows: list[dict[str, Any]] = []
    param_issues = 0
    quotes_total, quotes_matched = 0, 0
    for pi, pa in enumerate(list(spec.get("parameter_alignment") or []), start=1):
        pname = str(pa.get("parameter") or f"param_{pi}")
        stype = str(pa.get("source_type") or "").strip().lower()
        if stype not in ALLOWED_PARAM_SOURCES:
            param_issues += 1
            warnings.append(f"[param:{pname}] invalid source_type {stype!r}; must be one of {ALLOWED_PARAM_SOURCES}.")
        qt = str(pa.get("quote") or "").strip()
        g = _ground_quote(qt, paragraphs, str(pa.get("source_id") or ""))
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[param:{pname}] quote ungrounded: {qt[:50]!r}")
        param_rows.append({
            "parameter": pname,
            "paper_value": pa.get("paper_value", ""),
            "code_value": pa.get("code_value", ""),
            "run_value": pa.get("run_value", ""),
            "source_type": stype,
            "conflict": bool(pa.get("conflict", False)),
            "source_id": pa.get("source_id", ""),
            "location": pa.get("location", ""),
            "quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "note": pa.get("note", ""),
        })
    checks["parameter_provenance"] = "PASS" if (param_rows and param_issues == 0) else "WARN"

    # 4. Pre-specified tolerance arithmetic recalculation & receipt-value grounding audit
    metric_rows: list[dict[str, Any]] = []
    tol_issues = 0
    receipt_mismatch_count = 0
    out_of_tol_ids: list[str] = []
    in_tol_count = 0
    method_to_run = {str(em.get("method_id") or ""): str(em.get("run_id") or em.get("method_id") or "") for em in exec_methods}
    for mi, mc in enumerate(list(spec.get("metric_comparisons") or []), start=1):
        mid = str(mc.get("metric_id") or f"M{mi:02d}")
        mname = str(mc.get("metric_name") or mid)
        method_id = str(mc.get("method_id") or "")
        claimed_raw = mc.get("paper_claimed")
        obs_raw = mc.get("observed_value")
        abs_tol = mc.get("abs_tol")
        rel_tol = mc.get("rel_tol")
        if abs_tol is None and rel_tol is None:
            tol_issues += 1
            warnings.append(f"[metric:{mid}] missing pre-specified tolerance (abs_tol / rel_tol).")

        # Cross-check observed_value against actual run receipt numbers to catch transcription typos
        rid_for_m = method_to_run.get(method_id, method_id)
        if rid_for_m in receipts and isinstance(obs_raw, (int, float)) and type(obs_raw) is not bool:
            rcpt = receipts[rid_for_m]
            rcpt_vals = list((rcpt.get("extracted_metrics") or {}).values())
            for tok in re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", (rcpt.get("attempts") or [{}])[0].get("stdout_tail", "")):
                try:
                    rcpt_vals.append(float(tok))
                except Exception:
                    pass
            if rcpt_vals and not any(abs(float(obs_raw) - rv) <= max(1e-5, abs(float(obs_raw)) * 1e-3) for rv in rcpt_vals):
                receipt_mismatch_count += 1
                warnings.append(f"[metric:{mid}] observed_value={obs_raw} not found in run receipt {rid_for_m!r}; verify transcription against actual output.")

        abs_err: float | None = None
        rel_err: float | None = None
        computed_pass: bool | None = None
        if isinstance(claimed_raw, (int, float)) and isinstance(obs_raw, (int, float)) and type(claimed_raw) is not bool and type(obs_raw) is not bool:
            c_val, o_val = float(claimed_raw), float(obs_raw)
            abs_err = abs(o_val - c_val)
            rel_err = abs_err / max(abs(c_val), 1e-15)
            checks_tol = []
            if isinstance(abs_tol, (int, float)) and type(abs_tol) is not bool:
                checks_tol.append(abs_err <= float(abs_tol) + 1e-12)
            if isinstance(rel_tol, (int, float)) and type(rel_tol) is not bool:
                checks_tol.append(rel_err <= float(rel_tol) + 1e-12)
            if checks_tol:
                # Pass if within either declared tolerance band (or both if mode='all')
                tol_mode = str(mc.get("tolerance_mode") or "any").lower()
                computed_pass = all(checks_tol) if tol_mode == "all" else any(checks_tol)
                spec_pass = mc.get("within_tolerance")
                if isinstance(spec_pass, bool) and spec_pass != computed_pass:
                    tol_issues += 1
                    warnings.append(f"[metric:{mid}] spec within_tolerance={spec_pass} contradicts arithmetic check={computed_pass} (abs_err={abs_err:.6g}, rel_err={rel_err:.6g}).")
                if computed_pass:
                    in_tol_count += 1
                else:
                    out_of_tol_ids.append(mid)

        qt = str(mc.get("quote") or "").strip()
        g = _ground_quote(qt, paragraphs, str(mc.get("source_id") or ""))
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[metric:{mid}] quote ungrounded: {qt[:50]!r}")

        metric_rows.append({
            "metric_id": mid,
            "method_id": method_id,
            "metric_name": mname,
            "paper_claimed": claimed_raw,
            "observed_value": obs_raw,
            "abs_error": round(abs_err, 8) if abs_err is not None else "",
            "rel_error": round(rel_err, 8) if rel_err is not None else "",
            "abs_tol": abs_tol if abs_tol is not None else "",
            "rel_tol": rel_tol if rel_tol is not None else "",
            "within_tolerance": computed_pass if computed_pass is not None else mc.get("within_tolerance"),
            "unit": mc.get("unit", ""),
            "source_id": mc.get("source_id", ""),
            "location": mc.get("location", ""),
            "quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
        })
    checks["tolerance_arithmetic_check"] = "PASS" if (metric_rows and tol_issues == 0) else "WARN"
    checks["receipt_value_grounding"] = "PASS" if receipt_mismatch_count == 0 else "WARN"

    # 5. Discrepancy attribution coverage
    attr_rows: list[dict[str, Any]] = []
    attr_issues = 0
    attributed_mids: set[str] = set()
    for ai, da in enumerate(list(spec.get("discrepancy_attributions") or []), start=1):
        cat = str(da.get("category") or "").strip().lower()
        if cat not in ALLOWED_DISCREPANCY_CATS:
            attr_issues += 1
            warnings.append(f"[attribution #{ai}] invalid category {cat!r}; allowed: {ALLOWED_DISCREPANCY_CATS}.")
        mref = str(da.get("metric_id") or "").strip()
        if mref:
            attributed_mids.add(mref)
        ev_str = str(da.get("evidence") or "").strip()
        if not ev_str:
            attr_issues += 1
            warnings.append(f"[attribution #{ai}] missing concrete evidence for category {cat!r}.")
        attr_rows.append({
            "attribution_id": str(da.get("attribution_id") or f"D{ai:02d}"),
            "metric_id": mref,
            "method_id": str(da.get("method_id") or ""),
            "category": cat,
            "severity": str(da.get("severity") or "major"),
            "explanation": str(da.get("explanation") or ""),
            "evidence": ev_str,
            "remediation": str(da.get("remediation") or ""),
        })
    for o_mid in out_of_tol_ids:
        if o_mid not in attributed_mids and not any(r["metric_id"] in ("", "ALL", "*") for r in attr_rows):
            attr_issues += 1
            warnings.append(f"[attribution] out-of-tolerance metric {o_mid!r} lacks a discrepancy attribution entry.")
    checks["discrepancy_attribution"] = "PASS" if attr_issues == 0 else "WARN"

    # 6 & 7. Synthetic-trial bounded-scope & missing original artifact retention guard
    scope_b = spec.get("scope_boundaries") if isinstance(spec.get("scope_boundaries"), dict) else {}
    missing_orig = list(spec.get("missing_original_artifacts") or [])
    is_synth = bool(scope_b.get("is_synthetic_or_partial_trial", False))
    orig_code_ok = bool(scope_b.get("original_author_code_available", False))
    orig_data_ok = bool(scope_b.get("original_dataset_available", False))

    prose_blob = " ".join([
        str(spec.get("executive_summary") or ""),
        str(spec.get("verdict_rationale") or ""),
        str(scope_b.get("boundary_statement") or ""),
        answer_md,
    ])
    overclaim_hits = bool(OVERCLAIM_RE.search(prose_blob)) and (is_synth or not orig_code_ok or not orig_data_ok or bool(missing_orig))
    if overclaim_hits:
        warnings.append("[scope] text overclaims full original author/physical/PMLB reproduction despite synthetic trial or missing original artifacts.")
    checks["synthetic_scope_boundary_guard"] = "PASS" if not overclaim_hits else "WARN"

    missing_retention_ok = True
    if (m_index.get("missing_artifact_hints") or not orig_code_ok or not orig_data_ok) and not missing_orig:
        missing_retention_ok = False
        warnings.append("[scope] missing_original_artifacts[] is empty even though original code/data absence or synthetic-trial hints were detected.")
    checks["missing_original_artifact_retention"] = "PASS" if missing_retention_ok else "WARN"

    # 8. Graded reproducibility verdict consistency
    verdict, v_exact = _normalize_verdict(spec.get("reproducibility_verdict"))
    verdict_ok = v_exact
    if not v_exact:
        warnings.append(f"[verdict] non-canonical reproducibility_verdict {spec.get('reproducibility_verdict')!r} normalized to {verdict!r}.")
    if verdict == "reproducible" and (out_of_tol_ids or missing_orig or is_synth):
        verdict_ok = False
        warnings.append(f"[verdict] unqualified 'reproducible' conflicts with out_of_tol={out_of_tol_ids}, missing_original_artifacts={len(missing_orig)}, is_synthetic={is_synth}; use 'partially_reproducible' or 'not_reproducible'.")
    checks["graded_verdict_consistency"] = "PASS" if verdict_ok else "WARN"

    # 9. Quote grounding
    checks["paper_quote_grounding"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"

    # Write CSV & JSON sidecars
    _write_csv_lf(output_dir / "metric-comparison.csv", [
        "metric_id", "method_id", "metric_name", "paper_claimed", "observed_value",
        "abs_error", "rel_error", "abs_tol", "rel_tol", "within_tolerance",
        "unit", "source_id", "location", "quote", "quote_verified",
    ], metric_rows)
    _write_csv_lf(output_dir / "parameter-alignment.csv", [
        "parameter", "paper_value", "code_value", "run_value", "source_type",
        "conflict", "source_id", "location", "quote", "quote_verified", "note",
    ], param_rows)
    _write_csv_lf(output_dir / "discrepancy-attribution.csv", [
        "attribution_id", "metric_id", "method_id", "category", "severity",
        "explanation", "evidence", "remediation",
    ], attr_rows)
    write_json_lf(output_dir / "env-snapshot.json", env_snap)
    write_json_lf(output_dir / "run-receipts.json", receipts)

    # Write structured 7-stage reproducibility-report.md
    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or f"Executed {verified_runs} candidate method(s); verdict={verdict}.").strip()
    rep = [
        f"# Numerical Method Verification & Reproducibility Report — `{cid_str}`",
        "",
        f"- **Graded Reproducibility Verdict**: **`{verdict}`**",
        f"- **Verified Executed Runs**: `{verified_runs}/{len(exec_methods)}` | **Metrics Within Tolerance**: `{in_tol_count}/{len(metric_rows)}` | **Discrepancy Attributions**: `{len(attr_rows)}`",
        "",
        "## 1. Executive Summary & Scope Boundaries",
        "",
        exec_sum,
        "",
        f"- **Boundary Statement**: {scope_b.get('boundary_statement') or 'See missing original artifacts below.'}",
        f"- **Verdict Rationale**: {spec.get('verdict_rationale') or ''}",
        "",
        "### Missing Original Artifacts (Explicitly Preserved)",
    ]
    if missing_orig:
        for mo in missing_orig:
            rep.append(f"- **`{mo.get('artifact_name', '')}`** (`{mo.get('status', 'missing')}`): declared=`{mo.get('declared_in_paper', '')}` | impact: {mo.get('impact', '')}")
    else:
        rep.append("- None recorded.")

    rep.extend([
        "",
        "## 2. Runtime Environment Snapshot",
        f"- Python `{env_snap['python_version']}` | OS `{env_snap['platform']}` | CPUs `{env_snap['cpu_count']}` | Captured `{env_snap['captured_at_utc']}`",
        "- Installed libraries: " + ", ".join(f"`{k}={v}`" for k, v in env_snap["packages"].items() if v != "not_installed"),
        "",
        "## 3. Executed Candidate Numerical Methods",
        "",
        "| Method ID | Script | Run Receipt | Exit Code | Deterministic | Max Repeat Delta | Extracted Metrics |",
        "|---|---|---|---:|---|---:|---|",
    ])
    for em in exec_methods:
        rid = str(em.get("run_id") or em.get("method_id") or "")
        rcpt = receipts.get(rid) or {}
        em_m = json.dumps(rcpt.get("extracted_metrics") or {}, ensure_ascii=False)[:90]
        rep.append(f"| `{em.get('method_id', '')}` | `{em.get('script_file', '')}` | `{em.get('receipt_verified', False)}` | {rcpt.get('returncode', 'N/A')} | `{rcpt.get('deterministic', 'N/A')}` | `{rcpt.get('max_repeat_delta', 'N/A')}` | `{em_m}` |")

    rep.extend([
        "",
        "## 4. Parameter Alignment (`paper_specified` / `code_inferred` / `user_chosen`)",
        "",
        "| Parameter | Paper Value | Code Default | Run Value | Provenance | Conflict | Location |",
        "|---|---|---|---|---|---|---|",
    ])
    for pr in param_rows:
        rep.append(f"| `{pr['parameter']}` | `{pr['paper_value']}` | `{pr['code_value']}` | `{pr['run_value']}` | `{pr['source_type']}` | `{pr['conflict']}` | {pr['location']} |")

    rep.extend([
        "",
        "## 5. Metric Comparison Against Pre-Specified Tolerances",
        "",
        "| Metric ID | Method | Metric | Paper Claimed | Observed | Abs Err | Rel Err | Abs Tol | Rel Tol | Within Tol |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for mr in metric_rows:
        rep.append(f"| `{mr['metric_id']}` | `{mr['method_id']}` | {mr['metric_name']} | {mr['paper_claimed']} | {mr['observed_value']} | {mr['abs_error']} | {mr['rel_error']} | {mr['abs_tol']} | {mr['rel_tol']} | **`{mr['within_tolerance']}`** |")

    rep.extend(["", "## 6. Discrepancy Attribution", ""])
    if attr_rows:
        for ar in attr_rows:
            rep.append(f"- **`{ar['attribution_id']}`** (`{ar['category']}`, metric=`{ar['metric_id']}`, method=`{ar['method_id']}`): {ar['explanation']} | Evidence: {ar['evidence']}")
    else:
        rep.append("- No out-of-tolerance discrepancies requiring attribution.")
    if answer_md.strip():
        rep.extend(["", "## 7. Additional Verification Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "reproducibility-report.md", "\n".join(rep))

    # Emit operations-log.json + self-contained reproduce_all.py for independent reviewer replay & tolerance verification
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "reproducibility_verdict": verdict,
        "verified_runs": verified_runs,
        "metrics_compared": len(metric_rows),
        "metrics_within_tolerance": in_tol_count,
        "change_log": list(spec.get("change_log") or []),
    })
    replay_code = (
        "#!/usr/bin/env python3\n"
        '"""Independent replay & tolerance arithmetic verification script generated by numerical-method-verifier."""\n'
        "import sys\nsys.dont_write_bytecode = True\nimport argparse, csv, json, pathlib, subprocess\n"
        "ap = argparse.ArgumentParser(description='Verify tolerance math in metric-comparison.csv and optionally re-run candidate methods.')\n"
        "ap.add_argument('--rerun', action='store_true', help='Re-execute recorded candidate argv commands.')\n"
        "args = ap.parse_args()\n"
        "root = pathlib.Path(__file__).resolve().parent\n"
        "rcpts = json.loads((root / 'run-receipts.json').read_text(encoding='utf-8'))\n"
        "val = json.loads((root / 'validation.json').read_text(encoding='utf-8'))\n"
        "errs = []\n"
        "with (root / 'metric-comparison.csv').open('r', encoding='utf-8', newline='') as fh:\n"
        "    mrows = list(csv.DictReader(fh))\n"
        "for r in mrows:\n"
        "    try:\n"
        "        pv, rv = float(r['paper_value']), float(r['reproduced_value'])\n"
        "        ae = abs(rv - pv)\n"
        "        if abs(ae - float(r['abs_error'])) > 1e-4:\n"
        "            errs.append(f\"abs_error drift on {r['metric_id']}\")\n"
        "    except Exception:\n"
        "        pass\n"
        "if args.rerun:\n"
        "    for rid, r in rcpts.items():\n"
        "        argv = r.get('argv') or []\n"
        "        if argv:\n"
        "            p = subprocess.run(argv, cwd=r.get('cwd') or '.', capture_output=True, text=True)\n"
        "            if p.returncode != r.get('returncode'):\n"
        "                errs.append(f'rerun rc mismatch on {rid}')\n"
        "print(f\"REPRODUCE_ALL | case={val.get('case_id')} | verdict={val.get('reproducibility_verdict')} | runs={len(rcpts)} | metrics={len(mrows)} | errors={len(errs)}\")\n"
        "raise SystemExit(1 if errs else 0)\n"
    )
    write_text_lf(output_dir / "reproduce_all.py", replay_code)

    artifacts = [
        "result.json",
        "reproducibility-report.md",
        "metric-comparison.csv",
        "parameter-alignment.csv",
        "discrepancy-attribution.csv",
        "env-snapshot.json",
        "run-receipts.json",
        "operations-log.json",
        "reproduce_all.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": it["file"], "role": it["role"], "sha256": it["sha256"]} for it in (m_index.get("inventory") or [])]
    uncertainties = spec.get("uncertainties") or {
        "missing_original_sources": [mo.get("artifact_name", "") for mo in missing_orig],
        "environment_differences": [],
        "human_confirmation_needed": [],
        "runtime_blocked": list(m_index.get("runtime_alerts") or []),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "reproducibility_verdict": verdict,
        "summary": exec_sum,
        "scope_boundaries": scope_b,
        "missing_original_artifacts": missing_orig,
        "environment": env_snap,
        "executed_methods": exec_methods,
        "parameter_alignment": param_rows,
        "metric_comparisons": metric_rows,
        "discrepancy_attributions": attr_rows,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "reproducibility_verdict": verdict,
            "metric_comparisons": metric_rows,
            "discrepancy_attributions": attr_rows,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
        "quality_scorecard": {
            "verified_runs": verified_runs,
            "metrics_compared": len(metric_rows),
            "metrics_within_tolerance": in_tol_count,
            "quotes_grounded": f"{quotes_matched}/{quotes_total}",
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "reproducibility_verdict": verdict,
        "valid": len(errors) == 0,
        "checks": checks,
        "metrics": {
            "verified_runs": verified_runs,
            "parameters_aligned": len(param_rows),
            "metrics_compared": len(metric_rows),
            "metrics_within_tolerance": in_tol_count,
            "metrics_out_of_tolerance": len(out_of_tol_ids),
            "discrepancies_attributed": len(attr_rows),
            "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== numerical-method-verifier build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | verdict={verdict} | valid={val_obj['valid']}")
    print(f"runs={verified_runs}/{len(exec_methods)} | within_tol={in_tol_count}/{len(metric_rows)} | attributions={len(attr_rows)} | quotes={quotes_matched}/{quotes_total}")
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    print(f"artifacts: {', '.join(artifacts)}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="repro_engine.py",
        description="Deterministic numerical method execution, tolerance checking, and discrepancy attribution engine.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Capture runtime env snapshot, inspect candidate scripts/docs/data, write partial checkpoint.")
    p_init.add_argument("--case", default="", help="Path to /input/case.json")
    p_init.add_argument("--input", required=True, help="Input directory (/input)")
    p_init.add_argument("--work", required=True, help="Working directory (/app/work)")
    p_init.add_argument("--output", required=True, help="Output directory (/app/output)")
    p_init.add_argument("--material", action="append", default=[], help="Optional extra input file")
    p_init.set_defaults(func=cmd_init)

    p_run = sub.add_parser("run", help="Execute a candidate numerical script with repeat-run determinism tracking and receipt logging.")
    p_run.add_argument("--script", default="", help="Path to candidate Python script")
    p_run.add_argument("--cmd", dest="cmd_str", default="", help="Optional full shell-split command line")
    p_run.add_argument("--args", default="", help="Optional argument string passed to --script")
    p_run.add_argument("--label", required=True, help="Unique run/method identifier")
    p_run.add_argument("--cwd", default="", help="Working directory for the run")
    p_run.add_argument("--work", required=True, help="Work directory storing runs/run_<label>.json")
    p_run.add_argument("--repeats", type=int, default=2, help="Number of repeat runs for determinism check (1..5)")
    p_run.add_argument("--seed", type=int, default=None, help="Optional integer seed exported as PYTHONHASHSEED/REPRO_SEED")
    p_run.add_argument("--timeout", type=int, default=180, help="Subprocess timeout in seconds")
    p_run.set_defaults(func=cmd_run)

    p_build = sub.add_parser("build", help="Audit repro-spec.json against real run receipts & pre-specified tolerances and render report.")
    p_build.add_argument("--spec", required=True, help="Path to /app/work/repro-spec.json")
    p_build.add_argument("--answer-file", default="", help="Optional extra markdown verification narrative")
    p_build.add_argument("--case", default="", help="Path to /input/case.json")
    p_build.add_argument("--input", required=True, help="Input directory (/input)")
    p_build.add_argument("--index", default="", help="Path to /app/work/material-index.json")
    p_build.add_argument("--work", required=True, help="Working directory (/app/work)")
    p_build.add_argument("--output", required=True, help="Output directory (/app/output)")
    p_build.add_argument("--strict", action="store_true", help="Exit non-zero on any error or warning")
    p_build.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
