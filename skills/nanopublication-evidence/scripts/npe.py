#!/usr/bin/env python3
"""npe.py - Nanopublication evidence toolkit (Python 3.8+, stdlib only).

Subcommands
  index  : index PDFs / text sources into paragraph+line locators, sniff provenance metadata,
           write readable marked text, a draft skeleton and an early partial result checkpoint.
  find   : locate a phrase/quote in the indexed sources (exact -> normalized -> fuzzy hints).
  build  : turn the agent's draft.json (semantic work) into the final result: verify every quote,
           attach exact locators, ids, content hashes, provenance, rule-based QC, confidence,
           run status; export nanopublications (TriG + JSON-LD) and claims.jsonl; map to the
           case output_contract.
  check  : re-validate a result file against the case output_contract and re-verify quotes.

Exit codes: 0 ok, 2 bad input/usage, 3 source/extraction failure, 4 QC errors present (result still
written), 5 contract violation, 6 write failure.
"""
import argparse
import ast
import contextlib
import csv
import datetime as _dt
from decimal import Decimal, InvalidOperation
import difflib
import hashlib
import html
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

TOOL_VERSION = "npe 2.1.0"
SKILL_DIR = Path(__file__).resolve().parent.parent
VOCAB_PATH = SKILL_DIR / "references" / "relations.json"
NP_BASE = "http://purl.org/nanopub/temp/npe/"
MIN_PAGE_CHARS = 25


class NpeError(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


# ----------------------------------------------------------------------------- io helpers
def _no_duplicate_keys(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise NpeError("duplicate JSON object key: %r" % (k,), 2)
        obj[k] = v
    return obj


def _reject_nonfinite(val):
    raise NpeError("non-finite JSON number is not allowed: %s" % val, 2)


def _strict_float(val):
    num = float(val)
    if not math.isfinite(num):
        raise NpeError("JSON number outside finite range: %s" % val, 2)
    return num


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(
                fh,
                object_pairs_hook=_no_duplicate_keys,
                parse_constant=_reject_nonfinite,
                parse_float=_strict_float,
            )
    except NpeError:
        raise
    except FileNotFoundError:
        raise NpeError("file not found: %s" % path, 2)
    except json.JSONDecodeError as exc:
        raise NpeError("invalid JSON in %s: line %d col %d: %s" % (path, exc.lineno, exc.colno, exc.msg), 2)


def write_json(path, data):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.write("\n")
        os.replace(str(tmp), str(path))
    except (OSError, ValueError) as exc:
        raise NpeError("cannot write %s: %s" % (path, exc), 6)


def write_text(path, text):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except OSError as exc:
        raise NpeError("cannot write %s: %s" % (path, exc), 6)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def default_work():
    return "/app/work" if Path("/app").is_dir() else "npe_work"


def load_vocab():
    try:
        return read_json(VOCAB_PATH)
    except NpeError:
        return {"predicates": [], "modality": [], "polarity": []}


# ----------------------------------------------------------------------------- normalization
_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"), "-")
_QUOTES = {ord(c): "'" for c in "\u2018\u2019\u201a\u201b\u2032\u00b4`"}
_QUOTES.update({ord(c): '"' for c in "\u201c\u201d\u201e\u201f\u2033"})
_ZW = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"), None)


def _norm_char_stream(text, drop_letter_hyphens=False):
    """Return (skeleton, mapping): skeleton drops whitespace, case-folds, NFKC-normalises and
    unifies dashes/quotes; mapping[i] = index of that char in the original text."""
    out, mp = [], []
    n = len(text)
    for i, ch in enumerate(text):
        c = ch.translate(_ZW)
        if not c:
            continue
        c = unicodedata.normalize("NFKC", c).translate(_DASHES).translate(_QUOTES).casefold()
        for cc in c:
            if cc.isspace() or cc in "'\"":  # whitespace and quotation marks are not significant
                continue
            if drop_letter_hyphens and cc == "-":
                j = i - 1
                while j >= 0 and text[j].isspace():
                    j -= 1
                k = i + 1
                while k < n and text[k].isspace():
                    k += 1
                if j >= 0 and k < n and text[j].isalpha() and text[k].isalpha():
                    continue
            out.append(cc)
            mp.append(i)
    return "".join(out), mp


def norm_key(text):
    return _norm_char_stream(text or "")[0]


def words(text):
    return re.findall(r"[A-Za-z\u00c0-\u024f\u4e00-\u9fff][\w\u00c0-\u024f\u4e00-\u9fff\-]*|\d+(?:[.,]\d+)?", text or "")


NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)*")


NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
NUMBER_WORDS.update({"thirty": "30", "forty": "40", "fifty": "50", "hundred": "100", "thousand": "1000",
                     "half": "50", "twice": "2", "double": "2", "triple": "3", "dozen": "12"})
CJK_NUM_WORDS = {"零": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5",
                 "六": "6", "七": "7", "八": "8", "九": "9", "十": "10", "百": "100", "千": "1000", "半": "50"}


def numbers_in(text):
    vals = set()
    text = text or ""
    for w in re.findall(r"[A-Za-z]+", text):
        if w.lower() in NUMBER_WORDS:
            vals.add(NUMBER_WORDS[w.lower()])
    for ch, dig in CJK_NUM_WORDS.items():
        if ch in text:
            vals.add(dig)
    grouped = re.sub(r"(?<=\d)[ \u00a0\u2009\u202f,'](?=\d{3}(?!\d))", "", text)  # 10 803 231 / 10,803,231 -> 10803231
    for m in list(NUM_RE.finditer(text)) + list(NUM_RE.finditer(grouped)):
        tok = m.group(0).lstrip("+")
        for v in (tok, tok.replace(",", ""), tok.lstrip("-"), tok.replace(",", "").lstrip("-")):
            vals.add(v)
    return vals


# ----------------------------------------------------------------------------- extraction
def _run(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, b"", str(exc)


def _import_pymupdf():
    with contextlib.redirect_stdout(sys.stderr):
        try:
            import pymupdf as mod  # type: ignore
        except ImportError:
            import fitz as mod  # type: ignore
    return mod


def extract_pdf_pages(pdf, layout=False, backend="auto"):
    """Return (pages, method, warnings). Supports pdftotext -> PyMuPDF (including layout sort=True) -> pypdf."""
    warnings = []
    if backend in ("auto", "pdftotext"):
        if shutil.which("pdftotext"):
            rc, out, err = _run(["pdftotext", "-enc", "UTF-8"] + (["-layout"] if layout else []) + [str(pdf), "-"])
            if rc == 0:
                pages = out.decode("utf-8", "replace").split("\f")
                if pages and pages[-1].strip() == "":
                    pages = pages[:-1]
                return pages, "pdftotext" + ("-layout" if layout else ""), warnings
            warnings.append("pdftotext failed: %s" % err.strip()[:300])
        elif backend == "pdftotext":
            raise NpeError("pdftotext requested but not on PATH", 3)
        else:
            warnings.append("pdftotext not on PATH")
    if backend in ("auto", "pymupdf"):
        try:
            mod = _import_pymupdf()
            doc = mod.open(str(pdf))
            try:
                if getattr(doc, "needs_pass", False):
                    raise NpeError("PDF is encrypted and requires a password: %s" % pdf, 3)
                pages = [(doc.load_page(i).get_text("text", sort=bool(layout)) or "") for i in range(doc.page_count)]
            finally:
                doc.close()
            return pages, "pymupdf" + ("-layout" if layout else ""), warnings
        except NpeError:
            raise
        except ImportError:
            warnings.append("PyMuPDF not installed")
        except Exception as exc:  # noqa: BLE001
            warnings.append("PyMuPDF failed: %s" % exc)
    if backend in ("auto", "pypdf") and not layout:
        try:
            from pypdf import PdfReader
            rd = PdfReader(str(pdf))
            return [(pg.extract_text() or "") for pg in rd.pages], "pypdf", warnings
        except ImportError:
            warnings.append("pypdf not installed")
        except Exception as exc:  # noqa: BLE001
            warnings.append("pypdf failed: %s" % exc)
    raise NpeError("no PDF text extractor worked for %s (%s)" % (pdf, "; ".join(warnings)), 3)


def is_garbled_page(text):
    non_ws = len(re.sub(r"\s+", "", text or ""))
    if non_ws == 0:
        return False
    bad = (text or "").count("\ufffd") + sum(1 for ch in (text or "") if 0xE000 <= ord(ch) <= 0xF8FF)
    return bad >= 5 and (bad / non_ws) >= 0.05


def render_pdf_pages(pdf, page_numbers, out_dir, dpi=150):
    """Render 1-based PDF pages to PNG via PyMuPDF or pdftoppm for visual/OCR inspection."""
    pages_sorted = sorted({p for p in page_numbers if isinstance(p, int) and p >= 1})
    if not pages_sorted:
        return []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered = []
    try:
        mod = _import_pymupdf()
        doc = mod.open(str(pdf))
        try:
            if getattr(doc, "needs_pass", False):
                return []
            mat = mod.Matrix(float(dpi) / 72.0, float(dpi) / 72.0)
            for pno in pages_sorted:
                if pno <= doc.page_count:
                    dest = out_dir / ("%s-page-%03d.png" % (Path(pdf).stem, pno))
                    doc.load_page(pno - 1).get_pixmap(matrix=mat).save(str(dest))
                    rendered.append({"page": pno, "png": str(dest), "renderer": "pymupdf", "dpi": dpi})
        finally:
            doc.close()
        return rendered
    except Exception:
        pass
    if shutil.which("pdftoppm"):
        for pno in pages_sorted:
            prefix = out_dir / ("%s-page-%03d" % (Path(pdf).stem, pno))
            rc, _, _ = _run(["pdftoppm", "-png", "-r", str(int(dpi)), "-f", str(pno), "-l", str(pno), "-singlefile", str(pdf), str(prefix)], timeout=60)
            dest = Path(str(prefix) + ".png")
            if rc == 0 and dest.is_file():
                rendered.append({"page": pno, "png": str(dest), "renderer": "pdftoppm", "dpi": dpi})
    return rendered


def parse_page_spec(spec, max_page):
    pages = set()
    for part in str(spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            for p in range(max(1, int(a.strip())), min(max_page, int(b.strip())) + 1):
                pages.add(p)
        else:
            p = int(part)
            if 1 <= p <= max_page:
                pages.add(p)
    return sorted(pages)


def _extract_docx_text(path):
    with zipfile.ZipFile(str(path), "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise NpeError("invalid docx (missing word/document.xml): %s" % path, 3)
        root = ET.fromstring(zf.read("word/document.xml"))
    paras = []
    for para in root.iter():
        if para.tag.endswith("}p"):
            txt = "".join(el.text for el in para.iter() if el.tag.endswith("}t") and el.text).strip()
            if txt:
                paras.append(txt)
    return "\n\n".join(paras) + ("\n" if paras else "")


def ocr_pages(pdf, page_numbers):
    """Optional OCR for pages without a text layer (needs pdftoppm + tesseract)."""
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        return {}, "OCR unavailable (pdftoppm/tesseract not on PATH)"
    import tempfile
    res = {}
    with tempfile.TemporaryDirectory() as td:
        for pn in page_numbers:
            base = os.path.join(td, "p%d" % pn)
            rc, _, _ = _run(["pdftoppm", "-r", "300", "-f", str(pn), "-l", str(pn), "-png", "-singlefile", str(pdf), base])
            if rc != 0:
                continue
            rc, out, _ = _run(["tesseract", base + ".png", "-", "-l", "eng"], timeout=300)
            if rc == 0:
                res[pn] = out.decode("utf-8", "replace")
    return res, "tesseract"


def pdf_info(pdf):
    info = {}
    if shutil.which("pdfinfo"):
        rc, out, _ = _run(["pdfinfo", str(pdf)], timeout=60)
        if rc == 0:
            for line in out.decode("utf-8", "replace").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    info[k.strip()] = v.strip()
            if info:
                return info
    try:
        mod = _import_pymupdf()
        doc = mod.open(str(pdf))
        try:
            if not getattr(doc, "needs_pass", False):
                raw = doc.metadata or {}
                for k, target in (("title", "Title"), ("author", "Author"), ("creationDate", "CreationDate"), ("subject", "Subject")):
                    if isinstance(raw.get(k), str) and raw[k].strip():
                        info[target] = raw[k].strip()
        finally:
            doc.close()
    except Exception:
        pass
    return info


HEADING_RE = re.compile(
    r"^(?:(?:\d{1,2}(?:\.\d{1,2}){0,3}\.?|[IVX]{1,5}\.)\s+[A-Z][^\n]{1,80}|"
    r"(?:abstract|introduction|background|related work|methods?|materials and methods|results?|"
    r"discussion|conclusions?|limitations|acknowledg(?:e)?ments?|references|bibliography|"
    r"supplementary(?: material| information)?|data availability|funding|"
    r"\u6458\u8981|\u5f15\u8a00|\u65b9\u6cd5|\u7ed3\u679c|\u8ba8\u8bba|\u7ed3\u8bba|\u53c2\u8003\u6587\u732e)\s*:?)$",
    re.I)
CAPTION_RE = re.compile(r"^\s*(?:(fig(?:ure)?\.?|table|tab\.|\u56fe|\u8868)\s*(S?\d+[a-zA-Z]?|[IVX]{1,6})\s*(?:[.:|\u2013\u2014]|\s-\s|$)"
                        r"|(?-i:(FIG(?:URE)?\.?|TABLE|\u56fe|\u8868)\s*(S?\d+[a-zA-Z]?|[IVX]{1,6})\s))", re.I)


def is_heading(line):
    t = line.strip()
    if not t or len(t) > 90 or not HEADING_RE.match(t):
        return False
    m = re.match(r"^(?:\d{1,2}(?:\.\d{1,2}){0,3}\.?|[IVX]{1,5}\.)\s+(.*)$", t)
    if m:
        rest = m.group(1)
        lead = re.match(r"^(\d+)", t)
        if lead and int(lead.group(1)) > 20:
            return False
        if rest.endswith((".", ",", ";")) or len(rest) > 70:
            return False
        ws = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]*", rest) if w.lower() not in ("of", "and", "the", "in", "for", "on", "to", "a", "an", "with", "by", "vs")]
        if ws and sum(w[0].isupper() for w in ws) / len(ws) < 0.6:
            return False
    return True


def _label_from_caption(m):
    kind = (m.group(1) or m.group(3)).lower()
    num = m.group(2) or m.group(4)
    if kind.startswith("fig") or kind == "\u56fe":
        return "figure", "Figure " + num
    return "table", "Table " + num


def build_page_struct(page_no, text, line_base=0):
    """Split one page into paragraphs (blank-line / heading / caption boundaries) with line+char spans."""
    lines = text.split("\n")
    paras, cur = [], []
    for ln_idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            if cur:
                paras.append(cur)
                cur = []
            continue
        head_line = is_heading(stripped)
        starts_caption = bool(CAPTION_RE.match(stripped)) and len(stripped) > 15
        num_only = bool(re.fullmatch(r"\d{1,2}(?:\.\d{1,2}){0,3}\.?", stripped))
        if (head_line or starts_caption or num_only) and cur:
            paras.append(cur)
            cur = []
        cur.append((ln_idx, line))
        if head_line:
            paras.append(cur)
            cur = []
    if cur:
        paras.append(cur)
    merged = []
    for para in paras:
        if merged:
            prev = " ".join(l.strip() for _, l in merged[-1])
            cur_t = " ".join(l.strip() for _, l in para)
            # "Fig. 1." on its own line + caption text in the next block -> one caption paragraph
            if CAPTION_RE.match(prev) and len(prev) <= 15:
                merged[-1] = merged[-1] + para
                continue
            # "3.1" on its own line + "Encoder and Decoder Stacks" -> one heading
            if re.fullmatch(r"\d{1,2}(?:\.\d{1,2}){0,3}\.?", prev) and len(para) == 1 and is_heading(prev + " " + cur_t):
                merged[-1] = merged[-1] + para
                continue
        merged.append(para)
    paras = merged
    starts, pos = [], 0
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    out = []
    for k, para in enumerate(paras, 1):
        first, last = para[0][0], para[-1][0]
        ptext = " ".join(l.strip() for _, l in para)
        kind, label = "body", None
        m = CAPTION_RE.match(ptext)
        if m and len(ptext) > 15:
            kind, label = _label_from_caption(m)
            kind += "_caption"
        elif is_heading(ptext):
            kind = "heading"
        else:
            toks = ptext.split()
            if toks and all(re.fullmatch(r"[-+]?\d[\d.,%\u00b1\u00b7]*", t) for t in toks):
                kind = "table_or_figure_text"
            elif len(toks) >= 3 and sum(bool(re.fullmatch(r"[-+]?\d[\d.,%\u00b1]*", t)) for t in toks) / len(toks) >= 0.4:
                kind = "table_or_figure_text"
        out.append({"pid": "p%d.%d" % (page_no, k), "line_start": first + line_base, "line_end": last + line_base,
                    "char_start": starts[first - 1], "char_end": starts[last - 1] + len(lines[last - 1]),
                    "kind": kind, "label": label, "text": ptext})
    return out


def attach_sections(pages):
    section, last_label = None, None
    for pg in pages:
        page_label = None
        for para in pg["paragraphs"]:
            if para["kind"] == "heading" and not re.fullmatch(r"\d+", para["text"].strip()):
                section = para["text"].strip()
            para["section"] = section
            if para["label"]:
                page_label = last_label = para["label"]
            if para["kind"] == "table_or_figure_text":
                para["label"] = page_label
    return pages


def html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>|</li>|</tr>", "\n\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    return re.sub(r"\n\s*\n+", "\n\n", raw)


DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
ARXIV_RE = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})(v\d+)?", re.I)
DATA_DOI_PREFIXES = ("10.5281/", "10.6084/", "10.5061/", "10.17632/", "10.7910/")
YEAR_RE = re.compile(r"(?:\u00a9|\(c\)|copyright|published(?: online)?:?|received:?|accepted:?)\s*(?:\w+\s+){0,3}((?:19|20)\d{2})", re.I)


def sniff_metadata(pages, info, file_name):
    """Best-effort provenance from the file itself; every value carries its basis. Never from memory."""
    md = {"title": None, "authors": [], "year": None, "doi": None, "arxiv_id": None,
          "version": None, "venue": None, "url": None, "license": None}
    basis = {}
    head = "\n".join(pages[:2]) if pages else ""
    cands = []
    for pno, ptxt in enumerate(pages[:2], 1):
        for m in DOI_RE.finditer(ptxt):
            doi = m.group(1).rstrip(".,;)]}>")
            pre = ptxt[max(0, m.start() - 40):m.start()].lower()
            around = ptxt[max(0, m.start() - 120):m.end() + 60].lower()
            data_like = doi.startswith(DATA_DOI_PREFIXES) or bool(re.search(r"zenodo|figshare|dryad|dataset|software|github|data (?:are|is) available", around))
            labelled = bool(re.search(r"(doi\s*:?\s*|doi\.org/)$", pre))
            cands.append({"doi": doi, "page": pno, "labelled": labelled, "data_like": data_like, "context": " ".join(ptxt[max(0, m.start() - 60):m.end() + 20].split())})
    pick = next((c for c in cands if c["page"] == 1 and c["labelled"] and not c["data_like"]), None)
    if pick:
        md["doi"] = pick["doi"]
        basis["doi"] = "labelled DOI on page 1: %r" % pick["context"][:90]
    if cands:
        md["doi_candidates"] = cands[:6]
        basis["doi_candidates"] = "all DOIs on pages 1-2; data/software DOIs are NOT the paper DOI - decide from context"
    ma = ARXIV_RE.search(head)
    m = ma or re.search(r"(\d{4}\.\d{4,5})(v\d+)?", file_name)
    if m:
        md["arxiv_id"] = m.group(1)
        basis["arxiv_id"] = "arXiv stamp in text" if ma else "file name"
        if m.group(2):
            md["version"] = m.group(2)
            basis["version"] = "arXiv version suffix"
        md["year"] = 2000 + int(m.group(1)[:2])
        basis["year"] = "arXiv identifier yymm (first-submission year; confirm on page 1)"
        md["url"] = "https://arxiv.org/abs/%s%s" % (m.group(1), m.group(2) or "")
        basis["url"] = "constructed from arXiv id"
    if md["year"] is None:
        m = YEAR_RE.search(head)
        if m:
            md["year"] = int(m.group(1))
            basis["year"] = "regex %r on first pages" % m.group(0)[:40]
    if info.get("Title"):
        md["title"] = info["Title"]
        basis["title"] = "PDF info dictionary (confirm on page 1)"
    if info.get("Author"):
        md["authors"] = [a.strip() for a in re.split(r";|,| and ", info["Author"]) if a.strip()]
        basis["authors"] = "PDF info dictionary (confirm on page 1)"
    if md["year"] is None and info.get("CreationDate"):
        m = re.search(r"((?:19|20)\d{2})", info["CreationDate"])
        if m:
            md["year"] = int(m.group(1))
            basis["year"] = "PDF CreationDate (weak; confirm)"
    if md["doi"] and not md["url"]:
        md["url"] = "https://doi.org/" + md["doi"]
        basis["url"] = "constructed from DOI"
    m = re.search(r"(CC[ -]BY(?:[ -](?:NC|SA|ND))*(?: \d\.\d)?|Creative Commons [A-Za-z\- ]+License)", head)
    if m:
        md["license"] = m.group(1)
        basis["license"] = "regex on first-pages text"
    if not md["title"] and pages:
        cand = [" ".join(b.split()) for b in re.split(r"\n\s*\n", pages[0]) if b.strip()]
        cand = [c for c in cand[:15] if not ARXIV_RE.search(c) and not DOI_RE.search(c) and len(c) > 8 and "@" not in c
                and not re.search(r"permission|copyright|licen[cs]e|preprint|proceedings|conference|journal|vol\.|http", c, re.I)
                and 2 <= len(c.split()) <= 25]
        if cand:
            md["title_guess"] = cand[0]
            basis["title_guess"] = "heuristic: first lines of page 1 - confirm/correct in draft.source_overrides"
    return md, basis


def _decode_text(raw):
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8-replace"


def index_layout_variant(path, sid):
    """Column-preserving (pdftotext -layout) variant of a PDF for table rows; source id <sid>L."""
    pages, method, _ = extract_pdf_pages(path, layout=True)
    lsid = sid + "L"
    structs = [{"page": i, "text": t, "char_count": len(t.strip()), "line_base": 0,
                "paragraphs": build_page_struct(i, t)} for i, t in enumerate(pages, 1)]
    attach_sections(structs)
    idx = {"source_id": lsid, "file_name": Path(path).name, "sha256": sha256_file(path), "extraction": method,
           "line_numbering": "lines within PDF page (layout mode)", "pages": structs}
    return idx


def index_source(path, sid, ocr=False):
    path = Path(path)
    suffix = path.suffix.lower()
    rec = {"source_id": sid, "file_name": path.name, "path": str(path), "sha256": sha256_file(path),
           "media_type": None, "extraction": None, "warnings": []}
    info = {}
    per_file_lines = False
    if suffix == ".pdf":
        rec["media_type"] = "application/pdf"
        try:
            pages, method, warns = extract_pdf_pages(path)
        except NpeError as exc:
            rec.update(extraction="failed", page_count=0, empty_pages=[])
            rec["warnings"].append(str(exc))
            return rec, None
        rec["warnings"] += warns
        info = pdf_info(path)
        empty = [i for i, t in enumerate(pages, 1) if len(t.strip()) < MIN_PAGE_CHARS]
        rec["ocr_pages"] = []
        if empty and ocr:
            got, how = ocr_pages(path, empty)
            for pn, txt in got.items():
                pages[pn - 1] = txt
            rec["ocr_pages"] = sorted(got)
            if not got:
                rec["warnings"].append(how)
            empty = [i for i, t in enumerate(pages, 1) if len(t.strip()) < MIN_PAGE_CHARS]
        rec["extraction"] = method + ("+ocr" if rec["ocr_pages"] else "")
        rec["empty_pages"] = empty
        rec["garbled_pages"] = [i for i, t in enumerate(pages, 1) if i not in empty and is_garbled_page(t)]
        if rec["garbled_pages"]:
            rec["warnings"].append("garbled/broken-font glyphs detected on pages %s; inspect visually or via OCR" % rec["garbled_pages"])
        if pages and len(empty) == len(pages):
            rec["extraction"] = "no_text_layer"
            rec["warnings"].append("no text layer on any page; OCR %s" % ("failed/unavailable" if ocr else "not attempted (rerun index with --ocr or --render-suspect)"))
    elif suffix == ".docx":
        try:
            text = _extract_docx_text(path)
        except Exception as exc:  # noqa: BLE001
            rec.update(extraction="failed", page_count=0, empty_pages=[], garbled_pages=[])
            rec["warnings"].append(str(exc))
            return rec, None
        rec["media_type"], rec["extraction"] = "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx-xml"
        pages = [text]
        rec["empty_pages"] = []
        rec["garbled_pages"] = []
        if len(text.strip()) < MIN_PAGE_CHARS:
            rec["extraction"] = "empty_text"
        per_file_lines = True
    else:
        text, enc = _decode_text(path.read_bytes())
        if enc != "utf-8-sig":
            rec["warnings"].append("decoded as %s" % enc)
        if suffix in (".html", ".htm", ".xml"):
            text = html_to_text(text)
            rec["media_type"], rec["extraction"] = "text/html", "html-to-text"
        else:
            rec["media_type"], rec["extraction"] = "text/plain", "text:" + enc.replace("-sig", "")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        pages = text.split("\f") if "\f" in text else [text]
        rec["empty_pages"] = [i for i, t in enumerate(pages, 1) if len(t.strip()) < MIN_PAGE_CHARS] if len(pages) > 1 else []
        rec["garbled_pages"] = []
        if len(text.strip()) < MIN_PAGE_CHARS:
            rec["extraction"] = "empty_text"
        per_file_lines = True
    page_structs, base = [], 0
    for i, t in enumerate(pages, 1):
        page_structs.append({"page": i, "text": t, "char_count": len(t.strip()),
                             "line_base": base if per_file_lines else 0,
                             "paragraphs": build_page_struct(i, t, line_base=base if per_file_lines else 0)})
        if per_file_lines:
            base += t.count("\n")
    attach_sections(page_structs)
    md, basis = sniff_metadata(pages, info, path.name)
    rec["page_count"] = len(pages)
    rec["line_numbering"] = "file lines" if per_file_lines else "lines within PDF page"
    rec["metadata"], rec["metadata_basis"] = md, basis
    idx = {"source_id": sid, "file_name": path.name, "sha256": rec["sha256"], "extraction": rec["extraction"],
           "line_numbering": rec["line_numbering"], "pages": page_structs}
    return rec, idx


def readable_text(idx):
    out = ["# %s  file=%s  sha256=%s  extraction=%s  lines=%s" % (idx["source_id"], idx["file_name"], idx["sha256"][:12],
                                                                  idx["extraction"], idx["line_numbering"]),
           "# Each block: [source page paragraph-id lines kind:label section]. Copy quotes verbatim from the text lines.", ""]
    for pg in idx["pages"]:
        out.append("=== %s page %d ===" % (idx["source_id"], pg["page"]))
        if pg["char_count"] < MIN_PAGE_CHARS:
            out.append("[NO TEXT LAYER / EMPTY PAGE - content unreadable, do not call it 'not reported']")
        if "layout" in (idx.get("extraction") or ""):
            for n, line in enumerate(pg["text"].split("\n"), 1):
                if line.strip():
                    out.append("L%03d| %s" % (n, line.rstrip()))
            out.append("")
            continue
        for p in pg["paragraphs"]:
            tag = p["kind"] if not p["label"] else "%s:%s" % (p["kind"], p["label"])
            sec = (" | " + p["section"][:50]) if p.get("section") and p["kind"] != "heading" else ""
            out.append("[%s p%d %s L%d-%d %s%s]" % (idx["source_id"], pg["page"], p["pid"], p["line_start"], p["line_end"], tag, sec))
            out.append(p["text"])
            out.append("")
    return "\n".join(out)


SOURCE_EXT = (".pdf", ".txt", ".md", ".html", ".htm", ".xml", ".tex", ".csv", ".tsv", ".docx")
SKIP_NAMES = ("task.md", "readme.md", "instructions.md", "prompt.md")


def discover_inputs(inputs):
    files = []
    for item in inputs:
        p = Path(item)
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if (f.is_file() and not f.is_symlink() and f.suffix.lower() in SOURCE_EXT
                        and f.name.lower() not in SKIP_NAMES and not any(part.startswith(".") for part in f.parts)):
                    files.append(f)
    seen, uniq = set(), []
    for f in files:
        r = f.resolve()
        if r not in seen:
            seen.add(r)
            uniq.append(f)
    return uniq


def case_text_sources(case, work):
    """Long string fields inside case.json (English or Chinese passages) become text sources."""
    found = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k != "output_contract":
                    walk(v, path + [str(k)])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [str(i)])
        elif isinstance(node, str) and len(node) >= 100:
            cjk_count = len(re.findall(r"[\u4e00-\u9fff]", node))
            if (len(node) >= 400 and len(node.split()) >= 55) or cjk_count >= 80:
                found.append((".".join(path), node))
    walk(case, [])
    files = []
    for name, text in found:
        p = Path(work) / "case_text" / ("case.%s.txt" % re.sub(r"[^\w.-]+", "_", name)[:80])
        write_text(p, text)
        files.append((p, name))
    return files


