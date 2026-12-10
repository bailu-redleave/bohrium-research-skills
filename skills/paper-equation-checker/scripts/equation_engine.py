#!/usr/bin/env python3
"""Unified deterministic engine for Paper Equation Parsing, Explanation & Checking (challenge-7c37626c).

Zero external dependencies (pure Python 3.9+ stdlib core):
  - Presentation MathML XML -> structured LaTeX converter preserving source formula IDs,
    fractions, subscripts, superscripts, roots, matrices, accents, fences, and Greek symbols.
  - Safe AST-whitelisted numeric evaluator (forbids bare eval(), bounds exponents against DoS,
    refuses to substitute 0 for missing variables, auto-diagnoses sign-flip & 10^k unit errors).
  - Pure-stdlib 7-base-unit SI dimensional analysis checker (LHS vs RHS exponent vectors & scale).
  - Automatic detection of genuine missing-formula / non-recomputable branches.
  - 5-level lossless quote grounding for variable definitions and derivation claims.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import ast
import csv
import json
import math
import operator
import pathlib
import re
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
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

UNICODE_TO_TEX: dict[str, str] = {
    "\u03b1": r"\alpha", "\u03b2": r"\beta", "\u03b3": r"\gamma", "\u03b4": r"\delta",
    "\u03b5": r"\epsilon", "\u03f5": r"\varepsilon", "\u03b6": r"\zeta", "\u03b7": r"\eta",
    "\u03b8": r"\theta", "\u03d1": r"\vartheta", "\u03b9": r"\iota", "\u03ba": r"\kappa",
    "\u03bb": r"\lambda", "\u03bc": r"\mu", "\u00b5": r"\mu", "\u03bd": r"\nu",
    "\u03be": r"\xi", "\u03c0": r"\pi", "\u03c1": r"\rho", "\u03c3": r"\sigma",
    "\u03c4": r"\tau", "\u03c5": r"\upsilon", "\u03c6": r"\phi", "\u03d5": r"\varphi",
    "\u03c7": r"\chi", "\u03c8": r"\psi", "\u03c9": r"\omega",
    "\u0393": r"\Gamma", "\u0394": r"\Delta", "\u0398": r"\Theta", "\u039b": r"\Lambda",
    "\u039e": r"\Xi", "\u03a0": r"\Pi", "\u03a3": r"\Sigma", "\u03a6": r"\Phi",
    "\u03a8": r"\Psi", "\u03a9": r"\Omega",
    "\u2212": "-", "\u2013": "-", "\u00d7": r"\times", "\u00b7": r"\cdot", "\u22c5": r"\cdot",
    "\u00b1": r"\pm", "\u2213": r"\mp", "\u2264": r"\le", "\u2265": r"\ge",
    "\u2260": r"\ne", "\u2248": r"\approx", "\u2261": r"\equiv", "\u221d": r"\propto",
    "\u221e": r"\infty", "\u2202": r"\partial", "\u2207": r"\nabla",
    "\u2211": r"\sum", "\u220f": r"\prod", "\u222b": r"\int",
    "\u2208": r"\in", "\u2209": r"\notin", "\u2282": r"\subset", "\u2286": r"\subseteq",
    "\u2192": r"\to", "\u21d2": r"\Rightarrow", "\u2194": r"\leftrightarrow",
    "\u2026": r"\dots", "\u22ef": r"\cdots", "\u2032": "'", "\u2061": "", "\u2062": " ",
}
KNOWN_FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan", "sinh", "cosh", "tanh", "exp", "log", "ln", "log10", "log2", "sqrt", "min", "max", "arg", "det", "tr", "lim", "sup", "inf", "var", "cov", "std", "mean", "abs", "erf", "softmax", "sigmoid"}
VALID_DEF_ORIGINS = {"author_defined", "context_inferred", "standard_constant", "unreported"}
DEF_ALIASES = {"verbatim": "author_defined", "text": "author_defined", "explicit": "author_defined", "inferred": "context_inferred", "implied": "context_inferred", "constant": "standard_constant", "known": "standard_constant", "common_sense": "standard_constant", "missing": "unreported", "unknown": "unreported", "not_reported": "unreported"}

# 7 SI base dimensions: (M, L, T, I, Theta, N, J) + multiplicative factor to SI base
SI_UNITS: dict[str, tuple[float, tuple[int, int, int, int, int, int, int]]] = {
    "1": (1.0, (0, 0, 0, 0, 0, 0, 0)), "rad": (1.0, (0, 0, 0, 0, 0, 0, 0)), "deg": (math.pi / 180.0, (0, 0, 0, 0, 0, 0, 0)),
    "m": (1.0, (0, 1, 0, 0, 0, 0, 0)), "km": (1e3, (0, 1, 0, 0, 0, 0, 0)), "cm": (1e-2, (0, 1, 0, 0, 0, 0, 0)),
    "mm": (1e-3, (0, 1, 0, 0, 0, 0, 0)), "um": (1e-6, (0, 1, 0, 0, 0, 0, 0)), "nm": (1e-9, (0, 1, 0, 0, 0, 0, 0)),
    "kg": (1.0, (1, 0, 0, 0, 0, 0, 0)), "g": (1e-3, (1, 0, 0, 0, 0, 0, 0)), "mg": (1e-6, (1, 0, 0, 0, 0, 0, 0)), "ug": (1e-9, (1, 0, 0, 0, 0, 0, 0)),
    "s": (1.0, (0, 0, 1, 0, 0, 0, 0)), "ms": (1e-3, (0, 0, 1, 0, 0, 0, 0)), "us": (1e-6, (0, 0, 1, 0, 0, 0, 0)), "ns": (1e-9, (0, 0, 1, 0, 0, 0, 0)),
    "min": (60.0, (0, 0, 1, 0, 0, 0, 0)), "h": (3600.0, (0, 0, 1, 0, 0, 0, 0)),
    "A": (1.0, (0, 0, 0, 1, 0, 0, 0)), "mA": (1e-3, (0, 0, 0, 1, 0, 0, 0)), "uA": (1e-6, (0, 0, 0, 1, 0, 0, 0)),
    "K": (1.0, (0, 0, 0, 0, 1, 0, 0)), "mol": (1.0, (0, 0, 0, 0, 0, 1, 0)), "mmol": (1e-3, (0, 0, 0, 0, 0, 1, 0)),
    "L": (1e-3, (0, 3, 0, 0, 0, 0, 0)), "mL": (1e-6, (0, 3, 0, 0, 0, 0, 0)),
    "Hz": (1.0, (0, 0, -1, 0, 0, 0, 0)), "kHz": (1e3, (0, 0, -1, 0, 0, 0, 0)), "MHz": (1e6, (0, 0, -1, 0, 0, 0, 0)), "GHz": (1e9, (0, 0, -1, 0, 0, 0, 0)),
    "N": (1.0, (1, 1, -2, 0, 0, 0, 0)), "kN": (1e3, (1, 1, -2, 0, 0, 0, 0)),
    "Pa": (1.0, (1, -1, -2, 0, 0, 0, 0)), "kPa": (1e3, (1, -1, -2, 0, 0, 0, 0)), "MPa": (1e6, (1, -1, -2, 0, 0, 0, 0)), "GPa": (1e9, (1, -1, -2, 0, 0, 0, 0)),
    "J": (1.0, (1, 2, -2, 0, 0, 0, 0)), "kJ": (1e3, (1, 2, -2, 0, 0, 0, 0)), "eV": (1.602176634e-19, (1, 2, -2, 0, 0, 0, 0)),
    "GeV": (1.602176634e-10, (1, 2, -2, 0, 0, 0, 0)), "MeV": (1.602176634e-13, (1, 2, -2, 0, 0, 0, 0)),
    "W": (1.0, (1, 2, -3, 0, 0, 0, 0)), "mW": (1e-3, (1, 2, -3, 0, 0, 0, 0)),
    "C": (1.0, (0, 0, 1, 1, 0, 0, 0)), "V": (1.0, (1, 2, -3, -1, 0, 0, 0)), "mV": (1e-3, (1, 2, -3, -1, 0, 0, 0)), "kV": (1e3, (1, 2, -3, -1, 0, 0, 0)),
    "Ohm": (1.0, (1, 2, -3, -2, 0, 0, 0)), "F": (1.0, (-1, -2, 4, 2, 0, 0, 0)), "T": (1.0, (1, 0, -2, -1, 0, 0, 0)),
}


def _ltag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _map_uni(text: str) -> str:
    out = []
    for ch in text:
        out.append(UNICODE_TO_TEX.get(ch, ch))
    return "".join(out)


def mathml_to_latex(elem: ET.Element) -> str:
    """Convert a Presentation MathML subtree cleanly into structured LaTeX without dropping sub/superscripts."""
    tag = _ltag(elem.tag)
    ch = list(elem)
    txt = (elem.text or "").strip()

    if tag in ("mi", "mn", "mo"):
        mapped = _map_uni(txt)
        if tag == "mi" and mapped.lower() in KNOWN_FUNCS and len(mapped) >= 2:
            return rf"\operatorname{{{mapped}}}"
        return mapped
    if tag == "mtext":
        return rf"\text{{{txt}}}" if txt else ""
    if tag == "mspace":
        return r"\,"
    if tag in ("math", "mrow", "mstyle", "mpadded", "semantics", "merror"):
        if tag == "semantics":
            # Prefer presentation MathML first child unless annotation tex explicitly matches
            return mathml_to_latex(ch[0]) if ch else _map_uni(txt)
        parts = [mathml_to_latex(c) for c in ch]
        return " ".join(p for p in parts if p).replace("  ", " ").strip()
    if tag == "mfrac" and len(ch) >= 2:
        return rf"\frac{{{mathml_to_latex(ch[0])}}}{{{mathml_to_latex(ch[1])}}}"
    if tag == "msup" and len(ch) >= 2:
        return rf"{{{mathml_to_latex(ch[0])}}}^{{{mathml_to_latex(ch[1])}}}"
    if tag == "msub" and len(ch) >= 2:
        return rf"{{{mathml_to_latex(ch[0])}}}_{{{mathml_to_latex(ch[1])}}}"
    if tag == "msubsup" and len(ch) >= 3:
        return rf"{{{mathml_to_latex(ch[0])}}}_{{{mathml_to_latex(ch[1])}}}^{{{mathml_to_latex(ch[2])}}}"
    if tag == "msqrt":
        inner = " ".join(mathml_to_latex(c) for c in ch).strip()
        return rf"\sqrt{{{inner}}}"
    if tag == "mroot" and len(ch) >= 2:
        return rf"\sqrt[{mathml_to_latex(ch[1])}]{{{mathml_to_latex(ch[0])}}}"
    if tag == "mover" and len(ch) >= 2:
        base, acc = mathml_to_latex(ch[0]), (ch[1].text or "").strip()
        acc_map = {"^": r"\hat", "\u02c6": r"\hat", "~": r"\tilde", "\u02dc": r"\tilde", "\u00af": r"\bar", "\u203e": r"\bar", "-": r"\bar", "\u2192": r"\vec", "\u02d9": r"\dot", "\u00a8": r"\ddot"}
        if acc in acc_map:
            return rf"{acc_map[acc]}{{{base}}}"
        return rf"\overset{{{mathml_to_latex(ch[1])}}}{{{base}}}"
    if tag == "munder" and len(ch) >= 2:
        return rf"\underset{{{mathml_to_latex(ch[1])}}}{{{mathml_to_latex(ch[0])}}}"
    if tag == "munderover" and len(ch) >= 3:
        return rf"{mathml_to_latex(ch[0])}_{{{mathml_to_latex(ch[1])}}}^{{{mathml_to_latex(ch[2])}}}"
    if tag == "mfenced":
        op = elem.attrib.get("open", "(")
        cl = elem.attrib.get("close", ")")
        seps = elem.attrib.get("separators", ",")
        items = [mathml_to_latex(c) for c in ch]
        sep = (seps[0] + " ") if seps else ", "
        op_t = r"\{" if op == "{" else op
        cl_t = r"\}" if cl == "}" else cl
        return rf"\left{op_t} {sep.join(items)} \right{cl_t}"
    if tag == "mtable":
        rows_t = []
        for r in ch:
            if _ltag(r) == "mtr":
                cells = [mathml_to_latex(td) for td in list(r) if _ltag(td) == "mtd"]
                rows_t.append(" & ".join(cells))
        return r"\begin{matrix} " + r" \\ ".join(rows_t) + r" \end{matrix}"
    if tag == "mmultiscripts" and ch:
        base = mathml_to_latex(ch[0])
        rest = " ".join(mathml_to_latex(c) for c in ch[1:] if _ltag(c) not in ("mprescripts", "none"))
        return f"{{{base}}}({rest})" if rest else base
    if tag == "annotation":
        return ""
    # Generic container fallback
    parts = [mathml_to_latex(c) for c in ch]
    joined = " ".join(p for p in parts if p).strip()
    return joined or _map_uni(txt)


def extract_mathml_symbols(elem: ET.Element) -> list[str]:
    syms: list[str] = []
    seen: set[str] = set()
    for el in elem.iter():
        if _ltag(el.tag) == "mi" and el.text and el.text.strip():
            s = _map_uni(el.text.strip())
            if s.lower() not in KNOWN_FUNCS and s not in seen and len(s) <= 24:
                seen.add(s)
                syms.append(s)
    return syms


def extract_latex_symbols(tex: str) -> list[str]:
    """Extract candidate variable tokens from a LaTeX expression."""
    cleaned = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|mathit|left|right|frac|sqrt|begin|end|overset|underset|hat|bar|tilde|vec|dot|ddot)\b(?:\{[^}]*\})?", " ", tex)
    toks = re.findall(r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)\b|\b[A-Za-z](?:_[A-Za-z0-9]+)?\b", cleaned)
    out: list[str] = []
    for t in toks:
        if t.lower() not in KNOWN_FUNCS and t not in out:
            out.append(t)
    return out


def check_latex_balance(tex: str) -> dict[str, Any]:
    """Check balanced {}, (), [], and \\left/\\right delimiters in a LaTeX string."""
    stack: list[str] = []
    pairs = {"}": "{", ")": "(", "]": "["}
    errs: list[str] = []
    i = 0
    while i < len(tex):
        c = tex[i]
        if c == "\\" and i + 1 < len(tex):
            i += 2
            continue
        if c in "{([":
            stack.append(c)
        elif c in "})]":
            if not stack or stack[-1] != pairs[c]:
                errs.append(f"unmatched {c!r} at pos {i}")
            else:
                stack.pop()
        i += 1
    if stack:
        errs.append(f"unclosed delimiters {stack}")
    n_left = len(re.findall(r"\\left\b", tex))
    n_right = len(re.findall(r"\\right\b", tex))
    if n_left != n_right:
        errs.append(f"\\left ({n_left}) != \\right ({n_right})")
    return {"balanced": not errs, "errors": errs}


def safe_eval_math(expr: str, env: dict[str, float]) -> float:
    """AST-whitelisted numeric expression evaluator with bounded exponent (zero eval(), zero DoS)."""
    safe_funcs: dict[str, Any] = {
        "sin": math.sin, "cos": math.cos, "tan": math.tan,
        "asin": math.asin, "acos": math.acos, "atan": math.atan,
        "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
        "exp": lambda x: math.exp(x) if abs(x) <= 300.0 else (_ for _ in ()).throw(ValueError("exp overflow")),
        "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2,
        "sqrt": math.sqrt, "abs": abs, "fabs": math.fabs, "erf": math.erf,
        "min": min, "max": max,
    }
    consts = {"pi": math.pi, "e": math.e}
    bin_ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def _safe_pow(a: float, b: float) -> float:
        if abs(b) > 200.0:
            raise ValueError(f"Exponent {b} exceeds safe bound 200")
        if a < 0 and abs(b - round(b)) > 1e-12:
            raise ValueError(f"Fractional power of negative base {a}^{b}")
        if a != 0.0 and abs(b) * math.log10(max(abs(a), 1e-300)) > 150.0:
            raise ValueError("Power magnitude overflow")
        return float(math.pow(a, b))

    norm = expr.strip().replace("^", "**")
    tree = ast.parse(norm, mode="eval")

    def _ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                val = env[node.id]
                if val is None or isinstance(val, bool) or not math.isfinite(float(val)):
                    raise KeyError(f"Missing/non-finite variable {node.id!r}")
                return float(val)
            if node.id in consts:
                return consts[node.id]
            raise KeyError(f"Unbound variable {node.id!r}")
        if isinstance(node, ast.UnaryOp):
            v = _ev(node.operand)
            if isinstance(node.op, ast.UAdd):
                return +v
            if isinstance(node.op, ast.USub):
                return -v
            raise ValueError("Unsupported unary operator")
        if isinstance(node, ast.BinOp):
            lv, rv = _ev(node.left), _ev(node.right)
            if type(node.op) in bin_ops:
                if isinstance(node.op, ast.Div) and rv == 0.0:
                    raise ZeroDivisionError("Division by zero")
                return float(bin_ops[type(node.op)](lv, rv))
            if isinstance(node.op, ast.Pow):
                return _safe_pow(lv, rv)
            raise ValueError(f"Unsupported binary operator {type(node.op).__name__}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in safe_funcs and not node.keywords:
            args_v = [_ev(a) for a in node.args]
            return float(safe_funcs[node.func.id](*args_v))
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    out = _ev(tree)
    if not math.isfinite(out):
        raise ValueError("Non-finite evaluation result")
    return out


def parse_si_unit_expr(expr: str) -> tuple[float, tuple[int, int, int, int, int, int, int]]:
    """Parse unit product/quotient like 'kg*m^2/s^2' or 'mV/mm' into (si_scale, 7-dim exponents)."""
    clean = expr.strip().replace("\u00b5", "u").replace("\u03bc", "u").replace("\u2212", "-").replace("^", "**")
    if not clean or clean == "1":
        return 1.0, (0, 0, 0, 0, 0, 0, 0)
    tree = ast.parse(clean, mode="eval")

    def _ev(node: ast.AST) -> tuple[float, tuple[int, int, int, int, int, int, int]]:
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value), (0, 0, 0, 0, 0, 0, 0)
        if isinstance(node, ast.Name):
            if node.id not in SI_UNITS:
                raise KeyError(f"Unknown SI unit symbol {node.id!r}")
            return SI_UNITS[node.id]
        if isinstance(node, ast.BinOp):
            ls, ld = _ev(node.left)
            if isinstance(node.op, ast.Mult):
                rs, rd = _ev(node.right)
                return ls * rs, tuple(a + b for a, b in zip(ld, rd))  # type: ignore
            if isinstance(node.op, ast.Div):
                rs, rd = _ev(node.right)
                return ls / rs, tuple(a - b for a, b in zip(ld, rd))  # type: ignore
            if isinstance(node.op, ast.Pow):
                if isinstance(node.right, ast.Constant) and type(node.right.value) is int and abs(node.right.value) <= 12:
                    pw = node.right.value
                elif isinstance(node.right, ast.UnaryOp) and isinstance(node.right.op, ast.USub) and isinstance(node.right.operand, ast.Constant) and type(node.right.operand.value) is int:
                    pw = -node.right.operand.value
                else:
                    raise ValueError("Unit exponent must be small integer")
                return ls ** pw, tuple(a * pw for a in ld)  # type: ignore
        raise ValueError(f"Unsupported unit AST node: {type(node).__name__}")

    return _ev(tree)


def _extract_formulas_from_xml(path: pathlib.Path, rel: str) -> list[dict[str, Any]]:
    tree = ET.parse(path)
    root = tree.getroot()
    formulas: list[dict[str, Any]] = []
    seen_math_ids: set[int] = set()
    counter = 0

    def _add(wrapper: ET.Element, math_el: ET.Element, kind: str) -> None:
        nonlocal counter
        if id(math_el) in seen_math_ids:
            return
        seen_math_ids.add(id(math_el))
        counter += 1
        fid = wrapper.attrib.get("id") or math_el.attrib.get("id") or wrapper.attrib.get("formula-id") or f"{path.stem}-F{counter:03d}"
        label_el = next((c for c in wrapper if _ltag(c.tag) == "label"), None)
        label = ("".join(label_el.itertext()).strip() if label_el is not None else wrapper.attrib.get("label", ""))
        tex_ann = next((c for c in math_el.iter() if _ltag(c.tag) == "annotation" and "tex" in str(c.attrib.get("encoding", "")).lower()), None)
        tex = (tex_ann.text.strip() if (tex_ann is not None and tex_ann.text and tex_ann.text.strip()) else mathml_to_latex(math_el))
        bal = check_latex_balance(tex)
        syms = extract_mathml_symbols(math_el) or extract_latex_symbols(tex)
        formulas.append({
            "formula_id": str(fid),
            "source_file": rel,
            "kind": kind,
            "label": str(label),
            "latex_reconstructed": tex,
            "latex_balanced": bal["balanced"],
            "balance_errors": bal["errors"],
            "symbols_detected": syms,
            "mathml_preview": ET.tostring(math_el, encoding="unicode")[:600],
        })

    for el in root.iter():
        lt = _ltag(el.tag)
        if lt in ("disp-formula", "inline-formula", "formula", "equation"):
            for m in el.iter():
                if _ltag(m.tag) == "math":
                    _add(el, m, lt)
                    break
    for el in root.iter():
        if _ltag(el.tag) == "math" and id(el) not in seen_math_ids:
            _add(el, el, "math")
    return formulas


def _extract_latex_from_text(text: str, pid: str, rel: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # Display equations only ($$...$$, \[...\], \begin{equation}...\end{equation}); avoids $50...$80 currency traps
    pats = [
        r"\$\$(.+?)\$\$",
        r"\\\[(.+?)\\\]",
        r"\\begin\{(?:equation|align|gather)\*?\}(.+?)\\end\{(?:equation|align|gather)\*?\}",
    ]
    idx = 0
    for pat in pats:
        for m in re.finditer(pat, text, re.S):
            body = m.group(1).strip()
            if len(body) >= 3:
                idx += 1
                bal = check_latex_balance(body)
                out.append({
                    "formula_id": f"{pid}-EQ{idx}",
                    "source_file": rel,
                    "kind": "latex_display",
                    "label": "",
                    "latex_reconstructed": body,
                    "latex_balanced": bal["balanced"],
                    "balance_errors": bal["errors"],
                    "symbols_detected": extract_latex_symbols(body),
                })
    return out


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
    xml_formulas: list[dict[str, Any]] = []
    text_formulas: list[dict[str, Any]] = []
    units: list[dict[str, Any]] = []
    images: list[str] = []
    cnt = 0

    # Prioritize source-formulas.xml before publisher-source.xml to avoid duplicating same IDs
    xml_files = sorted(
        (p for p in all_files if p.suffix.lower() in (".xml", ".mml", ".nxml")),
        key=lambda p: (0 if "formula" in p.name.lower() else 1, p.name),
    )
    seen_fids: set[str] = set()
    for xp in xml_files:
        rel = xp.relative_to(input_dir).as_posix()
        try:
            for fm in _extract_formulas_from_xml(xp, rel):
                if fm["formula_id"] not in seen_fids:
                    seen_fids.add(fm["formula_id"])
                    xml_formulas.append(fm)
        except Exception as exc:
            parse_failures.append({"file": rel, "error": f"XML parse error: {exc}"})

    for p in all_files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        try:
            if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".svg"):
                images.append(rel)
            elif ext == ".json":
                obj = read_json_strict(p)
                paras = obj.get("paragraphs") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
                if isinstance(paras, list):
                    for item in paras:
                        if isinstance(item, dict):
                            t = item.get("text") or item.get("content") or item.get("body")
                            if isinstance(t, str) and t.strip():
                                cnt += 1
                                pid = str(item.get("paragraph_id") or item.get("id") or f"{p.stem}-P{cnt:03d}")
                                units.append({"paragraph_id": pid, "source_file": rel, "section": str(item.get("section", "")), "text": t.strip()})
                                text_formulas.extend(_extract_latex_from_text(t, pid, rel))
            elif ext in (".md", ".txt", ".tex"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                text_formulas.extend(_extract_latex_from_text(txt, p.stem, rel))
                for blk in re.split(r"\n\s*\n", txt):
                    if blk.strip():
                        cnt += 1
                        units.append({"paragraph_id": f"{p.stem}-P{cnt:03d}", "source_file": rel, "section": "text", "text": blk.strip()})
            elif ext == ".pdf":
                fitz_mod = try_import_pymupdf()
                if fitz_mod is not None:
                    doc = fitz_mod.open(p.as_posix())
                    for pno in range(len(doc)):
                        pt = (doc[pno].get_text("text") or "").strip()
                        if pt:
                            cnt += 1
                            units.append({"paragraph_id": f"{p.stem}-p{pno+1}", "source_file": rel, "section": f"page_{pno+1}", "text": pt})
                    doc.close()
                else:
                    parse_failures.append({"file": rel, "error": "pdf_detected_pymupdf_unavailable"})
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

    all_formulas = xml_formulas + text_formulas
    if xml_formulas:
        f_mode = "mathml_xml_present"
    elif text_formulas:
        f_mode = "latex_text_present"
    elif images:
        f_mode = "image_only_formulas"
    else:
        f_mode = "no_formula_source"

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    idx_obj = {
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "formula_source_mode": f_mode,
        "xml_formula_count": len(xml_formulas),
        "text_formula_count": len(text_formulas),
        "formulas": all_formulas,
        "images": images,
        "unit_count": len(units),
        "units": units,
        "parse_failures": parse_failures,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "material-index.json", idx_obj)

    fmd = [f"# Extracted Formulas Catalog — `{idx_obj['case_id']}` (`mode={f_mode}`)\n"]
    if not all_formulas:
        fmd.append("_WARNING: No MathML XML or LaTeX display formulas found in supplied materials. Check images or treat as genuine missing-formula branch: do NOT reverse-engineer equations or substitute 0 for missing inputs!_\n")
    for fm in all_formulas:
        fmd.append(f"## `{fm['formula_id']}` ({fm['source_file']}, kind=`{fm['kind']}`, label=`{fm['label']}`)")
        fmd.append(f"```latex\n{fm['latex_reconstructed']}\n```")
        fmd.append(f"- Balanced: `{fm['latex_balanced']}` | Symbols: `{', '.join(fm['symbols_detected'][:20])}`\n")
    write_text_lf(work_dir / "formulas-extracted.md", "\n".join(fmd))

    brief = [
        f"# Equation Checking Case Brief — `{idx_obj['case_id']}`",
        f"- **Formula Source Mode**: **`{f_mode}`** (XML MathML={len(xml_formulas)}, LaTeX={len(text_formulas)}, Images={len(images)})",
        f"- **Text Units**: {len(units)} | **Parse Failures**: {len(parse_failures)}",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
    ]
    if f_mode == "no_formula_source":
        brief.append("\n> **GENUINE MISSING-FORMULA BRANCH DETECTED**: Check all explicitly reported metrics and conditions; for derivations or recomputations requiring absent formulas/raw data, honestly report `partial` or `insufficient_evidence`. **NEVER fabricate formulas or fill unknowns with 0!**")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    default_st = "answered" if f_mode in ("mathml_xml_present", "latex_text_present", "image_only_formulas") else "partial"
    starter = {
        "case_id": idx_obj["case_id"],
        "status": map_status_to_enum(default_st, status_enum),
        "missing_formula_branch": (f_mode == "no_formula_source"),
        "formulas": [
            {
                "formula_id": fm["formula_id"],
                "source_file": fm["source_file"],
                "label": fm["label"],
                "latex": fm["latex_reconstructed"],
                "meaning_summary": "",
                "assumptions_and_domain": [],
                "depends_on": [],
                "variables": [
                    {"symbol": s, "definition": "", "definition_origin": "author_defined", "unit": None, "unit_status": "unlabeled_not_dimensionless", "domain_range": "", "location": "", "evidence": ""}
                    for s in fm["symbols_detected"][:15]
                ],
                "derivation_steps": [],
            }
            for fm in all_formulas[:40]
        ],
        "numeric_checks": [],
        "dimension_checks": [],
        "claims": [],
        "uncertainties": {
            "source_gap": ([{"item": "formula_source", "detail": "No MathML/LaTeX formula representation or raw recomputable predictions found in supplied snapshot."}] if f_mode == "no_formula_source" else []),
            "human_confirmation_needed": [],
            "runtime_blocked": [{"item": f["file"], "detail": f["error"]} for f in parse_failures],
        },
    }
    write_json_lf(work_dir / "equation-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": idx_obj["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {"stage": "early_checkpoint_after_init", "formula_source_mode": f_mode, "formulas_detected": len(all_formulas)},
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== EQ-CHECK INIT OK | case_id={idx_obj['case_id']} | mode={f_mode} ===")
    print(f"Formulas: XML_MathML={len(xml_formulas)}, LaTeX={len(text_formulas)}, Images={len(images)} | Text units={len(units)}")
    print(f"Early checkpoint written: {wrote} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'formulas-extracted.md'} & case-brief.md, draft equation-spec.json & answer.md, then run `build`.")
    return 0


def _evaluate_numeric_check(chk: dict[str, Any]) -> dict[str, Any]:
    out = dict(chk)
    cid = str(chk.get("check_id") or "CHK")
    expr = str(chk.get("expr") or "")
    raw_vars = chk.get("variables") or {}
    # Strictly forbid silently filling missing inputs with 0!
    missing_vars = [k for k, v in raw_vars.items() if v is None or (isinstance(v, str) and v.strip().lower() in ("", "na", "null", "unknown", "missing", "none"))]
    if missing_vars:
        out.update({"check_id": cid, "status": "not_computable_missing_input", "missing_variables": missing_vars, "computed_value": None, "diagnosis": "Required input(s) missing in source; refused to substitute 0."})
        return out
    env = {str(k): float(v) for k, v in raw_vars.items()}
    try:
        val = safe_eval_math(expr, env)
        out["computed_value"] = val
    except KeyError as ke:
        out.update({"check_id": cid, "status": "not_computable_missing_input", "computed_value": None, "diagnosis": str(ke)})
        return out
    except Exception as exc:
        out.update({"check_id": cid, "status": "eval_error", "computed_value": None, "diagnosis": str(exc)})
        return out

    rep = chk.get("reported_value")
    if rep is None:
        out.update({"check_id": cid, "status": "computed_only", "diagnosis": "No reported reference value provided."})
        return out
    rep_f = float(rep)
    tol_rel = float(chk.get("rel_tol", 0.02))
    tol_abs = float(chk.get("abs_tol", 1e-6))
    abs_err = abs(val - rep_f)
    rel_err = abs_err / max(abs(rep_f), 1e-12)
    out.update({"abs_err": abs_err, "rel_err": rel_err})
    if abs_err <= tol_abs or rel_err <= tol_rel:
        out.update({"check_id": cid, "status": "consistent", "diagnosis": "Matches reported value within tolerance."})
    elif rep_f != 0 and abs(val + rep_f) / max(abs(rep_f), 1e-12) <= max(tol_rel, 0.02):
        out.update({"check_id": cid, "status": "mismatch_sign_flip", "diagnosis": f"Possible sign error: computed {val:.6g} ~= -reported ({rep_f:.6g})."})
    elif rep_f != 0 and val != 0 and (val * rep_f > 0):
        log_r = math.log10(abs(val / rep_f))
        if abs(log_r - round(log_r)) < 0.08 and abs(round(log_r)) >= 1:
            out.update({"check_id": cid, "status": "mismatch_magnitude_10x", "diagnosis": f"Possible unit/prefix error: ratio ~= 10^{int(round(log_r))} ({val:.6g} vs {rep_f:.6g})."})
        else:
            out.update({"check_id": cid, "status": "mismatch_numeric", "diagnosis": f"Numeric discrepancy: computed {val:.6g} vs reported {rep_f:.6g} (rel_err={rel_err:.2%})."})
    else:
        out.update({"check_id": cid, "status": "mismatch_numeric", "diagnosis": f"Numeric discrepancy: computed {val:.6g} vs reported {rep_f:.6g}."})
    return out


def _evaluate_dimension_check(dc: dict[str, Any]) -> dict[str, Any]:
    out = dict(dc)
    try:
        ls, ld = parse_si_unit_expr(str(dc.get("lhs_unit", "1")))
        rs, rd = parse_si_unit_expr(str(dc.get("rhs_unit", "1")))
        same_dim = (ld == rd)
        ratio = ls / rs if rs != 0 else float("inf")
        out.update({
            "lhs_dim_MLTIThNJ": list(ld), "rhs_dim_MLTIThNJ": list(rd),
            "dimensionally_consistent": same_dim,
            "scale_ratio_lhs_over_rhs": round(ratio, 9) if math.isfinite(ratio) else None,
            "status": ("consistent" if (same_dim and abs(ratio - 1.0) < 1e-6) else ("unit_scale_mismatch" if same_dim else "dimension_mismatch")),
        })
    except Exception as exc:
        out.update({"dimensionally_consistent": None, "status": "unparsed_unit", "error": str(exc)})
    return out


def cmd_verify(args: argparse.Namespace) -> int:
    doc = read_json_strict(pathlib.Path(args.checks).resolve())
    n_res = [_evaluate_numeric_check(c) for c in (doc.get("numeric_checks") or [])]
    d_res = [_evaluate_dimension_check(c) for c in (doc.get("dimension_checks") or [])]
    out_obj = {"numeric_checks": n_res, "dimension_checks": d_res}
    if args.out:
        write_json_lf(pathlib.Path(args.out).resolve(), out_obj)
    print(f"=== EQ-VERIFY OK | numeric={len(n_res)} (consistent={sum(1 for x in n_res if x['status']=='consistent')}) | dim={len(d_res)} (consistent={sum(1 for x in d_res if x['status']=='consistent')}) ===")
    for x in n_res[:12]:
        print(f"  [NUM] {x.get('check_id')}: {x['status']} (val={x.get('computed_value')}) — {x.get('diagnosis','')}")
    for x in d_res[:12]:
        print(f"  [DIM] {x.get('check_id','D')}: {x['status']} (ratio={x.get('scale_ratio_lhs_over_rhs')})")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec).resolve())
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else None
    index_path = pathlib.Path(args.index).resolve() if args.index else (work_dir / "material-index.json")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    idx = read_json_strict(index_path) if index_path.is_file() else {"units": [], "formulas": [], "formula_source_mode": "unknown"}
    case_obj = read_json_strict(case_path) if (case_path and case_path.is_file()) else None
    answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8-sig").strip() if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""
    units_by_id = {u["paragraph_id"]: u for u in idx.get("units", [])}

    warnings: list[str] = []
    errors: list[str] = []

    formulas_out = []
    var_rows = []
    unbalanced_count = 0
    undef_sym_count = 0
    unit_flags = 0

    for fm in (spec.get("formulas") or []):
        fid = str(fm.get("formula_id") or "EQ")
        tex = str(fm.get("latex") or "")
        bal = check_latex_balance(tex)
        if not bal["balanced"]:
            unbalanced_count += 1
            warnings.append(f"formula {fid}: unbalanced LaTeX {bal['errors']}")
        fm["latex_check"] = bal
        declared_syms = set()
        for vb in (fm.get("variables") or []):
            sym = str(vb.get("symbol") or "").strip()
            declared_syms.add(sym)
            orig_raw = str(vb.get("definition_origin") or "author_defined").strip().lower()
            orig = orig_raw if orig_raw in VALID_DEF_ORIGINS else DEF_ALIASES.get(orig_raw, "context_inferred")
            vb["definition_origin"] = orig
            if str(vb.get("unit_status", "")).lower() == "unlabeled_not_dimensionless" and str(vb.get("unit", "")).lower() == "dimensionless":
                unit_flags += 1
                warnings.append(f"formula {fid} var {sym}: unlabeled unit mislabeled dimensionless")
            loc = str(vb.get("location") or "")
            ev = str(vb.get("evidence") or "")
            v_match = False
            if ev and loc in units_by_id:
                sn = snap_quote_5level(ev, units_by_id[loc]["text"])
                v_match = sn["matched"]
                if v_match and sn["snapped_quote"]:
                    vb["evidence"] = sn["snapped_quote"]
            var_rows.append({
                "formula_id": fid, "symbol": sym, "definition": vb.get("definition", ""),
                "definition_origin": orig, "unit": vb.get("unit") or "", "unit_status": vb.get("unit_status", ""),
                "domain_range": vb.get("domain_range", ""), "location": loc, "grounded": v_match,
            })
        det_syms = extract_latex_symbols(tex)
        missing_syms = [s for s in det_syms if s not in declared_syms and s.split("_")[0] not in declared_syms]
        if missing_syms:
            undef_sym_count += len(missing_syms)
            warnings.append(f"formula {fid}: symbol(s) missing from variable table: {missing_syms[:8]}")
        fm["missing_symbols"] = missing_syms
        formulas_out.append(fm)

    # Live deterministic re-verification of all numeric & dimensional checks
    num_out = [_evaluate_numeric_check(c) for c in (spec.get("numeric_checks") or [])]
    dim_out = [_evaluate_dimension_check(c) for c in (spec.get("dimension_checks") or [])]
    for nc in num_out:
        if nc["status"].startswith("mismatch"):
            warnings.append(f"numeric {nc['check_id']}: {nc['status']} — {nc.get('diagnosis')}")
    for dc in dim_out:
        if dc["status"] in ("dimension_mismatch", "unit_scale_mismatch"):
            warnings.append(f"dim {dc.get('check_id','D')}: {dc['status']}")

    # Ground claims via 5-level lossless quote alignment
    claims_out = []
    n_cg, n_ct = 0, 0
    for i, cl in enumerate(spec.get("claims") or [], 1):
        if not isinstance(cl, dict):
            continue
        loc = str(cl.get("location") or "")
        ev = str(cl.get("evidence") or "")
        g = {"matched": False, "level": None, "suggested_paragraph_id": None}
        if ev and loc in units_by_id:
            n_ct += 1
            sn = snap_quote_5level(ev, units_by_id[loc]["text"])
            if sn["matched"]:
                n_cg += 1
                g = {"matched": True, "level": sn["level"], "suggested_paragraph_id": None}
                if sn["snapped_quote"]:
                    ev = sn["snapped_quote"]
            else:
                for alt_id, alt_u in units_by_id.items():
                    s2 = snap_quote_5level(ev, alt_u["text"])
                    if s2["matched"]:
                        g = {"matched": False, "level": None, "suggested_paragraph_id": alt_id}
                        warnings.append(f"claim {i}: quote not in {loc}, found in {alt_id}")
                        break
        elif ev and units_by_id:
            n_ct += 1
            for alt_id, alt_u in units_by_id.items():
                s2 = snap_quote_5level(ev, alt_u["text"])
                if s2["matched"]:
                    n_cg += 1
                    g = {"matched": True, "level": s2["level"], "suggested_paragraph_id": alt_id}
                    break
        oc = dict(cl)
        oc.update({"claim_id": cl.get("claim_id") or f"EQCL-{i:03d}", "evidence": ev, "location": loc, "grounding": g})
        claims_out.append(oc)

    # Anti-overclaim check for genuine missing-formula branch
    f_mode = idx.get("formula_source_mode", "unknown")
    has_missing_num = any(x["status"] == "not_computable_missing_input" for x in num_out)
    req_st = str(spec.get("status") or "").strip().lower()
    if f_mode == "no_formula_source" and not formulas_out:
        if req_st in ("answered", "completed", ""):
            warnings.append("No formula source found in input snapshot; downgraded status to 'partial' (do not claim full formula derivation on missing-formula branch).")
            desired_st = "partial"
        else:
            desired_st = req_st
    elif has_missing_num and req_st == "":
        desired_st = "partial"
    else:
        desired_st = req_st or "answered"

    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    final_status = map_status_to_enum(desired_st, parse_status_enum(contract))

    g_rate = round(n_cg / max(1, n_ct), 4) if n_ct else 1.0
    scorecard = {
        "formula_source_mode": f_mode,
        "formulas_analyzed": len(formulas_out),
        "unbalanced_latex": unbalanced_count,
        "variables_documented": len(var_rows),
        "undefined_symbols_flagged": undef_sym_count,
        "numeric_checks_total": len(num_out),
        "numeric_consistent": sum(1 for x in num_out if x["status"] == "consistent"),
        "numeric_mismatches": sum(1 for x in num_out if x["status"].startswith("mismatch")),
        "numeric_missing_input": sum(1 for x in num_out if x["status"] == "not_computable_missing_input"),
        "dimension_checks_total": len(dim_out),
        "dimension_consistent": sum(1 for x in dim_out if x["status"] == "consistent"),
        "unit_flags": unit_flags,
        "claims_grounding_rate": g_rate,
        "warnings_count": len(warnings),
    }

    artifacts = ["result.json", "equation-report.md", "variables-table.csv", "numeric-checks.csv", "claims-evidence.csv", "validation.json"]
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", idx.get("case_id", "UNKNOWN")),
        "status": final_status,
        "result": {
            "formula_source_mode": f_mode,
            "answer_markdown": answer_text,
            "formulas": formulas_out,
            "numeric_checks": num_out,
            "dimension_checks": dim_out,
            "quality_scorecard": scorecard,
            "artifacts": artifacts,
        },
        "claims": claims_out,
        "uncertainties": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
    }, case_obj)

    res_path = output_dir / "result.json"
    write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    with (output_dir / "variables-table.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["formula_id", "symbol", "definition", "definition_origin", "unit", "unit_status", "domain_range", "location", "grounded"])
        w.writeheader()
        for r in var_rows:
            w.writerow(r)
    with (output_dir / "numeric-checks.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check_id", "formula_id", "expr", "computed_value", "reported_value", "abs_err", "rel_err", "status", "diagnosis"], extrasaction="ignore")
        w.writeheader()
        for r in num_out:
            w.writerow(r)
    with (output_dir / "claims-evidence.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["claim_id", "kind", "source_id", "location", "statement", "evidence", "matched"])
        w.writeheader()
        for c in claims_out:
            w.writerow({
                "claim_id": c.get("claim_id"), "kind": c.get("kind", ""), "source_id": c.get("source_id", ""),
                "location": c.get("location", ""), "statement": c.get("statement", ""), "evidence": c.get("evidence", ""),
                "matched": (c.get("grounding") or {}).get("matched"),
            })

    rep = [
        f"# Equation Parsing & Verification Report — `{payload.get('case_id')}`",
        f"- **Status**: `{final_status}` | **Source Mode**: `{f_mode}` | **Formulas**: `{len(formulas_out)}` (unbalanced=`{unbalanced_count}`)",
        f"- **Numeric Checks**: `{scorecard['numeric_consistent']}/{len(num_out)}` consistent (mismatch=`{scorecard['numeric_mismatches']}`, missing_input=`{scorecard['numeric_missing_input']}`) | **Dim Checks**: `{scorecard['dimension_consistent']}/{len(dim_out)}`",
    ]
    if answer_text:
        rep.append("\n## Detailed Analysis & Derivation Explanation\n\n" + answer_text)
    if formulas_out:
        rep.append("\n## Formulas Summary")
        for fm in formulas_out:
            rep.append(f"\n### `{fm.get('formula_id')}` {fm.get('label','')}\n```latex\n{fm.get('latex','')}\n```")
    if warnings:
        rep.append("\n## Audit Warnings")
        for wm in warnings:
            rep.append(f"- {wm}")
    write_text_lf(output_dir / "equation-report.md", "\n".join(rep))

    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_obj = {"valid": not errors, "status": final_status, "scorecard": scorecard, "contract_check": c_val, "warnings": warnings, "errors": errors, "artifacts": artifacts}
    write_json_lf(output_dir / "validation.json", val_obj)
    write_json_lf(work_dir / "build-report.json", val_obj)

    print(f"=== EQ-CHECK BUILD {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Mode={f_mode} | Formulas={len(formulas_out)} (unbal={unbalanced_count}) | Vars={len(var_rows)} (undef={undef_sym_count})")
    print(f"NumChecks={scorecard['numeric_consistent']}/{len(num_out)} (mis={scorecard['numeric_mismatches']},miss={scorecard['numeric_missing_input']}) | Dim={scorecard['dimension_consistent']}/{len(dim_out)} | Ground={g_rate:.1%}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)}")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic MathML/LaTeX equation parsing, dimensional & numeric checking engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Parse MathML XML (source-formulas.xml / publisher-source.xml) & LaTeX, detect missing-formula branch, write checkpoint.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pv = sub.add_parser("verify", help="Safely run AST-whitelisted numeric substitutions and SI dimensional checks (no eval).")
    pv.add_argument("--checks", required=True, help="JSON file with numeric_checks and dimension_checks")
    pv.add_argument("--out", default=None, help="Optional JSON report path")

    pb = sub.add_parser("build", help="Audit LaTeX balance, symbol coverage, numeric/SI checks, 5-level quote grounding, and emit result.json.")
    pb.add_argument("--spec", required=True, help="Path to equation-spec.json")
    pb.add_argument("--answer-file", default=None, help="Optional Markdown detailed derivation explanation")
    pb.add_argument("--case", default=None, help="Path to case.json")
    pb.add_argument("--index", default=None, help="Path to material-index.json")
    pb.add_argument("--work", required=True, help="Path to scratch work directory")
    pb.add_argument("--output", required=True, help="Path to final output directory")
    pb.add_argument("--strict", action="store_true", help="Treat audit warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
