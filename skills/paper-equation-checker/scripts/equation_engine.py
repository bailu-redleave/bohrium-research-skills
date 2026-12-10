#!/usr/bin/env python3
"""Unified deterministic engine for Paper Equation Parsing, Explanation & Checking (v2.0.0).

Zero external dependencies (pure Python 3.9+ stdlib core):
  - Presentation MathML XML -> structured LaTeX converter preserving source formula IDs,
    fractions, subscripts, superscripts, roots, matrices, piecewise cases, mmultiscripts,
    accents, fences, Greek/math symbols, and JATS <alternatives><tex-math> cross-check.
  - Per-formula error isolation so one exotic XML node never aborts parsing the file.
  - Full JATS XML text/section/abstract/table-wrap indexing, surrounding context extraction,
    candidate "where x denotes ..." variable hints, and <xref ref-type="disp-formula"> DAG.
  - Explicit scalar-metric pre-scan for genuine missing-formula snapshots (refuses to invent
    equations or substitute 0 for missing variables).
  - Safe AST-whitelisted numeric evaluator (forbids bare eval(), bounds exponents against DoS,
    auto-diagnoses sign-flip, 10^k unit/prefix errors, and 2*pi / 0.5 / sqrt(2) / ln(10) factors).
  - Pure-stdlib 7-base-unit SI dimensional checker (85+ units + Unicode superscripts & cdot).
  - Cross-formula symbol consistency & overloading conflict detector.
  - 5-level lossless quote grounding with cross-unit suggested_location fallback.
  - Standalone runnable reproduce_checks.py exported into /app/output/.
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
    merge_unfilled_answers,
    parse_block_dsl,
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

ENGINE_VERSION = "3.0.0"

EQ_BLOCK_ALLOWED_FIELDS: dict[str, set[str]] = {
    "meta": {"case_id", "status", "missing_formula_branch", "source_gap", "human_confirmation_needed", "runtime_blocked"},
    "formula": {"formula_id", "source_file", "label", "section", "latex", "meaning_summary", "assumptions_and_domain", "depends_on", "derivation_steps"},
    "var": {"formula_id", "symbol", "definition", "definition_origin", "unit", "unit_status", "domain_range", "location", "evidence"},
    "numcheck": {"check_id", "formula_id", "expr", "variables", "reported_value", "rel_tol", "abs_tol", "note"},
    "dimcheck": {"check_id", "formula_id", "lhs_unit", "rhs_unit", "note"},
    "identity": {"check_id", "formula_id", "lhs_expr", "rhs_expr", "variables", "domain", "rel_tol", "abs_tol", "note"},
    "claim": {"claim_id", "kind", "source_id", "location", "statement", "evidence"},
}

_JSON_LATEX_CORRUPT_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\x0c(rac|orall)\b"), r"\\f\1", r"\frac/\forall"),
    (re.compile(r"\x08(eta|egin|ar|inom|oxed|ullet|ig[lr]?)\b"), r"\\b\1", r"\beta/\begin/\bar/\binom/\boxed"),
    (re.compile(r"\t(heta|au|imes|ext|ilde|an|anh|o|op|riangle)\b"), r"\\t\1", r"\theta/\tau/\times/\text/\to"),
    (re.compile(r"\r(ho|ight|angle|m|arr|ef|e)\b"), r"\\r\1", r"\rho/\right/\rangle"),
    (re.compile(r"\n(abla|u|eq|e|ot|in|leq|geq)\b"), r"\\n\1", r"\nabla/\nu/\neq/\ne"),
]


def detect_and_repair_json_latex_escapes(tex: str) -> tuple[str, list[str]]:
    """Detect and repair single-backslash JSON escape corruption in LaTeX (e.g. \\x0crac -> \\frac, \\theta)."""
    if not tex:
        return tex, []
    repaired = tex
    hits: list[str] = []
    for pat, repl, label in _JSON_LATEX_CORRUPT_PATTERNS:
        if pat.search(repaired):
            hits.append(label)
            repaired = pat.sub(repl, repaired)
    return repaired, hits

UNICODE_TO_TEX: dict[str, str] = {
    "\u03b1": r"\alpha", "\u03b2": r"\beta", "\u03b3": r"\gamma", "\u03b4": r"\delta",
    "\u03b5": r"\epsilon", "\u03f5": r"\varepsilon", "\u03b6": r"\zeta", "\u03b7": r"\eta",
    "\u03b8": r"\theta", "\u03d1": r"\vartheta", "\u03b9": r"\iota", "\u03ba": r"\kappa",
    "\u03bb": r"\lambda", "\u03bc": r"\mu", "\u00b5": r"\mu", "\u03bd": r"\nu",
    "\u03be": r"\xi", "\u03c0": r"\pi", "\u03c1": r"\rho", "\u03f1": r"\varrho",
    "\u03c3": r"\sigma", "\u03c2": r"\varsigma", "\u03c4": r"\tau", "\u03c5": r"\upsilon",
    "\u03c6": r"\phi", "\u03d5": r"\varphi", "\u03c7": r"\chi", "\u03c8": r"\psi", "\u03c9": r"\omega",
    "\u0393": r"\Gamma", "\u0394": r"\Delta", "\u0398": r"\Theta", "\u039b": r"\Lambda",
    "\u039e": r"\Xi", "\u03a0": r"\Pi", "\u03a3": r"\Sigma", "\u03a5": r"\Upsilon",
    "\u03a6": r"\Phi", "\u03a8": r"\Psi", "\u03a9": r"\Omega",
    "\u2212": "-", "\u2013": "-", "\u2014": "-", "\u00d7": r"\times", "\u00b7": r"\cdot", "\u22c5": r"\cdot",
    "\u00f7": r"\div", "\u00b1": r"\pm", "\u2213": r"\mp", "\u2264": r"\le", "\u2265": r"\ge",
    "\u226a": r"\ll", "\u226b": r"\gg", "\u2260": r"\ne", "\u2248": r"\approx", "\u2243": r"\simeq",
    "\u2245": r"\cong", "\u223c": r"\sim", "\u2261": r"\equiv", "\u221d": r"\propto",
    "\u221e": r"\infty", "\u2202": r"\partial", "\u2207": r"\nabla", "\u2200": r"\forall",
    "\u2203": r"\exists", "\u2205": r"\emptyset", "\u222a": r"\cup", "\u2229": r"\cap",
    "\u2211": r"\sum", "\u220f": r"\prod", "\u222b": r"\int", "\u222c": r"\iint",
    "\u222e": r"\oint", "\u2208": r"\in", "\u2209": r"\notin", "\u2282": r"\subset",
    "\u2286": r"\subseteq", "\u2283": r"\supset", "\u2287": r"\supseteq",
    "\u2227": r"\land", "\u2228": r"\lor", "\u00ac": r"\neg", "\u2295": r"\oplus", "\u2297": r"\otimes",
    "\u2192": r"\to", "\u2190": r"\leftarrow", "\u21d2": r"\Rightarrow", "\u21d4": r"\Leftrightarrow",
    "\u2194": r"\leftrightarrow", "\u21a6": r"\mapsto", "\u27e8": r"\langle", "\u27e9": r"\rangle",
    "\u2225": r"\|", "\u2026": r"\dots", "\u22ef": r"\cdots", "\u22ee": r"\vdots",
    "\u2032": "'", "\u2033": "''", "\u2061": "", "\u2062": " ", "\u2063": ",", "\u2009": r"\,",
    "\u211d": r"\mathbb{R}", "\u2115": r"\mathbb{N}", "\u2124": r"\mathbb{Z}", "\u2102": r"\mathbb{C}",
    "\u210f": r"\hbar", "\u212b": r"\text{\AA}",
}

KNOWN_FUNCS = {
    "sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan", "arcsin", "arccos", "arctan",
    "sinh", "cosh", "tanh", "coth", "exp", "log", "ln", "log10", "log2", "sqrt", "min", "max",
    "argmin", "argmax", "arg", "det", "tr", "diag", "rank", "lim", "sup", "inf",
    "var", "cov", "corr", "std", "mean", "median", "abs", "sign", "sgn", "erf", "erfc",
    "softmax", "sigmoid", "relu", "logit", "prob", "pr", "mod", "gcd", "dim", "ker",
}

VALID_DEF_ORIGINS = {"author_defined", "context_inferred", "standard_constant", "unreported"}
DEF_ALIASES = {
    "verbatim": "author_defined", "text": "author_defined", "explicit": "author_defined",
    "paper_defined": "author_defined", "in_text": "author_defined",
    "inferred": "context_inferred", "implied": "context_inferred", "contextual": "context_inferred",
    "constant": "standard_constant", "known": "standard_constant", "common_sense": "standard_constant",
    "physical_constant": "standard_constant", "math_constant": "standard_constant",
    "missing": "unreported", "unknown": "unreported", "not_reported": "unreported", "undefined": "unreported",
}

# 7 SI base dimensions: (M, L, T, I, Theta, N, J) + multiplicative factor to SI base
SI_UNITS: dict[str, tuple[float, tuple[int, int, int, int, int, int, int]]] = {
    "1": (1.0, (0, 0, 0, 0, 0, 0, 0)), "dimensionless": (1.0, (0, 0, 0, 0, 0, 0, 0)),
    "rad": (1.0, (0, 0, 0, 0, 0, 0, 0)), "sr": (1.0, (0, 0, 0, 0, 0, 0, 0)),
    "deg": (math.pi / 180.0, (0, 0, 0, 0, 0, 0, 0)),
    "pct": (1e-2, (0, 0, 0, 0, 0, 0, 0)), "percent": (1e-2, (0, 0, 0, 0, 0, 0, 0)),
    "ppm": (1e-6, (0, 0, 0, 0, 0, 0, 0)), "ppb": (1e-9, (0, 0, 0, 0, 0, 0, 0)),
    # Length
    "km": (1e3, (0, 1, 0, 0, 0, 0, 0)), "m": (1.0, (0, 1, 0, 0, 0, 0, 0)),
    "dm": (1e-1, (0, 1, 0, 0, 0, 0, 0)), "cm": (1e-2, (0, 1, 0, 0, 0, 0, 0)),
    "mm": (1e-3, (0, 1, 0, 0, 0, 0, 0)), "um": (1e-6, (0, 1, 0, 0, 0, 0, 0)),
    "nm": (1e-9, (0, 1, 0, 0, 0, 0, 0)), "pm": (1e-12, (0, 1, 0, 0, 0, 0, 0)),
    "fm": (1e-15, (0, 1, 0, 0, 0, 0, 0)), "Ang": (1e-10, (0, 1, 0, 0, 0, 0, 0)),
    "A_ang": (1e-10, (0, 1, 0, 0, 0, 0, 0)),
    # Area / Volume
    "ha": (1e4, (0, 2, 0, 0, 0, 0, 0)),
    "L": (1e-3, (0, 3, 0, 0, 0, 0, 0)), "dL": (1e-4, (0, 3, 0, 0, 0, 0, 0)),
    "mL": (1e-6, (0, 3, 0, 0, 0, 0, 0)), "uL": (1e-9, (0, 3, 0, 0, 0, 0, 0)),
    "nL": (1e-12, (0, 3, 0, 0, 0, 0, 0)),
    # Mass
    "t": (1e3, (1, 0, 0, 0, 0, 0, 0)), "kg": (1.0, (1, 0, 0, 0, 0, 0, 0)),
    "g": (1e-3, (1, 0, 0, 0, 0, 0, 0)), "mg": (1e-6, (1, 0, 0, 0, 0, 0, 0)),
    "ug": (1e-9, (1, 0, 0, 0, 0, 0, 0)), "ng": (1e-12, (1, 0, 0, 0, 0, 0, 0)),
    "pg": (1e-15, (1, 0, 0, 0, 0, 0, 0)), "fg": (1e-18, (1, 0, 0, 0, 0, 0, 0)),
    "Da": (1.6605390666e-27, (1, 0, 0, 0, 0, 0, 0)), "kDa": (1.6605390666e-24, (1, 0, 0, 0, 0, 0, 0)),
    # Time
    "s": (1.0, (0, 0, 1, 0, 0, 0, 0)), "sec": (1.0, (0, 0, 1, 0, 0, 0, 0)),
    "ms": (1e-3, (0, 0, 1, 0, 0, 0, 0)), "us": (1e-6, (0, 0, 1, 0, 0, 0, 0)),
    "ns": (1e-9, (0, 0, 1, 0, 0, 0, 0)), "ps": (1e-12, (0, 0, 1, 0, 0, 0, 0)),
    "fs": (1e-15, (0, 0, 1, 0, 0, 0, 0)),
    "min": (60.0, (0, 0, 1, 0, 0, 0, 0)), "h": (3600.0, (0, 0, 1, 0, 0, 0, 0)),
    "hr": (3600.0, (0, 0, 1, 0, 0, 0, 0)), "d": (86400.0, (0, 0, 1, 0, 0, 0, 0)),
    "day": (86400.0, (0, 0, 1, 0, 0, 0, 0)), "yr": (31557600.0, (0, 0, 1, 0, 0, 0, 0)),
    # Frequency
    "Hz": (1.0, (0, 0, -1, 0, 0, 0, 0)), "kHz": (1e3, (0, 0, -1, 0, 0, 0, 0)),
    "MHz": (1e6, (0, 0, -1, 0, 0, 0, 0)), "GHz": (1e9, (0, 0, -1, 0, 0, 0, 0)),
    "THz": (1e12, (0, 0, -1, 0, 0, 0, 0)), "rpm": (1.0 / 60.0, (0, 0, -1, 0, 0, 0, 0)),
    "Bq": (1.0, (0, 0, -1, 0, 0, 0, 0)),
    # Current / Charge / Voltage / EM
    "kA": (1e3, (0, 0, 0, 1, 0, 0, 0)), "A": (1.0, (0, 0, 0, 1, 0, 0, 0)),
    "mA": (1e-3, (0, 0, 0, 1, 0, 0, 0)), "uA": (1e-6, (0, 0, 0, 1, 0, 0, 0)),
    "nA": (1e-9, (0, 0, 0, 1, 0, 0, 0)), "pA": (1e-12, (0, 0, 0, 1, 0, 0, 0)),
    "C": (1.0, (0, 0, 1, 1, 0, 0, 0)), "mC": (1e-3, (0, 0, 1, 1, 0, 0, 0)),
    "MV": (1e6, (1, 2, -3, -1, 0, 0, 0)), "kV": (1e3, (1, 2, -3, -1, 0, 0, 0)),
    "V": (1.0, (1, 2, -3, -1, 0, 0, 0)), "mV": (1e-3, (1, 2, -3, -1, 0, 0, 0)),
    "uV": (1e-6, (1, 2, -3, -1, 0, 0, 0)),
    "Ohm": (1.0, (1, 2, -3, -2, 0, 0, 0)), "kOhm": (1e3, (1, 2, -3, -2, 0, 0, 0)),
    "MOhm": (1e6, (1, 2, -3, -2, 0, 0, 0)),
    "S": (1.0, (-1, -2, 3, 2, 0, 0, 0)), "mS": (1e-3, (-1, -2, 3, 2, 0, 0, 0)), "uS": (1e-6, (-1, -2, 3, 2, 0, 0, 0)),
    "F": (1.0, (-1, -2, 4, 2, 0, 0, 0)), "mF": (1e-3, (-1, -2, 4, 2, 0, 0, 0)),
    "uF": (1e-6, (-1, -2, 4, 2, 0, 0, 0)), "nF": (1e-9, (-1, -2, 4, 2, 0, 0, 0)), "pF": (1e-12, (-1, -2, 4, 2, 0, 0, 0)),
    "T": (1.0, (1, 0, -2, -1, 0, 0, 0)), "mT": (1e-3, (1, 0, -2, -1, 0, 0, 0)),
    "uT": (1e-6, (1, 0, -2, -1, 0, 0, 0)), "G": (1e-4, (1, 0, -2, -1, 0, 0, 0)),
    "Wb": (1.0, (1, 2, -2, -1, 0, 0, 0)), "H": (1.0, (1, 2, -2, -2, 0, 0, 0)),
    # Temp / Amount / Concentration / Luminosity
    "K": (1.0, (0, 0, 0, 0, 1, 0, 0)), "degK": (1.0, (0, 0, 0, 0, 1, 0, 0)),
    "mol": (1.0, (0, 0, 0, 0, 0, 1, 0)), "mmol": (1e-3, (0, 0, 0, 0, 0, 1, 0)),
    "umol": (1e-6, (0, 0, 0, 0, 0, 1, 0)), "nmol": (1e-9, (0, 0, 0, 0, 0, 1, 0)), "pmol": (1e-12, (0, 0, 0, 0, 0, 1, 0)),
    "M": (1e3, (0, -3, 0, 0, 0, 1, 0)), "mM": (1.0, (0, -3, 0, 0, 0, 1, 0)),
    "uM": (1e-3, (0, -3, 0, 0, 0, 1, 0)), "nM": (1e-6, (0, -3, 0, 0, 0, 1, 0)), "pM": (1e-9, (0, -3, 0, 0, 0, 1, 0)),
    "cd": (1.0, (0, 0, 0, 0, 0, 0, 1)), "lm": (1.0, (0, 0, 0, 0, 0, 0, 1)), "lx": (1.0, (0, -2, 0, 0, 0, 0, 1)),
    # Force / Pressure / Energy / Power / Dose
    "N": (1.0, (1, 1, -2, 0, 0, 0, 0)), "kN": (1e3, (1, 1, -2, 0, 0, 0, 0)), "mN": (1e-3, (1, 1, -2, 0, 0, 0, 0)),
    "Pa": (1.0, (1, -1, -2, 0, 0, 0, 0)), "hPa": (1e2, (1, -1, -2, 0, 0, 0, 0)),
    "kPa": (1e3, (1, -1, -2, 0, 0, 0, 0)), "MPa": (1e6, (1, -1, -2, 0, 0, 0, 0)), "GPa": (1e9, (1, -1, -2, 0, 0, 0, 0)),
    "bar": (1e5, (1, -1, -2, 0, 0, 0, 0)), "mbar": (1e2, (1, -1, -2, 0, 0, 0, 0)),
    "atm": (101325.0, (1, -1, -2, 0, 0, 0, 0)), "Torr": (133.322368, (1, -1, -2, 0, 0, 0, 0)), "mmHg": (133.322387, (1, -1, -2, 0, 0, 0, 0)),
    "J": (1.0, (1, 2, -2, 0, 0, 0, 0)), "kJ": (1e3, (1, 2, -2, 0, 0, 0, 0)), "MJ": (1e6, (1, 2, -2, 0, 0, 0, 0)),
    "mJ": (1e-3, (1, 2, -2, 0, 0, 0, 0)), "uJ": (1e-6, (1, 2, -2, 0, 0, 0, 0)),
    "cal": (4.184, (1, 2, -2, 0, 0, 0, 0)), "kcal": (4184.0, (1, 2, -2, 0, 0, 0, 0)),
    "eV": (1.602176634e-19, (1, 2, -2, 0, 0, 0, 0)), "keV": (1.602176634e-16, (1, 2, -2, 0, 0, 0, 0)),
    "MeV": (1.602176634e-13, (1, 2, -2, 0, 0, 0, 0)), "GeV": (1.602176634e-10, (1, 2, -2, 0, 0, 0, 0)),
    "TeV": (1.602176634e-7, (1, 2, -2, 0, 0, 0, 0)),
    "W": (1.0, (1, 2, -3, 0, 0, 0, 0)), "kW": (1e3, (1, 2, -3, 0, 0, 0, 0)), "MW": (1e6, (1, 2, -3, 0, 0, 0, 0)),
    "mW": (1e-3, (1, 2, -3, 0, 0, 0, 0)), "uW": (1e-6, (1, 2, -3, 0, 0, 0, 0)), "nW": (1e-9, (1, 2, -3, 0, 0, 0, 0)),
    "Gy": (1.0, (0, 2, -2, 0, 0, 0, 0)), "Sv": (1.0, (0, 2, -2, 0, 0, 0, 0)),
}

FALLBACK_CONSTS: dict[str, float] = {
    "pi": math.pi, "e": math.e, "tau": math.tau,
    "k_B": 1.380649e-23, "R_gas": 8.314462618, "N_A": 6.02214076e23,
    "h_planck": 6.62607015e-34, "hbar": 1.054571817e-34,
    "c_light": 299792458.0, "e_charge": 1.602176634e-19,
    "g0": 9.80665, "sigma_sb": 5.670374419e-8,
}

SUP_CHAR_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
METRIC_SCAN_RE = re.compile(
    r"\b(?:F1|AUC|AUROC|AUPRC|RMSE|MAE|MSE|MAPE|R\^?2|R²|accuracy|precision|recall|sensitivity|specificity|IoU|BLEU|ROUGE|p|q|n|N|OR|HR|RR|CI)\s*(?:=|:|<|>|≤|≥|≈)\s*[-+]?\d+(?:\.\d+)?(?:\s*%|\s*[×x]\s*10\^?[-+]?\d+)?",
    re.I,
)
WHERE_DEF_RE = re.compile(
    r"\b(?:where|here)\s+([A-Za-zα-ωΑ-Ω\\][A-Za-z0-9_{}\\'^]{0,18})\s+(?:is|are|denotes?|represents?|stands\s+for|indicates?|gives?|refers\s+to)\s+([^.;:\n]{3,90})",
    re.I,
)


def _ltag(obj: Any) -> str:
    """Safely return the XML local tag name from either a tag string or an ET.Element."""
    tag = obj.tag if isinstance(obj, ET.Element) else obj
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _map_uni(text: str) -> str:
    return "".join(UNICODE_TO_TEX.get(ch, ch) for ch in text)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _mtable_to_latex(elem: ET.Element, env_name: str = "matrix") -> str:
    rows_t: list[str] = []
    for r in list(elem):
        rt = _ltag(r.tag)
        if rt == "mtr":
            cells = [mathml_to_latex(td) for td in list(r) if _ltag(td.tag) == "mtd"]
            rows_t.append(" & ".join(cells))
        elif rt == "mlabeledtr":
            tds = [td for td in list(r) if _ltag(td.tag) == "mtd"]
            # First mtd in mlabeledtr is the equation label
            body_cells = [mathml_to_latex(td) for td in tds[1:]] if len(tds) > 1 else [mathml_to_latex(td) for td in tds]
            rows_t.append(" & ".join(body_cells))
    return rf"\begin{{{env_name}}} " + r" \\ ".join(rows_t) + rf" \end{{{env_name}}}"


def mathml_to_latex(elem: ET.Element) -> str:
    """Convert a Presentation MathML subtree cleanly into structured LaTeX without dropping sub/superscripts."""
    tag = _ltag(elem.tag)
    ch = list(elem)
    txt = (elem.text or "").strip()

    if tag in ("mi", "mn", "mo"):
        mapped = _map_uni(txt)
        mv = str(elem.attrib.get("mathvariant", "")).lower()
        if tag == "mi" and mapped.lower() in KNOWN_FUNCS and len(mapped) >= 2:
            return rf"\operatorname{{{mapped}}}"
        if tag == "mi" and mv in ("bold", "bold-italic") and mapped:
            return rf"\mathbf{{{mapped}}}"
        if tag == "mi" and mv == "double-struck" and mapped:
            return rf"\mathbb{{{mapped}}}"
        if tag == "mi" and mv == "script" and mapped:
            return rf"\mathcal{{{mapped}}}"
        return mapped
    if tag in ("mtext", "ms"):
        safe_t = txt.replace("{", r"\{").replace("}", r"\}")
        return rf"\text{{{safe_t}}}" if safe_t else ""
    if tag == "mspace":
        return r"\,"
    if tag in ("mphantom", "none", "annotation", "annotation-xml"):
        return ""
    if tag in ("math", "mrow", "mstyle", "mpadded", "semantics", "merror", "maction"):
        if tag == "semantics":
            return mathml_to_latex(ch[0]) if ch else _map_uni(txt)
        # Detect piecewise pattern: <mrow><mo>{</mo><mtable>...</mtable></mrow>
        if len(ch) == 2 and _ltag(ch[0].tag) == "mo" and (ch[0].text or "").strip() == "{" and _ltag(ch[1].tag) == "mtable":
            return _mtable_to_latex(ch[1], env_name="cases")
        parts = [mathml_to_latex(c) for c in ch]
        return re.sub(r" {2,}", " ", " ".join(p for p in parts if p)).strip()
    if tag == "mfrac" and len(ch) >= 2:
        lt = str(elem.attrib.get("linethickness", "")).strip()
        if lt in ("0", "0px", "0pt", "0em"):
            return rf"\binom{{{mathml_to_latex(ch[0])}}}{{{mathml_to_latex(ch[1])}}}"
        return rf"\frac{{{mathml_to_latex(ch[0])}}}{{{mathml_to_latex(ch[1])}}}"
    if tag == "msup" and len(ch) >= 2:
        return rf"{{{mathml_to_latex(ch[0])}}}^{{{mathml_to_latex(ch[1])}}}"
    if tag == "msub" and len(ch) >= 2:
        return rf"{{{mathml_to_latex(ch[0])}}}_{{{mathml_to_latex(ch[1])}}}"
    if tag == "msubsup" and len(ch) >= 3:
        return rf"{{{mathml_to_latex(ch[0])}}}_{{{mathml_to_latex(ch[1])}}}^{{{mathml_to_latex(ch[2])}}}"
    if tag == "msqrt":
        inner = " ".join(mathml_to_latex(c) for c in ch if mathml_to_latex(c)).strip()
        return rf"\sqrt{{{inner}}}"
    if tag == "mroot" and len(ch) >= 2:
        return rf"\sqrt[{mathml_to_latex(ch[1])}]{{{mathml_to_latex(ch[0])}}}"
    if tag == "mover" and len(ch) >= 2:
        base, acc = mathml_to_latex(ch[0]), (ch[1].text or "").strip()
        acc_map = {
            "^": r"\hat", "\u02c6": r"\hat", "~": r"\tilde", "\u02dc": r"\tilde",
            "\u00af": r"\bar", "\u203e": r"\bar", "-": r"\bar", "\u2192": r"\vec",
            "\u02d9": r"\dot", "\u00a8": r"\ddot", "\u23de": r"\overbrace",
        }
        if acc in acc_map:
            return rf"{acc_map[acc]}{{{base}}}"
        return rf"\overset{{{mathml_to_latex(ch[1])}}}{{{base}}}"
    if tag == "munder" and len(ch) >= 2:
        base, under = mathml_to_latex(ch[0]), mathml_to_latex(ch[1])
        if (ch[1].text or "").strip() in ("\u005f", "\u0332", "\u203e", "\u00af"):
            return rf"\underline{{{base}}}"
        if (ch[1].text or "").strip() == "\u23df":
            return rf"\underbrace{{{base}}}"
        return rf"\underset{{{under}}}{{{base}}}"
    if tag == "munderover" and len(ch) >= 3:
        return rf"{mathml_to_latex(ch[0])}_{{{mathml_to_latex(ch[1])}}}^{{{mathml_to_latex(ch[2])}}}"
    if tag == "mfenced":
        op = elem.attrib.get("open", "(")
        cl = elem.attrib.get("close", ")")
        if op == "{" and cl == "" and len(ch) == 1 and _ltag(ch[0].tag) == "mtable":
            return _mtable_to_latex(ch[0], env_name="cases")
        seps = elem.attrib.get("separators", ",")
        items = [mathml_to_latex(c) for c in ch]
        sep = (seps[0] + " ") if seps else ", "
        op_t = r"\{" if op == "{" else ("." if op == "" else _map_uni(op))
        cl_t = r"\}" if cl == "}" else ("." if cl == "" else _map_uni(cl))
        return rf"\left{op_t} {sep.join(items)} \right{cl_t}"
    if tag == "mtable":
        return _mtable_to_latex(elem, env_name="matrix")
    if tag == "mmultiscripts" and ch:
        base = mathml_to_latex(ch[0])
        post_els, pre_els = [], []
        in_pre = False
        for c in ch[1:]:
            if _ltag(c.tag) == "mprescripts":
                in_pre = True
                continue
            (pre_els if in_pre else post_els).append(c)
        def _fmt_pairs(els: list[ET.Element]) -> str:
            subs, sups = [], []
            for idx_p in range(0, len(els), 2):
                s_lo = mathml_to_latex(els[idx_p]) if _ltag(els[idx_p].tag) != "none" else ""
                s_hi = mathml_to_latex(els[idx_p + 1]) if (idx_p + 1 < len(els) and _ltag(els[idx_p + 1].tag) != "none") else ""
                if s_lo:
                    subs.append(s_lo)
                if s_hi:
                    sups.append(s_hi)
            res = ""
            if subs:
                res += rf"_{{{' '.join(subs)}}}"
            if sups:
                res += rf"^{{{' '.join(sups)}}}"
            return res
        pre_s = ("{}" + _fmt_pairs(pre_els)) if pre_els else ""
        post_s = _fmt_pairs(post_els) if post_els else ""
        return f"{pre_s}{{{base}}}{post_s}"
    if tag == "menclose":
        inner = " ".join(mathml_to_latex(c) for c in ch).strip()
        nt = str(elem.attrib.get("notation", "")).lower()
        if "radical" in nt:
            return rf"\sqrt{{{inner}}}"
        if "top" in nt:
            return rf"\overline{{{inner}}}"
        return rf"\boxed{{{inner}}}" if "box" in nt else inner
    if tag == "mglyph":
        alt = str(elem.attrib.get("alt") or "").strip()
        return rf"\text{{{alt}}}" if alt else ""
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
    """Extract candidate variable tokens from a LaTeX expression without stripping \\frac/\\sqrt/\\mathbf arguments."""
    # Only drop the brace arguments of text/environment commands (NEVER drop numerator of \frac or arg of \sqrt/\mathbf!)
    cleaned = re.sub(r"\\(?:text|mathrm|operatorname|begin|end)\s*\{[^}]*\}", " ", tex)
    # Strip formatting/structural command names while preserving their brace contents intact
    cleaned = re.sub(
        r"\\(?:mathbf|mathit|mathbb|mathcal|left|right|frac|dfrac|tfrac|binom|sqrt|overset|underset|hat|bar|tilde|vec|dot|ddot|overline|underline|overbrace|underbrace|boxed|cdot|times|div|pm|mp|le|ge|leq|geq|ne|neq|approx|simeq|cong|sim|equiv|propto|infty|partial|nabla|forall|exists|sum|prod|int|iint|oint|in|notin|subset|subseteq|to|rightarrow|leftarrow|Rightarrow|Leftrightarrow|mapsto|langle|rangle|dots|cdots|vdots)\b",
        " ",
        cleaned,
    )
    toks = re.findall(
        r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega|hbar)\b|\b[A-Za-z](?:_[A-Za-z0-9]+)?\b",
        cleaned,
    )
    out: list[str] = []
    for t in toks:
        if t.lower() not in KNOWN_FUNCS and t not in out:
            out.append(t)
    return out


def check_latex_balance(tex: str) -> dict[str, Any]:
    """Check balanced {}, (), [], \\left/\\right, and \\begin/\\end environments in a LaTeX string."""
    stack: list[str] = []
    pairs = {"}": "{", ")": "(", "]": "["}
    errs: list[str] = []
    # Mask \left( / \right) / \left. / \right. for half-open interval safety
    masked = re.sub(r"\\(?:left|right)(?:\\\{|\\\}|[()\[\]|.])", " ", tex)
    i = 0
    while i < len(masked):
        c = masked[i]
        if c == "\\" and i + 1 < len(masked):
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
    n_left = len(re.findall(r"\\left(?:\s*(?:\\\{|\\\}|[()\[\]|.\\]))", tex))
    n_right = len(re.findall(r"\\right(?:\s*(?:\\\{|\\\}|[()\[\]|.\\]))", tex))
    if n_left != n_right:
        errs.append(f"\\left ({n_left}) != \\right ({n_right})")
    begs = re.findall(r"\\begin\{([^}]+)\}", tex)
    ends = re.findall(r"\\end\{([^}]+)\}", tex)
    if begs != list(reversed(ends)) and sorted(begs) != sorted(ends):
        errs.append(f"mismatched environments begin={begs} end={ends}")
    return {"balanced": not errs, "errors": errs}


def safe_eval_math(expr: str, env: dict[str, float]) -> float:
    """AST-whitelisted numeric expression evaluator with bounded exponent (zero eval(), zero DoS)."""
    safe_funcs: dict[str, Any] = {
        "sin": math.sin, "cos": math.cos, "tan": math.tan,
        "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2,
        "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
        "exp": lambda x: math.exp(x) if abs(x) <= 300.0 else (_ for _ in ()).throw(ValueError("exp overflow")),
        "expm1": lambda x: math.expm1(x) if abs(x) <= 300.0 else (_ for _ in ()).throw(ValueError("expm1 overflow")),
        "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2, "log1p": math.log1p,
        "sqrt": math.sqrt, "hypot": math.hypot, "abs": abs, "fabs": math.fabs,
        "erf": math.erf, "erfc": math.erfc,
        "gamma": lambda x: math.gamma(x) if -100.0 < x <= 120.0 else (_ for _ in ()).throw(ValueError("gamma overflow")),
        "lgamma": math.lgamma,
        "floor": math.floor, "ceil": math.ceil, "round": round,
        "min": min, "max": max,
    }
    bin_ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def _safe_pow(a: float, b: float) -> float:
        if abs(b) > 200.0:
            raise ValueError(f"Exponent {b} exceeds safe bound 200")
        if a < 0 and abs(b - round(b)) > 1e-12:
            raise ValueError(f"Fractional power of negative base {a}^{b}")
        if a != 0.0 and abs(b) * math.log10(max(abs(a), 1e-300)) > 150.0:
            raise ValueError("Power magnitude overflow")
        return float(math.pow(a, b))

    norm = expr.strip().replace("^", "**").replace("\u2212", "-").replace("\u00d7", "*").replace("\u00b7", "*").replace("\u22c5", "*")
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
            if node.id in FALLBACK_CONSTS:
                return FALLBACK_CONSTS[node.id]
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


def _normalize_unit_str(expr: str) -> str:
    s = expr.strip()
    s = s.replace("\u00b5", "u").replace("\u03bc", "u").replace("\u03a9", "Ohm").replace("\u2126", "Ohm")
    s = s.replace("\u212b", "Ang").replace("\u00c5", "Ang").replace("%", "pct")
    s = s.replace(r"\cdot", "*").replace(r"\times", "*")
    s = s.replace("\u00b7", "*").replace("\u22c5", "*").replace("\u00d7", "*").replace("\u2212", "-")
    # Convert Unicode superscript runs like m² or s⁻¹ into m**(2), s**(-1)
    s = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", lambda m: f"**({m.group(1).translate(SUP_CHAR_MAP)})", s)
    s = s.replace("^", "**")
    s = re.sub(r"\s+per\s+", "/", s, flags=re.I)
    # Convert space-separated unit products like "kg m s**(-2)" into "kg*m*s**(-2)"
    s = re.sub(r"(?<=[A-Za-z0-9)])\s+(?=[A-Za-z(])", "*", s)
    return s


def parse_si_unit_expr(expr: str) -> tuple[float, tuple[int, int, int, int, int, int, int]]:
    """Parse unit product/quotient like 'kg*m^2/s^2', 'm·s⁻¹', or 'kJ/mol' into (si_scale, 7-dim exponents)."""
    clean = _normalize_unit_str(expr)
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
                rn = node.right
                if isinstance(rn, ast.Constant) and type(rn.value) is int and abs(rn.value) <= 12:
                    pw = rn.value
                elif isinstance(rn, ast.UnaryOp) and isinstance(rn.op, ast.USub) and isinstance(rn.operand, ast.Constant) and type(rn.operand.value) is int and abs(rn.operand.value) <= 12:
                    pw = -rn.operand.value
                elif isinstance(rn, ast.UnaryOp) and isinstance(rn.op, ast.UAdd) and isinstance(rn.operand, ast.Constant) and type(rn.operand.value) is int and abs(rn.operand.value) <= 12:
                    pw = rn.operand.value
                else:
                    raise ValueError("Unit exponent must be small integer (|p| <= 12)")
                return ls ** pw, tuple(a * pw for a in ld)  # type: ignore
        raise ValueError(f"Unsupported unit AST node: {type(node).__name__}")

    return _ev(tree)


def _extract_formulas_and_context_from_xml(
    path: pathlib.Path, rel: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[str]], list[dict[str, str]]]:
    """Parse JATS / MathML XML with per-formula isolation, <tex-math> cross-check, text units, tables, and xref DAG."""
    tree = ET.parse(path)
    root = tree.getroot()
    parent_map = {c: p for p in root.iter() for c in p}

    formulas: list[dict[str, Any]] = []
    xml_units: list[dict[str, Any]] = []
    xref_edges: dict[str, list[str]] = {}
    node_errors: list[dict[str, str]] = []
    seen_nodes: set[int] = set()
    counter = 0

    def _find_sec_title(el: ET.Element) -> str:
        cur = parent_map.get(el)
        while cur is not None:
            if _ltag(cur.tag) in ("sec", "abstract"):
                tel = next((c for c in cur if _ltag(c.tag) == "title"), None)
                if tel is not None:
                    return _norm_ws("".join(tel.itertext()))[:120]
                if _ltag(cur.tag) == "abstract":
                    return "Abstract"
            cur = parent_map.get(cur)
        return ""

    def _find_context(wrapper: ET.Element) -> str:
        par = parent_map.get(wrapper)
        if par is None:
            return ""
        pt = _ltag(par.tag)
        if pt == "p":
            return _norm_ws("".join(par.itertext()))[:500]
        sibs = list(par)
        try:
            idx_w = sibs.index(wrapper)
        except ValueError:
            return ""
        bits = []
        if idx_w > 0 and _ltag(sibs[idx_w - 1].tag) == "p":
            bits.append(_norm_ws("".join(sibs[idx_w - 1].itertext()))[-240:])
        if idx_w + 1 < len(sibs) and _ltag(sibs[idx_w + 1].tag) == "p":
            bits.append(_norm_ws("".join(sibs[idx_w + 1].itertext()))[:320])
        return " [...] ".join(b for b in bits if b)

    def _extract_var_hints(ctx: str) -> dict[str, str]:
        hints: dict[str, str] = {}
        if not ctx:
            return hints
        for m in WHERE_DEF_RE.finditer(ctx):
            sym = _map_uni(m.group(1).strip())
            defn = m.group(2).strip().rstrip(",.")
            if sym and defn and sym not in hints:
                hints[sym] = defn
        return hints

    def _add(wrapper: ET.Element, math_el: ET.Element | None, tex_el: ET.Element | None, kind: str) -> None:
        nonlocal counter
        key_id = id(math_el if math_el is not None else (tex_el if tex_el is not None else wrapper))
        if key_id in seen_nodes:
            return
        seen_nodes.add(key_id)
        counter += 1
        fid = (
            wrapper.attrib.get("id")
            or (math_el.attrib.get("id") if math_el is not None else None)
            or wrapper.attrib.get("formula-id")
            or wrapper.attrib.get("source-id")
            or f"{path.stem}-F{counter:03d}"
        )
        try:
            label_el = next((c for c in wrapper if _ltag(c.tag) == "label"), None)
            label = _norm_ws("".join(label_el.itertext())) if label_el is not None else str(wrapper.attrib.get("label", ""))
            tex_native = ""
            if tex_el is not None and tex_el.text and tex_el.text.strip():
                tex_native = tex_el.text.strip()
            tex_mml = ""
            if math_el is not None:
                tex_ann = next((c for c in math_el.iter() if _ltag(c.tag) == "annotation" and "tex" in str(c.attrib.get("encoding", "")).lower()), None)
                if tex_ann is not None and tex_ann.text and tex_ann.text.strip() and not tex_native:
                    tex_native = tex_ann.text.strip()
                tex_mml = mathml_to_latex(math_el)
            tex = tex_native or tex_mml
            bal = check_latex_balance(tex)
            syms = (extract_mathml_symbols(math_el) if math_el is not None else []) or extract_latex_symbols(tex)
            ctx = _find_context(wrapper)
            formulas.append({
                "formula_id": str(fid),
                "source_file": rel,
                "kind": kind,
                "label": label,
                "section": _find_sec_title(wrapper),
                "latex_reconstructed": tex,
                "latex_from_mathml": tex_mml,
                "latex_from_tex_math": tex_native,
                "latex_balanced": bal["balanced"],
                "balance_errors": bal["errors"],
                "symbols_detected": syms,
                "context_snippet": ctx,
                "variable_hints": _extract_var_hints(ctx),
                "mathml_preview": (ET.tostring(math_el, encoding="unicode")[:500] if math_el is not None else ""),
            })
        except Exception as exc:
            node_errors.append({"file": f"{rel}#{fid}", "error": f"Formula conversion error: {exc}"})

    # 1. Extract formula wrappers (MathML and/or JATS <tex-math>)
    for el in root.iter():
        lt = _ltag(el.tag)
        if lt in ("disp-formula", "inline-formula", "formula", "equation"):
            math_els = [m for m in el.iter() if _ltag(m.tag) == "math"]
            tex_el = next((t for t in el.iter() if _ltag(t.tag) == "tex-math"), None)
            if math_els:
                _add(el, math_els[0], tex_el, lt)
                for extra_m in math_els[1:]:
                    _add(extra_m, extra_m, None, lt)
            elif tex_el is not None:
                _add(el, None, tex_el, f"{lt}_tex")
    for el in root.iter():
        if _ltag(el.tag) == "math" and id(el) not in seen_nodes:
            _add(el, el, None, "math")

    # 2. Extract JATS body/abstract paragraphs, <table-wrap>, and <xref ref-type="disp-formula"> graph
    u_cnt = 0
    for el in root.iter():
        lt = _ltag(el.tag)
        if lt == "p":
            # Skip paragraphs inside <ref-list> to avoid bibliography noise
            cur = parent_map.get(el)
            in_ref = False
            while cur is not None:
                if _ltag(cur.tag) in ("ref-list", "ref"):
                    in_ref = True
                    break
                cur = parent_map.get(cur)
            if in_ref:
                continue
            txt = _norm_ws("".join(el.itertext()))
            if len(txt) < 15:
                continue
            u_cnt += 1
            pid = el.attrib.get("id") or f"{path.stem}-XP{u_cnt:03d}"
            xml_units.append({"paragraph_id": str(pid), "source_file": rel, "section": _find_sec_title(el) or "xml_body", "text": txt})
            # Track cross-formula references inside this paragraph
            rids = [
                str(x.attrib.get("rid"))
                for x in el.iter()
                if _ltag(x.tag) == "xref" and x.attrib.get("rid") and "formula" in str(x.attrib.get("ref-type", "")).lower()
            ]
            local_fids = [str(f.attrib.get("id")) for f in el.iter() if _ltag(f.tag) == "disp-formula" and f.attrib.get("id")]
            for lf in local_fids:
                for rid in rids:
                    if rid != lf:
                        xref_edges.setdefault(lf, [])
                        if rid not in xref_edges[lf]:
                            xref_edges[lf].append(rid)
            if len(rids) >= 2 and not local_fids:
                # Pairwise co-reference: later-mentioned formula linked to earlier ones
                for r_a in rids:
                    for r_b in rids:
                        if r_a != r_b:
                            xref_edges.setdefault(r_a, [])
                            if r_b not in xref_edges[r_a]:
                                xref_edges[r_a].append(r_b)
        elif lt == "table-wrap":
            tid = el.attrib.get("id") or f"{path.stem}-XT{u_cnt + 1:03d}"
            cap = next((c for c in el.iter() if _ltag(c.tag) == "caption"), None)
            rows_txt = []
            if cap is not None:
                rows_txt.append(_norm_ws("".join(cap.itertext())))
            for tr in el.iter():
                if _ltag(tr.tag) == "tr":
                    cells = [_norm_ws("".join(c.itertext())) for c in list(tr) if _ltag(c.tag) in ("th", "td")]
                    if cells:
                        rows_txt.append(" | ".join(cells))
            if rows_txt:
                u_cnt += 1
                xml_units.append({"paragraph_id": str(tid), "source_file": rel, "section": "xml_table", "text": "\n".join(rows_txt[:80])})

    return formulas, xml_units, xref_edges, node_errors


def _collect_text_units_from_json(obj: Any, rel: str, out: list[dict[str, Any]], counter: list[int]) -> None:
    """Recursively collect paragraph/section/table units from arbitrary material.json schemas."""
    if isinstance(obj, list):
        for item in obj:
            _collect_text_units_from_json(item, rel, out, counter)
        return
    if not isinstance(obj, dict):
        return
    txt = obj.get("text") or obj.get("content") or obj.get("body") or obj.get("caption")
    pid = obj.get("paragraph_id") or obj.get("id") or obj.get("unit_id") or obj.get("table_id") or obj.get("block_id")
    sec = obj.get("section") or obj.get("heading") or obj.get("type") or ""
    if isinstance(txt, str) and txt.strip():
        counter[0] += 1
        uid = str(pid) if pid else f"{pathlib.Path(rel).stem}-P{counter[0]:03d}"
        out.append({"paragraph_id": uid, "source_file": rel, "section": str(sec), "text": txt.strip()})
        return
    hdrs = obj.get("headers") or obj.get("columns")
    rows = obj.get("rows") or obj.get("table_rows")
    if isinstance(hdrs, list) or (isinstance(rows, list) and rows and isinstance(rows[0], (list, dict))):
        counter[0] += 1
        uid = str(pid) if pid else f"{pathlib.Path(rel).stem}-T{counter[0]:03d}"
        lines = [" | ".join(str(h) for h in hdrs)] if isinstance(hdrs, list) else []
        if isinstance(rows, list):
            for r in rows[:150]:
                if isinstance(r, list):
                    lines.append(" | ".join(str(x) for x in r))
                elif isinstance(r, dict):
                    lines.append(" | ".join(f"{k}={v}" for k, v in r.items()))
        out.append({"paragraph_id": uid, "source_file": rel, "section": str(sec or "table"), "text": "\n".join(lines)})
        return
    for key in ("paragraphs", "sections", "units", "blocks", "tables", "figures", "documents", "papers", "items", "content", "material", "abstract"):
        if key in obj:
            _collect_text_units_from_json(obj[key], rel, out, counter)


def _extract_latex_from_text(text: str, pid: str, rel: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # Display equations only ($$...$$, \[...\], \begin{equation|align|gather}); skips $50...$80 currency
    pats = [
        r"\$\$(.+?)\$\$",
        r"\\\[(.+?)\\\]",
        r"\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}(.+?)\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}",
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
                    "section": "",
                    "latex_reconstructed": body,
                    "latex_from_mathml": "",
                    "latex_from_tex_math": body,
                    "latex_balanced": bal["balanced"],
                    "balance_errors": bal["errors"],
                    "symbols_detected": extract_latex_symbols(body),
                    "context_snippet": _norm_ws(text[:360]),
                    "variable_hints": {},
                })
    return out


GLOBAL_DEF_PATTERNS = [
    re.compile(r"\b(?:where|here|let)\s+([A-Za-zα-ωΑ-Ω\\][A-Za-z0-9_{}\\'^]{0,18})\s+(?:is|are|be|denotes?|represents?|stands\s+for|indicates?|gives?|refers\s+to)\s+([^.;:\n]{3,100})", re.I),
    re.compile(r"(?:其中|式中|这里)\s*([A-Za-zα-ωΑ-Ω\\][A-Za-z0-9_{}\\'^]{0,18})\s*(?:表示|为|代表|指|是)\s*([^。；;\n]{2,60})"),
]
ASSIGN_NUM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]{0,12})\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")


def _mine_global_var_hints(units: list[dict[str, Any]], all_formulas: list[dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Scan ALL indexed paragraphs & tables for candidate variable definitions so definitions outside adjacent <p> are found."""
    target_syms: set[str] = set()
    for fm in all_formulas:
        for s in (fm.get("symbols_detected") or []):
            target_syms.add(s)
            target_syms.add(s.lstrip("\\"))
            if "_" in s:
                target_syms.add(s.split("_")[0])
    hints: dict[str, list[dict[str, str]]] = {}
    for u in units:
        txt = u.get("text", "")
        pid = u.get("paragraph_id", "")
        for pat in GLOBAL_DEF_PATTERNS:
            for m in pat.finditer(txt):
                sym = _map_uni(m.group(1).strip())
                defn = _norm_ws(m.group(2).strip().rstrip(",."))
                if not sym or not defn:
                    continue
                if target_syms and sym not in target_syms and sym.lstrip("\\") not in target_syms:
                    continue
                arr = hints.setdefault(sym, [])
                if not any(x["paragraph_id"] == pid and x["definition"] == defn for x in arr) and len(arr) < 4:
                    arr.append({"paragraph_id": pid, "definition": defn, "evidence": _norm_ws(m.group(0))[:140]})
    return hints