# ----------------------------------------------------------------------------- contract helpers
def contract_schema(contract):
    """Normalise common output_contract shapes into a JSON-Schema-like dict."""
    if contract is None:
        return None
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except ValueError:
            keys = list(dict.fromkeys(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", contract) or
                                      re.findall(r"\b([a-z]+_[a-z0-9_]+|case_id|status|claims|sources)\b", contract)))
            return {"type": "object", "properties": {k: {} for k in keys}, "required": keys, "_from_text": True}
    if isinstance(contract, list):
        props, req = {}, []
        for it in contract:
            if isinstance(it, str):
                props[it] = {}
                req.append(it)
            elif isinstance(it, dict) and "name" in it:
                props[it["name"]] = {k: v for k, v in it.items() if k not in ("name", "required")}
                if it.get("required", True):
                    req.append(it["name"])
        return {"type": "object", "properties": props, "required": req}
    if isinstance(contract, dict):
        for key in ("schema", "json_schema", "result_schema"):
            if isinstance(contract.get(key), dict):
                return contract_schema(contract[key])
        if "properties" in contract:
            return contract
        if isinstance(contract.get("fields"), (list, dict)):
            return contract_schema(contract["fields"])
        if isinstance(contract.get("required_fields"), list):
            keys = contract["required_fields"]
            return {"type": "object", "properties": {k: {} for k in keys}, "required": keys}
        props = {}
        for k, v in contract.items():
            if isinstance(v, dict):
                props[k] = v
            elif isinstance(v, str) and v in ("string", "number", "integer", "boolean", "array", "object", "null"):
                props[k] = {"type": v}
            else:
                props[k] = {"description": v} if isinstance(v, str) else {}
        return {"type": "object", "properties": props, "required": list(props)}
    return None


def _types(schema):
    t = schema.get("type") if isinstance(schema, dict) else None
    if isinstance(t, list):
        return t
    return [t] if isinstance(t, str) else []


def _resolve_ref(schema, root):
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < 20:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            return {}
        node = root
        for part in ref[2:].split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        schema = node
        seen += 1
    return schema if isinstance(schema, dict) else {}


