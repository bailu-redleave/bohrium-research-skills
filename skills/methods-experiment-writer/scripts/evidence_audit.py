#!/usr/bin/env python3
"""Initialize, extract, synchronize, and audit Methods/Experiments deliverables.

Python 3.8+; standard library only. Paths are explicit so the script is portable
across the challenge runtime and ordinary local use.
"""

import argparse
import ast
import contextlib
import csv
import decimal
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
import zipfile
from xml.etree import ElementTree

STATUS_VALUES = {"supported", "inferred", "conflict", "missing", "not_applicable"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".xml",
    ".csv", ".tsv", ".py", ".r", ".sh", ".ps1", ".tex", ".cfg", ".ini",
    ".log", ".c", ".cc", ".cpp", ".h", ".hpp", ".java", ".js", ".ts",
    ".rst", ".out", ".bat",
}
ATTACHED_UNIT = (
    r"(?:ns|[µμu]s|ms|sec|s|min|hrs|hr|h|days|day|"
    r"nm|[µμu]m|mm|cm|km|m|Å|"
    r"ng|[µμu]g|mg|kg|g|"
    r"nL|[µμu]L|mL|L|"
    r"pM|nM|[µμu]M|mM|M|[µμu]mol|mmol|mol|"
    r"kDa|Da|Mb|kb|bp|"
    r"GHz|MHz|kHz|Hz|GPa|MPa|kPa|Pa|mbar|bar|atm|Torr|"
    r"kV|mV|V|[µμu]A|mA|A|kW|mW|W|"
    r"kcal|cal|kJ|J|MeV|keV|eV|kN|N|MΩ|kΩ|Ω|K|rpm|dB|×g|"
    r"KiB|MiB|GiB|TiB|kB|KB|MB|GB|TB|B|"
    r"Gbps|Mbps|kbps|bps|TFLOPs|GFLOPs|FLOPs|fps)"
)
COMPOUND_UNIT = (
    r"(?:(?:[µμu]g|mg|ng|kg|g|mmol|mol)/[mµμu]?L|"
    r"(?:kcal|kJ|g)/mol|"
    r"(?:km|m|cm|mm)/(?:h|s)|"
    r"(?:tokens|samples|img|it|MB|GB)/s)"
)
SIMPLE_UNIT = r"(?:" + COMPOUND_UNIT + r"|" + ATTACHED_UNIT + r"|°[CF]|℃|℉|wt%|vol%|%)"

NUMBER_CORE = r"[-+−]?(?:[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\.\d+|\d+)(?:[eE][-+−]?\d+)?"
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])" + NUMBER_CORE +
    r"(?=(?:" + ATTACHED_UNIT + r")?(?![A-Za-z0-9_]|\.\d))"
)
SUPERSCRIPT_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻−", "0123456789+--")
SCI_NOTATION_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:"
    r"(?P<coef>[-+−]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:×|\\times|\*)\s*10\s*"
    r"(?:\^\s*\{?\s*(?P<exp1>[-+−]?\d+)\s*\}?|(?P<exp2>[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))"
    r"|"
    r"10\s*(?:\^\s*\{?\s*(?P<pexp1>[-+−]?\d+)\s*\}?|(?P<pexp2>[⁺⁻][⁰¹²³⁴⁵⁶⁷⁸⁹]+))"
    r")"
    r"(?![A-Za-z0-9_])"
)
CHAPTER_UNIT_RE = re.compile(r"[ \t]*(" + SIMPLE_UNIT + r")(?![A-Za-z0-9_/·^²³])")
BOUND_OP_TRANS = {"≤": "<=", "≥": ">="}
BOUND_VALUE_RE = re.compile(r"^\s*(<=|>=|≤|≥|<|>)\s*(" + NUMBER_CORE + r")")

HEADING_NUM_RE = re.compile(r"^(\s*#{1,6}\s+)(\d+(?:\.\d+)*)\b")
LIST_INDEX_RE = re.compile(r"^(\s*)(?:\d+\.|\(\d+\)|\d+\))(?=\s+)")
SECTION_REF_RE = re.compile(r"§+\s*\d+(?:\.\d+)*")
DOC_REF_RE = re.compile(
    r"\b(?:Tables?|Figures?|Figs?\.|Equations?|Eqs?\.|Sections?|Secs?\.|"
    r"Algorithms?|Algs?\.|Steps?|Appendices|Appendix)\s*\(?\d+(?:\.\d+)*[A-Za-z]?\)?",
    re.IGNORECASE,
)
ZH_DOC_REF_RE = re.compile(
    r"(?:第\s*\d+(?:\.\d+)*\s*[章节步条表图]|(?:表|图|式|公式|算法|步骤)\s*\(?\d+(?:\.\d+)*[A-Za-z]?\)?)"
)
CITATION_BRACKET_RE = re.compile(r"(?<![=:])\[\s*\d{1,3}(?:\s*[-–—,，]\s*\d{1,3})*\s*\]")

MARKER_RE = re.compile(
    r"\[(?:作者确认|Author confirmation)\s*[:：][^\]]+\]|\b(?:TBD|TODO)\b|待确认|待定",
    re.IGNORECASE,
)
CONFLICT_PROSE_RE = re.compile(
    r"conflict|disagree|discrepanc|inconsisten|differ|mismatch|unresolved|whereas|\bvs\.?\b|"
    r"冲突|不一致|矛盾|差异|分歧",
    re.IGNORECASE,
)
PATH_KEY_RE = re.compile(
    r"(?:path|file|artifact|manuscript|chapter|preview|output|document|ledger|report)",
    re.IGNORECASE,
)
PROVENANCE_ALIASES = {
    "status": {"status", "run_status", "state"},
    "sources": {"sources", "source_records", "evidence"},
    "uncertainty": {"uncertainty", "uncertainties", "gaps", "limitations"},
    "change_records": {"change_records", "changes", "change_record", "revision_records"},
}
COVERAGE_ELEMENTS = (
    "Method steps",
    "Experimental settings",
    "Parameters",
    "Data and splits",
    "Controls and comparisons",
    "Reproducibility and limitations",
)
COVERAGE_STATUSES = {"covered", "partial", "missing", "not_applicable"}
PARAMETER_COLUMNS = [
    "name", "value", "unit", "object", "stage", "scope", "evidence_id",
    "status", "draft_locator", "source_path", "source_locator", "notes",
]
PARAMETER_COLUMN_SET = set(PARAMETER_COLUMNS)

PARAM_HINT_RE = re.compile(
    r"(?:learning[_\s-]?rate|\blr\b|batch[_\s-]?size|epoch|seed|optimizer|weight[_\s-]?decay|"
    r"dropout|scheduler|warmup|split|train|val(?:idation)?|test|dataset|model|metric|"
    r"gpu|cuda|cpu|precision|fp16|bf16|steps|layers|hidden|dim|heads|temperature|top_?[pk]|"
    r"sample[_\s-]?size|replicates?|folds?|alpha|beta|version|python|pytorch|torch|tensorflow|"
    r"concentration|buffer|incubation|wavelength|centrifuge|rpm|ph\b|dosage)",
    re.IGNORECASE,
)
KV_NUM_RE = re.compile(r"^\s*[\w.\-\"']+\s*[:=]\s*[^\s#].*\d")

CANONICAL_KEY_ALIASES = {
    "lr": "learning_rate",
    "learning_rate": "learning_rate",
    "init_lr": "learning_rate",
    "base_lr": "learning_rate",
    "bs": "batch_size",
    "batch_size": "batch_size",
    "train_batch_size": "batch_size",
    "per_device_train_batch_size": "batch_size",
    "wd": "weight_decay",
    "weight_decay": "weight_decay",
    "epochs": "epochs",
    "num_epochs": "epochs",
    "max_epochs": "epochs",
    "num_train_epochs": "epochs",
    "seed": "seed",
    "random_seed": "seed",
    "random_state": "seed",
    "dropout": "dropout",
    "dropout_rate": "dropout",
    "optimizer": "optimizer",
    "scheduler": "scheduler",
    "warmup_steps": "warmup_steps",
    "warmup_ratio": "warmup_ratio",
    "hidden_dim": "hidden_dim",
    "hidden_size": "hidden_dim",
    "temperature": "temperature",
}
ROLE_PRECEDENCE = {
    "code_default": 1,
    "static_config": 2,
    "cli_override": 3,
    "runtime_log": 4,
    "manuscript_or_note": 2,
}
ENV_FILENAMES = {
    "requirements.txt", "environment.yml", "environment.yaml",
    "pyproject.toml", "dockerfile", "setup.py", "setup.cfg", "pipfile", "conda.yml",
}


def read_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, data, overwrite=True):
    target = Path(path)
    if target.exists() and not overwrite:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(tmp), str(target))
    return True