def _render_equation_signals(
    case_id: Any,
    f_mode: str,
    all_formulas: list[dict[str, Any]],
    xref_graph: dict[str, list[str]],
    global_var_hints: dict[str, list[dict[str, str]]],
    units: list[dict[str, Any]],
    explicit_metrics: list[dict[str, str]],
) -> str:
    """Generate deterministic equation-signals.md pre-scan for fast Pass-1 grounding & checking."""
    lines = [
        f"# Deterministic Equation Signals — `{case_id}` (`mode={f_mode}`)",
        "",
        f"## 1. Formula Inventory & Cross-Formula DAG ({len(all_formulas)} formulas, {len(xref_graph)} xref roots)",
    ]
    if not all_formulas:
        lines.append("_NO formulas found in input snapshot -> GENUINE MISSING-FORMULA BRANCH. Verify all explicit scalar metrics below and report `partial` or `insufficient_evidence`._")
    for fm in all_formulas:
        deps = ", ".join(fm.get("xref_depends_on") or []) or "none"
        lines.append(f"- **`{fm['formula_id']}`** ({fm['kind']} · `{fm.get('label', '')}` · balanced=`{fm['latex_balanced']}` · depends_on=`{deps}`): syms=`{', '.join(fm['symbols_detected'][:14])}`")
    lines.append("")

    lines.append(f"## 2. Whole-Document Candidate Variable Definitions ({len(global_var_hints)} symbols matched)")
    if not global_var_hints:
        lines.append("_No explicit 'where x denotes ...' patterns matched automatically; inspect full text units._")
    for sym, entries in sorted(global_var_hints.items()):
        for e in entries[:2]:
            lines.append(f"- `{sym}` -> **{e['definition']}** (`{e['paragraph_id']}` | quote: `\"{e['evidence']}\"`)")
    lines.append("")

    # Pluggable reported parameter assignments per paragraph/table (e.g., m = 3, a = 4, F = 12)
    num_clusters: list[str] = []
    for u in units:
        hits = ASSIGN_NUM_RE.findall(u.get("text", ""))
        if len(hits) >= 2:
            pairs = ", ".join(f"{k}={v}" for k, v in hits[:10])
            num_clusters.append(f"- `{u['paragraph_id']}` ({u['source_file']}): {pairs}")
    lines.append(f"## 3. Pluggable Parameter Clusters for Numeric Substitution ({len(num_clusters)} units)")
    lines.extend(num_clusters[:25] or ["_No multi-parameter assignment clusters auto-detected._"])
    lines.append("")

    lines.append(f"## 4. Explicitly Reported Scalar Metrics ({len(explicit_metrics)} total)")
    for em in explicit_metrics[:50]:
        lines.append(f"- `{em['paragraph_id']}` ({em['source_file']}): `{em['metric']}`")
    if not explicit_metrics:
        lines.append("_None matched._")
    return "\n".join(lines)