def _json_equal(a, b):
    """JSON Schema equality: bool != int/float; numeric values compare mathematically."""
    a_num = isinstance(a, (int, float)) and not isinstance(a, bool)
    b_num = isinstance(b, (int, float)) and not isinstance(b, bool)
    if a_num or b_num:
        return a_num and b_num and a == b
    if isinstance(a, list) or isinstance(b, list):
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) or isinstance(b, dict):
        return isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def validate(value, schema, root, path, issues, depth=0, harness_root=False):
    """JSON-Schema core validator with exact bool/int typing and optional Bohrium harness-contract mode."""
    if depth > 30:
        return
    if schema is False:
        issues.append("%s: value forbidden by false schema" % path)
        return
    if not isinstance(schema, dict):
        return
    schema = _resolve_ref(schema, root)
    if isinstance(schema.get("allOf"), list):
        for sub in schema["allOf"]:
            validate(value, sub, root, path, issues, depth + 1)
    for key, exact_one in (("anyOf", False), ("oneOf", True)):
        if isinstance(schema.get(key), list):
            ok_branches = 0
            for sub in schema[key]:
                tmp = []
                validate(value, sub, root, path, tmp, depth + 1)
                if not tmp:
                    ok_branches += 1
            if ok_branches == 0 or (exact_one and ok_branches != 1):
                issues.append("%s: %s matched %d branches" % (path, key, ok_branches))
            return
    if "not" in schema:
        tmp = []
        validate(value, schema["not"], root, path, tmp, depth + 1)
        if not tmp:
            issues.append("%s: value matches forbidden 'not' schema" % path)
    types = _types(schema)
    tmap = {"string": str, "boolean": bool, "object": dict, "array": list}
    if types:
        good = False
        for t in types:
            if (t == "null" and value is None) or \
               (t == "integer" and isinstance(value, int) and not isinstance(value, bool)) or \
               (t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)) or \
               (t in tmap and isinstance(value, tmap[t])):
                good = True
        if not good:
            issues.append("%s: expected %s, got %s" % (path, "/".join(types), type(value).__name__))
            return
    if "enum" in schema and not any(_json_equal(value, opt) for opt in schema["enum"]):
        issues.append("%s: %r not in enum %s" % (path, value, schema["enum"]))
    if "const" in schema and not _json_equal(value, schema["const"]):
        issues.append("%s: must equal %r" % (path, schema["const"]))
    if isinstance(value, dict):
        props = schema.get("properties", {}) or {}
        req = list(schema.get("required", []) or [])
        if harness_root:
            req = list(dict.fromkeys(req + list(props.keys())))
        for r in req:
            if r not in value:
                issues.append("%s: missing required field '%s'" % (path, r))
        for k, v in value.items():
            if k in props:
                validate(v, props[k], root, "%s.%s" % (path, k), issues, depth + 1)
            elif schema.get("additionalProperties") is False:
                if not (harness_root and k == "case_id"):
                    issues.append("%s: field '%s' not allowed by contract" % (path, k))
            elif isinstance(schema.get("additionalProperties"), dict):
                validate(v, schema["additionalProperties"], root, "%s.%s" % (path, k), issues, depth + 1)
        if isinstance(schema.get("minProperties"), int) and len(value) < schema["minProperties"]:
            issues.append("%s: fewer than minProperties %d" % (path, schema["minProperties"]))
        if isinstance(schema.get("maxProperties"), int) and len(value) > schema["maxProperties"]:
            issues.append("%s: more than maxProperties %d" % (path, schema["maxProperties"]))
    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            issues.append("%s: needs at least %d items" % (path, schema["minItems"]))
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            issues.append("%s: at most %d items allowed" % (path, schema["maxItems"]))
        if schema.get("uniqueItems"):
            for i, v in enumerate(value):
                if any(_json_equal(v, prev) for prev in value[:i]):
                    issues.append("%s[%d]: duplicate array item" % (path, i))
        items_s = schema.get("items")
        if isinstance(items_s, list):
            for i, sub in enumerate(items_s):
                if i < len(value):
                    validate(value[i], sub, root, "%s[%d]" % (path, i), issues, depth + 1)
            add_i = schema.get("additionalItems", True)
            for i in range(len(items_s), len(value)):
                if add_i is False:
                    issues.append("%s[%d]: additional array item forbidden" % (path, i))
                elif isinstance(add_i, dict):
                    validate(value[i], add_i, root, "%s[%d]" % (path, i), issues, depth + 1)
        elif isinstance(items_s, dict):
            for i, v in enumerate(value):
                validate(v, items_s, root, "%s[%d]" % (path, i), issues, depth + 1)
    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            issues.append("%s: shorter than minLength %d" % (path, schema["minLength"]))
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            issues.append("%s: longer than maxLength %d" % (path, schema["maxLength"]))
        if isinstance(schema.get("pattern"), str):
            try:
                if not re.search(schema["pattern"], value):
                    issues.append("%s: does not match pattern %s" % (path, schema["pattern"]))
            except re.error:
                pass
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for kw, fn in (("minimum", lambda a, b: a < b), ("maximum", lambda a, b: a > b),
                       ("exclusiveMinimum", lambda a, b: a <= b), ("exclusiveMaximum", lambda a, b: a >= b)):
            if kw in schema and isinstance(schema[kw], (int, float)) and fn(value, schema[kw]):
                issues.append("%s: violates %s %s" % (path, kw, schema[kw]))
        if "multipleOf" in schema and isinstance(schema["multipleOf"], (int, float)) and schema["multipleOf"] > 0:
            try:
                q = Decimal(str(value)) / Decimal(str(schema["multipleOf"]))
                if q != q.to_integral_value():
                    issues.append("%s: not a multipleOf %s" % (path, schema["multipleOf"]))
            except (InvalidOperation, ValueError):
                pass


def placeholder(schema, key=None):
    schema = schema or {}
    types = _types(schema)
    if schema.get("enum"):
        for v in ("partial", "partially_completed", "partial_success", "in_progress", "undeterminable"):
            if v in schema["enum"]:
                return v
        return None if ("null" in types or None in schema["enum"]) else schema["enum"][0]
    if "null" in types:
        return None
    if "array" in types:
        return []
    if "object" in types:
        return {}
    if "string" in types:
        return ""
    if key in ("status", "run_status"):
        return "partial"
    return None


# ----------------------------------------------------------------------------- index command
def _public_source(s):
    md = s.get("metadata", {}) or {}
    return {"source_id": s["source_id"], "file_name": s["file_name"], "sha256": s["sha256"],
            "title": md.get("title"), "authors": md.get("authors") or [], "year": md.get("year"),
            "doi": md.get("doi"), "version": md.get("version"), "extraction": s.get("extraction")}


def cmd_index(args):
    work = Path(args.work or default_work())
    case = read_json(args.case) if args.case else None
    inputs = args.input if args.input else (["/input"] if Path("/input").exists() else [])
    if not inputs and case is None:
        raise NpeError("give --input (files or directories) and/or --case", 2)
    files = discover_inputs(inputs)
    case_files = case_text_sources(case, work) if case is not None else []
    if args.case:
        files = [f for f in files if f.resolve() != Path(args.case).resolve()]
    sources, summary_src = [], []
    origin = {str(p): name for p, name in case_files}
    for n, f in enumerate(files + [p for p, _ in case_files], 1):
        sid = "src-%d" % n
        rec, idx = index_source(f, sid, ocr=args.ocr)
        if str(f) in origin:
            rec["origin"] = "case.json field %s" % origin[str(f)]
        if isinstance(case, dict):
            hints = {k: case[k] for k in ("title", "doi", "authors", "year", "version", "paper_title", "citation", "source")
                     if k in case and isinstance(case[k], (str, int, list))}
            if hints:
                rec["case_metadata_hints"] = hints
        sources.append(rec)
        if idx is not None:
            write_json(work / "index" / ("%s.json" % sid), idx)
            write_text(work / "read" / ("%s.txt" % sid), readable_text(idx))
            has_tables = any(
                p.get("kind") in ("table_caption", "table_or_figure_text") or (p.get("label") or "").startswith("Table")
                for pg in idx["pages"] for p in pg["paragraphs"]
            )
            want_layout = (args.layout or has_tables) and not getattr(args, "no_layout", False)
            if want_layout and rec.get("media_type") == "application/pdf" and rec.get("extraction") != "no_text_layer":
                try:
                    lidx = index_layout_variant(f, sid)
                    lrec = {k: v for k, v in rec.items()}
                    lrec.update(source_id=lidx["source_id"], extraction=lidx["extraction"], variant_of=sid,
                                line_numbering=lidx["line_numbering"])
                    sources.append(lrec)
                    summary_src.append({"source_id": lrec["source_id"], "file_name": lrec["file_name"], "extraction": lrec["extraction"],
                                        "variant_of": sid, "use": "table rows / column alignment"})
                    write_json(work / "index" / ("%s.json" % lidx["source_id"]), lidx)
                    write_text(work / "read" / ("%s.txt" % lidx["source_id"]), readable_text(lidx))
                except NpeError as exc:
                    rec["warnings"].append(str(exc))
            if rec.get("media_type") == "application/pdf":
                render_set = set()
                if getattr(args, "render_suspect", False):
                    render_set.update(rec.get("empty_pages") or [])
                    render_set.update(rec.get("garbled_pages") or [])
                if getattr(args, "render_pages", None):
                    render_set.update(parse_page_spec(args.render_pages, rec.get("page_count") or 0))
                if render_set:
                    rec["rendered_pages"] = render_pdf_pages(f, sorted(render_set), work / "rendered_pages")
        summary_src.append({k: rec.get(k) for k in ("source_id", "file_name", "extraction", "page_count", "empty_pages", "garbled_pages", "rendered_pages", "warnings") if rec.get(k) not in (None, []) or k in ("source_id", "file_name", "extraction", "page_count", "empty_pages", "warnings")})
    write_json(work / "sources.json", {"tool": TOOL_VERSION, "sources": sources})
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    draft_path = work / "draft.json"
    if not draft_path.exists():
        skel = read_json(SKILL_DIR / "assets" / "draft-template.json")
        skel.pop("_comment", None)
        skel["case_id"] = case_id
        skel["source_overrides"] = {}
        for s in sources:
            md = s.get("metadata") or {}
            skel["source_overrides"][s["source_id"]] = {
                "title": md.get("title") or md.get("title_guess"), "authors": md.get("authors") or [],
                "year": md.get("year"), "doi": md.get("doi"), "version": md.get("version"),
                "basis": "TODO: confirm title/authors/year/doi/version on page 1 and write e.g. 'src-1 p1 header'"}
        skel["claims"] = []
        write_json(draft_path, skel)
    out = Path(args.output) if args.output else (Path("/app/output/result.json") if Path("/app").is_dir() else None)
    checkpoint = None
    if out is not None and not out.exists():
        early = {"case_id": case_id, "status": "partial",
                 "run_status": {"status": "partial", "reasons": ["checkpoint written by `npe.py index`; extraction in progress"],
                                "manual_takeover": []},
                 "sources": [_public_source(s) for s in sources], "claims": [],
                 "uncertainties": ["extraction not finished (checkpoint)"]}
        schema = contract_schema(case.get("output_contract")) if isinstance(case, dict) and case.get("output_contract") else None
        if schema:
            early = map_to_contract(early, schema, {}, {})
        write_json(out, early)
        write_text(work / ".checkpoint_sha", sha256_file(out) + "\n")
        checkpoint = str(out)
    summary = {"case_id": case_id, "work": str(work), "sources": summary_src,
               "read_files": [str(work / "read" / ("%s.txt" % s["source_id"])) for s in sources if (work / "read" / ("%s.txt" % s["source_id"])).exists()],
               "draft": str(draft_path), "checkpoint": checkpoint,
               "metadata_hints": {s["source_id"]: dict(s.get("metadata") or {}, basis=s.get("metadata_basis")) for s in sources}}
    bad = [s["source_id"] for s in sources if s.get("extraction") in ("failed", "no_text_layer", "empty_text")]
    if not sources:
        summary["ATTENTION"] = "no source files found in %s; if the paper is inaccessible report status undeterminable with the reason" % inputs
    elif bad:
        summary["ATTENTION"] = ("sources without usable text: %s -> rerun with --ocr if available; otherwise report partial/"
                                "undeterminable for affected content, never 'not reported'" % bad)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 3 if (not sources or len(bad) == len(sources)) else 0


# ----------------------------------------------------------------------------- locating quotes
class Corpus:
    def __init__(self, work):
        self.work = Path(work)
        sj = self.work / "sources.json"
        if not sj.exists():
            raise NpeError("no %s - run `npe.py index` first" % sj, 2)
        self.sources = {s["source_id"]: s for s in read_json(sj)["sources"]}
        self.idx = {}
        for sid in self.sources:
            p = self.work / "index" / ("%s.json" % sid)
            if p.exists():
                self.idx[sid] = read_json(p)
        self._cache = {}

    def _skel(self, sid, page, drop):
        key = (sid, page, drop)
        if key not in self._cache:
            self._cache[key] = _norm_char_stream(self.idx[sid]["pages"][page - 1]["text"], drop)
        return self._cache[key]

    @staticmethod
    def _boundary_ok(text, start, end, quote):
        """Reject matches that cut through a word/number or merge separate numbers across whitespace."""
        q = quote.strip()
        if not q:
            return False
        if q[0].isalnum() and start > 0 and text[start - 1].isalnum():
            return False
        if q[0].isdigit() and start > 1 and text[start - 1] in ".," and text[start - 2].isdigit():
            return False
        if q[-1].isalnum() and end + 1 < len(text) and text[end + 1].isalnum():
            if not (q[-1].isalpha() and text[end + 1].isdigit()):  # allow glued footnote markers: "countries1"
                return False
        if q[-1].isdigit() and end + 2 < len(text) and text[end + 1] in ".," and text[end + 2].isdigit():
            return False
        # Prevent unbroken numbers in quote (e.g. '15.5') from matching across separate table cells ('1   5.5')
        matched_span = text[start:end + 1]
        span_grouped = re.sub(r"(?<=\d)[ \u00a0\u2009\u202f](?=\d{3}(?!\d))", "", matched_span)
        for nm in re.finditer(r"(?<!\d)\d+(?:\.\d+)?(?!\d)", q):
            tok = nm.group(0)
            if len(tok) >= 2 and tok not in matched_span and tok not in span_grouped:
                return False
        return True

    def locate(self, quote, source_id=None, page_hint=None):
        """Return (matches, method). method in exact | normalized | normalized+dehyphenated | not_found | too_short."""
        sids = [source_id] if source_id in self.idx else list(self.idx)
        for drop, method in ((False, "normalized"), (True, "normalized+dehyphenated")):
            qk = _norm_char_stream(quote or "", drop)[0]
            if len(qk) < 4:
                return [], "too_short"
            found = []
            for sid in sids:
                pages = self.idx[sid]["pages"]
                for pg in pages:
                    sk, mp = self._skel(sid, pg["page"], drop)
                    text = pg["text"]
                    s = sk.find(qk)
                    while s != -1:
                        st, en = mp[s], mp[s + len(qk) - 1]
                        if self._boundary_ok(text, st, en, quote):
                            found.append({"source_id": sid, "page": pg["page"], "page_end": pg["page"],
                                          "char_start": st, "char_end": en + 1,
                                          "exact": " ".join(text[st:en + 1].split()) == " ".join(quote.split())})
                        s = sk.find(qk, s + 1)
                if not found:  # quote spanning a page break
                    for pg in pages[:-1]:
                        a, b = pg["text"], pages[pg["page"]]["text"]
                        sk, mp = _norm_char_stream(a + "\n" + b, drop)
                        off = len(a) + 1
                        s = sk.find(qk)
                        if s != -1:
                            st, en = mp[s], mp[s + len(qk) - 1]
                            if st < off <= en:
                                found.append({"source_id": sid, "page": pg["page"], "page_end": pg["page"] + 1,
                                              "char_start": st, "char_end": en + 1 - off, "exact": False})
            if found:
                if page_hint:
                    found.sort(key=lambda m: (m["page"] != page_hint, m["page"]))
                if method == "normalized" and any(m["exact"] for m in found):
                    method = "exact"
                return found, method
        return [], "not_found"

    def paragraph_at(self, sid, page, char_pos):
        paras = self.idx[sid]["pages"][page - 1]["paragraphs"]
        best = None
        for p in paras:
            if p["char_start"] <= char_pos <= p["char_end"]:
                return p
            if p["char_start"] <= char_pos:
                best = p
        return best

    def line_of(self, sid, page, char_pos):
        pg = self.idx[sid]["pages"][page - 1]
        return pg.get("line_base", 0) + pg["text"].count("\n", 0, char_pos) + 1

    def nearest(self, quote, source_id=None, k=3):
        qw = set(w.lower() for w in words(quote))
        cands = []
        for sid, idx in self.idx.items():
            if source_id and sid != source_id:
                continue
            for pg in idx["pages"]:
                for p in pg["paragraphs"]:
                    for s in re.split(r"(?<=[.!?;])\s+", p["text"]):
                        sw = set(w.lower() for w in words(s))
                        if sw:
                            ov = len(qw & sw) / max(1, len(qw))
                            if ov >= 0.3:
                                r = difflib.SequenceMatcher(None, quote.lower(), s.lower()).ratio()
                                cands.append((round(ov + r, 3), sid, pg["page"], p["pid"], s))
        cands.sort(key=lambda c: -c[0])
        return [{"source_id": c[1], "page": c[2], "paragraph": c[3], "sentence": c[4], "score": c[0]} for c in cands[:k]]