def write_text_atomic(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(str(tmp), str(target))


def _decode_bytes(raw):
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    if len(raw) >= 4 and raw.count(b"\x00") > max(2, len(raw) // 6):
        even_nulls = raw[0::2].count(0)
        odd_nulls = raw[1::2].count(0)
        enc = "utf-16-le" if odd_nulls >= even_nulls else "utf-16-be"
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            return raw.decode(enc, errors="replace"), enc
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8-sig", errors="replace"), "utf-8-replace"


def read_text_smart(path, max_full_bytes=2 * 1024 * 1024, window_bytes=256 * 1024):
    """Read text robustly across UTF-8/UTF-16/GB18030 and large log files (head+tail)."""
    p = Path(path)
    size = p.stat().st_size
    if size <= max_full_bytes:
        raw = p.read_bytes()
        text, enc = _decode_bytes(raw)
        lines = [(idx, ln) for idx, ln in enumerate(text.splitlines(), 1)]
        return {"lines": lines, "truncated": False, "encoding": enc, "line_count": len(lines)}

    with p.open("rb") as handle:
        head_raw = handle.read(window_bytes)
        tail_offset = max(0, size - window_bytes)
        if head_raw.startswith((b"\xff\xfe", b"\xfe\xff")) or (
            len(head_raw) >= 4 and head_raw.count(b"\x00") > max(2, len(head_raw) // 6)
        ):
            tail_offset &= ~1
        handle.seek(tail_offset)
        tail_raw = handle.read(window_bytes)

    head_text, enc = _decode_bytes(head_raw)
    if enc.startswith("utf-16"):
        try:
            tail_text = tail_raw.decode("utf-16-le" if enc in ("utf-16", "utf-16-le") else "utf-16-be", errors="replace")
        except UnicodeDecodeError:
            tail_text, _ = _decode_bytes(tail_raw)
    else:
        try:
            tail_text = tail_raw.decode(enc, errors="replace")
        except LookupError:
            tail_text, _ = _decode_bytes(tail_raw)

    head_lines_raw = head_text.splitlines()
    if len(head_lines_raw) > 1 and not head_text.endswith(("\n", "\r")):
        head_lines_raw = head_lines_raw[:-1]
    head_lines = [(idx, ln) for idx, ln in enumerate(head_lines_raw, 1)]

    tail_lines_raw = tail_text.splitlines()
    if len(tail_lines_raw) > 1:
        tail_lines_raw = tail_lines_raw[1:]

    total_lines = None
    if size <= 128 * 1024 * 1024:
        nl_count = 0
        tail_prefix_nls = 0
        pos = 0
        with p.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                chunk_end = pos + len(chunk)
                nl_count += chunk.count(b"\n")
                if pos < tail_offset:
                    if chunk_end <= tail_offset:
                        tail_prefix_nls += chunk.count(b"\n")
                    else:
                        tail_prefix_nls += chunk[: tail_offset - pos].count(b"\n")
                pos = chunk_end
        total_lines = nl_count + (0 if tail_raw.endswith(b"\n") else 1)
        tail_start = tail_prefix_nls + 2
        tail_lines = [(tail_start + idx, ln) for idx, ln in enumerate(tail_lines_raw)]
    else:
        tail_lines = [("tail+%d" % (idx + 1), ln) for idx, ln in enumerate(tail_lines_raw)]

    return {
        "lines": head_lines + tail_lines,
        "truncated": True,
        "encoding": enc,
        "line_count": total_lines if total_lines is not None else len(head_lines) + len(tail_lines),
    }


def classify_file_role(rel_path):
    p = Path(rel_path)
    name_lower = p.name.lower()
    rel_lower = rel_path.replace("\\", "/").lower()
    suffix = p.suffix.lower()
    if name_lower in ENV_FILENAMES or "dockerfile" in name_lower:
        return "environment"
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".docx":
        return "docx"
    if suffix in {".yaml", ".yml", ".toml", ".ini", ".cfg"}:
        return "config"
    if suffix == ".json":
        if name_lower == "case.json":
            return "case_spec"
        if any(tok in rel_lower for tok in ("data", "split", "manifest", "dataset")):
            return "dataset"
        return "config"
    if suffix in {".sh", ".ps1", ".bat"} or name_lower == "makefile":
        return "script"
    if suffix in {".py", ".r", ".c", ".cc", ".cpp", ".h", ".hpp", ".java", ".js", ".ts"}:
        return "code"
    if suffix == ".log" or (
        suffix in {".txt", ".out", ".jsonl"}
        and any(tok in rel_lower for tok in ("log", "stdout", "stderr", "eval", "metric", "history", "train_out"))
    ):
        return "log"
    if suffix in {".csv", ".tsv", ".jsonl", ".parquet", ".arrow"}:
        return "dataset"
    if suffix in {".md", ".tex", ".txt", ".rst"}:
        return "manuscript"
    return "binary"


def case_identifier(case):
    if not isinstance(case, dict):
        return None
    for key in ("case_id", "id"):
        value = case.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return value
    return None


def names_from_list(value):
    names = []
    if not isinstance(value, list):
        return names
    for item in value:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ("name", "key", "id", "path"):
                if isinstance(item.get(key), str):
                    names.append(item[key])
                    break
    return names


def contract_fields(case):
    """Extract common output-contract shapes without claiming a universal schema."""
    if not isinstance(case, dict):
        return []
    contract = case.get("output_contract")
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    if isinstance(contract, list):
        return list(dict.fromkeys(names_from_list(contract)))
    if not isinstance(contract, dict):
        return []

    for key in ("fields", "artifacts", "outputs"):
        value = contract.get(key)
        if isinstance(value, dict):
            return list(value.keys())
        listed = names_from_list(value)
        if listed:
            return list(dict.fromkeys(listed))

    properties = contract.get("properties")
    if isinstance(properties, dict):
        required = names_from_list(contract.get("required"))
        return list(dict.fromkeys(list(properties.keys()) + required))

    required = names_from_list(contract.get("required"))
    if required:
        return list(dict.fromkeys(required))

    ignored = {
        "description", "title", "type", "format", "version", "notes",
        "instructions", "schema", "$schema",
    }
    candidates = []
    for key, value in contract.items():
        if key in ignored:
            continue
        if isinstance(value, (str, dict, list)) or value is None:
            candidates.append(key)
    return candidates


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory_tree(root):
    root = Path(root).resolve()
    records = []
    if not root.exists():
        return records
    if root.is_file():
        candidates = [root]
    else:
        candidates = []
        for current, directories, files in os.walk(str(root), followlinks=False):
            directories[:] = sorted(d for d in directories if not Path(current, d).is_symlink())
            for filename in sorted(files):
                candidates.append(Path(current, filename))
    for path in candidates:
        rel = str(path.relative_to(root)) if root.is_dir() else path.name
        try:
            if path.is_symlink():
                continue
            stat = path.stat()
            record = {
                "path": str(path.resolve()),
                "relative_path": rel,
                "file_role": classify_file_role(rel),
                "size_bytes": stat.st_size,
                "empty_file": stat.st_size == 0,
                "sha256": file_digest(path) if stat.st_size <= 32 * 1024 * 1024 else None,
                "hash_status": "computed" if stat.st_size <= 32 * 1024 * 1024 else "skipped_file_over_32MiB",
            }
        except (OSError, ValueError) as exc:
            record = {"path": str(path), "relative_path": rel, "file_role": classify_file_role(rel), "error": str(exc)}
        records.append(record)
    return records


def _silent_pdf_summary(pdf_path):
    """Extract compact page count and per-page head/quantitative snippets without stdout pollution."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
        doc = _pdf_mod.open(str(pdf_path))
        try:
            pages = []
            total_chars = 0
            for idx in range(min(doc.page_count, 50)):
                txt = doc.load_page(idx).get_text("text") or ""
                total_chars += len(txt)
                pages.append(_summarize_pdf_page(idx + 1, txt))
            return {"backend": "pymupdf", "page_count": int(doc.page_count), "sampled_chars": total_chars, "pages": pages}
        finally:
            doc.close()
    except Exception:
        pass

    for mod_name in ("pypdf", "PyPDF2"):
        try:
            with contextlib.redirect_stdout(sys.stderr):
                mod = __import__(mod_name)
            reader = mod.PdfReader(str(pdf_path))
            pages = []
            total_chars = 0
            for idx, page in enumerate(reader.pages[:50], 1):
                txt = page.extract_text() or ""
                total_chars += len(txt)
                pages.append(_summarize_pdf_page(idx, txt))
            return {"backend": mod_name, "page_count": len(reader.pages), "sampled_chars": total_chars, "pages": pages}
        except Exception:
            continue

    try:
        with contextlib.redirect_stdout(sys.stderr):
            import pdfplumber  # type: ignore
        with pdfplumber.open(str(pdf_path)) as doc:
            pages = []
            total_chars = 0
            for idx, page in enumerate(doc.pages[:50], 1):
                txt = page.extract_text() or ""
                total_chars += len(txt)
                pages.append(_summarize_pdf_page(idx, txt))
            return {"backend": "pdfplumber", "page_count": len(doc.pages), "sampled_chars": total_chars, "pages": pages}
    except Exception:
        pass

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, "-enc", "UTF-8", str(pdf_path), "-"], capture_output=True, timeout=30, check=False)
            if proc.returncode == 0:
                raw = proc.stdout.decode("utf-8", errors="replace")
                split_pages = raw.split("\f")
                if raw.endswith("\f") and split_pages:
                    split_pages.pop()
                pages = [_summarize_pdf_page(idx, txt) for idx, txt in enumerate(split_pages[:50], 1)]
                return {"backend": "pdftotext", "page_count": len(split_pages), "sampled_chars": len(raw), "pages": pages}
        except Exception:
            pass
    return {"backend": "unavailable", "page_count": None, "note": "No PDF text backend available; use runtime PDF tools."}


def _summarize_pdf_page(page_num, text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    first_lines = lines[:3]
    quant = []
    for ln in lines:
        if len(ln) <= 220 and (PARAM_HINT_RE.search(ln) or NUMBER_RE.search(ln)):
            if ln not in first_lines:
                quant.append(ln[:180])
            if len(quant) >= 3:
                break
    return {
        "page": page_num,
        "chars": len(text),
        "preview": " | ".join(first_lines)[:200],
        "quantitative_snippets": quant,
    }


def _summarize_docx_input(docx_path):
    try:
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with zipfile.ZipFile(docx_path) as archive:
            with archive.open("word/document.xml") as stream:
                root = ElementTree.parse(stream).getroot()
        body = root.find(namespace + "body")
        if body is None:
            return {"error": "No WordprocessingML body"}
        paragraphs = []
        for idx, para in enumerate(body.iter(namespace + "p"), 1):
            text = "".join(
                (node.text or "") if node.tag == namespace + "t" else " "
                for node in para.iter()
                if node.tag in {namespace + "t", namespace + "tab", namespace + "br"}
            ).strip()
            if text:
                paragraphs.append((idx, text))
        tables = len(list(body.iter(namespace + "tbl")))
        snippets = [
            {"paragraph": idx, "text": txt[:200]}
            for idx, txt in paragraphs
            if PARAM_HINT_RE.search(txt) or NUMBER_RE.search(txt)
        ][:25]
        return {
            "non_empty_paragraphs": len(paragraphs),
            "table_count": tables,
            "candidate_paragraphs": snippets,
        }
    except Exception as exc:
        return {"error": str(exc)}


def _canonical_key(name):
    tail = name.strip().lstrip("-").replace("-", "_").lower().split(".")[-1]
    if tail in CANONICAL_KEY_ALIASES:
        return CANONICAL_KEY_ALIASES[tail]
    return tail


def _parse_scalar_token(raw):
    val = raw.strip()
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        if len(val) >= 2:
            return val[1:-1]
    low = val.lower()
    if low in {"true", "false"}:
        return low == "true"
    if low in {"null", "none", "~"}:
        return None
    if re.fullmatch(r"[-+]?\d+", val):
        try:
            return int(val)
        except ValueError:
            return val
    if re.fullmatch(r"[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?", val):
        try:
            return float(val)
        except ValueError:
            return val
    return val


def _strip_inline_comment(line):
    in_quote = None
    for idx, ch in enumerate(line):
        if ch in ('"', "'") and (idx == 0 or line[idx - 1] != "\\"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
        elif ch == "#" and in_quote is None and (idx == 0 or line[idx - 1].isspace()):
            return line[:idx].rstrip()
    return line.rstrip()


def _extract_yaml_params(rel, lines, out_params):
    stack = []
    for lineno, line in lines:
        cleaned = _strip_inline_comment(line)
        stripped = cleaned.strip()
        if not stripped or stripped.startswith("---") or stripped.startswith("- "):
            continue
        match = re.match(r"^([ \t]*)([A-Za-z0-9_.\-]+)\s*:\s*(.*)$", cleaned)
        if not match:
            continue
        indent = len(match.group(1).replace("\t", "  "))
        key = match.group(2)
        rest = match.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, key))
        if not rest or rest.startswith(("{", "[")):
            continue
        full_name = ".".join(item[1] for item in stack)
        out_params.append({
            "name": full_name,
            "canonical_key": _canonical_key(full_name),
            "value": _parse_scalar_token(rest),
            "raw_text": rest[:120],
            "source_role": "static_config",
            "relative_path": rel,
            "locator": "line %s; %s" % (lineno, full_name),
            "quote": stripped[:180],
        })


def _extract_toml_ini_params(rel, lines, out_params):
    section = None
    for lineno, line in lines:
        cleaned = _strip_inline_comment(line)
        stripped = cleaned.strip()
        if not stripped or stripped.startswith(";"):
            continue
        sec_match = re.fullmatch(r"\[([^\]]+)\]", stripped)
        if sec_match:
            section = sec_match.group(1).strip()
            continue
        kv = re.match(r"^([A-Za-z0-9_.\-]+)\s*=\s*(.+)$", stripped)
        if not kv:
            continue
        key, rest = kv.group(1), kv.group(2).strip()
        full_name = "%s.%s" % (section, key) if section else key
        loc = "line %s; [%s] %s" % (lineno, section, key) if section else "line %s; %s" % (lineno, key)
        out_params.append({
            "name": full_name,
            "canonical_key": _canonical_key(key),
            "value": _parse_scalar_token(rest),
            "raw_text": rest[:120],
            "source_role": "static_config",
            "relative_path": rel,
            "locator": loc,
            "quote": stripped[:180],
        })


def _escape_json_pointer(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def _walk_json_scalars(obj, pointer, key_path, acc):
    if len(acc) >= 200:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            next_ptr = "%s/%s" % (pointer, _escape_json_pointer(k))
            next_key = "%s.%s" % (key_path, k) if key_path else str(k)
            _walk_json_scalars(v, next_ptr, next_key, acc)
    elif isinstance(obj, list):
        if all(isinstance(x, (str, int, float, bool, type(None))) for x in obj) and len(obj) <= 8:
            acc.append((pointer, key_path, obj))
        else:
            for idx, v in enumerate(obj[:10]):
                _walk_json_scalars(v, "%s/%d" % (pointer, idx), key_path, acc)
    else:
        acc.append((pointer, key_path, obj))


def _extract_json_params(rel, lines, full_text, out_params):
    try:
        parsed = json.loads(full_text)
    except Exception:
        return
    if not isinstance(parsed, dict):
        return
    if "case_id" in parsed and "output_contract" in parsed:
        return
    scalars = []
    _walk_json_scalars(parsed, "#", "", scalars)
    for ptr, key_path, val in scalars:
        if not key_path:
            continue
        leaf = key_path.split(".")[-1]
        quote = ""
        locator = ptr
        pattern = re.compile(r'"' + re.escape(leaf) + r'"\s*:')
        matches = [(ln, txt) for ln, txt in lines if isinstance(ln, int) and pattern.search(txt)]
        if len(matches) == 1:
            ln, txt = matches[0]
            locator = "line %d; %s" % (ln, ptr)
            quote = txt.strip()[:180]
        elif matches:
            quote = matches[0][1].strip()[:180]
        out_params.append({
            "name": key_path,
            "canonical_key": _canonical_key(key_path),
            "value": val,
            "raw_text": scalar_text(val)[:120],
            "source_role": "static_config",
            "relative_path": rel,
            "locator": locator,
            "quote": quote,
        })


def _ast_literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def _extract_python_params(rel, lines, full_text, out_params, code_outline):
    try:
        tree = ast.parse(full_text)
    except SyntaxError:
        return
    line_map = {ln: txt for ln, txt in lines if isinstance(ln, int)}
    defs = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs.append({"name": node.name, "kind": type(node).__name__, "line": node.lineno})
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.isupper() and len(name) >= 2:
                val = _ast_literal(node.value)
                if isinstance(val, (int, float, str, bool)):
                    txt = line_map.get(node.lineno, "").strip()
                    out_params.append({
                        "name": name,
                        "canonical_key": _canonical_key(name),
                        "value": val,
                        "raw_text": scalar_text(val)[:120],
                        "source_role": "code_default",
                        "relative_path": rel,
                        "locator": "line %d; %s" % (node.lineno, name),
                        "quote": txt[:180],
                    })
    if defs:
        code_outline.append({"relative_path": rel, "symbols": defs[:30]})

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = ""
        if isinstance(node.func, ast.Attribute):
            func_name = node.func.attr
        elif isinstance(node.func, ast.Name):
            func_name = node.func.id

        if func_name == "add_argument":
            flags = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("-")]
            default_kw = next((kw for kw in node.keywords if kw.arg == "default"), None)
            if flags and default_kw is not None:
                val = _ast_literal(default_kw.value)
                if val is not None or (isinstance(default_kw.value, ast.Constant) and default_kw.value.value is None):
                    flag = max(flags, key=len)
                    start_ln = getattr(node, "lineno", 1)
                    end_ln = getattr(node, "end_lineno", start_ln)
                    excerpt = " ".join(line_map.get(i, "").strip() for i in range(start_ln, end_ln + 1)).strip()
                    loc = "line %d; %s" % (start_ln, flag) if start_ln == end_ln else "lines %d-%d; %s" % (start_ln, end_ln, flag)
                    out_params.append({
                        "name": flag.lstrip("-"),
                        "canonical_key": _canonical_key(flag),
                        "value": val,
                        "raw_text": scalar_text(val)[:120],
                        "source_role": "code_default",
                        "relative_path": rel,
                        "locator": loc,
                        "quote": excerpt[:180],
                    })
        elif func_name in {"manual_seed", "manual_seed_all", "seed", "seed_everything"} and node.args:
            val = _ast_literal(node.args[0])
            if isinstance(val, int):
                ln = getattr(node, "lineno", 1)
                out_params.append({
                    "name": "seed",
                    "canonical_key": "seed",
                    "value": val,
                    "raw_text": str(val),
                    "source_role": "code_default",
                    "relative_path": rel,
                    "locator": "line %d; %s" % (ln, func_name),
                    "quote": line_map.get(ln, "").strip()[:180],
                })


def _extract_shell_commands(rel, lines, out_params, cli_commands):
    joined = []
    buf = []
    start_ln = None
    for lineno, line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if start_ln is None:
            start_ln = lineno
        if stripped.endswith(("\\", "`")):
            buf.append(stripped[:-1].strip())
        else:
            buf.append(stripped)
            joined.append((start_ln, lineno, " ".join(buf)))
            buf = []
            start_ln = None
    if buf and start_ln is not None:
        joined.append((start_ln, lines[-1][0], " ".join(buf)))

    cmd_re = re.compile(r"(?:^|[;&|]\s*)(?:python3?|torchrun|accelerate|deepspeed|bash|sh|Rscript)\b")
    for s_ln, e_ln, cmd in joined:
        if not cmd_re.search(cmd):
            continue
        loc = "line %s" % s_ln if s_ln == e_ln else "lines %s-%s" % (s_ln, e_ln)
        cli_commands.append({"relative_path": rel, "locator": loc, "command": cmd[:260]})
        tokens = cmd.split()
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if tok.startswith("--") and len(tok) > 2:
                if "=" in tok:
                    k, v = tok[2:].split("=", 1)
                    out_params.append({
                        "name": k,
                        "canonical_key": _canonical_key(k),
                        "value": _parse_scalar_token(v),
                        "raw_text": v[:120],
                        "source_role": "cli_override",
                        "relative_path": rel,
                        "locator": "%s; --%s" % (loc, k),
                        "quote": tok[:180],
                    })
                elif idx + 1 < len(tokens) and not tokens[idx + 1].startswith("-"):
                    k = tok[2:]
                    v = tokens[idx + 1]
                    out_params.append({
                        "name": k,
                        "canonical_key": _canonical_key(k),
                        "value": _parse_scalar_token(v),
                        "raw_text": v[:120],
                        "source_role": "cli_override",
                        "relative_path": rel,
                        "locator": "%s; --%s" % (loc, k),
                        "quote": ("%s %s" % (tok, v))[:180],
                    })
                    idx += 1
            elif "=" in tok and not tok.startswith(("-", "http", "CUDA_VISIBLE_DEVICES")):
                k, v = tok.split("=", 1)
                if re.fullmatch(r"[A-Za-z0-9_.]+", k) and v:
                    out_params.append({
                        "name": k,
                        "canonical_key": _canonical_key(k),
                        "value": _parse_scalar_token(v),
                        "raw_text": v[:120],
                        "source_role": "cli_override",
                        "relative_path": rel,
                        "locator": "%s; %s" % (loc, k),
                        "quote": tok[:180],
                    })
            idx += 1


def _extract_log_or_note_params(rel, role, lines, out_params):
    source_role = "runtime_log" if role == "log" else "manuscript_or_note"
    kv_pair_re = re.compile(r"\b([A-Za-z][A-Za-z0-9_.\-]{1,40})\s*[:=]\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|true|false|[A-Za-z0-9_./\-]+)")
    for lineno, line in lines:
        stripped = line.strip()
        if not stripped or len(stripped) > 350:
            continue
        if not (PARAM_HINT_RE.search(stripped) or KV_NUM_RE.search(stripped)):
            continue
        for k, v in kv_pair_re.findall(stripped):
            if k.lower() in {"http", "https", "line", "file", "path", "step", "epoch"} and not isinstance(_parse_scalar_token(v), (int, float)):
                continue
            parsed_v = _parse_scalar_token(v)
            if not (isinstance(parsed_v, (int, float, bool)) or PARAM_HINT_RE.search(k)):
                continue
            out_params.append({
                "name": k,
                "canonical_key": _canonical_key(k),
                "value": parsed_v,
                "raw_text": v[:120],
                "source_role": source_role,
                "relative_path": rel,
                "locator": "line %s; %s" % (lineno, k),
                "quote": stripped[:180],
            })


def _norm_compare_value(value):
    if isinstance(value, bool):
        return ("bool", str(value).lower())
    if isinstance(value, (int, float)):
        try:
            return ("num", str(decimal.Decimal(str(value)).normalize()))
        except decimal.InvalidOperation:
            return ("str", str(value))
    if value is None:
        return ("null", "null")
    txt = str(value).strip()
    if re.fullmatch(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?", txt):
        try:
            return ("num", str(decimal.Decimal(txt).normalize()))
        except decimal.InvalidOperation:
            pass
    return ("str", txt.lower())


def _detect_conflicts(structured_parameters):
    grouped = {}
    for item in structured_parameters:
        ckey = item["canonical_key"]
        grouped.setdefault(ckey, []).append(item)
    conflicts = []
    for ckey, items in sorted(grouped.items()):
        distinct = {}
        for item in items:
            norm = _norm_compare_value(item["value"])
            distinct.setdefault(norm, []).append(item)
        if len(distinct) < 2:
            continue
        roles = {item["source_role"] for item in items}
        ranked = sorted(items, key=lambda x: ROLE_PRECEDENCE.get(x["source_role"], 0), reverse=True)
        top_role = ranked[0]["source_role"]
        top_vals = {_norm_compare_value(x["value"]) for x in items if x["source_role"] == top_role}
        kind = "override_chain" if (len(roles) >= 2 and len(top_vals) == 1) else "unresolved_conflict"
        conflicts.append({
            "canonical_key": ckey,
            "kind": kind,
            "highest_precedence_candidate": {
                "value": ranked[0]["value"],
                "source_role": ranked[0]["source_role"],
                "relative_path": ranked[0]["relative_path"],
                "locator": ranked[0]["locator"],
            },
            "occurrences": [
                {
                    "name": item["name"],
                    "value": item["value"],
                    "source_role": item["source_role"],
                    "relative_path": item["relative_path"],
                    "locator": item["locator"],
                }
                for item in items[:12]
            ],
        })
    return conflicts


def _extract_environment_facts(rel, role, lines):
    facts = []
    if role == "environment":
        for lineno, line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if len(facts) < 30:
                facts.append({"relative_path": rel, "locator": "line %s" % lineno, "fact": stripped[:160]})
        return facts
    env_re = re.compile(r"\b(?:Python|PyTorch|torch|CUDA|cuDNN|TensorFlow|JAX|NVIDIA|A100|V100|H100|RTX|CPU|Linux|Ubuntu|Windows)\b", re.I)
    for lineno, line in lines:
        stripped = line.strip()
        if env_re.search(stripped) and len(stripped) <= 220:
            facts.append({"relative_path": rel, "locator": "line %s" % lineno, "fact": stripped[:160]})
            if len(facts) >= 15:
                break
    return facts


def _detect_split_role(rel):
    low = rel.lower()
    if any(k in low for k in ("train", "trn")):
        return "train"
    if any(k in low for k in ("val", "valid", "dev")):
        return "validation"
    if any(k in low for k in ("test", "eval")):
        return "test"
    if any(k in low for k in ("all", "full", "total", "raw", "dataset")):
        return "total"
    return "unspecified"


def _inspect_dataset_file(path, rel):
    suffix = path.suffix.lower()
    try:
        if path.stat().st_size > 32 * 1024 * 1024:
            return {"relative_path": rel, "split_role": _detect_split_role(rel), "skipped": "exceeds_32MiB"}
        raw_text, _ = _decode_bytes(path.read_bytes())
        if suffix == ".jsonl":
            rows = [ln for ln in raw_text.splitlines() if ln.strip()]
            cols = []
            if rows:
                try:
                    first = json.loads(rows[0])
                    if isinstance(first, dict):
                        cols = list(first.keys())[:20]
                except Exception:
                    pass
            return {"relative_path": rel, "format": "jsonl", "split_role": _detect_split_role(rel), "record_count": len(rows), "columns": cols}
        if suffix in {".csv", ".tsv"}:
            delim = "\t" if suffix == ".tsv" else ","
            reader = csv.reader(raw_text.splitlines(), delimiter=delim)
            header = next(reader, [])
            count = sum(1 for row in reader if any(cell.strip() for cell in row))
            return {"relative_path": rel, "format": suffix.lstrip("."), "split_role": _detect_split_role(rel), "record_count": count, "columns": header[:20]}
    except Exception as exc:
        return {"relative_path": rel, "error": str(exc)}
    return None


def _check_dataset_splits(dataset_summaries):
    by_dir = {}
    for ds in dataset_summaries:
        if "record_count" not in ds:
            continue
        parent = str(Path(ds["relative_path"]).parent)
        by_dir.setdefault(parent, []).append(ds)
    checks = []
    for parent, items in sorted(by_dir.items()):
        counts = {item["split_role"]: item["record_count"] for item in items}
        parts = [counts[k] for k in ("train", "validation", "test") if k in counts]
        if len(parts) >= 2 and "total" in counts:
            part_sum = sum(parts)
            checks.append({
                "directory": parent,
                "split_counts": counts,
                "split_sum": part_sum,
                "declared_total": counts["total"],
                "arithmetic_consistent": part_sum == counts["total"],
            })
        elif len(parts) >= 2:
            checks.append({
                "directory": parent,
                "split_counts": counts,
                "split_sum": sum(parts),
                "arithmetic_consistent": None,
            })
    return checks


def _detect_gap_candidates(digest):
    all_text_parts = []
    for cand in digest["text_parameter_candidates"]:
        for item in cand["candidate_lines"]:
            all_text_parts.append(item["text"])
    for p in digest["structured_parameters"]:
        all_text_parts.append("%s=%s" % (p["name"], p["value"]))
    for e in digest["environment_facts"]:
        all_text_parts.append(e["fact"])
    for c in digest["cli_commands"]:
        all_text_parts.append(c["command"])
    for pdf in digest["pdf_summaries"]:
        for page in pdf.get("pages", []):
            all_text_parts.append(page.get("preview", ""))
            all_text_parts.extend(page.get("quantitative_snippets", []))
    blob = "\n".join(all_text_parts)

    checks = [
        ("seed", r"\b(?:seed|random_state|manual_seed)\b", "Random seed not detected in text/config/code pre-scan."),
        ("repetitions_or_stat_unit", r"\b(?:replicates?|repeats?|runs?|trials?|folds?|n\s*=|subjects?|patients?|±|std|sd|ci)\b|重复|次独立", "Repetition count or statistical unit not clearly detected in pre-scan."),
        ("hardware_or_device", r"\b(?:gpu|cuda|cpu|tpu|a100|v100|h100|rtx|ram|gb|memory|spectrometer|microscope|centrifuge)\b|硬件|设备", "Hardware or instrument specification not clearly detected in pre-scan."),
        ("software_versions", r"\b(?:python|pytorch|torch|tensorflow|cuda|scipy|numpy|sklearn|version|v\d+\.\d+)\b|==\d", "Software/package version pin not clearly detected in pre-scan."),
        ("dataset_split_or_version", r"\b(?:train|val(?:idation)?|test|split|dataset|accession|doi|release|v\d+)\b|划分|数据集", "Dataset version or train/val/test split specification not clearly detected."),
        ("entry_command", r"\b(?:python3?|torchrun|accelerate|bash|sh|Rscript)\b", "Reproducible entry command not detected in scripts/logs."),
    ]
    gaps = []
    for key, pattern, note in checks:
        if not re.search(pattern, blob, re.IGNORECASE):
            gaps.append({"dimension": key, "status": "candidate_not_reported", "note": note})
    return gaps


def build_source_digest(inventory_records):
    """Pre-extract candidate experimental parameters, overrides, datasets, PDFs, and gaps."""
    text_candidates = []
    pdf_summaries = []
    docx_summaries = []
    structured_parameters = []
    cli_commands = []
    code_outline = []
    environment_facts = []
    dataset_summaries = []
    file_exceptions = []
    scanned_text_files = 0

    for rec in inventory_records:
        raw_path = rec.get("path")
        rel = rec.get("relative_path", "")
        role = rec.get("file_role", "binary")
        if not raw_path or "error" in rec:
            file_exceptions.append({"relative_path": rel, "issue": "unreadable", "detail": rec.get("error", "unknown")})
            continue
        if rec.get("empty_file"):
            file_exceptions.append({"relative_path": rel, "issue": "empty_file", "detail": "0 bytes"})
            continue

        p = Path(raw_path)
        suffix = p.suffix.lower()
        if suffix == ".pdf":
            if len(pdf_summaries) < 8:
                info = _silent_pdf_summary(p)
                info["relative_path"] = rel
                pdf_summaries.append(info)
            continue
        if suffix == ".docx":
            if len(docx_summaries) < 8:
                info = _summarize_docx_input(p)
                info["relative_path"] = rel
                docx_summaries.append(info)
            continue
        if role == "dataset" and suffix in {".csv", ".tsv", ".jsonl"}:
            ds = _inspect_dataset_file(p, rel)
            if ds:
                dataset_summaries.append(ds)
        if suffix not in TEXT_SUFFIXES or scanned_text_files >= 60:
            continue

        scanned_text_files += 1
        try:
            read_res = read_text_smart(p)
        except OSError as exc:
            file_exceptions.append({"relative_path": rel, "issue": "unreadable", "detail": str(exc)})
            continue

        lines = read_res["lines"]
        if read_res["truncated"]:
            file_exceptions.append({
                "relative_path": rel,
                "issue": "truncated_head_tail_scan",
                "detail": "File exceeded 2 MiB; scanned head+tail 256 KiB windows (encoding=%s)." % read_res["encoding"],
            })

        all_hits = []
        for lineno, line in lines:
            stripped = line.strip()
            if not stripped or len(stripped) > 320:
                continue
            if PARAM_HINT_RE.search(stripped) or KV_NUM_RE.search(stripped):
                all_hits.append({"line": lineno, "text": stripped[:220]})
        if len(all_hits) > 40:
            hits = all_hits[:25] + [h for h in all_hits[-15:] if h not in all_hits[:25]]
        else:
            hits = all_hits
        if hits:
            text_candidates.append({
                "relative_path": rel,
                "file_role": role,
                "encoding": read_res["encoding"],
                "line_count": read_res["line_count"],
                "candidate_lines": hits,
            })

        if role == "case_spec":
            continue
        if suffix in {".yaml", ".yml"}:
            _extract_yaml_params(rel, lines, structured_parameters)
        elif suffix in {".toml", ".ini", ".cfg"}:
            _extract_toml_ini_params(rel, lines, structured_parameters)
        elif suffix == ".json" and not read_res["truncated"]:
            full_text = "\n".join(txt for _, txt in lines)
            _extract_json_params(rel, lines, full_text, structured_parameters)
        elif suffix == ".py" and not read_res["truncated"]:
            full_text = "\n".join(txt for _, txt in lines)
            _extract_python_params(rel, lines, full_text, structured_parameters, code_outline)
        elif role == "script":
            _extract_shell_commands(rel, lines, structured_parameters, cli_commands)
        elif role in {"log", "manuscript"}:
            _extract_log_or_note_params(rel, role, lines, structured_parameters)

        environment_facts.extend(_extract_environment_facts(rel, role, lines))

    digest = {
        "schema_version": "2.0",
        "note": "Automated multi-source pre-scan only; verify every parameter, override, and scope against the full source file before citing.",
        "scanned_text_files": scanned_text_files,
        "omitted_pdf_count": max(
            0,
            sum(str(rec.get("relative_path", "")).lower().endswith(".pdf") for rec in inventory_records) - len(pdf_summaries),
        ),
        "text_parameter_candidates": text_candidates,
        "structured_parameters": structured_parameters[:250],
        "conflict_candidates": _detect_conflicts(structured_parameters),
        "cli_commands": cli_commands[:30],
        "code_outline": code_outline[:20],
        "environment_facts": environment_facts[:50],
        "dataset_summaries": dataset_summaries[:20],
        "dataset_checks": _check_dataset_splits(dataset_summaries),
        "docx_summaries": docx_summaries,
        "pdf_summaries": pdf_summaries,
        "file_exceptions": file_exceptions,
    }
    digest["gap_candidates"] = _detect_gap_candidates(digest)
    return digest


def write_extraction_brief(path, digest, inventory_records):
    lines = [
        "# Extraction Brief (Pre-Scan Summary)",
        "",
        "> Verify every value, unit, override, and scope in the full original source before recording in `evidence_ledger.json`.",
        "",
        "## 1. Input Inventory",
        "- Total files: %d | Scanned text files: %d | PDFs summarized: %d (omitted: %d) | DOCX summarized: %d" % (
            len(inventory_records),
            digest.get("scanned_text_files", 0),
            len(digest.get("pdf_summaries", [])),
            digest.get("omitted_pdf_count", 0),
            len(digest.get("docx_summaries", [])),
        ),
    ]
    if digest.get("file_exceptions"):
        lines.append("")
        lines.append("## 2. File Exceptions")
        for exc in digest["file_exceptions"][:15]:
            lines.append("- `%s` [%s]: %s" % (exc["relative_path"], exc["issue"], exc["detail"]))

    if digest.get("conflict_candidates"):
        lines.append("")
        lines.append("## 3. Detected Override Chains & Conflicts")
        for c in digest["conflict_candidates"][:20]:
            top = c["highest_precedence_candidate"]
            occ_str = "; ".join(
                "%s=%r (%s @ %s %s)" % (o["name"], o["value"], o["source_role"], o["relative_path"], o["locator"])
                for o in c["occurrences"][:6]
            )
            lines.append("- **%s** [`%s` -> candidate effective: `%r` from `%s`]: %s" % (
                c["canonical_key"], c["kind"], top["value"], top["relative_path"], occ_str
            ))

    if digest.get("structured_parameters"):
        lines.append("")
        lines.append("## 4. Structured Parameters (Sample)")
        lines.append("| Name | Value | Role | Source | Locator |")
        lines.append("|---|---|---|---|---|")
        for p in digest["structured_parameters"][:25]:
            lines.append("| `%s` | `%s` | %s | `%s` | `%s` |" % (
                p["name"], scalar_text(p["value"]).replace("|", "\\|")[:60], p["source_role"], p["relative_path"], p["locator"]
            ))

    if digest.get("cli_commands"):
        lines.append("")
        lines.append("## 5. CLI Launch Commands")
        for cmd in digest["cli_commands"][:8]:
            lines.append("- `%s` (%s): `%s`" % (cmd["relative_path"], cmd["locator"], cmd["command"]))

    if digest.get("dataset_summaries") or digest.get("dataset_checks"):
        lines.append("")
        lines.append("## 6. Datasets & Split Checks")
        for ds in digest.get("dataset_summaries", [])[:12]:
            lines.append("- `%s` [%s]: rows=%s, columns=%s" % (
                ds["relative_path"], ds.get("split_role"), ds.get("record_count", ds.get("skipped", ds.get("error"))), ds.get("columns", [])[:8]
            ))
        for chk in digest.get("dataset_checks", []):
            lines.append("- Split sum check (`%s`): splits=%s, sum=%s, declared_total=%s, consistent=%s" % (
                chk["directory"], chk["split_counts"], chk["split_sum"], chk.get("declared_total"), chk.get("arithmetic_consistent")
            ))

    if digest.get("environment_facts"):
        lines.append("")
        lines.append("## 7. Environment & Hardware Facts")
        for env in digest["environment_facts"][:12]:
            lines.append("- `%s` (%s): %s" % (env["relative_path"], env["locator"], env["fact"]))

    if digest.get("pdf_summaries"):
        lines.append("")
        lines.append("## 8. PDF Page Outlines")
        for pdf in digest["pdf_summaries"]:
            lines.append("- `%s` (%s, pages=%s)" % (pdf["relative_path"], pdf.get("backend"), pdf.get("page_count")))
            for page in pdf.get("pages", [])[:8]:
                lines.append("  - Page %d (%d chars): %s" % (page["page"], page["chars"], page["preview"][:120]))

    if digest.get("gap_candidates"):
        lines.append("")
        lines.append("## 9. Candidate Gaps (Verify Against Task Scope)")
        for gap in digest["gap_candidates"]:
            lines.append("- `%s`: %s" % (gap["dimension"], gap["note"]))

    write_text_atomic(path, "\n".join(lines[:160]) + "\n")


def _load_or_fallback_case(case_arg, input_root):
    candidates = []
    if case_arg:
        candidates.append(Path(case_arg))
    if input_root:
        candidates.append(Path(input_root) / "case.json")
    for cand in candidates:
        if cand.is_file():
            return read_json(cand), str(cand), False
    print("WARNING: case.json not found; using local fallback case skeleton.", file=sys.stderr)
    return {
        "case_id": "local-case",
        "output_contract": {
            "fields": ["manuscript", "status", "sources", "uncertainty", "change_records"]
        },
    }, None, True


def command_extract(args):
    case, _, _ = _load_or_fallback_case(args.case, args.input_root)
    case_id = case_identifier(case)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    inv_files = inventory_tree(args.input_root)
    inventory_path = work_dir / "source_inventory.json"
    write_json(inventory_path, {"case_id": case_id, "input_root": str(Path(args.input_root).resolve()), "files": inv_files})
    digest = build_source_digest(inv_files)
    digest["case_id"] = case_id
    digest_path = work_dir / "source_digest.json"
    write_json(digest_path, digest)
    brief_path = work_dir / "extraction_brief.md"
    write_extraction_brief(brief_path, digest, inv_files)
    print(json.dumps({
        "case_id": case_id,
        "inventory": str(inventory_path),
        "digest": str(digest_path),
        "brief": str(brief_path),
        "structured_parameters": len(digest["structured_parameters"]),
        "conflict_candidates": len(digest["conflict_candidates"]),
        "dataset_summaries": len(digest["dataset_summaries"]),
        "file_exceptions": len(digest["file_exceptions"]),
    }, ensure_ascii=False, indent=2))
    return 0


def command_init(args):
    case, _, _ = _load_or_fallback_case(args.case, args.input_root)
    case_id = case_identifier(case)
    fields = contract_fields(case)
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    result = {"case_id": case_id}
    for field in fields:
        if field != "case_id":
            result[field] = None
    for field in ("status", "sources", "uncertainty", "change_records"):
        result.setdefault(field, None if field == "status" else [])
    metadata = dict(result)
    contract = case.get("output_contract", {})
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    closed_contract = isinstance(contract, dict) and contract.get("additionalProperties") is False
    if closed_contract:
        result = {key: value for key, value in result.items() if key in contract.get("properties", {})}

    ledger = {"schema_version": "1.0", "case_id": case_id, "entries": []}
    created = []
    preserved = []
    for path, data in (
        (output_dir / "result.json", result),
        (output_dir / "evidence_ledger.json", ledger),
    ):
        if write_json(path, data, overwrite=False):
            created.append(str(path))
        else:
            preserved.append(str(path))
    if closed_contract:
        metadata_path = output_dir / "run_metadata.json"
        if write_json(metadata_path, metadata, overwrite=False):
            created.append(str(metadata_path))
        else:
            preserved.append(str(metadata_path))

    inventory_path = work_dir / "source_inventory.json"
    inv_files = inventory_tree(args.input_root)
    write_json(inventory_path, {"case_id": case_id, "input_root": str(Path(args.input_root).resolve()), "files": inv_files})
    created.append(str(inventory_path))

    digest_path = work_dir / "source_digest.json"
    digest = build_source_digest(inv_files)
    digest["case_id"] = case_id
    write_json(digest_path, digest)
    created.append(str(digest_path))

    brief_path = work_dir / "extraction_brief.md"
    write_extraction_brief(brief_path, digest, inv_files)
    created.append(str(brief_path))

    query_path = output_dir / "author_queries.md"
    if not query_path.exists():
        query_path.write_text(
            "# Author queries\n\nNo queries recorded yet. Replace this line during evidence review; "
            "if none are needed, state that the supplied evidence raised no unresolved author queries.\n",
            encoding="utf-8",
        )
        created.append(str(query_path))
    else:
        preserved.append(str(query_path))

    asset_dir = Path(__file__).resolve().parents[1] / "assets"
    for asset_name in ("coverage_matrix.md", "parameter_table.csv"):
        target = output_dir / asset_name
        if target.exists():
            preserved.append(str(target))
        else:
            shutil.copyfile(str(asset_dir / asset_name), str(target))
            created.append(str(target))

    print(json.dumps({
        "case_id": case_id,
        "contract_fields": fields,
        "created": created,
        "preserved": preserved,
        "digest_summary": {
            "text_files_with_candidates": len(digest["text_parameter_candidates"]),
            "structured_parameters": len(digest["structured_parameters"]),
            "conflict_candidates": len(digest["conflict_candidates"]),
            "pdf_count": len(digest["pdf_summaries"]),
            "file_exceptions": len(digest["file_exceptions"]),
        },
    }, ensure_ascii=False, indent=2))
    if case_id is None:
        print("WARNING: case_id was not found; populate it from the actual case before submission.", file=sys.stderr)
    if not fields:
        print("WARNING: output_contract fields were not recognized; inspect and populate them manually.", file=sys.stderr)
    return 0


def sync_sidecars(output_dir, ledger_path, case_path=None, result_path=None, sync_result_provenance=False):
    """Deterministically sync parameter_table.csv, evidence_map.md, and author_queries.md from evidence_ledger.json."""
    out_dir = Path(output_dir)
    ledger = read_json(ledger_path)
    entries = ledger.get("entries", []) if isinstance(ledger, dict) else []
    valid_entries = [e for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)]

    param_path = out_dir / "parameter_table.csv"
    prior_rows = {}
    if param_path.is_file():
        try:
            with param_path.open("r", encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    eid = (row.get("evidence_id") or "").strip()
                    if eid:
                        prior_rows[eid] = row
        except (OSError, csv.Error):
            pass

    param_tmp = param_path.with_name(param_path.name + ".tmp")
    param_count = 0
    with param_tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PARAMETER_COLUMNS)
        writer.writeheader()
        for entry in valid_entries:
            if entry.get("kind") != "parameter":
                continue
            eid = entry["id"]
            prior = prior_rows.get(eid, {})
            status = entry.get("status") or ""
            scope = entry.get("scope") if isinstance(entry.get("scope"), dict) else {}
            sources = entry.get("sources") if isinstance(entry.get("sources"), list) else []
            first_src = sources[0] if sources and isinstance(sources[0], dict) else {}
            raw_val = entry.get("value")
            if status == "missing" and raw_val is None:
                val_str = ""
            else:
                val_str = scalar_text(raw_val)
            draft_loc = (entry.get("draft_locator") or "").strip()
            if not draft_loc:
                draft_loc = (prior.get("draft_locator") or "").strip() or "unresolved (see author_queries.md)"
            notes = (
                (entry.get("author_query") or "").strip()
                or (entry.get("rationale") or "").strip()
                or (entry.get("notes") or "").strip()
                or (prior.get("notes") or "").strip()
            )
            writer.writerow({
                "name": entry.get("name") or "",
                "value": val_str,
                "unit": scalar_text(entry.get("unit")),
                "object": scope.get("object", ""),
                "stage": scope.get("stage", ""),
                "scope": scope.get("context", ""),
                "evidence_id": eid,
                "status": status,
                "draft_locator": draft_loc,
                "source_path": str(first_src.get("path", "")),
                "source_locator": str(first_src.get("locator", "")),
                "notes": notes,
            })
            param_count += 1
    os.replace(str(param_tmp), str(param_path))

    map_lines = [
        "# Evidence Map",
        "",
        "| Draft locator | Evidence IDs | Kind | Status | Claim | Primary source |",
        "|---|---|---|---|---|---|",
    ]
    mapped_count = 0
    for entry in valid_entries:
        dloc = (entry.get("draft_locator") or "").strip()
        if not dloc:
            continue
        sources = entry.get("sources") if isinstance(entry.get("sources"), list) else []
        src_desc = "; ".join(
            "%s (%s)" % (s.get("path", ""), s.get("locator", ""))
            for s in sources[:2] if isinstance(s, dict)
        )
        claim_txt = str(entry.get("claim") or "").replace("|", "\\|").replace("\n", " ")[:120]
        map_lines.append("| %s | %s | %s | %s | %s | %s |" % (
            dloc.replace("|", "\\|"), entry["id"], entry.get("kind", ""), entry.get("status", ""), claim_txt, src_desc.replace("|", "\\|")
        ))
        mapped_count += 1
    if mapped_count == 0:
        map_lines.append("| (none linked yet) | - | - | - | Populate `draft_locator` in `evidence_ledger.json`. | - |")
    write_text_atomic(out_dir / "evidence_map.md", "\n".join(map_lines) + "\n")

    unresolved = [e for e in valid_entries if e.get("status") in {"conflict", "missing"}]
    query_lines = ["# Author queries", ""]
    if not unresolved:
        query_lines.append("All load-bearing facts in the requested scope are supported by supplied materials; no unresolved author queries remain.")
    else:
        query_lines.append("| Query | Evidence ID | Type | Affected claim | Inspected sources | Question for author |")
        query_lines.append("|---|---|---|---|---|---|")
        for idx, entry in enumerate(unresolved, 1):
            qtype = "Conflict" if entry.get("status") == "conflict" else "Missing / Not Reported"
            sources = entry.get("sources") if isinstance(entry.get("sources"), list) else []
            src_desc = "; ".join(
                "%s (%s)" % (s.get("path", ""), s.get("locator", ""))
                for s in sources[:3] if isinstance(s, dict)
            ) or "none"
            query_lines.append("| Q%03d | %s | %s | %s | %s | %s |" % (
                idx,
                entry["id"],
                qtype,
                str(entry.get("claim") or "").replace("|", "\\|"),
                src_desc.replace("|", "\\|"),
                str(entry.get("author_query") or "").replace("|", "\\|"),
            ))
    write_text_atomic(out_dir / "author_queries.md", "\n".join(query_lines) + "\n")

    if sync_result_provenance:
        res_file = Path(result_path) if result_path else (out_dir / "result.json")
        if res_file.is_file():
            contract = {}
            if case_path and Path(case_path).is_file():
                c_obj = read_json(case_path)
                contract = c_obj.get("output_contract", {}) if isinstance(c_obj, dict) else {}
                if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
                    contract = contract["schema"]
            closed = isinstance(contract, dict) and contract.get("additionalProperties") is False
            target_file = (out_dir / "run_metadata.json") if closed else res_file
            target_data = read_json(target_file) if target_file.is_file() else {}
            if isinstance(target_data, dict):
                if not target_data.get("sources"):
                    target_data["sources"] = ["evidence_ledger.json"]
                if unresolved and not target_data.get("uncertainty"):
                    target_data["uncertainty"] = [
                        "%s (%s): %s" % (e["id"], e.get("status"), e.get("author_query") or e.get("claim"))
                        for e in unresolved
                    ]
                write_json(target_file, target_data)

    return {
        "parameter_rows_written": param_count,
        "mapped_entries": mapped_count,
        "author_queries": len(unresolved),
    }


def command_sync(args):
    ledger_path = args.ledger or str(Path(args.output_dir) / "evidence_ledger.json")
    summary = sync_sidecars(
        args.output_dir,
        ledger_path,
        case_path=args.case,
        result_path=args.result,
        sync_result_provenance=args.sync_result_provenance,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def add(self, severity, code, message, location=None):
        item = {"code": code, "message": message}
        if location:
            item["location"] = str(location)
        getattr(self, severity).append(item)

    def error(self, code, message, location=None):
        self.add("errors", code, message, location)

    def warning(self, code, message, location=None):
        self.add("warnings", code, message, location)


def normalize_text(value):
    return re.sub(r"\s+", " ", value).strip()


def check_schema(value, schema, report, location):
    """Validate the bundled schema and common contract constraints without dependencies."""
    if schema is True:
        return
    if schema is False:
        report.error("schema_forbidden", "Value is forbidden by schema.", location)
        return
    if not isinstance(schema, dict):
        return
    supported = {
        "type", "required", "properties", "additionalProperties", "items",
        "enum", "const", "pattern", "minLength", "minItems", "allOf", "if", "then",
        "$schema", "$id", "title", "description", "default", "examples",
    }
    for key in sorted(set(schema) - supported):
        report.warning("schema_constraint_not_checked", "Manually validate schema keyword: %s" % key, location)
    types = {
        "null": value is None, "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "string": isinstance(value, str), "array": isinstance(value, list),
        "object": isinstance(value, dict),
    }
    expected = schema.get("type")
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(types.get(t, False) for t in allowed):
            report.error("schema_type_mismatch", "Expected type %r." % expected, location)
            return
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        report.error("schema_const_mismatch", "Value differs from required constant.", location)
    if "enum" in schema and not any(value == item and type(value) is type(item) for item in schema["enum"]):
        report.error("schema_enum_mismatch", "Value is not in the allowed enum.", location)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            report.error("schema_string_short", "String is shorter than minLength.", location)
        if "pattern" in schema and not re.search(schema["pattern"], value):
            report.error("schema_pattern_mismatch", "String does not match schema pattern.", location)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                report.error("schema_required_missing", "Required key is missing: %s" % key, location)
        properties = schema.get("properties", {})
        for key, child in value.items():
            if key in properties:
                check_schema(child, properties[key], report, "%s.%s" % (location, key))
            elif "additionalProperties" in schema:
                check_schema(child, schema["additionalProperties"], report, "%s.%s" % (location, key))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            report.error("schema_array_short", "Array is shorter than minItems.", location)
        if "items" in schema:
            for index, child in enumerate(value):
                check_schema(child, schema["items"], report, "%s[%d]" % (location, index))
    for child_schema in schema.get("allOf", []):
        check_schema(value, child_schema, report, location)
    if "if" in schema:
        probe = Report()
        check_schema(value, schema["if"], probe, location)
        if not probe.errors:
            check_schema(value, schema.get("then", True), report, location)


def resolve_source(path_value, input_root, output_dir, case_path):
    candidate = Path(path_value)
    if candidate.is_absolute():
        return candidate
    roots = [Path(input_root), Path(output_dir), Path(case_path).resolve().parent]
    for root in roots:
        resolved = root / candidate
        if resolved.exists():
            return resolved
    return roots[0] / candidate


def _resolve_json_pointer(data, pointer):
    if pointer in {"#", "/", ""}:
        return True
    raw = pointer[1:] if pointer.startswith("#") else pointer
    if not raw.startswith("/"):
        return False
    cur = data
    for segment in raw.split("/")[1:]:
        token = segment.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict):
            if token not in cur:
                return False
            cur = cur[token]
        elif isinstance(cur, list):
            try:
                idx = int(token)
                cur = cur[idx]
            except (ValueError, IndexError):
                return False
        else:
            return False
    return True


def check_source(source, location, input_root, output_dir, case_path, report, stats):
    if not isinstance(source, dict):
        report.error("invalid_source", "Source must be an object.", location)
        return
    path_value = source.get("path")
    locator = source.get("locator")
    if not isinstance(path_value, str) or not path_value.strip():
        report.error("source_path_missing", "A non-empty source path is required.", location)
        return
    if not isinstance(locator, str) or not locator.strip():
        report.error("source_locator_missing", "A precise source locator is required.", location)
    source_path = resolve_source(path_value, input_root, output_dir, case_path)
    if not source_path.is_file():
        report.error("source_not_found", "Source file does not exist: %s" % source_path, location)
        return

    is_text = source_path.suffix.lower() in TEXT_SUFFIXES
    content = None
    if is_text:
        try:
            if source_path.stat().st_size <= 32 * 1024 * 1024:
                raw = source_path.read_bytes()
                content, _ = _decode_bytes(raw)
        except OSError as exc:
            report.error("source_unreadable", str(exc), location)
            return

    if source_path.suffix.lower() == ".json" and content is not None and isinstance(locator, str):
        ptr_match = re.search(r"(?:^|;\s*)(#?/(?:[^\s;]+))$", locator.strip())
        if ptr_match:
            try:
                parsed_json = json.loads(content)
                if not _resolve_json_pointer(parsed_json, ptr_match.group(1)):
                    report.error("source_pointer_not_found", "JSON Pointer %s not found in %s." % (ptr_match.group(1), path_value), location)
            except json.JSONDecodeError as exc:
                report.error("source_unreadable", str(exc), location)

    quote = source.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        report.warning("quote_absent", "No verbatim quote was supplied; verify the locator manually.", location)
        return
    if not is_text:
        stats["quotes_not_checked"] += 1
        report.warning("quote_not_checked", "Binary source requires manual quote and locator verification.", location)
        return
    if content is None:
        report.warning("quote_not_checked", "Text source exceeds 32 MiB; verify its quote manually.", location)
        return
    if normalize_text(quote) not in normalize_text(content):
        report.error("quote_not_found", "Quoted evidence was not found in the indicated text source.", location)
    else:
        stats["quotes_checked"] += 1
        match = re.fullmatch(r"(?:line|lines|L)\s*(\d+)(?:\s*[-–:]\s*(\d+))?(?:\s*;.*)?", str(locator), re.IGNORECASE)
        if match:
            start = int(match.group(1))
            end = int(match.group(2) or start)
            lines = content.splitlines()
            if start < 1 or end < start or end > len(lines):
                report.error("source_line_range_invalid", "Line locator lies outside the source.", location)
            elif normalize_text(quote) not in normalize_text("\n".join(lines[start - 1:end])):
                report.error("quote_locator_mismatch", "Quote exists in file but not at the stated lines.", location)


def contains_key(value, key):
    if isinstance(value, dict):
        if key in value:
            return True
        return any(contains_key(child, key) for child in value.values())
    if isinstance(value, list):
        return any(contains_key(child, key) for child in value)
    return False


def alias_values(value, aliases):
    if isinstance(value, dict):
        found = [child for key, child in value.items() if key in aliases]
        for key, child in value.items():
            if key not in aliases:
                found.extend(alias_values(child, aliases))
        return found
    if isinstance(value, list):
        return [item for child in value for item in alias_values(child, aliases)]
    return []


def empty_value(value):
    return value is None or (isinstance(value, str) and not value.strip())


def check_ledger(ledger, input_root, output_dir, case_path, report, stats):
    schema_path = Path(__file__).resolve().parents[1] / "assets" / "evidence_ledger.schema.json"
    check_schema(ledger, read_json(schema_path), report, "ledger")
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), list):
        report.error("invalid_ledger", "Evidence ledger must be an object with an entries array.", "evidence_ledger.json")
        return []
    entries = ledger["entries"]
    seen = set()
    for index, entry in enumerate(entries):
        location = "entries[%d]" % index
        if not isinstance(entry, dict):
            report.error("invalid_entry", "Evidence entry must be an object.", location)
            continue
        evidence_id = entry.get("id")
        if not isinstance(evidence_id, str) or not re.fullmatch(r"E[0-9]{3,}", evidence_id):
            report.error("invalid_evidence_id", "Evidence ID must match E followed by at least three digits.", location)
        elif evidence_id in seen:
            report.error("duplicate_evidence_id", "Duplicate evidence ID: %s" % evidence_id, location)
        else:
            seen.add(evidence_id)
            location = "%s (%s)" % (location, evidence_id)
        for key in ("kind", "claim", "status", "sources", "draft_locator"):
            if key not in entry:
                report.error("entry_field_missing", "Required evidence field is missing: %s" % key, location)
        if empty_value(entry.get("claim")):
            report.error("claim_missing", "Evidence claim must be non-empty.", location)
        status = entry.get("status")
        if not isinstance(status, str):
            report.error("invalid_status", "Evidence status must be a string.", location)
            continue
        if status not in STATUS_VALUES:
            report.error("invalid_status", "Unknown evidence status: %r" % status, location)
        sources = entry.get("sources")
        if not isinstance(sources, list):
            report.error("invalid_sources", "Evidence sources must be an array.", location)
            sources = []
        if status in {"supported", "inferred"} and not sources:
            report.error("support_missing", "Supported/inferred evidence requires at least one source.", location)
        if status == "inferred" and empty_value(entry.get("rationale")):
            report.error("rationale_missing", "Inferred evidence requires a rationale.", location)
        if status == "not_applicable" and empty_value(entry.get("rationale")):
            report.error("rationale_missing", "Not-applicable evidence requires a study-specific rationale.", location)
        if status == "conflict" and len(sources) < 2:
            report.error("conflict_sources_missing", "A conflict requires at least two source records.", location)
        if status in {"conflict", "missing"} and empty_value(entry.get("author_query")):
            report.error("author_query_missing", "Missing/conflicting evidence requires an author query.", location)
        if status in {"supported", "inferred"} and entry.get("draft_locator") is None:
            report.warning("draft_locator_absent", "Supported evidence has no draft locator; confirm that it is intentionally unused.", location)
        for source_index, source in enumerate(sources):
            check_source(
                source,
                "%s.sources[%d]" % (location, source_index),
                input_root,
                output_dir,
                case_path,
                report,
                stats,
            )
    if not entries:
        report.error("ledger_empty", "Evidence ledger contains no entries.", "evidence_ledger.json")
    return [entry for entry in entries if isinstance(entry, dict)
            and isinstance(entry.get("id"), str) and isinstance(entry.get("status"), str)]


def looks_like_artifact(key, value):
    if not isinstance(value, str) or not value.strip() or "://" in value:
        return False
    suffix = Path(value).suffix.lower()
    if suffix not in TEXT_SUFFIXES | {".pdf", ".png", ".jpg", ".jpeg", ".docx", ".pptx", ".xlsx", ".html"}:
        return False
    return bool(PATH_KEY_RE.search(key) or "/" in value or "\\" in value or not re.search(r"\s", value))


def walk_artifacts(value, key="result", location="result"):
    found = []
    if isinstance(value, dict):
        for child_key, child in value.items():
            found.extend(walk_artifacts(child, str(child_key), "%s.%s" % (location, child_key)))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(walk_artifacts(child, key, "%s[%d]" % (location, index)))
    elif looks_like_artifact(key, value):
        found.append((location, value))
    return found


def _parse_sci_match(match):
    if match.group("coef") is not None:
        coef = match.group("coef").replace("−", "-")
        exp_raw = match.group("exp1") if match.group("exp1") is not None else match.group("exp2")
        exp = exp_raw.translate(SUPERSCRIPT_TRANS)
    else:
        coef = "1"
        exp_raw = match.group("pexp1") if match.group("pexp1") is not None else match.group("pexp2")
        exp = exp_raw.translate(SUPERSCRIPT_TRANS)
    return str(decimal.Decimal("%se%s" % (coef, exp)).normalize())


def numeric_tokens(value):
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float, decimal.Decimal)):
        value = str(value)
    if not isinstance(value, str):
        return set()
    tokens = set()
    chars = list(value)
    for m in SCI_NOTATION_RE.finditer(value):
        try:
            tokens.add(_parse_sci_match(m))
            for i in range(m.start(), m.end()):
                chars[i] = " "
        except decimal.InvalidOperation:
            continue
    masked = "".join(chars)
    for token in NUMBER_RE.findall(masked):
        try:
            tokens.add(str(decimal.Decimal(token.replace(",", "").replace("−", "-")).normalize()))
        except decimal.InvalidOperation:
            continue
    return tokens


def ledger_numbers(entries):
    numbers = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("status") in {"missing", "not_applicable"}:
            continue
        if entry.get("status") == "conflict":
            continue
        value = entry.get("value")
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        numbers.update(numeric_tokens(value))
    return numbers


def normalized_unit(unit):
    unit = unit.translate(str.maketrans({"µ": "μ", "℃": "°C", "℉": "°F"}))
    parts = unit.split("/")
    norm_parts = []
    for idx, part in enumerate(parts):
        if part in {"us", "um", "ug", "uL", "uM", "umol"}:
            part = "μ" + part[1:]
        elif part in {"hr", "hrs"}:
            part = "h"
        elif part == "sec":
            part = "s"
        elif part == "days":
            part = "day"
        norm_parts.append(part)
    return "/".join(norm_parts)


def ledger_quantity_units(entries):
    known = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("status") in {"missing", "not_applicable", "conflict"}:
            continue
        unit = entry.get("unit")
        if not isinstance(unit, str) or not re.fullmatch(SIMPLE_UNIT, unit.strip()):
            continue
        unit = normalized_unit(unit.strip())
        for value in ledger_numbers([entry]):
            known.setdefault(value, set()).add(unit)
    return known


def ledger_quantity_bounds(entries):
    bounds = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("status") in {"missing", "not_applicable", "conflict"}:
            continue
        value = entry.get("value")
        op = entry.get("operator")
        if isinstance(value, str):
            bm = BOUND_VALUE_RE.match(value)
            if bm:
                op = bm.group(1)
        if not isinstance(op, str) or op.strip() not in {"<=", ">=", "≤", "≥", "<", ">"}:
            continue
        norm_op = BOUND_OP_TRANS.get(op.strip(), op.strip())
        for num in ledger_numbers([entry]):
            bounds.setdefault(num, set()).add(norm_op)
    return bounds


def _mask_structural_refs(line):
    chars = list(line)
    for pattern, group_idx in (
        (HEADING_NUM_RE, 2),
        (LIST_INDEX_RE, 0),
        (SECTION_REF_RE, 0),
        (DOC_REF_RE, 0),
        (ZH_DOC_REF_RE, 0),
        (CITATION_BRACKET_RE, 0),
    ):
        for m in pattern.finditer(line):
            s, e = m.span(group_idx)
            for i in range(s, e):
                chars[i] = " "
    return "".join(chars)


def _leading_bound_op(line, start_idx):
    prefix = line[:start_idx].rstrip(" \t$")
    for op in ("<=", ">=", "≤", "≥", "<", ">"):
        if prefix.endswith(op):
            return BOUND_OP_TRANS.get(op, op)
    return None


def chapter_lines(path):
    if path.suffix.lower() != ".docx":
        return path.read_text(encoding="utf-8-sig").splitlines(), "line"
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        with archive.open("word/document.xml") as stream:
            root = ElementTree.parse(stream).getroot()
    body = root.find(namespace + "body")
    if body is None:
        raise ValueError("DOCX has no WordprocessingML body")
    paragraphs = []
    for paragraph in body.iter(namespace + "p"):
        paragraphs.append("".join(
            (node.text or "") if node.tag == namespace + "t" else " "
            for node in paragraph.iter()
            if node.tag in {namespace + "t", namespace + "tab", namespace + "br"}
        ))
    return paragraphs, "paragraph"


def check_chapter(chapter_path, entries, report, stats):
    path = Path(chapter_path)
    try:
        if not path.is_file():
            report.error("chapter_not_found", "Main editable chapter does not exist: %s" % path, "chapter")
            return
        if path.stat().st_size == 0:
            report.error("chapter_empty", "Main editable chapter is empty.", str(path))
            return
    except OSError as exc:
        report.error("chapter_unreadable", str(exc), str(path))
        return
    if path.suffix.lower() not in TEXT_SUFFIXES | {".docx"}:
        stats["chapter_text_checked"] = False
        report.warning("chapter_text_not_checked", "Binary chapter requires manual content and preview inspection.", str(path))
        return
    try:
        lines, locator_kind = chapter_lines(path)
    except (OSError, ValueError, ElementTree.ParseError, zipfile.BadZipFile, KeyError) as exc:
        report.error("chapter_unreadable", str(exc), str(path))
        return
    if not any(line.strip() for line in lines):
        report.error("chapter_no_text", "Main chapter contains no auditable text.", str(path))
        return
    stats["chapter_text_checked"] = True
    stats["chapter_locator_unit"] = locator_kind
    markers = []
    unmatched = []
    supported_numbers = ledger_numbers(entries)
    supported_units = ledger_quantity_units(entries)
    supported_bounds = ledger_quantity_bounds(entries)
    scoped_numbers = {}
    scoped_units = {}
    scoped_bounds = {}
    conflict_lines = []

    for entry in entries:
        locator = entry.get("draft_locator")
        if not isinstance(locator, str):
            continue
        scope = re.fullmatch(locator_kind + r"s?\s+(\d+)(?:\s*[-–]\s*(\d+))?", locator.strip(), re.I)
        if not scope:
            continue
        start = int(scope.group(1))
        end = int(scope.group(2) or start)
        if not 1 <= start <= end <= len(lines):
            report.error("draft_line_range_invalid", "Manuscript locator is outside the audited chapter.", entry["id"])
            continue
        if entry.get("status") == "conflict":
            conflict_lines.append((entry["id"], start, end))
        values = ledger_numbers([entry])
        units = ledger_quantity_units([entry])
        bounds = ledger_quantity_bounds([entry])
        for line_number in range(start, end + 1):
            scoped_numbers.setdefault(line_number, set()).update(values)
            local_units = scoped_units.setdefault(line_number, {})
            for value, options in units.items():
                local_units.setdefault(value, set()).update(options)
            local_bounds = scoped_bounds.setdefault(line_number, {})
            for value, bops in bounds.items():
                local_bounds.setdefault(value, set()).update(bops)

    stats["chapter_lines_scoped"] = len(scoped_numbers)
    scoped_mismatches = []
    unit_mismatches = []
    bound_mismatches = []

    for line_number, line in enumerate(lines, 1):
        for match in MARKER_RE.finditer(line):
            markers.append({locator_kind: line_number, "marker": match.group(0), "context": line.strip()[:240]})

        masked_line = _mask_structural_refs(line)
        sci_spans = []
        work_chars = list(masked_line)
        for match in SCI_NOTATION_RE.finditer(masked_line):
            try:
                norm_val = _parse_sci_match(match)
            except decimal.InvalidOperation:
                continue
            sci_spans.append((match.start(), match.end(), match.group(0), norm_val))
            for i in range(match.start(), match.end()):
                work_chars[i] = " "
        work_line = "".join(work_chars)

        occurrences = []
        for s_idx, e_idx, raw_tok, norm_val in sci_spans:
            occurrences.append((s_idx, e_idx, raw_tok, {norm_val}))
        for match in NUMBER_RE.finditer(work_line):
            token = match.group(0)
            normalized = numeric_tokens(token)
            if normalized:
                occurrences.append((match.start(), match.end(), token, normalized))
        occurrences.sort(key=lambda item: item[0])

        for s_idx, e_idx, token, normalized in occurrences:
            detail = {locator_kind: line_number, "value": token, "context": line.strip()[:240]}
            if not normalized.intersection(supported_numbers):
                unmatched.append(detail)
            elif line_number in scoped_numbers and not normalized.intersection(scoped_numbers[line_number]):
                scoped_mismatches.append(detail)

            value = next(iter(normalized))
            unit = CHAPTER_UNIT_RE.match(line, e_idx)
            if unit:
                candidates = scoped_units.get(line_number, {}).get(value) or supported_units.get(value)
                if candidates and normalized_unit(unit[1]) not in candidates:
                    unit_mismatches.append(dict(detail, unit=unit[1], recorded_units=sorted(candidates)))

            bound_op = _leading_bound_op(line, s_idx)
            if bound_op:
                expected_bounds = scoped_bounds.get(line_number, {}).get(value) or supported_bounds.get(value)
                if expected_bounds and bound_op not in expected_bounds:
                    bound_mismatches.append(dict(detail, bound=bound_op, recorded_bounds=sorted(expected_bounds)))

    undisclosed_conflicts = []
    for eid, start, end in conflict_lines:
        segment = "\n".join(lines[start - 1:end])
        if not (MARKER_RE.search(segment) or CONFLICT_PROSE_RE.search(segment)):
            undisclosed_conflicts.append({"evidence_id": eid, locator_kind: "%d-%d" % (start, end) if start != end else start})

    stats["numbers_found_only_outside_linked_lines"] = len(scoped_mismatches)
    if scoped_mismatches:
        report.warning("number_scope_mismatch", json.dumps(scoped_mismatches[:100], ensure_ascii=False), str(path))
    stats["quantity_unit_mismatches"] = len(unit_mismatches)
    if unit_mismatches:
        report.warning("quantity_unit_mismatch", json.dumps(unit_mismatches[:100], ensure_ascii=False), str(path))
    stats["quantity_bound_mismatches"] = len(bound_mismatches)
    if bound_mismatches:
        report.warning("quantity_bound_mismatch", json.dumps(bound_mismatches[:100], ensure_ascii=False), str(path))
    if undisclosed_conflicts:
        report.warning("conflict_undisclosed_in_prose", json.dumps(undisclosed_conflicts[:50], ensure_ascii=False), str(path))
    stats["unresolved_markers"] = len(markers)
    stats["unmatched_numbers"] = len(unmatched)
    if markers:
        report.warning("unresolved_markers", json.dumps(markers[:50], ensure_ascii=False), str(path))
    if unmatched:
        report.warning("unmatched_numbers", json.dumps(unmatched[:100], ensure_ascii=False), str(path))


def markdown_cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def check_coverage(output_dir, entries, report, stats):
    path = Path(output_dir) / "coverage_matrix.md"
    if not path.is_file():
        report.error("coverage_matrix_missing", "Coverage matrix is missing: %s" % path, "coverage_matrix.md")
        return {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        report.error("coverage_matrix_unreadable", str(exc), str(path))
        return {}
    entry_ids = {entry.get("id") for entry in entries if isinstance(entry, dict)}
    statuses = {}
    for element in COVERAGE_ELEMENTS:
        matches = [line for line in lines if markdown_cells(line) and markdown_cells(line)[0] == element]
        if len(matches) != 1:
            report.error("coverage_row_invalid", "Expected exactly one row for %s; found %d." % (element, len(matches)), str(path))
            continue
        cells = markdown_cells(matches[0])
        if len(cells) < 5:
            report.error("coverage_row_columns", "Coverage row must have five columns: %s" % element, str(path))
            continue
        status = cells[1].lower()
        evidence_cell, draft_locator, rationale = cells[2], cells[3], cells[4]
        if status not in COVERAGE_STATUSES:
            report.error("coverage_status_invalid", "%s has unresolved or invalid status %r." % (element, cells[1]), str(path))
            continue
        statuses[element] = status
        references = re.findall(r"E[0-9]{3,}", evidence_cell)
        unknown = sorted(set(references) - entry_ids)
        if unknown:
            report.error("coverage_evidence_unknown", "%s references unknown evidence IDs: %s" % (element, ", ".join(unknown)), str(path))
        if status in {"covered", "partial"} and not references:
            report.error("coverage_evidence_missing", "%s requires evidence IDs for status %s." % (element, status), str(path))
        if status in {"covered", "partial"} and not draft_locator:
            report.error("coverage_locator_missing", "%s requires a draft locator for status %s." % (element, status), str(path))
        if status != "covered" and not rationale:
            report.error("coverage_rationale_missing", "%s requires a rationale or author query for status %s." % (element, status), str(path))
        stats["coverage_rows_checked"] += 1
    return statuses


def scalar_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def parameter_values_match(table_value, ledger_value):
    if isinstance(ledger_value, (dict, list)):
        try:
            return json.loads(table_value) == ledger_value
        except (json.JSONDecodeError, TypeError):
            pass
    left = scalar_text(table_value).strip()
    right = scalar_text(ledger_value).strip()
    if normalize_text(left) == normalize_text(right):
        return True
    if NUMBER_RE.fullmatch(left) and NUMBER_RE.fullmatch(right):
        try:
            return decimal.Decimal(left.replace(",", "").replace("−", "-")) == decimal.Decimal(right.replace(",", "").replace("−", "-"))
        except decimal.InvalidOperation:
            return False
    return False


def check_parameter_table(output_dir, entries, coverage_statuses, report, stats):
    path = Path(output_dir) / "parameter_table.csv"
    if not path.is_file():
        report.error("parameter_table_missing", "Parameter table template/output is missing: %s" % path, "parameter_table.csv")
        return
    entry_map = {entry.get("id"): entry for entry in entries if isinstance(entry, dict)}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing_columns = sorted(PARAMETER_COLUMN_SET - set(reader.fieldnames or []))
            if missing_columns:
                report.error("parameter_columns_missing", "Missing columns: %s" % ", ".join(missing_columns), str(path))
                return
            rows = [row for row in reader if any(isinstance(value, str) and value.strip() for value in row.values())]
    except (OSError, csv.Error) as exc:
        report.error("parameter_table_unreadable", str(exc), str(path))
        return
    if not rows and coverage_statuses.get("Parameters") in {"covered", "partial"}:
        report.warning("parameter_table_empty", "Parameters are marked covered/partial but the parameter table has no rows; confirm that a table is unnecessary.", str(path))
    for index, row in enumerate(rows, 2):
        location = "%s row %d" % (path, index)
        name = (row.get("name") or "").strip()
        evidence_id = (row.get("evidence_id") or "").strip()
        status = (row.get("status") or "").strip()
        if not name:
            report.error("parameter_name_missing", "Parameter name is required.", location)
        if not re.fullmatch(r"E[0-9]{3,}", evidence_id):
            report.error("parameter_evidence_invalid", "A single valid evidence_id is required.", location)
            continue
        entry = entry_map.get(evidence_id)
        if entry is None:
            report.error("parameter_evidence_unknown", "Unknown evidence_id: %s" % evidence_id, location)
            continue
        if status not in STATUS_VALUES:
            report.error("parameter_status_invalid", "Invalid parameter status: %r" % status, location)
        elif status != entry.get("status"):
            report.error("parameter_status_mismatch", "Table status %r differs from ledger status %r." % (status, entry.get("status")), location)
        if not (row.get("draft_locator") or "").strip():
            report.error("parameter_locator_missing", "draft_locator is required.", location)
        if status in {"supported", "inferred", "conflict"} and not (row.get("value") or "").strip():
            report.error("parameter_value_missing", "A value is required for status %s." % status, location)
        elif status in {"supported", "inferred"} and not parameter_values_match(row.get("value") or "", entry.get("value")):
            report.error("parameter_value_mismatch", "Table value %r differs from ledger value %r." % (row.get("value"), entry.get("value")), location)
        for column in ("name", "unit"):
            if column in entry and normalize_text(row.get(column) or "") != normalize_text(scalar_text(entry[column])):
                report.error("parameter_%s_mismatch" % column, "Table %s differs from ledger." % column, location)
        scope = entry.get("scope")
        if isinstance(scope, dict):
            for column in ("object", "stage"):
                if column in scope and normalize_text(row.get(column) or "") != normalize_text(scalar_text(scope[column])):
                    report.error("parameter_%s_mismatch" % column, "Table %s differs from ledger scope." % column, location)
            if "context" in scope and normalize_text(row.get("scope") or "") != normalize_text(scalar_text(scope["context"])):
                report.error("parameter_scope_mismatch", "Table scope differs from ledger scope.context.", location)
        if status in {"supported", "inferred"}:
            source_path = (row.get("source_path") or "").strip()
            source_locator = (row.get("source_locator") or "").strip()
            if not source_path or not source_locator:
                report.error("parameter_source_missing", "Supported/inferred rows require source_path and source_locator.", location)
            else:
                matches = any(
                    isinstance(source, dict)
                    and normalize_text(source_path) == normalize_text(str(source.get("path", "")))
                    and normalize_text(source_locator) == normalize_text(str(source.get("locator", "")))
                    for source in (entry.get("sources") if isinstance(entry.get("sources"), list) else [])
                )
                if not matches:
                    report.error("parameter_source_mismatch", "Table source does not match a source in the ledger entry.", location)
        if status in {"missing", "conflict"} and not (row.get("notes") or "").strip():
            report.error("parameter_query_missing", "Missing/conflicting rows require an author query in notes.", location)
        stats["parameter_rows_checked"] += 1


def check_traceability(output_dir, entries, report):
    path = Path(output_dir) / "evidence_map.md"
    if not path.is_file():
        report.error("evidence_map_missing", "Create a manuscript-locator to evidence-ID map.", str(path))
    else:
        content = path.read_text(encoding="utf-8-sig")
        mapped = set(re.findall(r"\bE[0-9]{3,}\b", content))
        known = {entry["id"] for entry in entries}
        for evidence_id in sorted(mapped - known):
            report.error("map_evidence_unknown", "Unknown evidence ID: %s" % evidence_id, str(path))
        for entry in entries:
            if entry.get("draft_locator") and entry["id"] not in mapped:
                report.error("map_evidence_missing", "Used evidence is absent from map: %s" % entry["id"], str(path))
    queries = Path(output_dir) / "author_queries.md"
    if not queries.is_file():
        report.error("author_queries_missing", "Author-query sidecar is missing.", str(queries))
    else:
        content = queries.read_text(encoding="utf-8-sig")
        if "No queries recorded yet. Replace this line" in content:
            report.error("author_queries_placeholder", "Replace the initialized author-query placeholder.", str(queries))


def command_audit(args):
    if getattr(args, "sync", False) and Path(args.ledger).is_file():
        sync_sidecars(args.output_dir, args.ledger, case_path=args.case, result_path=args.result, sync_result_provenance=False)

    report = Report()
    stats = {
        "quotes_checked": 0,
        "quotes_not_checked": 0,
        "artifacts_checked": 0,
        "chapter_text_checked": False,
        "unresolved_markers": 0,
        "unmatched_numbers": 0,
        "coverage_rows_checked": 0,
        "parameter_rows_checked": 0,
    }
    try:
        case = read_json(args.case)
    except Exception as exc:
        case = {}
        report.error("case_unreadable", str(exc), args.case)
    try:
        result = read_json(args.result)
    except Exception as exc:
        result = None
        report.error("result_unreadable", str(exc), args.result)
    try:
        ledger = read_json(args.ledger)
    except Exception as exc:
        ledger = None
        report.error("ledger_unreadable", str(exc), args.ledger)

    expected_case_id = case_identifier(case)
    if result is not None and not isinstance(result, dict):
        report.error("result_not_object", "result.json must be an object.", "result")
    if isinstance(result, dict):
        contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
        if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
            contract = contract["schema"]
        if isinstance(contract, dict) and ("properties" in contract or "type" in contract):
            check_schema(result, contract, report, "result")
        metadata_path = Path(args.output_dir) / "run_metadata.json"
        if isinstance(contract, dict) and contract.get("additionalProperties") is False and metadata_path.is_file():
            metadata = read_json(metadata_path)
            if isinstance(metadata, dict):
                result = dict(metadata, **result)
            else:
                report.error("metadata_not_object", "run_metadata.json must be an object.", str(metadata_path))
        actual_case_id = result.get("case_id")
        if empty_value(actual_case_id):
            report.error("case_id_missing", "result.json must contain case_id.", "result.case_id")
        elif expected_case_id is not None and str(actual_case_id) != str(expected_case_id):
            report.error("case_id_mismatch", "Expected %r but found %r." % (expected_case_id, actual_case_id), "result.case_id")
        required_fields = (
            names_from_list(contract.get("required"))
            if isinstance(contract, dict) and "properties" in contract
            else contract_fields(case)
        )
        if args.harness_contract:
            required_fields = list(dict.fromkeys(required_fields + contract_fields(case)))
        for field in required_fields:
            if field not in result:
                report.error("contract_field_missing", "Original output_contract field is absent: %s" % field, "result")
            elif empty_value(result[field]) and not (isinstance(contract, dict) and "properties" in contract):
                report.error("contract_field_empty", "Required output_contract field is empty: %s" % field, "result.%s" % field)
            elif isinstance(result[field], (list, dict)) and not result[field]:
                report.warning("contract_field_empty_container", "Confirm that the empty container is intentional: %s" % field, "result.%s" % field)
        for field, aliases in PROVENANCE_ALIASES.items():
            if not any(contains_key(result, alias) for alias in aliases):
                report.error("provenance_field_missing", "No %s field or contract equivalent was found." % field, "result")
        if not any(not empty_value(v) for v in alias_values(result, PROVENANCE_ALIASES["status"])):
            report.error("status_empty", "A non-empty run status is required.", "result")

        artifacts = walk_artifacts(result)
        if not artifacts:
            report.warning("no_artifact_paths", "No artifact paths were recognized in result.json; inspect the contract manually.", "result")
        seen_paths = set()
        for location, value in artifacts:
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = Path(args.output_dir) / candidate
                if not candidate.exists() and re.search(r"\.(sources|source_records|evidence)(?:\.|\[)", location):
                    candidate = resolve_source(value, args.input_root, args.output_dir, args.case)
            normalized = str(candidate)
            if normalized in seen_paths:
                continue
            seen_paths.add(normalized)
            if candidate.resolve() == Path(args.report).resolve():
                continue
            if not candidate.is_file():
                report.error("artifact_not_found", "Declared artifact does not exist: %s" % candidate, location)
            elif candidate.stat().st_size == 0:
                report.error("artifact_empty", "Declared artifact is empty: %s" % candidate, location)
            else:
                stats["artifacts_checked"] += 1

    entries = []
    if ledger is not None:
        entries = check_ledger(ledger, args.input_root, args.output_dir, args.case, report, stats)
        if isinstance(ledger, dict) and ledger.get("case_id") != expected_case_id:
            report.error("ledger_case_id_mismatch", "Ledger case_id differs from input case.", "ledger.case_id")

    check_chapter(args.chapter, entries, report, stats)
    coverage_statuses = check_coverage(args.output_dir, entries, report, stats)
    check_parameter_table(args.output_dir, entries, coverage_statuses, report, stats)
    check_traceability(args.output_dir, entries, report)
    unresolved = [entry for entry in entries if isinstance(entry, dict) and entry.get("status") in {"missing", "conflict"}]
    if unresolved and isinstance(result, dict) and not any(contains_key(result, key) for key in PROVENANCE_ALIASES["uncertainty"]):
        report.error("uncertainty_missing", "Unresolved evidence requires an uncertainty disclosure.", "result")
    if unresolved and isinstance(result, dict):
        uncertainties = alias_values(result, PROVENANCE_ALIASES["uncertainty"])
        if not any(v for v in uncertainties):
            report.error("uncertainty_empty", "Unresolved evidence requires a non-empty uncertainty disclosure (or contract equivalent).", "result")

    output = {
        "case_id": result.get("case_id") if isinstance(result, dict) else expected_case_id,
        "result": str(Path(args.result).resolve()),
        "ledger": str(Path(args.ledger).resolve()),
        "chapter": str(Path(args.chapter).resolve()),
        "status": "failed" if report.errors else "passed_with_warnings" if report.warnings else "passed",
        "checks": stats,
        "errors": report.errors,
        "warnings": report.warnings,
        "summary": {"error_count": len(report.errors), "warning_count": len(report.warnings)},
        "scope_note": "Structural/textual audit only; scientific interpretation and actual execution require source review.",
    }
    write_json(args.report, output)
    summary = dict(output["summary"])
    summary.update({"status": output["status"], "report": str(Path(args.report).resolve())})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if report.errors else 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="Create non-overwriting result/ledger skeletons and source pre-scan.")
    init.add_argument("--case", required=False, default=None)
    init.add_argument("--input-root", required=True)
    init.add_argument("--work-dir", required=True)
    init.add_argument("--output-dir", required=True)
    init.set_defaults(func=command_init)

    extract = subparsers.add_parser("extract", help="Refresh source_inventory.json, source_digest.json, and extraction_brief.md.")
    extract.add_argument("--case", required=False, default=None)
    extract.add_argument("--input-root", required=True)
    extract.add_argument("--work-dir", required=True)
    extract.set_defaults(func=command_extract)

    sync = subparsers.add_parser("sync", help="Synchronize parameter_table.csv, evidence_map.md, and author_queries.md from evidence_ledger.json.")
    sync.add_argument("--output-dir", required=True)
    sync.add_argument("--case", required=False, default=None)
    sync.add_argument("--ledger", required=False, default=None)
    sync.add_argument("--result", required=False, default=None)
    sync.add_argument("--sync-result-provenance", action="store_true", help="Also backfill sources/uncertainty in result.json or run_metadata.json")
    sync.set_defaults(func=command_sync)

    audit = subparsers.add_parser("audit", help="Audit result, evidence, artifacts, and chapter consistency.")
    audit.add_argument("--case", required=True)
    audit.add_argument("--input-root", required=True)
    audit.add_argument("--output-dir", required=True)
    audit.add_argument("--result")
    audit.add_argument("--ledger")
    audit.add_argument("--chapter", required=True)
    audit.add_argument("--report", required=True)
    audit.add_argument("--sync", action="store_true", help="Synchronize parameter_table.csv, evidence_map.md, and author_queries.md before auditing")
    audit.add_argument("--harness-contract", action="store_true", help="Retain all original top-level fields under the Bohrium runtime contract")
    audit.set_defaults(func=command_audit)

    args = parser.parse_args()
    if args.command == "audit":
        if not args.result:
            args.result = str(Path(args.output_dir) / "result.json")
        if not args.ledger:
            args.ledger = str(Path(args.output_dir) / "evidence_ledger.json")
    return args


def main():
    args = build_parser()
    try:
        return args.func(args)
    except Exception as exc:
        print("FATAL: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