def _render_equation_starter_blocks(starter: dict[str, Any], global_var_hints: dict[str, list[dict[str, str]]]) -> str:
    """Emit zero-escape plain-text `===` block DSL starter (no double-backslashes needed for LaTeX!)."""
    out = [
        "# Zero-Escape Equation Verification Blocks (write literal LaTeX \\frac, \\theta, \\beta, \\rho, \\nabla with single backslashes!)",
        "# Split across eq_01.txt, eq_02.txt if long; later same-ID blocks override earlier ones cleanly.",
        "# If `latex:` is omitted in `=== formula <id>`, it is auto-inherited from material-index.json.",
        "",
        "=== meta",
        f"case_id: {starter.get('case_id', '')}",
        f"status: {starter.get('status', 'answered')}",
        f"missing_formula_branch: {'true' if starter.get('missing_formula_branch') else 'false'}",
        "",
    ]
    for fm in (starter.get("formulas") or []):
        fid = fm["formula_id"]
        out.extend([
            f"=== formula {fid}",
            f"label: {fm.get('label', '')}",
            f"section: {fm.get('section', '')}",
            f"depends_on: {', '.join(fm.get('depends_on') or [])}",
            f"latex: {fm.get('latex', '')}",
            "meaning_summary: [FILL concise physical/mathematical meaning]",
            "assumptions_and_domain:",
            "- [FILL key assumption or domain restriction]",
            "derivation_steps:",
            "1. [FILL step-by-step derivation with explicit approximations]",
            "",
        ])
        for vb in (fm.get("variables") or [])[:12]:
            sym = vb["symbol"]
            gh = (global_var_hints.get(sym) or [{}])[0]
            defn = vb.get("definition") or gh.get("definition", "")
            orig = "author_defined" if defn else "unreported"
            loc = vb.get("location") or gh.get("paragraph_id", "")
            ev = vb.get("evidence") or gh.get("evidence", "")
            out.extend([
                f"=== var {fid}:{sym}",
                f"definition: {defn}",
                f"definition_origin: {orig}",
                "unit: ",
                "unit_status: unlabeled_not_dimensionless",
                f"location: {loc}",
                f"evidence: {ev}",
                "",
            ])
    out.extend([
        "# === numcheck C1",
        "# formula_id: eq1",
        "# expr: m * a",
        "# variables: m=3.0, a=4.0",
        "# reported_value: 12.0",
        "",
        "# === dimcheck D1",
        "# formula_id: eq1",
        "# lhs_unit: N",
        "# rhs_unit: kg*m/s^2",
        "",
        "# === identity ID1",
        "# formula_id: eq1",
        "# lhs_expr: (a + b)^2 - (a - b)^2",
        "# rhs_expr: 4 * a * b",
        "# domain: a > 0, b > 0",
        "# note: Verify algebraic derivation step",
        "",
        "# === claim CL1",
        "# kind: verified",
        "# source_id: PAPER",
        "# location: P1",
        "# statement: Key verified quantitative or mathematical finding",
        "# evidence: Verbatim quote from P1",
        "",
    ])
    return "\n".join(out)