def cmd_find(args):
    corpus = Corpus(args.work or default_work())
    q = " ".join(args.query)
    matches, method = corpus.locate(q, args.source)
    res = {"query": q, "method": method, "matches": []}
    for m in matches[:10]:
        para = corpus.paragraph_at(m["source_id"], m["page"], m["char_start"])
        res["matches"].append({"source_id": m["source_id"], "page": m["page"], "paragraph": para and para["pid"],
                               "section": para and para.get("section"), "kind": para and para["kind"],
                               "label": para and para.get("label"),
                               "line": corpus.line_of(m["source_id"], m["page"], m["char_start"]),
                               "context": para and para["text"][:400]})
    if not matches:
        kws = [w.lower() for w in args.query if len(w) > 2]
        hits = []
        for sid, idx in corpus.idx.items():
            for pg in idx["pages"]:
                for p in pg["paragraphs"]:
                    t = p["text"].lower()
                    sc = sum(1 for w in kws if w in t)
                    if sc:
                        hits.append((sc, sid, pg["page"], p["pid"], p["text"][:300]))
        hits.sort(key=lambda h: -h[0])
        res["keyword_hits"] = [{"score": h[0], "source_id": h[1], "page": h[2], "paragraph": h[3], "text": h[4]} for h in hits[:8]]
        res["nearest_sentences"] = corpus.nearest(q, args.source)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


# ----------------------------------------------------------------------------- QC rules (see references/qc-rules.md)
HEDGE_RE = re.compile(
    r"\b(may|might|could|suggests?|suggested|suggesting|possibl[ey]|likely|unlikely|potential(?:ly)?|"
    r"hypothes\w+|propose[sd]?|appears?|seems?|presumabl[ey]|perhaps|speculat\w+|expect(?:s|ed)?|preliminary)\b|"
    r"(?:可能|或许|提示|推测|假设|初步|似乎|倾向于|表明可能)",
    re.I,
)
NEG_RE = re.compile(
    r"\b(not|no|never|neither|nor|without|fail(?:s|ed)?|unable|lack(?:s|ed|ing)?|absence|absent|"
    r"none|cannot|non-?significant|insignificant)\b|n't\b|\bn\.s\.|"
    r"(?:未观察到|无显著|不显著|未达到显著|未发现|没有差异|无差异|无效|未影响|并非|不存在)",
    re.I,
)
NONSIG_RE = re.compile(
    r"\b(not\s+significant|no\s+significant\s+difference|did\s+not\s+differ\s+significantly|"
    r"non-?significant|insignificant|p\s*>\s*0\.05|p\s*=\s*0\.[1-9])\b|\bn\.s\.|"
    r"(?:无统计学显著|差异无显著|无显著差异|不显著|未达显著)",
    re.I,
)
ASSOC_RE = re.compile(r"\b(associat\w+|correlat\w+|linked|relationship|related to|odds ratio|hazard ratio)\b|(?:相关|关联|联系)", re.I)
CAUSAL_RE = re.compile(
    r"\b(caus\w+|lead[s]? to|led to|result(?:s|ed)? in|induc\w+|due to|because|effect of|"
    r"randomi[sz]ed|knock-?out|knock-?down|activat\w+|inhibit\w+|block\w+|suppress\w+)\b|"
    r"(?:导致|引起|诱发|激活|抑制|阻断|因果|随机对照|敲除)",
    re.I,
)
RESULT_VERBS = re.compile(
    r"\b(increase[sd]?|decrease[sd]?|reduce[sd]?|improve[sd]?|cause[sd]?|outperform\w*|achieve[sd]?|"
    r"inhibit\w*|activate[sd]?|enable[sd]?|predict\w*|correlate[sd]?|bind[s]?|produce[sd]?|"
    r"require[sd]?|prevent\w*|exceed\w*)\b|"
    r"(?:升高|降低|增加|减少|提高|抑制|激活|导致|优于|相关|预测|结合)",
    re.I,
)
STOP = set("the a an of in on for to and or with by from as at is are was were be been this that these those its it their "
           "we our study paper data using used use based than more less which into per".split())
STRONG_SCOPE = re.compile(r"\b(all|always|every|any|universally|in general|never|proves?|definitively)\b|(?:所有|总是|绝不|普遍|完全证明|必然)", re.I)
BARE_PRONOUN_SUBJECTS = {
    "it", "this", "that", "they", "these", "those", "we", "our", "us", "here",
    "the authors", "authors", "this study", "the study", "this paper", "the paper",
    "the experiment", "this work", "它", "这", "该研究", "本研究", "本文", "我们", "作者",
}


def _safe_eval_arith(expr):
    """Evaluate basic arithmetic (+ - * / unary +/-) safely via AST; forbids ** exponentiation DoS."""
    tree = ast.parse(expr, mode="eval")
    ops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
    }
    uops = {ast.UAdd: lambda a: +a, ast.USub: lambda a: -a}

    def _ev(node):
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in uops:
            return uops[type(node.op)](_ev(node.operand))
        raise ValueError("unsupported arithmetic expression node: %s" % type(node).__name__)

    res = _ev(tree)
    if not math.isfinite(res):
        raise ValueError("non-finite calculation result")
    return res


def _content_tokens(label):
    toks = [t.lower() for t in re.findall(r"[A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f\-]{2,}|\d+[A-Za-z]+|[A-Z]{2,}\d*|[\u4e00-\u9fff]{2,}", label or "")]
    return [t for t in toks if t not in STOP]


