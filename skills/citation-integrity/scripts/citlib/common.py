#!/usr/bin/env python3
"""Shared normalization, hashing, strict JSON, author/pinyin, and identifier helpers.

Runtime dependency: Python 3.9+ standard library only.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple


class CitationToolError(ValueError):
    """Structured CLI error resulting in exit code 2."""


def strict_json(text: str) -> object:
    """Parse JSON strictly: reject duplicate keys and NaN/Infinity."""

    def pairs(items: List[Tuple[str, object]]) -> Dict[str, object]:
        result: Dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise CitationToolError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def nonfinite(value: str) -> None:
        raise CitationToolError(f"Non-finite JSON number: {value}")

    def finite_float(value: str) -> float:
        num = float(value)
        if not math.isfinite(num):
            nonfinite(value)
        return num

    return json.loads(
        text,
        object_pairs_hook=pairs,
        parse_constant=nonfinite,
        parse_float=finite_float,
    )


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CitationToolError(f"{path}: expected UTF-8 text: {exc}") from exc
    except OSError as exc:
        raise CitationToolError(f"{path}: cannot read: {exc}") from exc


def write_json(path: Path, value: object, force: bool = False) -> None:
    if path.exists() and not force:
        raise CitationToolError(f"Refusing to overwrite existing output: {path}; use --force")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        path.write_text(payload, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise CitationToolError(f"{path}: cannot write: {exc}") from exc


def write_text(path: Path, text: str, force: bool = False) -> None:
    if path.exists() and not force:
        raise CitationToolError(f"Refusing to overwrite existing output: {path}; use --force")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise CitationToolError(f"{path}: cannot write: {exc}") from exc


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_input_snapshot(paths: Sequence[Path]) -> Dict[str, object]:
    items: List[Dict[str, object]] = []
    seen: Set[Path] = set()
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if not path.is_file():
            raise CitationToolError(f"Input is not a readable file: {path}")
        items.append({
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": file_sha256(path),
            "suffix": path.suffix.lower(),
        })
    return {"hash_algorithm": "sha256", "inputs": items}


# Common LaTeX diacritics and escaped symbols for comparison & clean display.
_LATEX_REPLACEMENTS: Sequence[Tuple[str, str]] = (
    (r"\&", "&"),
    (r"\%", "%"),
    (r"\_", "_"),
    (r"\$", "$"),
    (r"\#", "#"),
    (r"\ss", "ß"),
    (r"\ae", "æ"),
    (r"\AE", "Æ"),
    (r"\oe", "œ"),
    (r"\OE", "Œ"),
    (r"\aa", "å"),
    (r"\AA", "Å"),
    (r"\o", "ø"),
    (r"\O", "Ø"),
    (r"\l", "ł"),
    (r"\L", "Ł"),
    (r"\i", "i"),
    (r"---", "—"),
    (r"--", "–"),
)

_ACCENT_COMBINING: Dict[str, str] = {
    "'": "\u0301",
    "`": "\u0300",
    "^": "\u0302",
    '"': "\u0308",
    "~": "\u0303",
    "=": "\u0304",
    ".": "\u0307",
    "u": "\u0306",
    "v": "\u030c",
    "H": "\u030b",
    "c": "\u0327",
    "k": "\u0328",
    "r": "\u030a",
}


def decode_latex_accents(text: str) -> str:
    """Decode common LaTeX accents/escapes to Unicode while leaving raw fields intact elsewhere."""
    if "\\" not in text and "--" not in text and "~" not in text:
        return text

    def _accent_sub(match: re.Match[str]) -> str:
        cmd, base = match.group(1), match.group(2)
        if base == r"\i":
            base = "i"
        comb = _ACCENT_COMBINING.get(cmd)
        if comb and len(base) == 1:
            return unicodedata.normalize("NFC", base + comb)
        return base

    out = re.sub(r"\{\\([\'`^\"~=.]|[uvHckr])\s*\{(\\i|[A-Za-z])\}\}", _accent_sub, text)
    out = re.sub(r"\{\\([\'`^\"~=.])([A-Za-z])\}", _accent_sub, out)
    out = re.sub(r"\\([\'`^\"~=.]|[uvHckr])\s*\{(\\i|[A-Za-z])\}", _accent_sub, out)
    out = re.sub(r"\\([\'`^\"~=.])([A-Za-z])", _accent_sub, out)
    for src, dst in _LATEX_REPLACEMENTS:
        out = out.replace(src, dst)
    out = out.replace("~", " ")
    return out


def clean_field(value: str) -> str:
    value = value.strip().rstrip(",").strip()
    while len(value) >= 2 and (
        (value[0] == "{" and value[-1] == "}")
        or (value[0] == '"' and value[-1] == '"')
    ):
        # Only strip outer braces if they actually match each other.
        if value[0] == "{":
            depth = 0
            matched_outer = True
            for idx, ch in enumerate(value):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0 and idx < len(value) - 1:
                        matched_outer = False
                        break
            if not matched_outer:
                break
        value = value[1:-1].strip()
    return value


def plain_title(value: str) -> str:
    value = decode_latex_accents(clean_field(value))
    value = re.sub(r"\\(?:text[a-z]+|emph|textbf|textit|mathrm|mathit|mathcal)\s*", "", value)
    value = re.sub(r"\\(?:[a-zA-Z]+|.)", " ", value)
    value = value.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", value).strip()


def normalize_title(value: str) -> str:
    cleaned = unicodedata.normalize("NFKC", plain_title(value)).casefold()
    # Fold Latin diacritics for resilient matching (e.g. Schrödinger -> schrodinger).
    decomposed = unicodedata.normalize("NFKD", cleaned)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in stripped if ch.isalnum())


_STOPWORDS = frozenset({
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "with", "by",
    "from", "at", "as", "into", "via", "using", "based", "study", "analysis",
    "的研究", "研究", "分析", "基于", "的",
})


def title_tokens(value: str) -> Set[str]:
    text = unicodedata.normalize("NFKC", plain_title(value)).casefold()
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    tokens: Set[str] = set()
    for word in re.findall(r"[a-z0-9]+", ascii_folded):
        if len(word) >= 2 and word not in _STOPWORDS:
            tokens.add(word)
    # Add CJK character bigrams for Chinese/Japanese/Korean titles.
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    for run in cjk_runs:
        if len(run) == 1:
            tokens.add(run)
        else:
            for idx in range(len(run) - 1):
                tokens.add(run[idx : idx + 2])
    return tokens


def contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text))


def script_profile(text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if cjk == 0 and latin == 0:
        return "empty"
    if cjk > 0 and latin == 0:
        return "cjk"
    if latin > 0 and cjk == 0:
        return "latin"
    if cjk >= 3 and cjk / max(1, cjk + latin) >= 0.20:
        return "cjk"
    return "latin"


def normalize_doi(value: str) -> str:
    raw = clean_field(value).strip()
    if not raw:
        return ""
    match = re.search(r"10\.\d{4,9}/[^\s<>\"']+", raw, flags=re.I)
    if not match:
        return ""
    doi = match.group(0).rstrip(".,;，。；")
    pairs = {"}": "{", "]": "[", ")": "("}
    while doi and doi[-1] in pairs and doi.count(doi[-1]) > doi.count(pairs[doi[-1]]):
        doi = doi[:-1]
    return doi.casefold()


def normalize_arxiv(value: str) -> str:
    """Extract canonical arXiv ID without version suffix (e.g., 2301.12345 or hep-th/9901001)."""
    raw = clean_field(value).strip()
    if not raw:
        return ""
    # Match 10.48550/arXiv.2301.12345v2, arXiv:2301.12345v1, arxiv.org/abs/2301.12345, etc.
    new_style = re.search(
        r"(?:arxiv[:./\s]+|arxiv\.org/(?:abs|pdf)/)([0-9]{4}\.[0-9]{4,5})(?:v\d+)?",
        raw,
        flags=re.I,
    )
    if new_style:
        return new_style.group(1)
    old_style = re.search(
        r"(?:arxiv[:./\s]+|arxiv\.org/(?:abs|pdf)/)([a-z\-]+(?:\.[A-Z]{2})?/[0-9]{7})(?:v\d+)?",
        raw,
        flags=re.I,
    )
    if old_style:
        return old_style.group(1).lower()
    bare_new = re.fullmatch(r"([0-9]{4}\.[0-9]{4,5})(?:v\d+)?", raw, flags=re.I)
    if bare_new:
        return bare_new.group(1)
    return ""


def normalize_pmid(value: str) -> str:
    raw = clean_field(value).strip()
    match = re.search(r"(?:pmid[:\s]*)?(\d{5,10})", raw, flags=re.I)
    return match.group(1) if match else ""


def normalize_isbn(value: str) -> str:
    raw = re.sub(r"[^0-9Xx]", "", clean_field(value))
    if len(raw) in {10, 13}:
        return raw.upper()
    return ""


def extract_year(value: str) -> str:
    match = re.search(r"\b((?:18|19|20|21)\d{2})\b", clean_field(value))
    if match:
        return match.group(1)
    match = re.search(r"(?:18|19|20|21)\d{2}", clean_field(value))
    return match.group(0) if match else ""


def normalize_pages(value: str) -> Tuple[str, str, str]:
    """Return (start_page, end_page, normalized_span)."""
    raw = unicodedata.normalize("NFKC", clean_field(value)).strip()
    if not raw:
        return "", "", ""
    raw = re.sub(r"^(?:pp?\.|pages?)\s*", "", raw, flags=re.I)
    match = re.search(r"([A-Za-z]?\d+)\s*[-–—]+\s*([A-Za-z]?\d+)", raw)
    if match:
        start, end = match.group(1), match.group(2)
        # Handle abbreviated end pages like 1234-40 -> 1234-1240 when numeric.
        if start.isdigit() and end.isdigit() and len(end) < len(start):
            end = start[: len(start) - len(end)] + end
        return start, end, f"{start}-{end}"
    single = re.search(r"([A-Za-z]?\d+)", raw)
    if single:
        val = single.group(1)
        return val, "", val
    return "", "", raw


def fold_ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def alnum_norm(text: str) -> str:
    return "".join(ch for ch in fold_ascii(text) if ch.isalnum())


# Top Chinese surnames -> common pinyin spellings (including frequent variants/polyphones)
# Used ONLY for bilingual CJK-Latin duplicate candidate discovery (never silent auto-merge without evidence).
CHINESE_SURNAME_PINYIN: Dict[str, Tuple[str, ...]] = {
    "王": ("wang",), "李": ("li",), "张": ("zhang",), "刘": ("liu",), "陈": ("chen",),
    "杨": ("yang",), "黄": ("huang",), "赵": ("zhao",), "吴": ("wu",), "周": ("zhou",),
    "徐": ("xu",), "孙": ("sun",), "马": ("ma",), "朱": ("zhu",), "胡": ("hu",),
    "郭": ("guo",), "何": ("he",), "林": ("lin",), "高": ("gao",), "罗": ("luo",),
    "郑": ("zheng",), "梁": ("liang",), "谢": ("xie",), "宋": ("song",), "唐": ("tang",),
    "许": ("xu",), "邓": ("deng",), "冯": ("feng",), "韩": ("han",), "曹": ("cao",),
    "曾": ("zeng", "ceng"), "彭": ("peng",), "萧": ("xiao",), "肖": ("xiao",), "蔡": ("cai",),
    "潘": ("pan",), "田": ("tian",), "董": ("dong",), "袁": ("yuan",), "于": ("yu",),
    "余": ("yu",), "叶": ("ye",), "蒋": ("jiang",), "杜": ("du",), "苏": ("su",),
    "魏": ("wei",), "程": ("cheng",), "吕": ("lv", "lu", "lyu"), "丁": ("ding",), "沈": ("shen",),
    "任": ("ren",), "姚": ("yao",), "卢": ("lu",), "傅": ("fu",), "钟": ("zhong",),
    "姜": ("jiang",), "崔": ("cui",), "谭": ("tan",), "廖": ("liao",), "范": ("fan",),
    "汪": ("wang",), "陆": ("lu",), "金": ("jin",), "石": ("shi",), "戴": ("dai",),
    "贾": ("jia",), "韦": ("wei",), "夏": ("xia",), "邱": ("qiu",), "方": ("fang",),
    "侯": ("hou",), "邹": ("zou",), "熊": ("xiong",), "孟": ("meng",), "秦": ("qin",),
    "白": ("bai",), "江": ("jiang",), "阎": ("yan",), "闫": ("yan",), "薛": ("xue",),
    "尹": ("yin",), "段": ("duan",), "雷": ("lei",), "黎": ("li",), "史": ("shi",),
    "龙": ("long",), "陶": ("tao",), "贺": ("he",), "顾": ("gu",), "毛": ("mao",),
    "郝": ("hao",), "龚": ("gong",), "邵": ("shao",), "万": ("wan",), "钱": ("qian",),
    "严": ("yan",), "赖": ("lai",), "覃": ("qin", "tan"), "洪": ("hong",), "武": ("wu",),
    "莫": ("mo",), "孔": ("kong",), "汤": ("tang",), "向": ("xiang",), "常": ("chang",),
    "温": ("wen",), "康": ("kang",), "施": ("shi",), "文": ("wen",), "牛": ("niu",),
    "樊": ("fan",), "葛": ("ge",), "邢": ("xing",), "安": ("an",), "齐": ("qi",),
    "易": ("yi",), "乔": ("qiao",), "伍": ("wu",), "颜": ("yan",), "倪": ("ni",),
    "庄": ("zhuang",), "聂": ("nie",), "章": ("zhang",), "鲁": ("lu",), "岳": ("yue",),
    "翟": ("zhai",), "殷": ("yin",), "詹": ("zhan",), "申": ("shen",), "欧": ("ou",),
    "耿": ("geng",), "关": ("guan",), "兰": ("lan",), "焦": ("jiao",), "俞": ("yu",),
    "左": ("zuo",), "柳": ("liu",), "甘": ("gan",), "祝": ("zhu",), "包": ("bao",),
    "宁": ("ning",), "尚": ("shang",), "符": ("fu",), "舒": ("shu",), "阮": ("ruan",),
    "柯": ("ke",), "纪": ("ji",), "梅": ("mei",), "童": ("tong",), "凌": ("ling",),
    "毕": ("bi",), "单": ("shan", "dan"), "季": ("ji",), "裴": ("pei",), "霍": ("huo",),
    "涂": ("tu",), "成": ("cheng",), "苗": ("miao",), "谷": ("gu",), "盛": ("sheng",),
    "曲": ("qu",), "翁": ("weng",), "冉": ("ran",), "骆": ("luo",), "蓝": ("lan",),
    "路": ("lu",), "游": ("you",), "辛": ("xin",), "靳": ("jin",), "喻": ("yu",),
    "管": ("guan",), "牟": ("mou",), "宗": ("zong",), "华": ("hua",), "房": ("fang",),
    "屈": ("qu",), "项": ("xiang",), "祝": ("zhu",), "董": ("dong",), "庞": ("pang",),
    "欧阳": ("ouyang",), "司马": ("sima",), "上官": ("shangguan",), "诸葛": ("zhuge",),
    "司徒": ("situ",), "慕容": ("murong",), "皇甫": ("huangfu",), "令狐": ("linghu",),
    "长孙": ("zhangsun",), "东方": ("dongfang",), "宇文": ("yuwen",), "公孙": ("gongsun",),
}

_CORPORATE_KEYWORDS = (
    "organization", "organisation", "committee", "institute", "association",
    "ministry", "commission", "bureau", "department", "society", "consortium",
    "council", "university", "group", "team", "center", "centre", "agency",
    "委员会", "研究院", "学会", "协会", "标准", "组织", "部", "局", "中心", "课题组",
)

_NAME_PARTICLES = frozenset({
    "van", "von", "de", "del", "della", "der", "den", "di", "da", "dos", "das",
    "la", "le", "du", "des", "st", "st.", "al", "el", "bin", "ibn", "mac", "mc",
})


def split_authors(author_field: str) -> List[str]:
    """Split author lists across BibTeX 'and', semicolons, CJK lists, APA ('Last, F., & ...'), and GB/T/Vancouver."""
    raw = decode_latex_accents(clean_field(author_field)).strip()
    if not raw:
        return []
    # Strip trailing 'et al.' or '等'
    raw = re.sub(r"(?:,?\s*(?:and\s+)?et\s+al\.?|[,，、\s]+等)\s*$", "", raw, flags=re.I).strip()
    if not raw:
        return []
    lower_raw = raw.casefold()
    is_corp_single = (raw.startswith("{") and raw.endswith("}") and raw.count("{") == 1) or (
        any(kw in lower_raw for kw in _CORPORATE_KEYWORDS) and not re.search(r"\s+and\s+|[;；、]", raw, flags=re.I)
    )
    if is_corp_single:
        return [raw]

    # 1. Semicolons or CJK dunhao
    if ";" in raw or "；" in raw:
        parts = [p.strip() for p in re.split(r"[;；]+", raw) if p.strip()]
    elif "、" in raw:
        parts = [p.strip() for p in raw.split("、") if p.strip()]
    # 2. BibTeX ' and ' (may also have comma-separated IEEE authors before ', and ')
    elif re.search(r"\s+and\s+", raw, flags=re.I):
        chunks = _split_outside_braces(raw, re.compile(r",?\s+and\s+", flags=re.I))
        parts = []
        for ch in chunks:
            parts.extend(_split_comma_authors_if_multi(ch))
    # 3. CJK comma-delimited list
    elif contains_cjk(raw) and ("," in raw or "，" in raw):
        parts = [p.strip() for p in re.split(r"[,，]+", raw) if p.strip()]
    # 4. APA / inverted-initial list ("Smith, J. A., Doe, B. C., & Lee, K.")
    elif re.search(r",\s*&\s*", raw) or re.search(r"[A-Z]\.\s*,\s*[A-Z]", raw):
        apa_raw = re.sub(r"\.\.\.\s*", "", raw)
        parts = [p.strip() for p in re.split(r"(?<=\.)\s*,\s*(?:&\s*)?|,\s*&\s*", apa_raw) if p.strip()]
    # 5. GB/T 7714 / Vancouver / IEEE comma-separated multi-word names ("ZHANG W, LI M, CHEN H")
    elif "," in raw:
        parts = _split_comma_authors_if_multi(raw)
    else:
        parts = [raw]

    cleaned: List[str] = []
    for part in parts:
        p = part.strip().lstrip("&").strip()
        if not p or p.lower() in {"others", "et al", "et al.", "等", "..."}:
            continue
        cleaned.append(p)
    return cleaned


def _split_comma_authors_if_multi(chunk: str) -> List[str]:
    """Split 'ZHANG W, LI M, CHEN H' or 'J. Smith, A. Doe' while keeping single 'Smith, John' intact."""
    if "," not in chunk:
        return [chunk]
    segs = [s.strip() for s in chunk.split(",") if s.strip()]
    if len(segs) >= 2 and all(len(s.split()) >= 2 for s in segs):
        return segs
    return [chunk]


def _split_outside_braces(text: str, pattern: re.Pattern[str]) -> List[str]:
    parts: List[str] = []
    depth = 0
    last = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "{":
            depth += 1
            i += 1
        elif ch == "}":
            depth = max(0, depth - 1)
            i += 1
        elif depth == 0:
            m = pattern.match(text, i)
            if m:
                parts.append(text[last:i].strip())
                i = m.end()
                last = i
            else:
                i += 1
        else:
            i += 1
    parts.append(text[last:].strip())
    return [p for p in parts if p]


def parse_author_name(raw_name: str) -> Dict[str, object]:
    """Parse a single author string into structured family/given/initials/corporate metadata."""
    text = raw_name.strip()
    is_braced_corp = text.startswith("{") and text.endswith("}") and text.count("{") == 1
    plain = decode_latex_accents(text.strip("{}")).strip()
    plain = re.sub(r"\s+", " ", plain)
    lower = plain.casefold()
    is_corp = is_braced_corp or any(kw in lower for kw in _CORPORATE_KEYWORDS)
    cjk = contains_cjk(plain)

    if is_corp:
        return {
            "raw": plain,
            "family": plain,
            "given": "",
            "initials": "",
            "is_cjk": cjk,
            "is_corporate": True,
            "family_norm": alnum_norm(plain),
            "pinyin_surnames": [],
        }

    if cjk:
        clean_cjk = re.sub(r"\s+", "", plain)
        pinyin_surnames: List[str] = []
        family = clean_cjk[:1]
        given = clean_cjk[1:]
        if len(clean_cjk) >= 3 and clean_cjk[:2] in CHINESE_SURNAME_PINYIN:
            family = clean_cjk[:2]
            given = clean_cjk[2:]
            pinyin_surnames = list(CHINESE_SURNAME_PINYIN[family])
        elif family in CHINESE_SURNAME_PINYIN:
            pinyin_surnames = list(CHINESE_SURNAME_PINYIN[family])
        return {
            "raw": clean_cjk,
            "family": family,
            "given": given,
            "initials": "",
            "is_cjk": True,
            "is_corporate": False,
            "family_norm": alnum_norm(clean_cjk),
            "surname_norm": alnum_norm(family),
            "pinyin_surnames": pinyin_surnames,
        }

    # Latin author name parsing: "Last, First Middle" vs "First Middle Last" vs "SMITH J M" (GB/T/PubMed)
    family = ""
    given = ""
    if "," in plain:
        chunks = [c.strip() for c in plain.split(",")]
        family = chunks[0]
        given = " ".join(chunks[1:]).strip()
    else:
        tokens = plain.split()
        if len(tokens) == 1:
            family = tokens[0]
        elif len(tokens) >= 2 and re.fullmatch(r"[A-Z]{1,4}\.?", tokens[-1]) and not tokens[0].endswith("."):
            # PubMed / GB/T style: "Smith J", "Zhang Wei" vs "ZHANG W" / "Smith JA"
            if tokens[0].isupper() or len(tokens[-1].rstrip(".")) <= 2 and tokens[-1].rstrip(".").isupper():
                family = tokens[0]
                given = " ".join(tokens[1:])
            else:
                family = tokens[-1]
                given = " ".join(tokens[:-1])
        else:
            # Handle multi-word surname particles like "van der Berg"
            fam_tokens = [tokens[-1]]
            idx = len(tokens) - 2
            while idx > 0 and tokens[idx].casefold().rstrip(".") in _NAME_PARTICLES:
                fam_tokens.insert(0, tokens[idx])
                idx -= 1
            family = " ".join(fam_tokens)
            given = " ".join(tokens[: idx + 1])

    initials_list: List[str] = []
    if given:
        for tok in re.split(r"[\s\-]+", given.replace(".", " ")):
            tok = tok.strip()
            if not tok:
                continue
            if tok.isupper() and len(tok) <= 3 and re.fullmatch(r"[A-Z]+", tok):
                initials_list.extend(list(tok))
            else:
                alpha = re.search(r"[A-Za-z]", tok)
                if alpha:
                    initials_list.append(alpha.group(0).upper())
    initials = "".join(initials_list)
    return {
        "raw": plain,
        "family": family,
        "given": given,
        "initials": initials,
        "is_cjk": False,
        "is_corporate": False,
        "family_norm": alnum_norm(family),
        "surname_norm": alnum_norm(family),
        "pinyin_surnames": [],
    }


def authors_compatible(left: Dict[str, object], right: Dict[str, object]) -> Tuple[bool, str]:
    """Check whether two parsed first-author records are compatible (supports CJK<->Pinyin & initials)."""
    if not left or not right:
        return False, "missing_author"
    if left.get("is_cjk") and right.get("is_cjk"):
        if left["raw"] == right["raw"]:
            return True, "exact_cjk_name"
        return False, "different_cjk_name"
    # Bilingual CJK <-> Latin surname match (e.g., 张三 <-> Zhang, San / Zhang S)
    if left.get("is_cjk") != right.get("is_cjk"):
        cjk_a = left if left.get("is_cjk") else right
        lat_a = right if left.get("is_cjk") else left
        lat_fam = str(lat_a.get("family_norm") or "")
        if lat_fam and lat_fam in set(cjk_a.get("pinyin_surnames") or []):
            return True, "bilingual_surname_pinyin_match"
        return False, "bilingual_surname_mismatch"

    # Both Latin
    lf = str(left.get("family_norm") or "")
    rf = str(right.get("family_norm") or "")
    if not lf or not rf or lf != rf:
        return False, "different_surname"
    li = str(left.get("initials") or "")
    ri = str(right.get("initials") or "")
    lg = alnum_norm(str(left.get("given") or ""))
    rg = alnum_norm(str(right.get("given") or ""))
    # Guard against distinct people with same surname: "Zhang, Wei" vs "Zhang, Ming"
    if li and ri:
        if li[0] != ri[0]:
            return False, "same_surname_different_first_initial"
        # Both have full given names starting with same letter (e.g., Wei vs Wen): check compatibility!
        if len(lg) >= 3 and len(rg) >= 3 and lg != rg and not (lg.startswith(rg) or rg.startswith(lg)):
            return False, "same_surname_different_given_name"
        return True, "surname_and_initial_compatible"
    return True, "surname_match_missing_given"


PREPRINT_VENUE_PATTERNS = (
    "arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "research square",
    "researchsquare", "chinaxiv", "preprints", "osf preprints", "techrxiv",
    "eartharxiv", "psyarxiv", "socarxiv",
)

PREPRINT_DOI_PREFIXES = (
    "10.48550/arxiv", "10.1101/", "10.2139/ssrn", "10.21203/rs.3.rs-",
    "10.26434/chemrxiv", "10.20944/preprints", "10.31219/osf.io",
)


def is_preprint_record(record: Dict[str, object]) -> bool:
    doi = str(record.get("doi") or "").casefold()
    if any(doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        return True
    container = str(record.get("container") or "").casefold()
    if any(v in container for v in PREPRINT_VENUE_PATTERNS):
        return True
    etype = str(record.get("entry_type") or "").casefold()
    if etype in {"preprint", "unpublished"} and (record.get("arxiv_id") or any(v in container for v in PREPRINT_VENUE_PATTERNS)):
        return True
    if record.get("arxiv_id") and (not container or any(v in container for v in PREPRINT_VENUE_PATTERNS)):
        return True
    return False


def compute_source_id(record: Dict[str, object]) -> str:
    """Order-independent content-based record identity hash."""
    payload = {
        "format": record.get("source_format", ""),
        "key": record.get("key", ""),
        "entry_type": record.get("entry_type", ""),
        "fields": {
            str(k).casefold(): str(v)
            for k, v in sorted((record.get("fields") or {}).items())
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return "src-" + hashlib.sha256(raw).hexdigest()[:12]