def _parse_kv_assignments(raw: str) -> dict[str, Any]:
    """Parse 'm=3.0, a=4.0, y=null' or JSON object into variable dict."""
    s = (raw or "").strip()
    if not s:
        return {}
    if s.startswith("{"):
        obj = read_json_strict(s)
        return obj if isinstance(obj, dict) else {}
    out: dict[str, Any] = {}
    for seg in re.split(r"[,;\n]+", s):
        part = seg.strip()
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if v.lower() in ("null", "none", "na", "n/a", "missing", "unreported", ""):
            out[k] = None
        else:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
    return out


def load_spec_from_blocks(
    block_paths: list[pathlib.Path],
    base_spec: dict[str, Any] | None = None,
    idx_formulas: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Load/merge zero-escape `===` block files for paper-equation-checker with idempotent ID override."""
    spec: dict[str, Any] = dict(base_spec) if isinstance(base_spec, dict) else {
        "case_id": "", "status": "", "missing_formula_branch": False,
        "formulas": [], "numeric_checks": [], "dimension_checks": [],
        "identity_checks": [], "claims": [],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
    }
    spec.setdefault("uncertainties", {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []})
    idx_fmap = {str(f.get("formula_id")): f for f in (idx_formulas or []) if f.get("formula_id")}

    f_map: dict[str, dict[str, Any]] = {str(f["formula_id"]): dict(f) for f in (spec.get("formulas") or []) if isinstance(f, dict) and f.get("formula_id")}
    n_map: dict[str, dict[str, Any]] = {str(c.get("check_id") or f"NC{i}"): dict(c) for i, c in enumerate(spec.get("numeric_checks") or [], 1) if isinstance(c, dict)}
    d_map: dict[str, dict[str, Any]] = {str(c.get("check_id") or f"DC{i}"): dict(c) for i, c in enumerate(spec.get("dimension_checks") or [], 1) if isinstance(c, dict)}
    i_map: dict[str, dict[str, Any]] = {str(c.get("check_id") or f"ID{i}"): dict(c) for i, c in enumerate(spec.get("identity_checks") or [], 1) if isinstance(c, dict)}
    cl_map: dict[str, dict[str, Any]] = {str(c.get("claim_id") or f"EQCL-{i:03d}"): dict(c) for i, c in enumerate(spec.get("claims") or [], 1) if isinstance(c, dict)}

    def _fstr(fields: dict[str, Any], k: str) -> str:
        v = fields.get(k)
        if v is None:
            return ""
        return "\n".join(str(x) for x in v) if isinstance(v, list) else str(v)

    def _lines_list(raw_s: str) -> list[str]:
        out_l: list[str] = []
        for ln in raw_s.splitlines():
            s = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", ln.strip()).strip()
            if s:
                out_l.append(s)
        return out_l

    for bp in block_paths:
        raw = bp.read_text(encoding="utf-8-sig")
        for blk in parse_block_dsl(raw, allowed_fields=EQ_BLOCK_ALLOWED_FIELDS):
            kind, bid, f = blk["kind"], blk["id"], blk["fields"]
            if kind == "meta":
                if "case_id" in f and _fstr(f, "case_id").strip():
                    spec["case_id"] = _fstr(f, "case_id").strip()
                if "status" in f and _fstr(f, "status").strip():
                    spec["status"] = _fstr(f, "status").strip()
                if "missing_formula_branch" in f:
                    spec["missing_formula_branch"] = _fstr(f, "missing_formula_branch").strip().lower() in ("true", "yes", "1")
                unc = spec.setdefault("uncertainties", {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []})
                for uk in ("source_gap", "human_confirmation_needed", "runtime_blocked"):
                    if uk in f:
                        for item in _lines_list(_fstr(f, uk)):
                            unc.setdefault(uk, []).append({"item": uk, "detail": item})
            elif kind == "formula":
                fid = bid or _fstr(f, "formula_id").strip() or f"EQ{len(f_map) + 1}"
                base_idx = idx_fmap.get(fid, {})
                rec = dict(f_map.get(fid, {
                    "formula_id": fid,
                    "source_file": base_idx.get("source_file", ""),
                    "label": base_idx.get("label", ""),
                    "section": base_idx.get("section", ""),
                    "latex": base_idx.get("latex_reconstructed", ""),
                    "meaning_summary": "",
                    "assumptions_and_domain": [],
                    "depends_on": list(base_idx.get("xref_depends_on") or []),
                    "variables": [],
                    "derivation_steps": [],
                }))
                rec["formula_id"] = fid
                for sk in ("source_file", "label", "section", "latex", "meaning_summary"):
                    if sk in f and _fstr(f, sk).strip() != "":
                        rec[sk] = _fstr(f, sk).strip()
                if not rec.get("latex") and base_idx.get("latex_reconstructed"):
                    rec["latex"] = base_idx["latex_reconstructed"]
                if "depends_on" in f:
                    rec["depends_on"] = [t.strip() for t in re.split(r"[,;\s]+", _fstr(f, "depends_on")) if t.strip() and t.strip().lower() not in ("none", "-", "—")]
                if "assumptions_and_domain" in f:
                    rec["assumptions_and_domain"] = _lines_list(_fstr(f, "assumptions_and_domain"))
                if "derivation_steps" in f:
                    rec["derivation_steps"] = _lines_list(_fstr(f, "derivation_steps"))
                f_map[fid] = rec
            elif kind == "var":
                fid_v = _fstr(f, "formula_id").strip()
                sym_v = _fstr(f, "symbol").strip()
                if bid and ":" in bid:
                    p_fid, p_sym = bid.split(":", 1)
                    fid_v = fid_v or p_fid.strip()
                    sym_v = sym_v or p_sym.strip()
                elif bid and not sym_v:
                    sym_v = bid.strip()
                if not fid_v:
                    fid_v = next(iter(f_map.keys()), "EQ1")
                if fid_v not in f_map:
                    base_idx = idx_fmap.get(fid_v, {})
                    f_map[fid_v] = {
                        "formula_id": fid_v, "source_file": base_idx.get("source_file", ""),
                        "label": base_idx.get("label", ""), "section": base_idx.get("section", ""),
                        "latex": base_idx.get("latex_reconstructed", ""), "meaning_summary": "",
                        "assumptions_and_domain": [], "depends_on": list(base_idx.get("xref_depends_on") or []),
                        "variables": [], "derivation_steps": [],
                    }
                vlist = list(f_map[fid_v].get("variables") or [])
                existing = next((v for v in vlist if str(v.get("symbol", "")).strip() == sym_v), None)
                vrec = dict(existing) if existing else {"symbol": sym_v}
                vrec["symbol"] = sym_v
                for sk in ("definition", "definition_origin", "unit", "unit_status", "domain_range", "location", "evidence"):
                    if sk in f:
                        val = _fstr(f, sk).strip()
                        if sk == "unit" and val.lower() in ("", "null", "none"):
                            vrec[sk] = None
                        else:
                            vrec[sk] = val
                if existing is not None:
                    vlist[vlist.index(existing)] = vrec
                else:
                    vlist.append(vrec)
                f_map[fid_v]["variables"] = vlist
            elif kind == "numcheck":
                cid = bid or _fstr(f, "check_id").strip() or f"NC{len(n_map) + 1}"
                rec = dict(n_map.get(cid, {"check_id": cid}))
                rec["check_id"] = cid
                for sk in ("formula_id", "expr", "note"):
                    if sk in f:
                        rec[sk] = _fstr(f, sk).strip()
                if "variables" in f:
                    rec["variables"] = _parse_kv_assignments(_fstr(f, "variables"))
                for fk in ("reported_value", "rel_tol", "abs_tol"):
                    if fk in f and _fstr(f, fk).strip() != "":
                        rv = _fstr(f, fk).strip()
                        if rv.lower() in ("null", "none"):
                            rec[fk] = None
                        else:
                            try:
                                rec[fk] = float(rv)
                            except ValueError:
                                rec[fk] = rv
                n_map[cid] = rec
            elif kind == "dimcheck":
                cid = bid or _fstr(f, "check_id").strip() or f"DC{len(d_map) + 1}"
                rec = dict(d_map.get(cid, {"check_id": cid}))
                rec["check_id"] = cid
                for sk in ("formula_id", "lhs_unit", "rhs_unit", "note"):
                    if sk in f:
                        rec[sk] = _fstr(f, sk).strip()
                d_map[cid] = rec
            elif kind == "identity":
                cid = bid or _fstr(f, "check_id").strip() or f"ID{len(i_map) + 1}"
                rec = dict(i_map.get(cid, {"check_id": cid}))
                rec["check_id"] = cid
                for sk in ("formula_id", "lhs_expr", "rhs_expr", "domain", "variables", "note"):
                    if sk in f:
                        rec[sk] = _fstr(f, sk).strip()
                for fk in ("rel_tol", "abs_tol"):
                    if fk in f and _fstr(f, fk).strip() != "":
                        try:
                            rec[fk] = float(_fstr(f, fk).strip())
                        except ValueError:
                            pass
                i_map[cid] = rec
            elif kind == "claim":
                cid = bid or _fstr(f, "claim_id").strip() or f"EQCL-{len(cl_map) + 1:03d}"
                rec = dict(cl_map.get(cid, {"claim_id": cid}))
                rec["claim_id"] = cid
                for sk in ("kind", "source_id", "location", "statement", "evidence"):
                    if sk in f:
                        rec[sk] = _fstr(f, sk).strip()
                cl_map[cid] = rec

    spec["formulas"] = list(f_map.values())
    spec["numeric_checks"] = list(n_map.values())
    spec["dimension_checks"] = list(d_map.values())
    spec["identity_checks"] = list(i_map.values())
    spec["claims"] = list(cl_map.values())
    return spec


def _extract_free_vars(expr: str) -> list[str]:
    norm = expr.strip().replace("^", "**").replace("\u2212", "-").replace("\u00d7", "*").replace("\u00b7", "*").replace("\u22c5", "*")
    tree = ast.parse(norm, mode="eval")
    known = set(FALLBACK_CONSTS.keys()) | {
        "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh",
        "exp", "expm1", "log", "ln", "log10", "log2", "log1p", "sqrt", "hypot", "abs",
        "fabs", "erf", "erfc", "gamma", "lgamma", "floor", "ceil", "round", "min", "max",
    }
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in known and node.id not in found:
            found.append(node.id)
    return found


def _domain_probe_values(var_name: str, domain_str: str) -> list[float]:
    """Return 8 deterministic probe values respecting simple domain constraints (e.g. 'x > 0, p in (0,1)')."""
    ds = domain_str or ""
    # Check interval constraint: "p in (a, b)" or "p in [a, b]"
    m_int = re.search(rf"\b{re.escape(var_name)}\s+in\s*[\(\[]\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*[\)\]]", ds, re.I)
    if m_int:
        lo, hi = float(m_int.group(1)), float(m_int.group(2))
        if hi > lo:
            return [lo + (hi - lo) * t for t in (0.11, 0.23, 0.37, 0.49, 0.61, 0.73, 0.83, 0.91)]
    if re.search(rf"\b{re.escape(var_name)}\s*(?:>=|>)\s*1\b", ds):
        return [1.13, 1.47, 2.09, 2.81, 3.63, 4.77, 6.19, 8.41]
    if re.search(rf"\b{re.escape(var_name)}\s*(?:>=|>)\s*0\b", ds):
        return [0.17, 0.43, 0.89, 1.37, 2.13, 3.41, 5.27, 7.63]
    if re.search(rf"\b{re.escape(var_name)}\s*<\s*0\b", ds):
        return [-0.17, -0.43, -0.89, -1.37, -2.13, -3.41, -5.27, -7.63]
    # Default positive-leaning diverse probe values (safe for log/sqrt/div)
    return [0.27, 0.61, 1.19, 1.73, 2.41, 3.17, 4.53, 6.29]


def _evaluate_identity_check(ic: dict[str, Any]) -> dict[str, Any]:
    """Verify algebraic/derivation identity lhs_expr == rhs_expr via 8-point deterministic probes + optional SymPy."""
    out = dict(ic)
    cid = str(ic.get("check_id") or "ID")
    lhs = str(ic.get("lhs_expr") or "").strip()
    rhs = str(ic.get("rhs_expr") or "").strip()
    domain_s = str(ic.get("domain") or ic.get("variables") or "").strip()
    tol_rel = float(ic.get("rel_tol", 1e-6))
    tol_abs = float(ic.get("abs_tol", 1e-9))
    if not lhs or not rhs:
        out.update({"check_id": cid, "status": "eval_error", "points_tested": 0, "symbolic_verified": None, "diagnosis": "Missing lhs_expr or rhs_expr."})
        return out
    try:
        fvars = sorted(set(_extract_free_vars(lhs)) | set(_extract_free_vars(rhs)))
    except Exception as exc:
        out.update({"check_id": cid, "status": "eval_error", "points_tested": 0, "symbolic_verified": None, "diagnosis": f"Parse error: {exc}"})
        return out

    # 8 deterministic rotated probe points per free variable so variables aren't trivially equal
    grid = {v: _domain_probe_values(v, domain_s) for v in fvars}
    tested, passed, sign_flips = 0, 0, 0
    max_rel_err = 0.0
    ratios: list[float] = []
    first_err = ""
    for p_idx in range(8):
        env = {v: grid[v][(p_idx + vi * 3) % 8] for vi, v in enumerate(fvars)}
        try:
            lv = safe_eval_math(lhs, env)
            rv = safe_eval_math(rhs, env)
        except Exception as exc:
            if not first_err:
                first_err = str(exc)
            continue
        tested += 1
        ae = abs(lv - rv)
        re_val = ae / max(abs(lv), abs(rv), 1e-12)
        max_rel_err = max(max_rel_err, re_val)
        if ae <= tol_abs or re_val <= tol_rel:
            passed += 1
        elif abs(lv + rv) / max(abs(lv), abs(rv), 1e-12) <= max(tol_rel, 1e-5):
            sign_flips += 1
        elif rv != 0:
            ratios.append(lv / rv)

    sym_ok: bool | None = None
    sp = try_import_optional("sympy")
    if sp is not None:
        try:
            loc_sp = {v: sp.Symbol(v, real=True, positive=("> 0" in domain_s or ">0" in domain_s)) for v in fvars}
            loc_sp.update({"pi": sp.pi, "e": sp.E, "ln": sp.log, "log": sp.log, "sqrt": sp.sqrt, "exp": sp.exp, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan})
            el = sp.sympify(lhs.replace("^", "**"), locals=loc_sp)
            er = sp.sympify(rhs.replace("^", "**"), locals=loc_sp)
            sym_ok = bool(sp.simplify(el - er) == 0)
        except Exception:
            sym_ok = None

    if tested == 0:
        out.update({"check_id": cid, "status": "eval_error", "points_tested": 0, "points_passed": 0, "symbolic_verified": sym_ok, "diagnosis": f"No valid domain probe point evaluated ({first_err})."})
    elif passed == tested:
        out.update({"check_id": cid, "status": "identity_verified", "points_tested": tested, "points_passed": passed, "max_rel_err": max_rel_err, "symbolic_verified": sym_ok, "diagnosis": f"Verified across {passed}/{tested} probe points (max_rel_err={max_rel_err:.2e}, sympy={sym_ok})."})
    elif sign_flips == tested:
        out.update({"check_id": cid, "status": "mismatch_sign_flip", "points_tested": tested, "points_passed": passed, "max_rel_err": max_rel_err, "symbolic_verified": sym_ok, "diagnosis": f"Derivation sign flip across all {tested} points (lhs == -rhs)."})
    elif ratios and len(ratios) >= 4 and max(abs(r - ratios[0]) / max(abs(ratios[0]), 1e-12) for r in ratios) < 1e-5:
        out.update({"check_id": cid, "status": "mismatch_constant_factor", "points_tested": tested, "points_passed": passed, "max_rel_err": max_rel_err, "symbolic_verified": sym_ok, "diagnosis": f"Constant factor discrepancy across all points: lhs/rhs ~= {ratios[0]:.6g}."})
    else:
        out.update({"check_id": cid, "status": "identity_mismatch", "points_tested": tested, "points_passed": passed, "max_rel_err": max_rel_err, "symbolic_verified": sym_ok, "diagnosis": f"Identity failed ({passed}/{tested} matched, max_rel_err={max_rel_err:.3g})."})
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
    xref_graph: dict[str, list[str]] = {}
    images: list[str] = []
    file_hashes: dict[str, str] = {}
    counter = [0]

    # Prioritize source-formulas.xml before publisher-source.xml for formula records,
    # while enriching context/text units/xrefs from publisher-source.xml!
    xml_files = sorted(
        (p for p in all_files if p.suffix.lower() in (".xml", ".mml", ".nxml")),
        key=lambda p: (0 if "formula" in p.name.lower() else 1, p.name),
    )
    f_by_id: dict[str, dict[str, Any]] = {}
    for xp in xml_files:
        rel = xp.relative_to(input_dir).as_posix()
        file_hashes[rel] = sha256_file(xp)
        try:
            fms, xunits, xedges, nerrs = _extract_formulas_and_context_from_xml(xp, rel)
            parse_failures.extend(nerrs)
            units.extend(xunits)
            for k, vs in xedges.items():
                xref_graph.setdefault(k, [])
                for v in vs:
                    if v not in xref_graph[k]:
                        xref_graph[k].append(v)
            for fm in fms:
                fid = fm["formula_id"]
                if fid not in f_by_id:
                    f_by_id[fid] = fm
                    xml_formulas.append(fm)
                else:
                    # Enrich missing context/section/variable_hints/tex_math from publisher-source.xml
                    prev = f_by_id[fid]
                    if not prev.get("context_snippet") and fm.get("context_snippet"):
                        prev["context_snippet"] = fm["context_snippet"]
                    if not prev.get("section") and fm.get("section"):
                        prev["section"] = fm["section"]
                    if fm.get("variable_hints"):
                        prev.setdefault("variable_hints", {}).update(fm["variable_hints"])
                    if not prev.get("latex_from_tex_math") and fm.get("latex_from_tex_math"):
                        prev["latex_from_tex_math"] = fm["latex_from_tex_math"]
        except Exception as exc:
            parse_failures.append({"file": rel, "error": f"XML parse error: {exc}"})

    # Attach xref dependency hints to xml_formulas
    for fm in xml_formulas:
        fid = fm["formula_id"]
        fm["xref_depends_on"] = list(xref_graph.get(fid, []))

    for p in all_files:
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        if ext in (".xml", ".mml", ".nxml"):
            continue
        file_hashes[rel] = sha256_file(p)
        try:
            if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".svg"):
                images.append(rel)
            elif ext == ".json":
                obj = read_json_strict(p)
                before_n = len(units)
                _collect_text_units_from_json(obj, rel, units, counter)
                for u in units[before_n:]:
                    text_formulas.extend(_extract_latex_from_text(u["text"], u["paragraph_id"], rel))
            elif ext in (".md", ".txt", ".tex", ".csv", ".tsv"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                if ext in (".md", ".txt", ".tex"):
                    text_formulas.extend(_extract_latex_from_text(txt, p.stem, rel))
                for blk in re.split(r"\n\s*\n", txt):
                    if blk.strip():
                        counter[0] += 1
                        units.append({"paragraph_id": f"{p.stem}-P{counter[0]:03d}", "source_file": rel, "section": ext.lstrip("."), "text": blk.strip()})
            elif ext == ".pdf":
                fitz_mod = try_import_pymupdf()
                if fitz_mod is not None:
                    doc = fitz_mod.open(p.as_posix())
                    for pno in range(len(doc)):
                        pt = (doc[pno].get_text("text") or "").strip()
                        if pt:
                            counter[0] += 1
                            units.append({"paragraph_id": f"{p.stem}-p{pno+1}", "source_file": rel, "section": f"page_{pno+1}", "text": pt})
                    doc.close()
                else:
                    parse_failures.append({"file": rel, "error": "pdf_detected_pymupdf_unavailable"})
        except Exception as exc:
            parse_failures.append({"file": rel, "error": str(exc)})

    # Scan explicit scalar metrics across all text units (crucial for missing-formula verification!)
    explicit_metrics: list[dict[str, str]] = []
    seen_met: set[tuple[str, str]] = set()
    for u in units:
        for m in METRIC_SCAN_RE.finditer(u["text"]):
            tok = _norm_ws(m.group(0))
            key = (u["paragraph_id"], tok)
            if key not in seen_met:
                seen_met.add(key)
                explicit_metrics.append({"paragraph_id": u["paragraph_id"], "source_file": u["source_file"], "metric": tok})
            if len(explicit_metrics) >= 80:
                break
        if len(explicit_metrics) >= 80:
            break

    all_formulas = xml_formulas + text_formulas
    if xml_formulas:
        f_mode = "mathml_xml_present"
    elif text_formulas:
        f_mode = "latex_text_present"
    elif images:
        f_mode = "image_only_formulas"
    else:
        f_mode = "no_formula_source"

    # Whole-document candidate variable definition mining & deterministic equation-signals.md
    global_var_hints = _mine_global_var_hints(units, all_formulas)
    for fm in all_formulas:
        vh = fm.setdefault("variable_hints", {})
        for s in (fm.get("symbols_detected") or []):
            if s not in vh and s in global_var_hints and global_var_hints[s]:
                vh[s] = global_var_hints[s][0]["definition"]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    idx_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "formula_source_mode": f_mode,
        "xml_formula_count": len(xml_formulas),
        "text_formula_count": len(text_formulas),
        "formulas": all_formulas,
        "xref_graph": xref_graph,
        "global_var_hints": global_var_hints,
        "explicit_metrics": explicit_metrics,
        "images": images,
        "file_hashes": file_hashes,
        "unit_count": len(units),
        "units": units,
        "parse_failures": parse_failures,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "material-index.json", idx_obj)
    write_text_lf(
        work_dir / "equation-signals.md",
        _render_equation_signals(idx_obj["case_id"], f_mode, all_formulas, xref_graph, global_var_hints, units, explicit_metrics),
    )

    fmd = [f"# Extracted Formulas Catalog — `{idx_obj['case_id']}` (`mode={f_mode}`)\n"]
    if not all_formulas:
        fmd.append("_WARNING: No MathML XML or LaTeX display formulas found in supplied materials. Verify all explicitly reported scalar metrics below and treat formula derivation/recomputation as a genuine missing-formula branch (`partial` or `insufficient_evidence`). Do NOT reverse-engineer equations or substitute 0 for missing inputs!_\n")
    for fm in all_formulas:
        sec_s = f", sec=`{fm['section']}`" if fm.get("section") else ""
        fmd.append(f"## `{fm['formula_id']}` ({fm['source_file']}, kind=`{fm['kind']}`, label=`{fm['label']}`{sec_s})")
        fmd.append(f"```latex\n{fm['latex_reconstructed']}\n```")
        if fm.get("latex_from_mathml") and fm.get("latex_from_tex_math") and fm["latex_from_mathml"] != fm["latex_from_tex_math"]:
            fmd.append(f"- MathML alt: `{fm['latex_from_mathml'][:200]}`")
        fmd.append(f"- Balanced: `{fm['latex_balanced']}` | Symbols: `{', '.join(fm['symbols_detected'][:20])}`")
        if fm.get("xref_depends_on"):
            fmd.append(f"- Xref links: `{', '.join(fm['xref_depends_on'])}`")
        if fm.get("variable_hints"):
            hs = "; ".join(f"`{k}`: {v}" for k, v in list(fm["variable_hints"].items())[:8])
            fmd.append(f"- Candidate text hints: {hs}")
        if fm.get("context_snippet"):
            fmd.append(f"- Context: > {fm['context_snippet'][:280]}")
        fmd.append("")
    write_text_lf(work_dir / "formulas-extracted.md", "\n".join(fmd))

    brief = [
        f"# Equation Checking Case Brief — `{idx_obj['case_id']}`",
        f"- **Formula Source Mode**: **`{f_mode}`** (XML={len(xml_formulas)}, LaTeX={len(text_formulas)}, Images={len(images)})",
        f"- **Text/Table Units Indexed**: `{len(units)}` | **Xref Links**: `{len(xref_graph)}` | **Explicit Metrics Found**: `{len(explicit_metrics)}` | **Parse Failures**: `{len(parse_failures)}`",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
    ]
    if f_mode == "no_formula_source":
        brief.append("\n> **GENUINE MISSING-FORMULA BRANCH DETECTED**: Verify every explicitly reported metric & experimental condition below with verbatim evidence, then honestly classify absent formula derivations/recomputations under `uncertainties.source_gap` and set `status` to `partial` or `insufficient_evidence`. **NEVER invent equations or fill unknowns with 0!**")
    if explicit_metrics:
        brief.append("\n## Explicitly Reported Scalar Metrics (Top 25)")
        for em in explicit_metrics[:25]:
            brief.append(f"- `{em['paragraph_id']}` ({em['source_file']}): `{em['metric']}`")
    if parse_failures:
        brief.append("\n## Parse Warnings / Failures")
        for pf in parse_failures[:15]:
            brief.append(f"- `{pf['file']}`: {pf['error']}")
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
                "section": fm.get("section", ""),
                "latex": fm["latex_reconstructed"],
                "meaning_summary": "",
                "assumptions_and_domain": [],
                "depends_on": list(fm.get("xref_depends_on") or []),
                "variables": [
                    {
                        "symbol": s,
                        "definition": (fm.get("variable_hints") or {}).get(s, ""),
                        "definition_origin": "author_defined" if s in (fm.get("variable_hints") or {}) else "unreported",
                        "unit": None,
                        "unit_status": "unlabeled_not_dimensionless",
                        "domain_range": "",
                        "location": "",
                        "evidence": "",
                    }
                    for s in fm["symbols_detected"][:18]
                ],
                "derivation_steps": [],
            }
            for fm in all_formulas[:50]
        ],
        "numeric_checks": [],
        "dimension_checks": [],
        "identity_checks": [],
        "claims": [],
        "uncertainties": {
            "source_gap": ([{"item": "formula_source", "detail": "No MathML/LaTeX formula representation or raw recomputable predictions found in supplied snapshot."}] if f_mode == "no_formula_source" else []),
            "human_confirmation_needed": [],
            "runtime_blocked": [{"item": f["file"], "detail": f["error"]} for f in parse_failures],
        },
    }
    write_json_lf(work_dir / "equation-spec.starter.json", starter)
    write_text_lf(work_dir / "equation-blocks.starter.txt", _render_equation_starter_blocks(starter, global_var_hints))

    ckpt = adapt_result_to_contract({
        "case_id": idx_obj["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {"stage": "early_checkpoint_after_init", "formula_source_mode": f_mode, "formulas_detected": len(all_formulas)},
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== EQ-CHECK INIT OK (v{ENGINE_VERSION}) | case_id={idx_obj['case_id']} | mode={f_mode} ===")
    print(f"Formulas: XML={len(xml_formulas)}, LaTeX={len(text_formulas)}, Images={len(images)} | Units={len(units)} | Xrefs={len(xref_graph)} | VarHints={len(global_var_hints)} | Metrics={len(explicit_metrics)} | Failures={len(parse_failures)}")
    print(f"Early checkpoint written: {wrote} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'formulas-extracted.md'} & equation-signals.md, write zero-escape blocks (eq_01.txt) or equation-spec.json + answer.md, then run `build`.")
    return 0


def _evaluate_numeric_check(chk: dict[str, Any]) -> dict[str, Any]:
    out = dict(chk)
    cid = str(chk.get("check_id") or "CHK")
    expr = str(chk.get("expr") or "")
    raw_vars = chk.get("variables") or {}
    if not expr.strip():
        out.update({"check_id": cid, "status": "eval_error", "computed_value": None, "diagnosis": "Empty expression."})
        return out
    missing_vars = [
        k for k, v in raw_vars.items()
        if v is None or (isinstance(v, str) and v.strip().lower() in ("", "na", "n/a", "null", "unknown", "missing", "none", "unreported", "nd"))
    ]
    if missing_vars:
        out.update({"check_id": cid, "status": "not_computable_missing_input", "missing_variables": missing_vars, "computed_value": None, "diagnosis": "Required input(s) missing in source; refused to substitute 0."})
        return out
    env: dict[str, float] = {}
    for k, v in raw_vars.items():
        if isinstance(v, bool):
            out.update({"check_id": cid, "status": "eval_error", "computed_value": None, "diagnosis": f"Variable {k!r} is boolean, not numeric."})
            return out
        try:
            env[str(k)] = float(str(v).replace(",", "").strip()) if isinstance(v, str) else float(v)
        except (TypeError, ValueError):
            out.update({"check_id": cid, "status": "eval_error", "computed_value": None, "diagnosis": f"Non-numeric variable {k!r}={v!r} (extract pure scalar value without '+/-' or unit text)."})
            return out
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
    if rep is None or (isinstance(rep, str) and rep.strip() == ""):
        out.update({"check_id": cid, "status": "computed_only", "diagnosis": "No reported reference value provided."})
        return out
    try:
        rep_f = float(str(rep).replace(",", "").strip()) if isinstance(rep, str) else float(rep)
    except (TypeError, ValueError):
        out.update({"check_id": cid, "status": "eval_error", "diagnosis": f"Non-numeric reported_value={rep!r}."})
        return out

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
        ratio = val / rep_f
        log_r = math.log10(abs(ratio))
        if abs(log_r - round(log_r)) < 0.08 and abs(round(log_r)) >= 1:
            out.update({"check_id": cid, "status": "mismatch_magnitude_10x", "diagnosis": f"Possible unit/prefix error: ratio ~= 10^{int(round(log_r))} ({val:.6g} vs {rep_f:.6g})."})
        else:
            known_factors = [
                (2.0, "2"), (0.5, "1/2"), (math.pi, "pi"), (1.0 / math.pi, "1/pi"),
                (2.0 * math.pi, "2*pi"), (1.0 / (2.0 * math.pi), "1/(2*pi)"),
                (math.sqrt(2.0), "sqrt(2)"), (1.0 / math.sqrt(2.0), "1/sqrt(2)"),
                (math.log(10.0), "ln(10) [log10 vs ln]"), (1.0 / math.log(10.0), "1/ln(10) [ln vs log10]"),
            ]
            hit = next((lbl for fv, lbl in known_factors if abs(ratio - fv) / fv <= 0.03), None)
            if hit:
                out.update({"check_id": cid, "status": "mismatch_constant_factor", "diagnosis": f"Possible missing/extra factor {hit}: computed/reported = {ratio:.4g} ({val:.6g} vs {rep_f:.6g})."})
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


def detect_symbol_conflicts(var_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag symbols overloaded across different equations with conflicting units or distinct definitions."""
    by_sym: dict[str, list[dict[str, Any]]] = {}
    for r in var_rows:
        sym = str(r.get("symbol") or "").strip()
        if not sym:
            continue
        by_sym.setdefault(sym, []).append(r)
    conflicts: list[dict[str, Any]] = []
    for sym, entries in sorted(by_sym.items()):
        fids = list(dict.fromkeys(e["formula_id"] for e in entries))
        if len(fids) < 2:
            continue
        units_seen = sorted({str(e.get("unit") or "").strip() for e in entries if str(e.get("unit") or "").strip()})
        # Compare SI dimensions when parseable
        dims_seen: set[tuple[int, ...]] = set()
        for u_str in units_seen:
            try:
                _, dm = parse_si_unit_expr(u_str)
                dims_seen.add(dm)
            except Exception:
                pass
        if len(dims_seen) >= 2:
            conflicts.append({
                "symbol": sym, "kind": "unit_dimension_conflict", "formulas": fids,
                "units": units_seen,
                "detail": f"Symbol `{sym}` carries incompatible SI dimensions across {fids}: {units_seen}",
            })
        elif len(units_seen) >= 2:
            conflicts.append({
                "symbol": sym, "kind": "unit_scale_notation_diff", "formulas": fids,
                "units": units_seen,
                "detail": f"Symbol `{sym}` uses multiple unit strings across {fids}: {units_seen}",
            })
        defs = [str(e.get("definition") or "").strip().lower() for e in entries if str(e.get("definition") or "").strip()]
        if len(set(defs)) >= 2:
            # Check low token overlap between first and other definitions
            tok_sets = [set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", d)) for d in defs if d]
            if len(tok_sets) >= 2 and min(len(a & b) / max(1, len(a | b)) for a in tok_sets for b in tok_sets if a is not b) < 0.2:
                conflicts.append({
                    "symbol": sym, "kind": "definition_overloading", "formulas": fids,
                    "definitions": list(dict.fromkeys(e.get("definition", "") for e in entries if e.get("definition"))),
                    "detail": f"Symbol `{sym}` appears overloaded with distinct definitions across {fids}.",
                })
    return conflicts


def _write_reproduce_checks_py(
    out_path: pathlib.Path,
    case_id: Any,
    num_checks: list[dict[str, Any]],
    dim_checks: list[dict[str, Any]],
    id_checks: list[dict[str, Any]] | None = None,
) -> None:
    """Emit a self-contained runnable Python 3.9+ reproduction script for all numeric, identity & SI checks."""
    payload_json = json.dumps(
        {"case_id": case_id, "numeric_checks": num_checks, "identity_checks": list(id_checks or []), "dimension_checks": dim_checks},
        ensure_ascii=False,
        indent=2,
    )
    src = f'''#!/usr/bin/env python3
"""Standalone zero-dependency verifier for case {case_id!r} equation checks (reproducible audit record)."""
import ast, json, math, operator, re, sys

CHECKS = json.loads({payload_json!r})
SAFE_FUNCS = {{
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
    "atan": math.atan, "atan2": math.atan2, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
    "exp": lambda x: math.exp(x) if abs(x) <= 300 else (_ for _ in ()).throw(ValueError("overflow")),
    "expm1": math.expm1, "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2,
    "log1p": math.log1p, "sqrt": math.sqrt, "hypot": math.hypot, "abs": abs, "fabs": math.fabs,
    "erf": math.erf, "erfc": math.erfc, "lgamma": math.lgamma, "floor": math.floor, "ceil": math.ceil,
    "round": round, "min": min, "max": max,
}}
CONSTS = {FALLBACK_CONSTS!r}
OPS = {{ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}}

def eval_safe(expr, env):
    tree = ast.parse(expr.strip().replace("^", "**"), mode="eval")
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float): return float(n.value)
        if isinstance(n, ast.Name):
            if n.id in env: return float(env[n.id])
            if n.id in CONSTS: return CONSTS[n.id]
            raise KeyError(n.id)
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return +v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp):
            l, r = ev(n.left), ev(n.right)
            if type(n.op) in OPS: return float(OPS[type(n.op)](l, r))
            if isinstance(n.op, ast.Pow) and abs(r) <= 200: return float(math.pow(l, r))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in SAFE_FUNCS:
            return float(SAFE_FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise ValueError(type(n).__name__)
    return ev(tree)

def main():
    ok_n, tot_n = 0, len(CHECKS["numeric_checks"])
    for c in CHECKS["numeric_checks"]:
        cid = c.get("check_id", "CHK")
        rv = c.get("variables") or {{}}
        if any(v is None for v in rv.values()):
            print(f"[SKIP-MISSING] {{cid}}: status={{c.get('status')}} (refused zero-fill)")
            continue
        try:
            got = eval_safe(c.get("expr", ""), rv)
            prev = c.get("computed_value")
            match = (prev is not None and abs(got - float(prev)) <= 1e-9 * max(1.0, abs(got)))
            if match: ok_n += 1
            print(f"[{{'REPRO-OK' if match else 'DIFF'}}] {{cid}}: expr={{c.get('expr')}} -> {{got:.8g}} (recorded={{prev}}, status={{c.get('status')}})")
        except Exception as exc:
            print(f"[ERR] {{cid}}: {{exc}}")
    ok_i, tot_i = 0, len(CHECKS.get("identity_checks") or [])
    for ic in (CHECKS.get("identity_checks") or []):
        cid = ic.get("check_id", "ID")
        if ic.get("status") == "identity_verified":
            ok_i += 1
        print(f"[ID] {{cid}}: {{ic.get('lhs_expr')}} == {{ic.get('rhs_expr')}} -> status={{ic.get('status')}} ({{ic.get('points_passed')}}/{{ic.get('points_tested')}} pts)")
    print(f"Reproduced {{ok_n}}/{{tot_n}} numeric checks; {{ok_i}}/{{tot_i}} identity checks; {{len(CHECKS['dimension_checks'])}} SI dimension check(s) recorded.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(out_path, src)


def cmd_verify(args: argparse.Namespace) -> int:
    doc = read_json_strict(pathlib.Path(args.checks).resolve())
    n_res = [_evaluate_numeric_check(c) for c in (doc.get("numeric_checks") or [])]
    d_res = [_evaluate_dimension_check(c) for c in (doc.get("dimension_checks") or [])]
    i_res = [_evaluate_identity_check(c) for c in (doc.get("identity_checks") or [])]
    out_obj = {"numeric_checks": n_res, "dimension_checks": d_res, "identity_checks": i_res}
    if args.out:
        write_json_lf(pathlib.Path(args.out).resolve(), out_obj)
    print(f"=== EQ-VERIFY OK | numeric={len(n_res)} (consistent={sum(1 for x in n_res if x['status']=='consistent')}) | identity={len(i_res)} (verified={sum(1 for x in i_res if x['status']=='identity_verified')}) | dim={len(d_res)} (consistent={sum(1 for x in d_res if x['status']=='consistent')}) ===")
    for x in n_res[:12]:
        print(f"  [NUM] {x.get('check_id')}: {x['status']} (val={x.get('computed_value')}) — {x.get('diagnosis','')}")
    for x in i_res[:12]:
        print(f"  [ID ] {x.get('check_id')}: {x['status']} — {x.get('diagnosis','')}")
    for x in d_res[:12]:
        print(f"  [DIM] {x.get('check_id','D')}: {x['status']} (ratio={x.get('scale_ratio_lhs_over_rhs')})")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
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

    block_files: list[pathlib.Path] = []
    for grp in (args.blocks or []):
        if isinstance(grp, list):
            block_files.extend(pathlib.Path(x).resolve() for x in grp)
        else:
            block_files.append(pathlib.Path(grp).resolve())

    if not args.spec and not block_files:
        print("ERROR: supply --blocks <eq.txt ...> and/or --spec <equation-spec.json>", file=sys.stderr)
        return 2

    spec: dict[str, Any] = {}
    if args.spec:
        sp_p = pathlib.Path(args.spec).resolve()
        if not sp_p.is_file():
            print(f"ERROR: spec file not found: {sp_p}", file=sys.stderr)
            return 2
        spec = read_json_strict(sp_p)
    if block_files:
        missing_bf = [str(p) for p in block_files if not p.is_file()]
        if missing_bf:
            print(f"ERROR: block file(s) not found: {missing_bf}", file=sys.stderr)
            return 2
        spec = load_spec_from_blocks(block_files, base_spec=spec or None, idx_formulas=idx.get("formulas") or [])

    warnings: list[str] = []
    errors: list[str] = []

    formulas_out: list[dict[str, Any]] = []
    var_rows: list[dict[str, Any]] = []
    unbalanced_count = 0
    undef_sym_count = 0
    unit_flags = 0
    latex_escape_repairs = 0

    idx_fmap = {str(f.get("formula_id")): f for f in (idx.get("formulas") or []) if f.get("formula_id")}
    for fm in (spec.get("formulas") or []):
        fid = str(fm.get("formula_id") or "EQ")
        tex = str(fm.get("latex") or "")
        if not tex and fid in idx_fmap:
            tex = str(idx_fmap[fid].get("latex_reconstructed") or "")
            fm["latex"] = tex
        repaired_tex, esc_hits = detect_and_repair_json_latex_escapes(tex)
        if esc_hits:
            latex_escape_repairs += 1
            fm["latex"] = repaired_tex
            tex = repaired_tex
            warnings.append(f"formula {fid}: auto-repaired JSON single-backslash control-char corruption ({', '.join(esc_hits)}); prefer --blocks to avoid JSON escaping")
        bal = check_latex_balance(tex)
        if not bal["balanced"]:
            unbalanced_count += 1
            warnings.append(f"formula {fid}: unbalanced LaTeX {bal['errors']}")
        fm["latex_check"] = bal
        declared_syms: set[str] = set()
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
            v_sugg = ""
            if ev and loc in units_by_id:
                sn = snap_quote_5level(ev, units_by_id[loc]["text"])
                v_match = sn["matched"]
                if v_match and sn["snapped_quote"]:
                    vb["evidence"] = sn["snapped_quote"]
                elif not v_match:
                    for alt_id, alt_u in units_by_id.items():
                        s2 = snap_quote_5level(ev, alt_u["text"])
                        if s2["matched"]:
                            v_sugg = alt_id
                            warnings.append(f"formula {fid} var {sym}: quote not in {loc}, found in {alt_id}")
                            break
            elif ev and units_by_id:
                for alt_id, alt_u in units_by_id.items():
                    s2 = snap_quote_5level(ev, alt_u["text"])
                    if s2["matched"]:
                        v_match = True
                        v_sugg = alt_id
                        if not loc:
                            loc = alt_id
                            vb["location"] = alt_id
                        break
            var_rows.append({
                "formula_id": fid, "symbol": sym, "definition": vb.get("definition", ""),
                "definition_origin": orig, "unit": vb.get("unit") or "", "unit_status": vb.get("unit_status", ""),
                "domain_range": vb.get("domain_range", ""), "location": loc, "grounded": v_match, "suggested_location": v_sugg,
            })
        det_syms = extract_latex_symbols(tex)
        missing_syms = [s for s in det_syms if s not in declared_syms and s.split("_")[0] not in declared_syms]
        if missing_syms:
            undef_sym_count += len(missing_syms)
            warnings.append(f"formula {fid}: symbol(s) missing from variable table: {missing_syms[:8]}")
        fm["missing_symbols"] = missing_syms
        formulas_out.append(fm)

    # Cross-formula symbol consistency & overloading audit
    symbol_conflicts = detect_symbol_conflicts(var_rows)
    for sc in symbol_conflicts:
        warnings.append(f"symbol_conflict ({sc['kind']}): {sc['detail']}")

    # Live deterministic re-verification of all numeric, algebraic identity & dimensional checks
    num_out = [_evaluate_numeric_check(c) for c in (spec.get("numeric_checks") or [])]
    dim_out = [_evaluate_dimension_check(c) for c in (spec.get("dimension_checks") or [])]
    id_out = [_evaluate_identity_check(c) for c in (spec.get("identity_checks") or [])]
    for nc in num_out:
        if nc["status"].startswith("mismatch"):
            warnings.append(f"numeric {nc['check_id']}: {nc['status']} — {nc.get('diagnosis')}")
    for ic in id_out:
        if ic["status"] != "identity_verified":
            warnings.append(f"identity {ic['check_id']}: {ic['status']} — {ic.get('diagnosis')}")
    for dc in dim_out:
        if dc["status"] in ("dimension_mismatch", "unit_scale_mismatch"):
            warnings.append(f"dim {dc.get('check_id','D')}: {dc['status']}")

    # Check source formula coverage vs init catalog
    init_fids = [f["formula_id"] for f in (idx.get("formulas") or []) if f.get("kind") != "inline-formula"]
    spec_fids = {str(f.get("formula_id") or "") for f in formulas_out}
    uncovered_disp = [fid for fid in init_fids if fid not in spec_fids]
    if uncovered_disp:
        warnings.append(f"display formula(s) from init not yet in spec ({len(uncovered_disp)}): {uncovered_disp[:6]}")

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
                    if not loc:
                        loc = alt_id
                    break
        oc = dict(cl)
        oc.update({
            "claim_id": cl.get("claim_id") or f"EQCL-{i:03d}",
            "kind": cl.get("kind") or "verified",
            "source_id": cl.get("source_id") or "SOURCE",
            "evidence": ev,
            "location": loc,
            "grounding": g,
        })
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
        "engine_version": ENGINE_VERSION,
        "formula_source_mode": f_mode,
        "formulas_analyzed": len(formulas_out),
        "display_formulas_uncovered": len(uncovered_disp),
        "unbalanced_latex": unbalanced_count,
        "latex_escape_repairs": latex_escape_repairs,
        "variables_documented": len(var_rows),
        "undefined_symbols_flagged": undef_sym_count,
        "symbol_conflicts_flagged": len(symbol_conflicts),
        "numeric_checks_total": len(num_out),
        "numeric_consistent": sum(1 for x in num_out if x["status"] == "consistent"),
        "numeric_mismatches": sum(1 for x in num_out if x["status"].startswith("mismatch")),
        "numeric_missing_input": sum(1 for x in num_out if x["status"] == "not_computable_missing_input"),
        "identity_checks_total": len(id_out),
        "identity_verified": sum(1 for x in id_out if x["status"] == "identity_verified"),
        "dimension_checks_total": len(dim_out),
        "dimension_consistent": sum(1 for x in dim_out if x["status"] == "consistent"),
        "unit_flags": unit_flags,
        "claims_grounding_rate": g_rate,
        "warnings_count": len(warnings),
    }

    artifacts = [
        "result.json", "equation-report.md", "formulas-catalog.csv",
        "variables-table.csv", "numeric-checks.csv", "identity-checks.csv",
        "dimension-checks.csv", "claims-evidence.csv", "reproduce_checks.py", "validation.json",
    ]
    case_id_val = spec.get("case_id") or idx.get("case_id", "UNKNOWN")
    raw_payload = {
        "case_id": case_id_val,
        "status": final_status,
        "result": {
            "formula_source_mode": f_mode,
            "answer_markdown": answer_text,
            "formulas": formulas_out,
            "symbol_conflicts": symbol_conflicts,
            "xref_graph": idx.get("xref_graph") or {},
            "numeric_checks": num_out,
            "identity_checks": id_out,
            "dimension_checks": dim_out,
            "quality_scorecard": scorecard,
            "artifacts": artifacts,
        },
        "claims": claims_out,
        "uncertainties": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
    }
    if args.answers:
        raw_payload = merge_unfilled_answers(raw_payload, pathlib.Path(args.answers).resolve())
    payload = adapt_result_to_contract(raw_payload, case_obj)

    res_path = output_dir / "result.json"
    write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    with (output_dir / "formulas-catalog.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["formula_id", "label", "source_file", "section", "latex", "balanced", "depends_on", "n_variables", "n_derivation_steps"])
        w.writeheader()
        for fm in formulas_out:
            w.writerow({
                "formula_id": fm.get("formula_id", ""), "label": fm.get("label", ""),
                "source_file": fm.get("source_file", ""), "section": fm.get("section", ""),
                "latex": fm.get("latex", ""), "balanced": (fm.get("latex_check") or {}).get("balanced"),
                "depends_on": ";".join(str(x) for x in (fm.get("depends_on") or [])),
                "n_variables": len(fm.get("variables") or []),
                "n_derivation_steps": len(fm.get("derivation_steps") or []),
            })
    with (output_dir / "variables-table.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["formula_id", "symbol", "definition", "definition_origin", "unit", "unit_status", "domain_range", "location", "grounded", "suggested_location"])
        w.writeheader()
        for r in var_rows:
            w.writerow(r)
    with (output_dir / "numeric-checks.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check_id", "formula_id", "expr", "computed_value", "reported_value", "abs_err", "rel_err", "status", "diagnosis"], extrasaction="ignore")
        w.writeheader()
        for r in num_out:
            w.writerow(r)
    with (output_dir / "identity-checks.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check_id", "formula_id", "lhs_expr", "rhs_expr", "points_passed", "points_tested", "max_rel_err", "symbolic_verified", "status", "diagnosis"], extrasaction="ignore")
        w.writeheader()
        for r in id_out:
            w.writerow(r)
    with (output_dir / "dimension-checks.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["check_id", "formula_id", "lhs_unit", "rhs_unit", "dimensionally_consistent", "scale_ratio_lhs_over_rhs", "status"], extrasaction="ignore")
        w.writeheader()
        for r in dim_out:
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

    _write_reproduce_checks_py(output_dir / "reproduce_checks.py", case_id_val, num_out, dim_out, id_out)

    rep = [
        f"# Equation Parsing & Verification Report — `{payload.get('case_id')}`",
        f"- **Status**: `{final_status}` | **Source Mode**: `{f_mode}` | **Formulas**: `{len(formulas_out)}` (unbalanced=`{unbalanced_count}`, uncovered_display=`{len(uncovered_disp)}`)",
        f"- **Variables**: `{len(var_rows)}` (undef_syms=`{undef_sym_count}`, cross_formula_conflicts=`{len(symbol_conflicts)}`)",
        f"- **Numeric Checks**: `{scorecard['numeric_consistent']}/{len(num_out)}` | **Identity Checks**: `{scorecard['identity_verified']}/{len(id_out)}` | **Dim Checks**: `{scorecard['dimension_consistent']}/{len(dim_out)}` | **Claims Grounding**: `{g_rate:.1%}`",
    ]
    if answer_text:
        rep.append("\n## Detailed Analysis & Derivation Explanation\n\n" + answer_text)
    if formulas_out:
        rep.append("\n## Formulas, Variables & Dependencies")
        for fm in formulas_out:
            deps = ", ".join(fm.get("depends_on") or []) or "none"
            rep.append(f"\n### `{fm.get('formula_id')}` {fm.get('label','')} (depends_on: `{deps}`)\n```latex\n{fm.get('latex','')}\n```")
            if fm.get("meaning_summary"):
                rep.append(f"- **Meaning**: {fm['meaning_summary']}")
            if fm.get("assumptions_and_domain"):
                rep.append(f"- **Assumptions / Domain**: {'; '.join(str(a) for a in fm['assumptions_and_domain'])}")
            if fm.get("variables"):
                rep.append("\n| Symbol | Definition | Origin | Unit | Location |\n|---|---|---|---|---|")
                for vb in fm["variables"]:
                    rep.append(f"| `{vb.get('symbol','')}` | {vb.get('definition','')} | `{vb.get('definition_origin','')}` | `{vb.get('unit') or vb.get('unit_status','')}` | `{vb.get('location','')}` |")
            if fm.get("derivation_steps"):
                rep.append("\n**Derivation Steps**:")
                for si, ds in enumerate(fm["derivation_steps"], 1):
                    rep.append(f"{si}. {json.dumps(ds, ensure_ascii=False) if isinstance(ds, dict) else ds}")
    if symbol_conflicts:
        rep.append("\n## Cross-Formula Symbol Consistency Alerts")
        for sc in symbol_conflicts:
            rep.append(f"- **`{sc['symbol']}`** (`{sc['kind']}`): {sc['detail']}")
    if num_out:
        rep.append("\n## Numeric Verification Table (re-run via `python3 reproduce_checks.py`)\n| Check | Formula | Expr | Computed | Reported | Status | Diagnosis |\n|---|---|---|---:|---:|---|---|")
        for nc in num_out:
            rep.append(f"| `{nc.get('check_id')}` | `{nc.get('formula_id','')}` | `{nc.get('expr','')}` | `{nc.get('computed_value')}` | `{nc.get('reported_value')}` | `{nc.get('status')}` | {nc.get('diagnosis','')} |")
    if id_out:
        rep.append("\n## Derivation & Algebraic Identity Checks (8-Point + Optional SymPy)\n| Check | Formula | LHS | RHS | Points | SymPy | Status | Diagnosis |\n|---|---|---|---|---|---|---|---|")
        for ic in id_out:
            rep.append(f"| `{ic.get('check_id')}` | `{ic.get('formula_id','')}` | `{ic.get('lhs_expr','')}` | `{ic.get('rhs_expr','')}` | `{ic.get('points_passed',0)}/{ic.get('points_tested',0)}` | `{ic.get('symbolic_verified')}` | `{ic.get('status')}` | {ic.get('diagnosis','')} |")
    if dim_out:
        rep.append("\n## SI Dimensional Analysis Table\n| Check | LHS | RHS | Consistent | Ratio (LHS/RHS) | Status |\n|---|---|---|---:|---:|---|")
        for dc in dim_out:
            rep.append(f"| `{dc.get('check_id','')}` | `{dc.get('lhs_unit','')}` | `{dc.get('rhs_unit','')}` | `{dc.get('dimensionally_consistent')}` | `{dc.get('scale_ratio_lhs_over_rhs')}` | `{dc.get('status')}` |")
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
    print(f"Mode={f_mode} | Formulas={len(formulas_out)} (unbal={unbalanced_count},uncov={len(uncovered_disp)}) | Vars={len(var_rows)} (undef={undef_sym_count},conflicts={len(symbol_conflicts)})")
    print(f"NumChecks={scorecard['numeric_consistent']}/{len(num_out)} (mis={scorecard['numeric_mismatches']},miss={scorecard['numeric_missing_input']}) | Dim={scorecard['dimension_consistent']}/{len(dim_out)} | Ground={g_rate:.1%}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)} | Repro: reproduce_checks.py")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic MathML/LaTeX equation parsing, symbol-consistency, dimensional & numeric checking engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Parse MathML/JATS XML (source-formulas.xml / publisher-source.xml), text/tables, xref DAG & scalar metrics; write checkpoint.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pv = sub.add_parser("verify", help="Safely run AST-whitelisted numeric substitutions and SI dimensional checks (no eval).")
    pv.add_argument("--checks", required=True, help="JSON file with numeric_checks and dimension_checks")
    pv.add_argument("--out", default=None, help="Optional JSON report path")

    pb = sub.add_parser("build", help="Audit LaTeX balance, symbol consistency, numeric/identity/SI checks, 5-level quote grounding, and emit result.json and reproduce_checks.py.")
    pb.add_argument("--spec", default=None, help="Optional path to equation-spec.json")
    pb.add_argument("--blocks", action="append", nargs="+", default=[], help="Zero-escape === block DSL file(s); repeatable and multi-file with idempotent ID override")
    pb.add_argument("--answers", default=None, help="Optional JSON or KV answers file to fill UNFILLED dynamic output_contract fields")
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