def _stem(t):
    for suf in ("ations", "ation", "ings", "ing", "ions", "ion", "ies", "ed", "es", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def _mentions(label, text):
    toks = _content_tokens(label)
    if not toks:
        return True
    low = norm_key(text)
    hit = sum(1 for t in toks if _stem(norm_key(t)) in low)
    return hit / len(toks) >= 0.5 or hit >= 2


def qc_claim(c, vocab_ids, vocab_flags, ctx_text):
    """Deterministic, reproducible checks. Each issue: rule id, severity (error|warning|info), message."""
    issues = []

    def add(rule, sev, msg):
        issues.append({"rule": rule, "severity": sev, "claim_id": c["claim_id"], "message": msg})

    ev = c["evidence"]
    quotes = " ".join(e.get("quote", "") for e in ev)
    stmt = c.get("statement") or ""
    kind, etype, verdict = c.get("claim_kind"), c.get("evidence_type"), c.get("verdict")
    quals = c.get("qualifiers") or {}
    pred = c.get("predicate")
    if not stmt.strip():
        add("Q01_missing_statement", "error", "statement is empty")
    if isinstance(pred, str) and pred.startswith(("does_not_", "not_", "no_")):
        add("Q02_negated_predicate", "error", "invented negated predicate %r; use base predicate with polarity='negative'" % pred)
    elif pred not in vocab_ids:
        add("Q02_unknown_predicate", "error", "predicate %r not in controlled vocabulary (references/relations.json or draft.external_vocabulary)" % pred)
    flags = vocab_flags.get(pred, [])
    if pred == "other" and not c.get("predicate_note"):
        add("Q02_other_without_note", "warning", "predicate 'other' requires predicate_note")
    subj_lbl = ((c.get("subject") or {}).get("label") or "").strip()
    if not subj_lbl:
        add("Q03_missing_subject", "error", "subject label missing")
    elif subj_lbl.lower() in BARE_PRONOUN_SUBJECTS:
        add("Q03_unresolved_anaphora", "warning", "subject %r is an unresolved pronoun or generic reference; resolve to the concrete entity (keep original in source_term)" % subj_lbl)
    if not (c.get("object") or {}).get("label") and (c.get("object") or {}).get("value") in (None, ""):
        add("Q03_missing_object", "error", "object label/value missing")
    if (etype in ("direct", "indirect") or verdict in ("supported", "partially_supported", "contradicted")) and not ev:
        add("Q04_no_evidence", "error", "evidence_type=%s / verdict=%s but no evidence quote" % (etype, verdict))
    if verdict == "contradicted" and not any(e.get("role") == "refutes" for e in ev):
        add("Q04_contradiction_role", "warning", "verdict contradicted but no evidence has role=refutes")
    if verdict in ("not_reported", "undeterminable") and not c.get("search_scope"):
        add("Q04_scope_missing", "warning", "%s needs search_scope (which pages/sections/terms were searched)" % verdict)
    if etype == "direct" and verdict in ("not_reported", "undeterminable"):
        add("Q04_verdict_evidence_mismatch", "warning", "verdict %s with direct evidence; check verdict" % verdict)
    for e in ev:
        if e.get("match") == "not_found":
            add("Q05_quote_not_found", "error", "%s quote not found in %s: %r" % (e["evidence_id"], e.get("source_id") or "any source", e.get("quote", "")[:120]))
        elif e.get("match") == "unknown_source":
            add("Q05_unknown_source", "error", "%s references unknown source %r" % (e["evidence_id"], e.get("source_id")))
        elif e.get("match") == "too_short":
            add("Q05_quote_too_short", "error", "%s quote too short to locate unambiguously" % e["evidence_id"])
        elif (e.get("occurrences") or 1) > 1:
            add("Q05_ambiguous_quote", "info", "%s quote occurs %d times; first match on the hinted page used" % (e["evidence_id"], e["occurrences"]))
        q = e.get("quote", "")
        if re.search(r"\.\.\.|\u2026|\[\s*\.\.\.\s*\]", q):
            add("Q05_ellipsis_quote", "error", "%s uses an ellipsis; split into separate contiguous quotes" % e["evidence_id"])
        nw = len(q.split())
        ncjk = len(re.findall(r"[\u4e00-\u9fff]", q))
        if nw > 60 or ncjk > 220 or len(re.findall(r"[.!?。！？](?:\s|$)", q.strip()[:-1] if q.strip() else q)) > 2:
            add("Q06_evidence_not_minimal", "warning", "%s is %d words (%d CJK chars) / multi-sentence; cut to the minimal sufficient span" % (e["evidence_id"], nw, ncjk))
        if e.get("ocr"):
            add("Q06_ocr_evidence", "warning", "%s comes from OCR text; verify against the page image" % e["evidence_id"])
    if ev and verdict not in ("contradicted", "not_reported", "undeterminable"):
        allowed = numbers_in(quotes) | numbers_in(c.get("derivation") or "")
        num_text = " ".join([stmt, str((c.get("object") or {}).get("value") or "")] +
                            [str(v) for k, v in quals.items() if v is not None and k not in ("figure", "table", "section", "page")])
        missing = []
        for m in NUM_RE.finditer(num_text):
            tok = m.group(0).lstrip("+")
            pre = num_text[max(0, m.start() - 12):m.start()].lower()
            if re.search(r"(fig(?:ure)?\.?|table|section|sec\.|eq\.?|equation|step|phase|version|v|ref\.?|图|表|公式|第)\s*$", pre):
                continue
            if tok in allowed or tok.replace(",", "").lstrip("-") in allowed:
                continue
            missing.append(tok)
        ctx_nums = numbers_in(ctx_text)
        hard = sorted(set(t for t in missing if t not in ctx_nums and t.replace(",", "").lstrip("-") not in ctx_nums))
        soft = sorted(set(missing) - set(hard))
        if hard:
            add("Q07_number_not_in_evidence", "error" if etype == "direct" else "warning",
                "numbers %s in the claim occur neither in its evidence quotes%s nor in their paragraphs" % (hard, "" if etype == "direct" else " / derivation"))
        if soft:
            add("Q07_number_from_context", "warning",
                "numbers %s come from the surrounding paragraph, not the quote; add a short context quote that carries them" % soft)
    calc = c.get("calc")
    if calc:
        expr = str(calc.get("expression", ""))
        if not re.fullmatch(r"[\d\s.+\-*/()]+", expr) or "**" in expr or "//" in expr:
            add("Q14_calc_invalid", "error", "calc.expression may only contain numbers and + - * / ( )")
        else:
            try:
                val = _safe_eval_arith(expr)
                want = float(calc.get("result"))
                tol = float(calc.get("tolerance", max(abs(want) * 0.005, 0.5 * 10 ** -_decimals(calc.get("result")))))
                if abs(val - want) > tol:
                    add("Q14_calc_mismatch", "error", "calc %s = %.6g, but claim states %s" % (expr, val, calc.get("result")))
                consts = set(str(k) for k in (calc.get("constants") or {}))
                ev_nums = numbers_in(quotes)
                bad = [t for t in re.findall(r"\d+(?:\.\d+)?", expr) if t not in ev_nums and t not in consts]
                if bad:
                    add("Q14_calc_operand_unsupported", "warning", "calc operands %s are neither in the evidence nor declared constants" % bad)
            except (SyntaxError, ZeroDivisionError, TypeError, ValueError) as exc:
                add("Q14_calc_invalid", "error", "calc could not be evaluated: %s" % exc)
    elif etype == "indirect" and re.search(r"\d", c.get("derivation") or ""):
        add("Q14_calc_missing", "info", "numeric derivation without a machine-checkable calc {expression, result}")
    if etype == "indirect" and not c.get("derivation"):
        add("Q07_indirect_without_derivation", "warning", "indirect evidence needs a derivation (premises + reasoning)")
    nwords = len(stmt.split())
    scjk = len(re.findall(r"[\u4e00-\u9fff]", stmt))
    verbs = sorted(set(v.lower() for v in RESULT_VERBS.findall(stmt)))
    if nwords > 45 or scjk > 160:
        add("Q08_over_broad", "warning", "statement has %d words (%d CJK chars); atomic claims are usually <= 40 words / <= 140 CJK chars" % (nwords, scjk))
    if ";" in stmt or "；" in stmt or len(verbs) >= 3 or (len(verbs) >= 2 and re.search(r"\b(and|while|whereas|but|respectively)\b|(?:并|且|同时|而|分别)", stmt)):
        add("Q08_compound_claim", "warning", "statement looks compound (%s); one relation per claim" % (", ".join(verbs) or ";"))
    if ev and STRONG_SCOPE.search(stmt) and not STRONG_SCOPE.search(quotes):
        add("Q08_scope_inflation", "warning", "claim uses %r but evidence does not: over-generalisation" % STRONG_SCOPE.search(stmt).group(0))
    if ev:
        hm = HEDGE_RE.search(quotes)
        if c.get("modality", "asserted") == "asserted" and hm and kind != "metadata":
            add("Q09_modality_mismatch", "warning", "evidence is hedged (%r) but modality=asserted" % hm.group(0))
        nm = NEG_RE.search(quotes)
        if c.get("polarity", "positive") == "positive" and nm:
            add("Q09_polarity_check", "info", "evidence contains negation cue %r; confirm polarity=positive" % nm.group(0))
        if c.get("polarity") == "negative" and not nm:
            add("Q09_negative_without_cue", "warning", "polarity=negative but evidence has no negation cue")
        if "causal" in flags and ASSOC_RE.search(quotes) and not CAUSAL_RE.search(quotes):
            add("Q10_relation_type_mismatch", "warning", "causal predicate %r but evidence only states association" % pred)
        if pred == "equal_to" and NONSIG_RE.search(quotes):
            add("Q10_nonsignificance_as_equivalence", "warning", "predicate 'equal_to' bound to non-significant difference evidence; non-significance does not prove equivalence")
        if "associational" in flags and CAUSAL_RE.search(quotes):
            add("Q10_relation_maybe_too_weak", "info", "evidence has causal wording; check if a causal predicate is licensed")
        if "needs_comparator" in flags and not (quals.get("comparator") or (c.get("object") or {}).get("label")):
            add("Q10_missing_comparator", "warning", "predicate %s needs a comparator" % pred)
        if "value_required" in flags and (c.get("object") or {}).get("value") in (None, ""):
            add("Q10_missing_value", "warning", "has_value without object.value")
        for role in ("subject", "object"):
            ent = c.get(role) or {}
            if ent.get("label") and not (_mentions(ent["label"], quotes) or _mentions(ent.get("source_term") or "", quotes)):
                in_ctx = _mentions(ent["label"], ctx_text) or _mentions(ent.get("source_term") or "", ctx_text)
                add("Q11_%s_not_in_evidence" % role, "info" if in_ctx else "warning",
                    "%s %r not mentioned in the evidence%s" % (role, ent["label"], " (resolved from the surrounding paragraph)" if in_ctx
                                                               else " nor its paragraph: entity confusion risk; set source_term or add evidence"))
    if kind == "background" and not c.get("cited_reference"):
        add("Q12_background_claim", "info", "background claim: reported by the paper, not its own finding; set cited_reference if given")
    return issues


def _decimals(v):
    t = str(v)
    return len(t.split(".")[1]) if "." in t else 0


def compute_confidence(c, issues):
    """Rule-based confidence (no invented probabilities): high | medium | low + human-readable basis."""
    errs = [i for i in issues if i["severity"] == "error"]
    warns = [i for i in issues if i["severity"] == "warning"]
    ev = c["evidence"]
    ok = [e for e in ev if e.get("match") in ("exact", "normalized", "normalized+dehyphenated")]
    parts = []
    if ev:
        locs = ", ".join("%s p%s %s L%s-%s (%s)" % (e.get("source_id"), e.get("page"), e.get("paragraph"),
                                                    e.get("line_start"), e.get("line_end"), e.get("match")) for e in ev)
        parts.append("%d/%d evidence quotes verified in source text: %s" % (len(ok), len(ev), locs))
    else:
        parts.append("no evidence quote")
    parts.append("evidence_type=%s" % c.get("evidence_type"))
    if c.get("modality") not in (None, "asserted"):
        parts.append("source modality=%s" % c["modality"])
    verdict = c.get("verdict")
    if verdict in ("not_reported", "undeterminable", "contradicted"):
        parts.append("confidence refers to the verdict '%s'" % verdict)
    if errs:
        level = "low"
    elif verdict == "not_reported":
        level = "medium" if c.get("search_scope") else "low"
        parts.append("absence judged after search_scope: %s" % (c.get("search_scope") or "MISSING"))
    elif verdict == "undeterminable":
        level = "low"
    elif verdict == "contradicted":
        level = "high" if ok and not warns and all(e.get("match") in ("exact", "normalized", "normalized+dehyphenated") for e in ev) else "medium"
    elif not ev or c.get("evidence_type") == "none":
        level = "low"
    elif c.get("evidence_type") == "indirect" or warns or any(e.get("ocr") for e in ev) or c.get("modality") == "hypothesized":
        level = "medium"
    else:
        level = "high"
    if c.get("verdict") == "partially_supported" and level == "high":
        level = "medium"
    rules = sorted(set(i["rule"] for i in errs + warns))
    parts.append("QC: %d error(s), %d warning(s)%s" % (len(errs), len(warns), (" [%s]" % ", ".join(rules)) if rules else ""))
    if c.get("confidence_note"):
        parts.append("agent: " + c["confidence_note"])
    return level, "; ".join(parts)


# ----------------------------------------------------------------------------- build
def _as_entity(v, value_ok=False):
    if v is None:
        return {"label": None}
    if isinstance(v, dict):
        d = dict(v)
        d.setdefault("label", d.get("name") or d.get("text"))
        return d
    if value_ok and isinstance(v, (int, float)) and not isinstance(v, bool):
        return {"label": None, "value": v}
    return {"label": str(v)}


def _slug(s, n=40):
    s = re.sub(r"[^A-Za-z0-9]+", "-", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()).strip("-").lower()
    return s[:n] or "x"


def content_hash(src_sha, c):
    payload = json.dumps([src_sha, norm_key(c["subject"].get("label")), c.get("predicate"),
                          norm_key(c["object"].get("label")), str(c["object"].get("value")),
                          c.get("polarity"), c.get("modality"),
                          sorted((k, str(v)) for k, v in (c.get("qualifiers") or {}).items() if v not in (None, "", []))],
                         ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


CLAIM_KEYS = ("target_id", "parent_claim_id", "target_statement", "statement", "statement_zh", "claim_kind",
              "predicate_note", "polarity", "modality", "evidence_type", "verdict", "verdict_reason",
              "derivation", "search_scope", "cited_reference", "confidence_note", "translation", "notes", "calc")


def _resolve_evidence(c, raw_e, j, corpus, default_sid, src_by_id):
    e = {"quote": raw_e} if isinstance(raw_e, str) else dict(raw_e)
    ee = {"evidence_id": "%s-E%d" % (c["claim_id"], j), "quote": e.get("quote") or e.get("text") or "",
          "source_id": e.get("source_id") or default_sid,
          "role": e.get("role") or ("refutes" if c.get("verdict") == "contradicted" else "supports")}
    for k in ("figure", "table", "panel", "note"):
        if e.get(k):
            ee[k] = e[k]
    sid = ee["source_id"]
    if sid and sid not in corpus.sources:
        ee["match"] = "unknown_source"
        return ee
    if sid and sid not in corpus.idx:
        ee["match"], ee["note"] = "not_found", "source has no usable text"
        return ee
    ms, method = corpus.locate(ee["quote"], sid, e.get("page"))
    if not ms:
        ee["match"] = method
        if method == "not_found":
            ee["nearest"] = corpus.nearest(ee["quote"], sid, k=2)
        return ee
    m = ms[0]
    idx = corpus.idx[m["source_id"]]
    para = corpus.paragraph_at(m["source_id"], m["page"], m["char_start"])
    ee.update(source_id=m["source_id"], match=method, page=m["page"])
    if m["page_end"] != m["page"]:
        ee["page_end"] = m["page_end"]
    ee["paragraph"] = para["pid"] if para else None
    ee["section"] = para.get("section") if para else None
    ee["line_start"] = corpus.line_of(m["source_id"], m["page"], m["char_start"])
    ee["line_end"] = corpus.line_of(m["source_id"], m["page_end"], max(m["char_end"] - 1, 0))
    ee["char_start"], ee["char_end"] = m["char_start"], m["char_end"]
    ee["line_numbering"] = idx.get("line_numbering")
    if m["page_end"] == m["page"]:
        ee["source_text"] = " ".join(idx["pages"][m["page"] - 1]["text"][m["char_start"]:m["char_end"]].split())
    ee["occurrences"] = sum(1 for x in ms if x["source_id"] == m["source_id"])  # layout variants are not duplicates
    if para and para["kind"] != "body":
        ee["text_kind"] = para["kind"]
        if para.get("label"):
            ee.setdefault("figure" if para["label"].startswith("Figure") else "table", para["label"])
    if m["page"] in (corpus.sources[m["source_id"]].get("ocr_pages") or []):
        ee["ocr"] = True
    ee["extraction"] = src_by_id[m["source_id"]].get("extraction")
    return ee


def build(draft, corpus, case, vocab):
    vocab_ids = {p["id"] for p in vocab.get("predicates", [])} | set(draft.get("external_vocabulary") or [])
    vocab_flags = {p["id"]: p.get("flags", []) for p in vocab.get("predicates", [])}
    case_id = draft.get("case_id")
    if isinstance(case, dict) and case.get("case_id", case.get("id")) is not None:
        cid = case.get("case_id", case.get("id"))
        if case_id not in (None, cid):
            raise NpeError("draft case_id %r != case.json case_id %r" % (case_id, cid), 2)
        case_id = cid
    case_slug = _slug(case_id if case_id is not None else "case", 60)
    run_issues, sources = [], []
    overrides = draft.get("source_overrides") or {}
    for sid, s in corpus.sources.items():
        md, basis = dict(s.get("metadata") or {}), dict(s.get("metadata_basis") or {})
        ov = dict(overrides.get(s.get("variant_of")) or {}) if s.get("variant_of") else {}
        ov.update(overrides.get(sid) or {})
        ob = ov.get("basis")
        ob = ob if ob and not str(ob).startswith("TODO") else None
        for k, v in ov.items():
            if k == "basis" or v in (None, "", []) or (isinstance(v, str) and v.startswith("TODO")):
                continue
            if md.get(k) != v:
                md[k] = v
                basis[k] = "agent (see agent_basis)" if ob else "agent, read from source (no basis given)"
            else:
                basis[k] = "%s; confirmed by agent" % basis.get(k, "sniffed")
        if ob:
            basis["agent_basis"] = ob
        if md.get("title"):
            md.pop("title_guess", None)
            basis.pop("title_guess", None)
        missing = [k for k in ("title", "authors", "year") if not md.get(k)]
        if not any(md.get(k) for k in ("doi", "arxiv_id", "pmid", "url")):
            missing.append("identifier(doi/arxiv/pmid/url)")
        src = {"source_id": sid, "file_name": s["file_name"], "sha256": s["sha256"], "media_type": s.get("media_type"),
               "extraction": s.get("extraction"), "page_count": s.get("page_count"), "line_numbering": s.get("line_numbering"),
               "title": md.get("title"), "authors": md.get("authors") or [], "year": md.get("year"),
               "doi": md.get("doi"), "arxiv_id": md.get("arxiv_id"), "pmid": md.get("pmid"), "version": md.get("version"),
               "venue": md.get("venue"), "url": md.get("url"), "license": md.get("license"),
               "metadata_basis": basis, "metadata_missing": missing, "empty_pages": s.get("empty_pages") or []}
        if s.get("origin"):
            src["origin"] = s["origin"]
        if s.get("extraction") in ("failed", "no_text_layer", "empty_text"):
            run_issues.append({"rule": "R01_source_unreadable", "severity": "error", "claim_id": None,
                               "message": "%s (%s) unreadable: %s %s" % (sid, s["file_name"], s.get("extraction"), "; ".join(s.get("warnings") or []))})
        elif s.get("empty_pages"):
            run_issues.append({"rule": "R02_empty_pages", "severity": "warning", "claim_id": None,
                               "message": "%s pages without text layer: %s (content there is unread, not 'not reported')" % (sid, s["empty_pages"])})
        if s.get("garbled_pages"):
            run_issues.append({"rule": "R02_garbled_pages", "severity": "warning", "claim_id": None,
                               "message": "%s pages with garbled/broken font glyphs: %s (verify via rendered PNG or OCR)" % (sid, s["garbled_pages"])})
        if missing:
            run_issues.append({"rule": "R03_metadata_missing", "severity": "warning", "claim_id": None,
                               "message": "%s provenance fields not found in the source: %s" % (sid, missing)})
        sources.append(src)
    src_by_id = {s["source_id"]: s for s in sources}
    readable = [s["source_id"] for s in sources if s["source_id"] in corpus.idx]
    default_sid = readable[0] if len(readable) == 1 else None
    claims, all_issues, seen_hash = [], list(run_issues), {}
    for n, raw in enumerate(draft.get("claims") or [], 1):
        c = {"claim_id": str(raw.get("claim_id") or raw.get("id") or "C%03d" % n)}
        for k in CLAIM_KEYS:
            if raw.get(k) is not None:
                c[k] = raw[k]
        c["subject"] = _as_entity(raw.get("subject"))
        c["predicate"] = raw.get("predicate") or raw.get("relation")
        c["object"] = _as_entity(raw.get("object"), value_ok=True)
        c.setdefault("polarity", "positive")
        c.setdefault("modality", "asserted")
        c.setdefault("claim_kind", "result")
        c["qualifiers"] = dict(raw.get("qualifiers") or {})
        c["evidence"] = [_resolve_evidence(c, e, j, corpus, default_sid, src_by_id) for j, e in enumerate(raw.get("evidence") or [], 1)]
        c.setdefault("evidence_type", "direct" if c["evidence"] else "none")
        ctx = []
        for e in c["evidence"]:
            if e.get("page"):
                p = corpus.paragraph_at(e["source_id"], e["page"], e["char_start"])
                if p:
                    ctx.append(p["text"])
        issues = qc_claim(c, vocab_ids, vocab_flags, " ".join(ctx))
        first_src = next((src_by_id[e["source_id"]] for e in c["evidence"] if e.get("source_id") in src_by_id), None) \
            or (sources[0] if sources else {"sha256": "", "source_id": None})
        h = content_hash(first_src.get("sha256"), c)
        if h in seen_hash:
            issues.append({"rule": "Q13_duplicate_claim", "severity": "warning", "claim_id": c["claim_id"],
                           "message": "same subject/predicate/object/qualifiers as %s; merge (keep both evidence) or differentiate" % seen_hash[h]})
        else:
            seen_hash[h] = c["claim_id"]
        c["content_hash"] = h
        c["np_uri"] = "%s%s/%s" % (NP_BASE, case_slug, _slug(c["claim_id"], 30))
        c["confidence"], c["confidence_basis"] = compute_confidence(c, issues)
        c["qc"] = [{"rule": i["rule"], "severity": i["severity"], "message": i["message"]} for i in issues]
        c["provenance"] = {"source_id": first_src.get("source_id"), "title": first_src.get("title"),
                           "authors": first_src.get("authors"), "year": first_src.get("year"),
                           "doi": first_src.get("doi"), "arxiv_id": first_src.get("arxiv_id"),
                           "version": first_src.get("version"), "url": first_src.get("url"),
                           "sha256": first_src.get("sha256")}
        claims.append(c)
        all_issues.extend(issues)
    # conflicts declared by the agent: verify their quotes too
    conflicts = []
    for k, cf in enumerate(draft.get("conflicts") or [], 1):
        cf = dict(cf)
        pseudo = {"claim_id": "CONFLICT%d" % k, "verdict": None}
        cf["evidence"] = [_resolve_evidence(pseudo, e, j, corpus, default_sid, src_by_id) for j, e in enumerate(cf.get("evidence") or [], 1)]
        for e in cf["evidence"]:
            if e.get("match") in ("not_found", "unknown_source", "too_short"):
                all_issues.append({"rule": "Q05_quote_not_found", "severity": "error", "claim_id": pseudo["claim_id"],
                                   "message": "conflict evidence %s not found: %r" % (e["evidence_id"], e.get("quote", "")[:100])})
        conflicts.append(cf)
    # automatic value-conflict & directional-conflict detection between claims
    groups = {}
    dir_groups = {}
    antonyms = {p["id"]: p.get("antonym") for p in vocab.get("predicates", []) if p.get("antonym")}
    for c in claims:
        q = c.get("qualifiers") or {}
        scope_k = norm_key(str(q.get("task") or q.get("condition") or q.get("conditions") or q.get("population") or ""))
        if c.get("predicate") == "has_value" and c["object"].get("value") not in (None, ""):
            key = (norm_key(c["subject"].get("label")), norm_key(c["object"].get("label")),
                   scope_k, norm_key(str(c["object"].get("unit") or "")))
            groups.setdefault(key, []).append(c)
        if c["subject"].get("label") and c["object"].get("label") and c.get("predicate"):
            dkey = (norm_key(c["subject"].get("label")), norm_key(c["object"].get("label")), scope_k)
            dir_groups.setdefault(dkey, []).append(c)
    declared = json.dumps(draft.get("conflicts") or [], ensure_ascii=False)
    for key, cs in groups.items():
        vals = set(str(c["object"]["value"]) for c in cs)
        if len(vals) > 1:
            ids = [c["claim_id"] for c in cs]
            sev = "info" if all(i in declared for i in ids) else "warning"
            all_issues.append({"rule": "R04_value_conflict", "severity": sev, "claim_id": None,
                               "message": "claims %s give different values %s for the same subject/quantity/scope%s" % (
                                   ids, sorted(vals), " (declared in conflicts)" if sev == "info" else "; report it in conflicts or differentiate the scope")})
    for dkey, cs in dir_groups.items():
        if len(cs) < 2:
            continue
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                a, b = cs[i], cs[j]
                opp_pol = a["predicate"] == b["predicate"] and a.get("polarity") != b.get("polarity")
                opp_pred = antonyms.get(a["predicate"]) == b["predicate"] and a.get("polarity") == b.get("polarity")
                if opp_pol or opp_pred:
                    ids = [a["claim_id"], b["claim_id"]]
                    sev = "info" if (all(x in declared for x in ids) or a.get("verdict") == "contradicted" or b.get("verdict") == "contradicted") else "warning"
                    all_issues.append({"rule": "R05_directional_conflict", "severity": sev, "claim_id": None,
                                       "message": "claims %s conflict directionally (%s/%s vs %s/%s) on same subject/object/scope%s" % (
                                           ids, a["predicate"], a.get("polarity"), b["predicate"], b.get("polarity"),
                                           " (declared in conflicts)" if sev == "info" else "; report in conflicts or differentiate qualifiers")})
    # verification targets enforcement when supplied
    vtargets = draft.get("_verification_targets")
    if vtargets:
        all_issues.extend(_check_verification_targets(vtargets, claims))
    errs = [i for i in all_issues if i["severity"] == "error"]
    reasons = []
    if draft.get("refused"):
        status = "refused"
        reasons.append(str(draft["refused"]))
    elif not corpus.idx or (not readable):
        status = "undeterminable"
        reasons.append("no source text could be read (missing, inaccessible or scanned without OCR)")
    elif errs or draft.get("coverage_complete") is False or not claims or any(i["rule"] == "R02_empty_pages" for i in all_issues):
        status = "partial"
        if errs:
            reasons.append("%d QC error(s): %s" % (len(errs), ", ".join(sorted(set(i["rule"] for i in errs)))))
        if draft.get("coverage_complete") is False:
            reasons.append("incomplete coverage: %s" % (draft.get("coverage_note") or "see uncertainties"))
        if not claims:
            reasons.append("no claims produced")
        if any(i["rule"] == "R02_empty_pages" for i in all_issues):
            reasons.append("some pages have no text layer")
    else:
        status = "success"
        reasons.append("all claims carry verified evidence; no QC errors")
    if draft.get("status_override") in ("partial", "undeterminable", "refused") and status == "success":
        status = draft["status_override"]
        reasons.append("agent override: %s" % (draft.get("coverage_note") or ""))
    takeover = sorted(set("%s: %s" % (i.get("claim_id") or "run", i["rule"]) for i in errs))
    uncertainties = list(draft.get("uncertainties") or [])
    uncertainties += [i["message"] for i in all_issues if i["rule"].startswith("R0") and i["severity"] != "info"]
    counts = {"claims": len(claims), "evidence": sum(len(c["evidence"]) for c in claims),
              "evidence_verified": sum(1 for c in claims for e in c["evidence"] if e.get("match") in ("exact", "normalized", "normalized+dehyphenated")),
              "errors": len(errs), "warnings": sum(1 for i in all_issues if i["severity"] == "warning"),
              "confidence": {lv: sum(1 for c in claims if c["confidence"] == lv) for lv in ("high", "medium", "low")},
              "evidence_type": {t: sum(1 for c in claims if c.get("evidence_type") == t) for t in ("direct", "indirect", "none")}}
    result = {"case_id": case_id, "task_mode": draft.get("task_mode") or "extraction", "status": status,
              "run_status": {"status": status, "reasons": reasons, "manual_takeover": takeover},
              "input": {"case_file": draft.get("_case_path"), "source_ids": [s["source_id"] for s in sources],
                        "task_summary": draft.get("task_summary")},
              "sources": sources, "claims": claims, "answer": draft.get("answer"),
              "not_reported": draft.get("not_reported") or [], "conflicts": conflicts,
              "uncertainties": uncertainties, "qc_summary": {"counts": counts, "issues": all_issues},
              "generated_by": {"tool": TOOL_VERSION, "vocabulary": vocab.get("vocabulary_version"),
                               "created": draft.get("created") or _now()}}
    for k, v in (draft.get("extra") or {}).items():
        result.setdefault(k, v)
    return result


def _check_verification_targets(targets, claims):
    """Ensure 1-to-1 primary verdict coverage and unaltered original statement per verification target."""
    if not isinstance(targets, list) or not targets:
        raise NpeError("verification targets manifest must be a nonempty JSON array", 2)
    expected = {}
    for item in targets:
        if not isinstance(item, dict):
            raise NpeError("each verification target must be an object", 2)
        tid, stmt = item.get("target_id"), item.get("statement")
        if not isinstance(tid, str) or not tid.strip() or tid in expected:
            raise NpeError("verification target_id must be unique nonempty strings", 2)
        if not isinstance(stmt, str) or not stmt.strip():
            raise NpeError("verification target %r requires original statement" % tid, 2)
        expected[tid] = stmt
    issues, observed = [], set()
    primaries = {c["claim_id"]: c for c in claims if not c.get("parent_claim_id")}
    for c in claims:
        parent = c.get("parent_claim_id")
        if parent:
            prim = primaries.get(parent)
            if prim is None or prim.get("target_id") != c.get("target_id"):
                issues.append({"rule": "Q15_target_child_mismatch", "severity": "error", "claim_id": c["claim_id"],
                               "message": "child claim must reference a primary verdict for the same target_id"})
            continue
        tid = c.get("target_id")
        if not isinstance(tid, str) or tid not in expected:
            issues.append({"rule": "Q15_target_unknown", "severity": "error", "claim_id": c["claim_id"],
                           "message": "primary verdict has unknown or missing target_id %r" % tid})
            continue
        if tid in observed:
            issues.append({"rule": "Q15_target_duplicate", "severity": "error", "claim_id": c["claim_id"],
                           "message": "duplicate primary verdict for target %s" % tid})
        observed.add(tid)
        stmt = c.get("target_statement") or c.get("statement") or ""
        if norm_key(stmt) != norm_key(expected[tid]):
            issues.append({"rule": "Q15_target_altered", "severity": "error", "claim_id": c["claim_id"],
                           "message": "primary verdict altered the original target statement for %s" % tid})
        if not (c.get("verdict") or "").strip():
            issues.append({"rule": "Q15_target_no_verdict", "severity": "error", "claim_id": c["claim_id"],
                           "message": "primary verdict for target %s has no verdict status" % tid})
    for missing_tid in sorted(set(expected) - observed):
        issues.append({"rule": "Q15_target_missing", "severity": "error", "claim_id": None,
                       "message": "missing primary verdict for target %s" % missing_tid})
    return issues


def _now():
    sde = os.environ.get("SOURCE_DATE_EPOCH")
    if sde and sde.isdigit():
        return _dt.datetime.fromtimestamp(int(sde), _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------------- nanopublication export
PREFIXES = {
    "np": "http://www.nanopub.org/nschema#",
    "npx": "http://purl.org/nanopub/x/",
    "prov": "http://www.w3.org/ns/prov#",
    "dct": "http://purl.org/dc/terms/",
    "cito": "http://purl.org/spar/cito/",
    "oa": "http://www.w3.org/ns/oa#",
    "eco": "http://purl.obolibrary.org/obo/ECO_",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "fabio": "http://purl.org/spar/fabio/",
    "npe": "https://github.com/bailu-redleave/bohrium-research-skills/vocab/npe#",
    "rel": "https://github.com/bailu-redleave/bohrium-research-skills/vocab/npe-rel#",
}
RDF_TYPE = PREFIXES["rdf"] + "type"


def I(curie_or_iri):
    if re.match(r"^[a-z]+:", curie_or_iri) and curie_or_iri.split(":", 1)[0] in PREFIXES:
        p, l = curie_or_iri.split(":", 1)
        return ("iri", PREFIXES[p] + l)
    return ("iri", curie_or_iri)


def L(v, dtype=None):
    if dtype is None:
        if isinstance(v, bool):
            return ("lit", "true" if v else "false", PREFIXES["xsd"] + "boolean")
        if isinstance(v, int):
            return ("lit", str(v), PREFIXES["xsd"] + "integer")
        if isinstance(v, float):
            return ("lit", repr(v), PREFIXES["xsd"] + "decimal")
        if isinstance(v, (list, dict)):
            v = json.dumps(v, ensure_ascii=False)
        return ("lit", str(v), None)
    return ("lit", str(v), PREFIXES["xsd"] + dtype)


def source_iri(src):
    if src.get("doi"):
        return "https://doi.org/" + src["doi"]
    if src.get("url"):
        return src["url"]
    if src.get("arxiv_id"):
        return "https://arxiv.org/abs/" + src["arxiv_id"] + (src.get("version") or "")
    return "urn:sha256:" + (src.get("sha256") or "unknown")


def nanopub_graphs(result):
    """Yield (np_uri, [(graph_iri, [(s, p, o)])]) following the nanopublication model:
    Head -> assertion / provenance / pubinfo. Terms are ('iri', x) or ('lit', value, datatype)."""
    vocab = load_vocab()
    rel_iri = {p["id"]: p["iri"] for p in vocab.get("predicates", [])}
    rel_match = {p["id"]: p.get("close_match") for p in vocab.get("predicates", []) if p.get("close_match")}
    eco_map = vocab.get("evidence_type_eco") or {
        "direct": "http://purl.obolibrary.org/obo/ECO_0000302",
        "indirect": "http://purl.obolibrary.org/obo/ECO_0000305",
    }
    srcs = {s["source_id"]: s for s in result.get("sources", [])}
    created = (result.get("generated_by") or {}).get("created") or _now()
    for c in result.get("claims", []):
        u = c["np_uri"]
        this = I(u)
        sub = lambda x, u=u: I(u + "#" + x)  # noqa: E731
        A, P, PI, H = sub("assertion"), sub("provenance"), sub("pubinfo"), sub("Head")
        typ = I(RDF_TYPE)
        head = [(this, typ, I("np:Nanopublication")), (this, I("np:hasAssertion"), A),
                (this, I("np:hasProvenance"), P), (this, I("np:hasPublicationInfo"), PI)]
        s_node, o_node, claim = sub("subject"), sub("object"), sub("claim")
        pred_id = c.get("predicate")
        pred = I(rel_iri.get(pred_id, PREFIXES["rel"] + _slug(pred_id, 40)))
        a = [(claim, typ, I("npe:AtomicClaim")), (claim, I("rdfs:label"), L(c.get("statement") or "")),
             (claim, I("npe:subject"), s_node), (claim, I("npe:predicate"), pred), (claim, I("npe:object"), o_node),
             (claim, I("npe:polarity"), L(c.get("polarity"))), (claim, I("npe:modality"), L(c.get("modality"))),
             (claim, I("npe:claimKind"), L(c.get("claim_kind"))),
             (s_node, I("rdfs:label"), L(c["subject"].get("label") or "")),
             (o_node, I("rdfs:label"), L(c["object"].get("label") or ""))]
        if pred_id in rel_match:
            a.append((pred, I("skos:closeMatch"), I(rel_match[pred_id])))
        if c["object"].get("value") not in (None, ""):
            a.append((o_node, I("npe:value"), L(c["object"]["value"])))
        if c["object"].get("unit"):
            a.append((o_node, I("npe:unit"), L(c["object"]["unit"])))
        for k, v in sorted((c.get("qualifiers") or {}).items()):
            if v not in (None, "", []):
                a.append((claim, I("npe:q_" + _slug(k, 30).replace("-", "_")), L(v)))
        if c.get("polarity") == "positive" and c.get("modality") == "asserted" and not any(
                v not in (None, "", []) for v in (c.get("qualifiers") or {}).values()):
            a.append((s_node, pred, o_node))  # bare triple only for unqualified, positive, asserted claims
        p = []
        eco_uri = eco_map.get(c.get("evidence_type"))
        if eco_uri:
            p.append((A, I("npe:ecoEvidenceType"), I(eco_uri)))
        for e in c.get("evidence", []):
            en = sub(_slug(e["evidence_id"], 30))
            sel = sub(_slug(e["evidence_id"], 30) + "-sel")
            src = srcs.get(e.get("source_id"), {})
            si = I(source_iri(src))
            cito_pred = I("cito:disagreesWith") if e.get("role") == "refutes" or c.get("verdict") == "contradicted" else I("cito:citesAsEvidence")
            p += [(A, I("prov:wasDerivedFrom"), en), (A, cito_pred, si),
                  (en, typ, I("npe:EvidenceSpan")), (en, typ, I("oa:Annotation")),
                  (en, I("prov:value"), L(e.get("quote", ""))),
                  (en, I("oa:hasSource"), si), (en, I("oa:hasSelector"), sel),
                  (sel, typ, I("oa:TextQuoteSelector")), (sel, I("oa:exact"), L(e.get("quote", ""))),
                  (en, I("npe:role"), L(e.get("role"))), (en, I("npe:match"), L(e.get("match"))),
                  (en, I("dct:isPartOf"), si)]
            for k, pk in (("page", "npe:page"), ("page_end", "npe:pageEnd"), ("paragraph", "npe:paragraph"),
                          ("line_start", "npe:lineStart"), ("line_end", "npe:lineEnd"), ("char_start", "npe:charStart"),
                          ("char_end", "npe:charEnd"), ("section", "npe:section"), ("figure", "npe:figure"),
                          ("table", "npe:table"), ("panel", "npe:panel")):
                if e.get(k) not in (None, ""):
                    p.append((en, I(pk), L(e[k])))
        p += [(A, I("npe:evidenceType"), L(c.get("evidence_type"))), (A, I("npe:confidence"), L(c.get("confidence"))),
              (A, I("npe:confidenceBasis"), L(c.get("confidence_basis") or ""))]
        if c.get("derivation"):
            p.append((A, I("npe:derivation"), L(c["derivation"])))
        if c.get("verdict"):
            p.append((A, I("npe:verdict"), L(c["verdict"])))
        done = set()
        for e in c.get("evidence", []):
            src = srcs.get(e.get("source_id"))
            if not src or src["source_id"] in done:
                continue
            done.add(src["source_id"])
            si = I(source_iri(src))
            p += [(A, I("prov:wasQuotedFrom"), si), (si, typ, I("fabio:ScholarlyWork"))]
            if src.get("title"):
                p.append((si, I("dct:title"), L(src["title"])))
            for au in src.get("authors") or []:
                p.append((si, I("dct:creator"), L(au)))
            if src.get("year"):
                p.append((si, I("dct:issued"), L(src["year"], "gYear")))
            if src.get("version"):
                p.append((si, I("npe:version"), L(src["version"])))
            if src.get("doi"):
                p.append((si, I("dct:identifier"), L("doi:" + src["doi"])))
            if src.get("arxiv_id"):
                p.append((si, I("dct:identifier"), L("arXiv:" + src["arxiv_id"] + (src.get("version") or ""))))
            p.append((si, I("npe:sha256"), L(src.get("sha256"))))
        pi = [(this, I("dct:created"), L(created, "dateTime")), (this, I("npe:generatedBy"), L(TOOL_VERSION)),
              (this, I("npe:contentHash"), L(c.get("content_hash"))), (this, I("npe:claimId"), L(c["claim_id"])),
              (this, I("rdfs:label"), L((c.get("statement") or "")[:200])),
              (this, I("npx:hasNanopubType"), I("npe:AtomicClaim"))]
        if result.get("case_id") is not None:
            pi.append((this, I("npe:caseId"), L(result["case_id"])))
        yield u, [(H, head), (A, a), (P, p), (PI, pi)]


def _ttl_term(t):
    if t[0] == "iri":
        for p, ns in PREFIXES.items():
            if t[1].startswith(ns) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_]*", t[1][len(ns):]):
                return "%s:%s" % (p, t[1][len(ns):])
        return "<%s>" % re.sub(r"[\s<>\"{}|^`\\]", lambda m: "%%%02X" % ord(m.group(0)), t[1])
    s = t[1].replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return '"%s"' % s + ("^^%s" % _ttl_term(("iri", t[2])) if t[2] else "")


def verify_trig_syntax(trig_text):
    depth = 0
    for lineno, raw in enumerate(trig_text.splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("@prefix"):
            continue
        if s.endswith("{"):
            depth += 1
        elif s == "}":
            depth -= 1
            if depth < 0:
                raise NpeError("TriG syntax error at line %d: unmatched '}'" % lineno, 6)
        elif depth != 1 or not s.endswith(" ."):
            raise NpeError("TriG syntax error at line %d: invalid triple line" % lineno, 6)
    if depth != 0:
        raise NpeError("TriG syntax error: unclosed named graph block", 6)


def to_trig(result):
    out = ["@prefix %s: <%s> ." % kv for kv in PREFIXES.items()] + [""]
    for _, graphs in nanopub_graphs(result):
        for g, triples in graphs:
            out.append("%s {" % _ttl_term(g))
            out += ["  %s %s %s ." % (_ttl_term(s), "a" if p == I(RDF_TYPE) else _ttl_term(p), _ttl_term(o)) for s, p, o in triples]
            out += ["}", ""]
    text = "\n".join(out)
    verify_trig_syntax(text)
    return text


def to_jsonld(result):
    """JSON-LD 1.1 (expanded form): a list of named graphs (Head/assertion/provenance/pubinfo per nanopub)."""
    graphs = []
    for _, gs in nanopub_graphs(result):
        for g, triples in gs:
            nodes = {}
            for s, p, o in triples:
                n = nodes.setdefault(s[1], {"@id": s[1]})
                if p[1] == RDF_TYPE:
                    n.setdefault("@type", []).append(o[1])
                    continue
                if o[0] == "iri":
                    val = {"@id": o[1]}
                else:
                    val = {"@value": o[1]}
                    if o[2]:
                        val["@type"] = o[2]
                n.setdefault(p[1], []).append(val)
            graphs.append({"@id": g[1], "@graph": list(nodes.values())})
    return graphs


def _to_csv(result):
    fields = [
        "case_id", "claim_id", "target_id", "np_uri", "statement",
        "subject", "predicate", "object", "value", "unit", "qualifiers",
        "polarity", "modality", "evidence_type", "verdict", "confidence",
        "evidence_id", "source_id", "page", "paragraph", "line_start", "line_end",
        "section", "table", "figure", "quote", "doi", "arxiv_id", "sha256", "content_hash",
    ]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    for c in result.get("claims", []):
        evs = c.get("evidence") or [{}]
        prov = c.get("provenance") or {}
        for e in evs:
            w.writerow({
                "case_id": result.get("case_id") or "", "claim_id": c["claim_id"],
                "target_id": c.get("target_id") or "", "np_uri": c["np_uri"],
                "statement": c.get("statement") or "", "subject": (c.get("subject") or {}).get("label") or "",
                "predicate": c.get("predicate") or "", "object": (c.get("object") or {}).get("label") or "",
                "value": "" if (c.get("object") or {}).get("value") is None else c["object"]["value"],
                "unit": (c.get("object") or {}).get("unit") or "",
                "qualifiers": json.dumps(c.get("qualifiers") or {}, ensure_ascii=False, sort_keys=True),
                "polarity": c.get("polarity") or "", "modality": c.get("modality") or "",
                "evidence_type": c.get("evidence_type") or "", "verdict": c.get("verdict") or "",
                "confidence": c.get("confidence") or "", "evidence_id": e.get("evidence_id") or "",
                "source_id": e.get("source_id") or "", "page": "" if e.get("page") is None else e["page"],
                "paragraph": e.get("paragraph") or "", "line_start": "" if e.get("line_start") is None else e["line_start"],
                "line_end": "" if e.get("line_end") is None else e["line_end"],
                "section": e.get("section") or "", "table": e.get("table") or "", "figure": e.get("figure") or "",
                "quote": e.get("quote") or "", "doi": prov.get("doi") or "", "arxiv_id": prov.get("arxiv_id") or "",
                "sha256": prov.get("sha256") or "", "content_hash": c.get("content_hash") or "",
            })
    return buf.getvalue()


def _to_audit_md(result):
    lines = [
        "# Nanopublication Audit Report",
        "",
        "- **Case ID**: `%s`" % (result.get("case_id") or ""),
        "- **Status**: `%s`" % (result.get("status") or ""),
        "- **Claims**: %d" % len(result.get("claims", [])),
        "- **Sources**: %d" % len(result.get("sources", [])),
        "",
    ]
    for c in result.get("claims", []):
        lines.append("## %s — %s" % (c["claim_id"], c.get("statement") or ""))
        lines.append("- **Triple**: `%s` — `%s` → `%s` | polarity=`%s`, modality=`%s`, confidence=`%s`" % (
            (c.get("subject") or {}).get("label"), c.get("predicate"), (c.get("object") or {}).get("label"),
            c.get("polarity"), c.get("modality"), c.get("confidence")))
        lines.append("- **Confidence Basis**: %s" % (c.get("confidence_basis") or ""))
        for e in c.get("evidence") or []:
            lines.append('- **Evidence `%s`** [%s p%s %s L%s-%s]: "%s"' % (
                e.get("evidence_id"), e.get("source_id"), e.get("page"), e.get("paragraph"),
                e.get("line_start"), e.get("line_end"), e.get("quote")))
        lines.append("")
    return "\n".join(lines)


def write_exports(result, out_dir):
    out_dir = Path(out_dir)
    write_text(out_dir / "nanopubs.trig", to_trig(result))
    write_json(out_dir / "nanopubs.jsonld", to_jsonld(result))
    lines = []
    for c in result.get("claims", []):
        e0 = (c.get("evidence") or [{}])[0]
        lines.append(json.dumps({"case_id": result.get("case_id"), "claim_id": c["claim_id"], "np_uri": c["np_uri"],
                                 "statement": c.get("statement"), "subject": c["subject"].get("label"),
                                 "predicate": c.get("predicate"), "object": c["object"].get("label"),
                                 "value": c["object"].get("value"), "unit": c["object"].get("unit"),
                                 "qualifiers": c.get("qualifiers"), "polarity": c.get("polarity"), "modality": c.get("modality"),
                                 "evidence_type": c.get("evidence_type"), "verdict": c.get("verdict"),
                                 "quote": e0.get("quote"), "source_id": e0.get("source_id"), "page": e0.get("page"),
                                 "paragraph": e0.get("paragraph"), "line_start": e0.get("line_start"),
                                 "line_end": e0.get("line_end"), "confidence": c.get("confidence"),
                                 "doi": (c.get("provenance") or {}).get("doi"), "content_hash": c.get("content_hash")},
                                ensure_ascii=False))
    write_text(out_dir / "claims.jsonl", "\n".join(lines) + ("\n" if lines else ""))
    write_text(out_dir / "claims.csv", _to_csv(result))
    write_text(out_dir / "audit-report.md", _to_audit_md(result))
    return {"trig": str(out_dir / "nanopubs.trig"), "jsonld": str(out_dir / "nanopubs.jsonld"),
            "jsonl": str(out_dir / "claims.jsonl"), "csv": str(out_dir / "claims.csv"),
            "markdown": str(out_dir / "audit-report.md")}


# ----------------------------------------------------------------------------- output_contract mapping
TOP_SYN = {
    "claims": ["claims", "assertions", "atomic_claims", "nanopublications", "nanopubs", "statements", "claim_list",
               "items", "results", "extracted_claims", "verifications", "verified_claims", "knowledge_units", "triples",
               "records", "units"],
    "sources": ["sources", "source_metadata", "provenance", "metadata", "papers", "paper", "source",
                "bibliographic_metadata", "paper_metadata", "documents", "source_info"],
    "status": ["status", "state", "completion_status", "outcome", "run_state"],
    "run_status": ["run_status", "status_detail", "status_reason", "status_reasons", "run_info", "execution"],
    "uncertainties": ["uncertainties", "uncertain_items", "uncertainty", "limitations", "issues", "warnings",
                      "open_questions", "boundaries", "caveats"],
    "not_reported": ["not_reported", "unreported", "missing_items", "missing", "not_found", "unanswerable", "unreported_items"],
    "conflicts": ["conflicts", "contradictions", "conflicting_evidence"],
    "answer": ["answer", "answers", "response", "qa", "main_result", "final_answer"],
    "qc_summary": ["qc", "qc_summary", "quality_checks", "quality_report", "validation", "checks", "qc_report"],
    "case_id": ["case_id", "id", "input_id", "case"],
    "task_mode": ["task_mode", "task_type", "mode"],
    "input": ["input", "inputs", "input_ids"],
}
CLAIM_SYN = {
    "claim_id": ["claim_id", "id", "assertion_id"],
    "statement": ["statement", "claim", "claim_text", "text", "assertion", "assertion_text", "atomic_claim", "content", "sentence"],
    "subject": ["subject", "entity", "head"],
    "predicate": ["predicate", "relation", "relation_type", "relationship", "property"],
    "object": ["object", "tail", "value_object"],
    "qualifiers": ["qualifiers", "conditions", "context", "scope", "constraints", "condition"],
    "evidence": ["evidence", "evidences", "supporting_evidence", "evidence_spans", "evidence_list", "support"],
    "evidence_type": ["evidence_type", "support_type", "evidence_kind", "evidence_status", "evidence_level"],
    "confidence": ["confidence", "confidence_level", "certainty"],
    "confidence_basis": ["confidence_basis", "confidence_rationale", "rationale", "justification", "confidence_reason", "reasoning"],
    "provenance": ["provenance", "source_metadata", "citation"],
    "verdict": ["verdict", "label", "judgement", "judgment", "verification", "support_status", "verification_result"],
    "target_id": ["target_id", "input_claim_id", "question_id"],
    "np_uri": ["np_uri", "uri", "iri", "identifier", "nanopub_id", "nanopub_uri"],
    "polarity": ["polarity", "negated", "negation"],
    "modality": ["modality", "hedging", "certainty_marker", "hedge"],
    "qc": ["qc", "quality_flags", "flags", "checks"],
}
EV_SYN = {
    "quote": ["quote", "text", "span", "snippet", "evidence_text", "excerpt", "evidence_quote", "sentence"],
    "page": ["page", "pdf_page", "page_number", "page_no"],
    "paragraph": ["paragraph", "paragraph_id", "para"],
    "line_start": ["line_start", "start_line"],
    "line_end": ["line_end", "end_line"],
    "source_id": ["source_id", "source", "paper_id", "document_id"],
    "section": ["section", "heading"],
    "figure": ["figure", "fig"],
    "table": ["table"],
    "evidence_id": ["evidence_id", "id"],
    "char_start": ["char_start", "start", "start_char", "offset"],
    "char_end": ["char_end", "end", "end_char"],
    "role": ["role", "relation_to_claim", "stance"],
    "match": ["match", "verification", "quote_check"],
}
SRC_SYN = {"source_id": ["source_id", "id"], "title": ["title", "paper_title"], "authors": ["authors", "author", "creators"],
           "year": ["year", "publication_year", "date", "published"], "doi": ["doi", "identifier", "doi_or_id"],
           "version": ["version", "revision"], "sha256": ["sha256", "hash", "checksum"], "file_name": ["file_name", "file", "filename", "path"],
           "url": ["url", "link"], "venue": ["venue", "journal", "container_title"]}
ENUM_SYN = {
    "status": {"success": ["success", "completed", "complete", "succeeded", "ok", "done"],
               "partial": ["partial", "partially_completed", "partial_success", "incomplete"],
               "undeterminable": ["undeterminable", "unverifiable", "cannot_determine", "unknown", "failed", "failure", "unable"],
               "refused": ["refused", "rejected", "declined", "refusal"]},
    "evidence_type": {"direct": ["direct", "direct_evidence", "explicit", "stated"],
                      "indirect": ["indirect", "inference", "inferred", "indirect_inference", "derived", "indirect_evidence"],
                      "none": ["none", "not_reported", "no_evidence"]},
    "verdict": {"supported": ["supported", "support", "supports", "true", "entailed", "SUPPORTS", "consistent"],
                "partially_supported": ["partially_supported", "partial", "partly_supported", "mixed"],
                "contradicted": ["contradicted", "refuted", "refutes", "contradiction", "false", "REFUTES"],
                "not_reported": ["not_reported", "not_found", "no_evidence", "NOT_ENOUGH_INFO", "insufficient", "not_enough_info"],
                "undeterminable": ["undeterminable", "unverifiable", "cannot_determine", "unknown"]},
}
ENUM_SYN["run_status"] = ENUM_SYN["status"]
ENUM_SYN["evidence_status"] = ENUM_SYN["evidence_type"]
_FIELD_MAP = {}


def _enum_map(value, enum, table):
    if value in enum:
        return value
    for canon, alts in table.items():
        if value == canon or value in alts:
            for a in [canon] + alts:
                for e in enum:
                    if isinstance(e, str) and e.lower() == str(a).lower():
                        return e
    return value


def _lookup(obj, key, syn, fmap):
    """Find a value for contract key `key` in canonical dict `obj`. Returns (found, value, canonical_key)."""
    if key in fmap:
        node = obj
        for part in str(fmap[key]).split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                node = node[int(part)]
            else:
                return False, None, None
        return True, node, str(fmap[key]).split(".")[0]
    if key in obj:
        return True, obj[key], key
    for canon, alts in syn.items():
        if key in alts and canon in obj:
            return True, obj[canon], canon
    return False, None, None


def _flat_claim(c):
    f = dict(c)
    e0 = (c.get("evidence") or [{}])[0] if isinstance(c.get("evidence"), list) and c.get("evidence") else {}
    for k in ("quote", "page", "paragraph", "line_start", "line_end", "section", "figure", "table", "source_id"):
        f.setdefault(k, e0.get(k))
        f.setdefault("evidence_" + k, e0.get(k))
    if e0:
        loc = {k: e0.get(k) for k in ("source_id", "page", "paragraph", "line_start", "line_end", "section", "figure", "table") if e0.get(k) is not None}
        f.setdefault("locator", loc)
        f.setdefault("location", "%s p%s %s L%s-%s" % (e0.get("source_id"), e0.get("page"), e0.get("paragraph"), e0.get("line_start"), e0.get("line_end")))
        f.setdefault("evidence_location", f["location"])
    allq = [e.get("quote") for e in (c.get("evidence") or []) if isinstance(e, dict) and e.get("quote")]
    for k in ("evidence_text", "evidence_quote", "evidence_quotes", "quotes", "evidence_span", "support_text"):
        f.setdefault(k, " | ".join(allq) if allq else None)
    pages = sorted(set(e.get("page") for e in (c.get("evidence") or []) if isinstance(e, dict) and e.get("page")))
    f.setdefault("pages", pages)
    q = c.get("qualifiers") or {}
    f.setdefault("condition", q.get("condition") or q.get("conditions"))
    f.setdefault("source", (c.get("provenance") or {}).get("source_id"))
    # Native 4-graph Nanopublication object views (used when output_contract expects object-typed head/assertion/provenance/pubinfo)
    f["_np_head"] = {"nanopub_uri": c.get("np_uri"), "claim_id": c.get("claim_id")}
    f["_np_assertion"] = {
        "statement": c.get("statement"), "subject": c.get("subject"), "predicate": c.get("predicate"),
        "object": c.get("object"), "qualifiers": c.get("qualifiers"), "polarity": c.get("polarity"),
        "modality": c.get("modality"), "claim_kind": c.get("claim_kind"),
    }
    prov_full = dict(c.get("provenance") or {})
    prov_full.update({
        "evidence": c.get("evidence") or [], "evidence_type": c.get("evidence_type"),
        "verdict": c.get("verdict"), "derivation": c.get("derivation"),
        "search_scope": c.get("search_scope"), "confidence": c.get("confidence"),
        "confidence_basis": c.get("confidence_basis"),
    })
    f["_np_provenance"] = prov_full
    f["_np_pubinfo"] = {
        "np_uri": c.get("np_uri"), "claim_id": c.get("claim_id"), "content_hash": c.get("content_hash"),
        "generated_by": TOOL_VERSION, "confidence": c.get("confidence"), "confidence_basis": c.get("confidence_basis"),
    }
    return f


def _coerce(value, schema, root, key=None, kind=None):
    schema = _resolve_ref(schema or {}, root)
    types = _types(schema)
    if key in ("status", "run_status") and isinstance(value, dict) and "object" not in types:
        value = value.get("status")
    if schema.get("enum") and isinstance(value, str):
        value = _enum_map(value, schema["enum"], ENUM_SYN.get(key, {}))
    if key == "confidence" and ("number" in types or "integer" in types) and isinstance(value, str):
        value = {"high": 0.9, "medium": 0.6, "low": 0.3}.get(value, value)
    if key in ("polarity", "negated", "negation") and "boolean" in types and isinstance(value, str):
        value = value == "negative"
    if not types:
        if isinstance(value, list) and isinstance(schema.get("items"), dict):
            types = ["array"]
        elif isinstance(value, dict) and isinstance(schema.get("properties"), dict):
            types = ["object"]
        else:
            return value
    if isinstance(value, dict) and "object" not in types and "string" in types:
        if "label" in value:
            v = value.get("label") or ""
            if value.get("value") not in (None, ""):
                num = ("%s %s" % (value["value"], value.get("unit") or "")).strip()
                v = "%s (%s)" % (num, v) if v else num
            return v
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list) and "array" not in types:
        if "string" in types:
            return "; ".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in value)
        if "object" in types and len(value) == 1 and isinstance(value[0], dict):
            value = value[0]
    if value is not None and not isinstance(value, list) and "array" in types and not ("object" in types and isinstance(value, dict)):
        value = [value]
    if "string" in types and isinstance(value, (int, float)) and not isinstance(value, bool) and not ({"integer", "number"} & set(types)):
        value = str(value)
    if ({"integer", "number"} & set(types)) and isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value):
        value = int(value) if ("integer" in types and "." not in value) else float(value)
    if isinstance(value, dict) and isinstance(schema.get("properties"), dict):
        value = _map_obj(value, schema, root, kind or "generic")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        it = _resolve_ref(schema["items"], root)
        value = [_coerce(v, it, root, None, kind) for v in value]
    if value is None and types and "null" not in types:
        value = placeholder(schema, key)
    return value


def _map_obj(obj, schema, root, kind):
    syn = {"claims": CLAIM_SYN, "evidence": EV_SYN, "sources": SRC_SYN}.get(kind, {})
    fmap = _FIELD_MAP.get(kind, {})
    src = _flat_claim(obj) if kind == "claims" else obj
    out, used = {}, set()
    for k, ps in (schema.get("properties") or {}).items():
        ps_res = _resolve_ref(ps, root)
        ps_types = _types(ps_res)
        # Native 4-graph object routing when a contract expects object-typed head/assertion/provenance/pubinfo
        if kind == "claims" and ("object" in ps_types or isinstance(ps_res.get("properties"), dict)) and k in ("head", "assertion", "provenance", "pubinfo"):
            np_key = "_np_" + k
            v = src.get(np_key)
            if k == "provenance":
                # If schema asks for evidence inside provenance, use _np_provenance with evidence sub-mapping
                sub_k = "claims" if any(ek in (ps_res.get("properties") or {}) for ek in ("evidence", "evidences", "supporting_evidence", "evidence_type", "verdict")) else "sources"
            elif k == "assertion":
                sub_k = "claims"
            else:
                sub_k = "generic"
            used.add(k)
            out[k] = _coerce(v, ps, root, k, sub_k)
            continue
        found, v, ck = _lookup(src, k, syn, fmap)
        if found:
            used.add(ck)
        else:
            v = placeholder(ps_res, k)
        sub_kind = {"evidence": "evidence", "provenance": "sources", "sources": "sources"}.get(ck, kind if ck is None else "generic")
        out[k] = _coerce(v, ps, root, ck or k, sub_kind)
    if schema.get("additionalProperties") is not False:
        for k, v in obj.items():
            if k not in out and k not in used and not str(k).startswith("_np_"):
                out[k] = v
    return out


def map_to_contract(canon, schema, overrides, field_map):
    """Produce a result that keeps every declared contract field (exact names), fills it from the canonical
    result via field_map / exact name / synonyms, coerces types & enums, and keeps extra canonical
    fields only where the contract allows additional properties."""
    global _FIELD_MAP
    _FIELD_MAP = {"claims": field_map.get("claim", {}), "evidence": field_map.get("evidence", {}), "sources": field_map.get("source", {})}
    top_map = field_map.get("top", {})
    props = schema.get("properties", {}) or {}
    out, used = {}, set()
    for k, ps in props.items():
        if k in overrides:
            out[k] = overrides[k]
            continue
        found, v, ck = _lookup(canon, k, TOP_SYN, top_map)
        if found:
            used.add(ck)
        else:
            v = placeholder(_resolve_ref(ps, schema), k)
        kind = ck if ck in ("claims", "sources") else None
        out[k] = _coerce(v, ps, schema, ck or k, kind)
    if "case_id" not in out and canon.get("case_id") is not None and schema.get("additionalProperties") is not False:
        out["case_id"] = canon["case_id"]
    if schema.get("additionalProperties") is not False:
        keep = canon.keys() if not schema.get("_from_text") else ("run_status", "qc_summary", "exports")
        for k in keep:
            if k in canon and k not in out and k not in used:
                out[k] = canon[k]
    for k, v in overrides.items():
        out.setdefault(k, v)
    return out


# ----------------------------------------------------------------------------- build / check commands
def _contains_checkpoint_marker(node):
    if isinstance(node, str):
        return "checkpoint written by `npe.py index`" in node or "extraction not finished (checkpoint)" in node
    if isinstance(node, dict):
        return any(_contains_checkpoint_marker(v) for v in node.values())
    if isinstance(node, list):
        return any(_contains_checkpoint_marker(v) for v in node)
    return False


def _collect_result_quotes(node):
    """Collect (quote_text, page_hint, source_hint, label) directly from result.json (regardless of synonym keys)."""
    found = []
    q_keys = ("quote", "evidence_quote", "verbatim_quote", "evidence_text", "excerpt", "source_quote")
    p_keys = ("page", "pdf_page", "page_number", "page_no")

    def walk(x, path="$"):
        if isinstance(x, dict):
            q = next((x[k] for k in q_keys if isinstance(x.get(k), str) and x[k].strip()), None)
            if q and not any(k in x for k in ("claims", "assertions", "nanopublications")):
                pg = next((x[k] for k in p_keys if isinstance(x.get(k), int) and not isinstance(x.get(k), bool)), None)
                sid = x.get("source_id") if isinstance(x.get("source_id"), str) else None
                for part in q.split(" | "):
                    part = part.strip()
                    if len(part) >= 4:
                        found.append((part, pg, sid, x.get("evidence_id") or path))
            for k, v in x.items():
                walk(v, path + "." + str(k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, "%s[%d]" % (path, i))
    walk(node)
    return found


def _reverify_source_origins(corpus, reextract=False):
    """Verify original source files on disk match indexed SHA-256 (and optionally re-extract PDFs)."""
    failures, verified = [], 0
    seen_files = set()
    for sid, s in corpus.sources.items():
        if s.get("variant_of"):
            continue
        p_str = s.get("path")
        if not p_str:
            continue
        p = Path(p_str)
        if not p.is_file():
            continue
        if str(p.resolve()) in seen_files:
            continue
        seen_files.add(str(p.resolve()))
        actual_sha = sha256_file(p)
        if actual_sha != s.get("sha256"):
            failures.append("%s (%s): original file SHA-256 changed since indexing" % (sid, s.get("file_name")))
            continue
        if reextract and s.get("media_type") == "application/pdf" and sid in corpus.idx:
            ext = s.get("extraction") or ""
            if ext in ("pdftotext", "pdftotext-layout", "pymupdf", "pymupdf-layout"):
                backend = "pymupdf" if ext.startswith("pymupdf") else "pdftotext"
                try:
                    fresh_pages, _, _ = extract_pages_for_reverify(p, layout=ext.endswith("-layout"), backend=backend)
                    indexed_pages = [pg["text"] for pg in corpus.idx[sid]["pages"]]
                    if fresh_pages != indexed_pages:
                        failures.append("%s (%s): indexed text differs from fresh original-PDF re-extraction" % (sid, s.get("file_name")))
                        continue
                except NpeError as exc:
                    failures.append("%s (%s): re-extraction failed: %s" % (sid, s.get("file_name"), exc))
                    continue
        verified += 1
    return verified, failures


def extract_pages_for_reverify(pdf, layout=False, backend="auto"):
    return extract_pdf_pages(pdf, layout=layout, backend=backend)


def cmd_build(args):
    work = Path(args.work or default_work())
    draft = read_json(args.draft or (work / "draft.json"))
    case = read_json(args.case) if args.case else None
    if args.case:
        draft["_case_path"] = str(args.case)
    if getattr(args, "verification_targets", None):
        draft["_verification_targets"] = read_json(args.verification_targets)
    corpus = Corpus(work)
    canon = build(draft, corpus, case, load_vocab())
    out = Path(args.out or ("/app/output/result.json" if Path("/app").is_dir() else work / "result.json"))
    if not args.no_export:
        canon["exports"] = write_exports(canon, Path(args.export_dir) if args.export_dir else out.parent)
    write_json(work / "result.full.json", canon)
    schema = contract_schema(case.get("output_contract")) if isinstance(case, dict) and case.get("output_contract") else None
    final, contract_issues = canon, []
    harness = bool(getattr(args, "harness_contract", False))
    if schema:
        final = map_to_contract(canon, schema, draft.get("contract_overrides") or {}, draft.get("field_map") or {})
        if harness and isinstance(case, dict) and case.get("case_id", case.get("id")) is not None and isinstance(final, dict):
            final.setdefault("case_id", case.get("case_id", case.get("id")))
        validate(final, schema, schema, "$", contract_issues, harness_root=harness)
    write_json(out, final)
    chk_marker = work / ".checkpoint_sha"
    if chk_marker.exists():
        try:
            chk_marker.unlink()
        except OSError:
            pass
    qc = canon["qc_summary"]
    report = {"status": canon["status"], "reasons": canon["run_status"]["reasons"], "counts": qc["counts"],
              "errors": [i for i in qc["issues"] if i["severity"] == "error"],
              "warnings": [i for i in qc["issues"] if i["severity"] == "warning"],
              "contract_issues": contract_issues, "result": str(out), "full_result": str(work / "result.full.json"),
              "exports": canon.get("exports")}
    hints = {e["evidence_id"]: e["nearest"] for c in canon["claims"] for e in c["evidence"] if e.get("nearest")}
    if hints:
        report["fix_hints_nearest_sentences"] = hints
    write_json(work / "qc_report.json", report)
    if args.quiet:
        report = {k: report[k] for k in ("status", "reasons", "counts", "errors", "contract_issues", "result")}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if contract_issues:
        return 5
    return 4 if report["errors"] else 0


def cmd_check(args):
    res = read_json(args.result)
    issues = []
    work = args.work or (default_work() if Path(default_work(), "sources.json").exists() else None)
    chk_file = (Path(work) / ".checkpoint_sha") if work else None
    if _contains_checkpoint_marker(res) or (chk_file and chk_file.is_file() and chk_file.read_text(encoding="utf-8").strip() == sha256_file(args.result)):
        issues.append("$: uncleaned index checkpoint placeholder remains in delivered result.json")
    case = read_json(args.case) if args.case else None
    harness = bool(getattr(args, "harness_contract", False))
    if isinstance(case, dict) and case.get("output_contract"):
        schema = contract_schema(case["output_contract"])
        validate(res, schema, schema, "$", issues, harness_root=harness)
    if isinstance(case, dict):
        cid = case.get("case_id", case.get("id"))
        if cid is not None and isinstance(res, dict):
            if harness and "case_id" not in res:
                issues.append("$.case_id: missing required case_id under --harness-contract")
            elif "case_id" in res and (type(res["case_id"]) is not type(cid) or res["case_id"] != cid):
                issues.append("$.case_id: %r (%s) != case %r (%s)" % (res.get("case_id"), type(res.get("case_id")).__name__, cid, type(cid).__name__))
    reverify, checked, orig_verified, origin_failures = [], 0, 0, []
    target_issues = []
    if work and Path(work, "sources.json").exists():
        corpus = Corpus(work)
        orig_verified, origin_failures = _reverify_source_origins(corpus, reextract=bool(getattr(args, "reextract", False)))
        # 1. Always re-verify quotes present directly in delivered result.json
        for q, pg, sid, lbl in _collect_result_quotes(res):
            checked += 1
            ms, _ = corpus.locate(q, sid)
            if not ms:
                reverify.append("result.json %s: quote not found in source" % lbl)
            elif pg and all(m["page"] != pg for m in ms):
                reverify.append("result.json %s: quote found, but not on page %s" % (lbl, pg))
        # 2. Also re-verify result.full.json if present (for custom contracts where quotes were simplified/omitted)
        full = Path(work) / "result.full.json"
        full_doc = read_json(full) if full.exists() else None
        if isinstance(full_doc, dict) and full.resolve() != Path(args.result).resolve():
            for c in full_doc.get("claims", []):
                for e in c.get("evidence", []) if isinstance(c, dict) and isinstance(c.get("evidence"), list) else []:
                    q = e.get("quote") if isinstance(e, dict) else None
                    if not q:
                        continue
                    checked += 1
                    ms, _ = corpus.locate(q, e.get("source_id"))
                    if not ms:
                        reverify.append("full %s: quote not found in source" % e.get("evidence_id"))
                    elif e.get("page") and all(m["page"] != e["page"] for m in ms):
                        reverify.append("full %s: quote found, but not on page %s" % (e.get("evidence_id"), e["page"]))
        if getattr(args, "verification_targets", None):
            vtargets = read_json(args.verification_targets)
            claim_src = full_doc if isinstance(full_doc, dict) and isinstance(full_doc.get("claims"), list) else res
            if isinstance(claim_src, dict) and isinstance(claim_src.get("claims"), list):
                target_issues = _check_verification_targets(vtargets, claim_src["claims"])
    try:
        json.dumps(res, allow_nan=False)
    except ValueError:
        issues.append("$: contains NaN/Infinity")
    ok = not issues and not reverify and not origin_failures and not target_issues
    rep = {"contract_issues": issues, "quotes_rechecked": checked, "quote_reverification_failures": reverify,
           "original_sources_verified": orig_verified, "origin_verification_failures": origin_failures,
           "verification_target_issues": target_issues, "ok": ok}
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if issues:
        return 5
    return 0 if ok else 4


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd")
    a = sp.add_parser("index", help="index sources, sniff metadata, write draft skeleton + checkpoint")
    a.add_argument("--input", nargs="*", help="files or directories (default /input)")
    a.add_argument("--case", help="case.json (optional)")
    a.add_argument("--work", help="work dir (default /app/work, else ./npe_work)")
    a.add_argument("--output", help="checkpoint result path (default /app/output/result.json when /app exists)")
    a.add_argument("--ocr", action="store_true", help="OCR pages lacking a text layer (needs pdftoppm + tesseract)")
    a.add_argument("--layout", action="store_true", help="always index a column-preserving variant (<sid>L) for PDFs")
    a.add_argument("--no-layout", action="store_true", help="disable automatic <sid>L layout variant on PDFs with tables")
    a.add_argument("--render-suspect", action="store_true", help="render empty/garbled PDF pages to PNG for visual/OCR inspection")
    a.add_argument("--render-pages", help="1-based page list/ranges to render as PNG (e.g. '1,3-5')")
    f = sp.add_parser("find", help="locate a quote or keywords in the indexed sources")
    f.add_argument("query", nargs="+")
    f.add_argument("--work")
    f.add_argument("--source")
    b = sp.add_parser("build", help="verify draft quotes, QC, export nanopubs, map to output_contract")
    b.add_argument("--draft", help="default <work>/draft.json")
    b.add_argument("--case")
    b.add_argument("--work")
    b.add_argument("--out", help="final result path (default /app/output/result.json or <work>/result.json)")
    b.add_argument("--export-dir", help="where nanopubs.trig/.jsonld, claims.jsonl/.csv and audit-report.md go (default: next to --out)")
    b.add_argument("--no-export", action="store_true")
    b.add_argument("--harness-contract", action="store_true", help="Bohrium runtime: retain exact case_id and all declared top-level output_contract fields")
    b.add_argument("--verification-targets", help="JSON array of original {target_id, statement} records for verification coverage checks")
    b.add_argument("--quiet", action="store_true", help="print only status, counts, errors")
    c = sp.add_parser("check", help="validate a result against the contract, verify original hashes, and re-verify quotes")
    c.add_argument("--result", required=True)
    c.add_argument("--case")
    c.add_argument("--work")
    c.add_argument("--harness-contract", action="store_true", help="Bohrium runtime: retain exact case_id and all declared top-level output_contract fields")
    c.add_argument("--verification-targets", help="JSON array of original {target_id, statement} records")
    c.add_argument("--reextract", action="store_true", help="re-extract original PDFs with matching backend to verify zero index tampering")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    try:
        return {"index": cmd_index, "find": cmd_find, "build": cmd_build, "check": cmd_check}[args.cmd](args)
    except NpeError as exc:
        print(json.dumps({"error": str(exc), "exit_code": exc.code}, ensure_ascii=False), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
