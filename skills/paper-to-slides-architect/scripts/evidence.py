"""Ground slide claims in explicit sources, page fragments and table cells."""

from __future__ import annotations
import sys

sys.dont_write_bytecode = True
import csv, hashlib, math, re, unicodedata


def source(root, rel):
    clean_rel = str(rel or "").strip()
    if clean_rel.startswith("./"):
        clean_rel = clean_rel[2:]
    p = (root / clean_rel).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():
        raise ValueError("source unavailable: " + str(rel))
    return p


def norm(x):
    return re.sub(
        r"\s+", " ", unicodedata.normalize("NFC", str(x)).replace("\u00ad", "").replace("−", "-")
    ).strip()


def deck_text(path):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx import Presentation
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    pages = []
    for n, page in enumerate(Presentation(str(path)).slides, 1):
        chunks = [f"[Slide {n}]"]
        for sh in page.shapes:
            if sh.has_text_frame:
                chunks.append(sh.text)
            if sh.has_table:
                chunks.extend(" | ".join(c.text for c in row.cells) for row in sh.table.rows)
            if sh.has_chart:
                for series in sh.chart.series:
                    chunks.append(str(series.name) + " " + " ".join(map(str, series.values)))
        if page.has_notes_slide and page.notes_slide.notes_text_frame:
            chunks.append(page.notes_slide.notes_text_frame.text)
        pages.append("\n".join(chunks))
    return "\n\n".join(pages)


def locate(text, a):
    q = norm(a.get("quote", ""))
    loc = str(a.get("locator", "")).strip()
    if not q or not loc:
        raise ValueError("need quote and locator")
    lines = text.splitlines()
    first, last = 0, len(lines)
    number = a.get("page") if a.get("page") is not None else a.get("slide")
    if number is not None and (type(number) != int or number <= 0):
        raise ValueError("Physical page/slide numbers begin at 1")
    m = re.match(r"(?:p(?:age)?\.?|slide|第)\s*(\d+)(?:页|\b)", loc, re.I)
    if number is not None and m and int(m[1]) != int(number):
        raise ValueError("page and locator disagree")
    if a.get("slide") is not None and a.get("page") is not None:
        raise ValueError("use exactly one kind of page locator")
    if number is None and m:
        number = int(m[1])
    if number is not None and number < 1:
        raise ValueError("Page numbers begin at one")
    pages = [
        (j, int(v[1]))
        for j, line in enumerate(lines)
        if (v := re.fullmatch(r"\[(?:Page|Slide) (\d+)\]", line.strip()))
    ]
    row = re.fullmatch(r"(?:L|lines?\s*|rows?\s*)(\d+)(?:[-–:](?:L)?(\d+))?", loc, re.I)
    heads = [
        (j, line.lstrip("# ").strip()) for j, line in enumerate(lines) if re.match(r"^#{1,6}\s+", line)
    ]
    if number is not None:
        match = [j for j, p in pages if p == int(number)]
        if not match:
            raise ValueError(f"unknown page or slide {number}")
        first = match[0] + 1
        last = next((j for j, _ in pages if j >= first), last)
    elif row:
        first, last = int(row[1]) - 1, int(row[2] or row[1])
        if first < 0 or last <= first or last > len(lines):
            raise ValueError("invalid line span")
    elif heads:
        match = [j for j, title in heads if norm(title).casefold() == loc.casefold()]
        if not match:
            sub_match = [j for j, title in heads if loc.casefold() in norm(title).casefold()]
            if len(sub_match) == 1:
                match = sub_match
        if len(match) != 1:
            raise ValueError("use unique Markdown heading or Lx-Ly: " + loc)
        first = match[0]
        depth = len(lines[first]) - len(lines[first].lstrip("#"))
        last = next(
            (j for j, _ in heads if j > first and len(lines[j]) - len(lines[j].lstrip("#")) <= depth),
            last,
        )
    elif pages:
        raise ValueError("include physical page or slide number")
    else:
        raise ValueError("use numbered lines for plain text")
    region = "\n".join(lines[first:last])
    # Preserve physical line numbers while resolving discretionary end-of-line hyphens.
    if q not in norm(region) and re.search(r"(?<=[a-z])-\s*\n(?=[a-z])", region):
        unwrapped = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", region)
        if q in norm(unwrapped):
            if norm(unwrapped).count(q) > 1:
                raise ValueError("ambiguous quotation")
            for j in range(first, last):
                for k in range(j, min(last, j + 20)):
                    merged = norm(re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", "\n".join(lines[j : k + 1])))
                    if q in merged and q not in norm(
                        re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", "\n".join(lines[j + 1 : k + 1]))
                    ):
                        return {
                            "source": a["source_rel"],
                            "locator": loc,
                            "lines": [j + 1, k + 1],
                            "quote": q,
                            "context": q,
                            "dehyphenated": True,
                        }
            raise ValueError("use a shorter quote")
    compact = norm(region)
    if q not in compact:
        raise ValueError("quote not found at " + loc)
    if compact.count(q) > 1:
        raise ValueError("ambiguous quotation; narrow the locator")
    pos = compact.index(q)
    cursor = 0
    start = end = first
    for j in range(first, last):
        chunk = norm(lines[j])
        if not chunk:
            continue
        if cursor <= pos < cursor + len(chunk):
            start = j
        if cursor + len(chunk) >= pos + len(q):
            end = j
            break
        cursor += len(chunk) + 1
    end = max(start, end)
    # Only the matched paragraph in a named section; a physical page alone is not a numeric citation.
    context = norm("\n".join(lines[start : end + 1])) if end - start < 5 else q
    if len(context) > 1200 or q not in context:
        context = q
    col_units = _extract_table_row_column_units(lines, start, end, str(a.get("source_rel") or ""))
    return {
        "source": a["source_rel"],
        "locator": loc,
        "lines": [start + 1, end + 1],
        "quote": q,
        "context": context,
        "table_col_units": col_units,
    }


_HDR_UNIT_PATTERNS = [
    (
        re.compile(
            r"\((%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|W|Pa|d)(?:\s+cm[-−]2|/[A-Za-z0-9²³μµ]+)?\)",
            re.I,
        ),
        1,
    ),
    (re.compile(r"(?:^|_)pct(?:$|_)", re.I), "%"),
    (re.compile(r"(?:^|_)mA(?:$|_)", re.I), "mA"),
    (re.compile(r"(?:^|_)mV(?:$|_)", re.I), "mV"),
    (re.compile(r"(?:^|_)V(?:$|_)"), "V"),
    (re.compile(r"(?:^|_)nm(?:$|_)", re.I), "nm"),
    (re.compile(r"(?:^|_)mg(?:$|_)", re.I), "mg"),
    (re.compile(r"(?:^|_)mL(?:$|_)", re.I), "mL"),
    (re.compile(r"(?:^|_)h(?:$|_)", re.I), "h"),
]


def _unit_from_col_header(hdr: str) -> str:
    h = norm(hdr)
    for token in re.findall(r"[\(\[]([^()\[\]]+)[\)\]]", h):
        match = NUM.fullmatch("1 " + token.strip())
        if match and match[2]:
            return match[2].replace("µ", "μ")
    for pat, repl in _HDR_UNIT_PATTERNS:
        m = pat.search(h)
        if m:
            u = m.group(repl) if isinstance(repl, int) else repl
            return u.replace("µ", "μ")
    return ""


def _resolve_hdr_col_units(hdr_cells: list[str]) -> list[str]:
    col_units = [_unit_from_col_header(h) for h in hdr_cells]
    for ci, h in enumerate(hdr_cells):
        if (
            not col_units[ci]
            and ci > 0
            and col_units[ci - 1]
            and re.search(r"(?:^|[_\s\-])(?:sd|std|se|sem|err|error|ci)$", h.strip(), re.I)
        ):
            col_units[ci] = col_units[ci - 1]
    return col_units


def _extract_table_row_column_units(
    lines: list[str], start: int, end: int, source_rel: str
) -> list[tuple[str, str]]:
    """When an anchor matches a Markdown table row or CSV/TSV row, bind each column's declared header unit
    STRICTLY to the unitless number in that exact column (never loosening cross-unit mismatch checks)."""
    out: list[tuple[str, str]] = []
    if not lines or start < 0 or start >= len(lines):
        return out
    first_ln = lines[start].strip()
    if first_ln.startswith("|") and first_ln.count("|") >= 2:
        # Walk upward to find the Markdown table header row immediately above the separator/data rows
        hdr_idx = start - 1
        while hdr_idx >= 0 and lines[hdr_idx].strip().startswith("|"):
            hdr_idx -= 1
        hdr_idx += 1
        if hdr_idx <= end and lines[hdr_idx].strip().startswith("|"):
            hdr_cells = [c.strip() for c in lines[hdr_idx].strip().strip("|").split("|")]
            col_units = _resolve_hdr_col_units(hdr_cells)
            for r_i in range(max(hdr_idx + 1, start), min(len(lines), end + 1)):
                ln = lines[r_i].strip()
                if not ln.startswith("|") or re.fullmatch(r"[\|\s:\-]+", ln):
                    continue
                cells = [c.strip() for c in ln.strip("|").split("|")]
                for ci, cell in enumerate(cells):
                    if ci < len(col_units) and col_units[ci]:
                        for n, u in quantities(cell):
                            if not u:
                                out.append((n, col_units[ci]))
    elif source_rel.lower().endswith((".csv", ".tsv")) and end >= 1:
        delim = "\t" if source_rel.lower().endswith(".tsv") else ","
        try:
            hdr_cells = next(csv.reader([lines[0]], delimiter=delim))
            col_units = _resolve_hdr_col_units(hdr_cells)
            for r_i in range(max(1, start), min(len(lines), end + 1)):
                cells = next(csv.reader([lines[r_i]], delimiter=delim))
                for ci, cell in enumerate(cells):
                    if ci < len(col_units) and col_units[ci]:
                        for n, u in quantities(cell):
                            if not u:
                                out.append((n, col_units[ci]))
        except Exception:
            pass
    return out


# Keep compound units intact, so a changed denominator cannot pass on matching numerators.
NUM = re.compile(
    r"(?<![A-Za-z0-9_])([+\-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)\s*((?:%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|kWh|mWh|Wh|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|C|m|W|Pa|d|years?|stations?)(?:/(?:[μµumk]?g|[μµum]?L|m[lL]|mol|[μµunckm]?m(?:[²³]|\^?[23])?|s|min|d|h|yr|kWh|Wh|K))?)?(?![a-zA-Z0-9_])"
)

STAGING_NUM_RE = re.compile(
    r"(?:"
    r"\b(?:slide|slides|page|pages|step|steps|part|parts|point|points|section|sections|phase|phases|stage|stages|question|q)\s*#?\d+(?:\.\d+)*(?:\s*[-–]\s*\d+)?\b"
    r"|\b\d+(?:\.\d+)?\s*(?:seconds?|secs?|minutes?|mins?)\b"
    r"|第\s*\d+\s*[页步节条题点阶段]"
    r"|\d+\s*(?:秒|分钟)"
    r")",
    re.I,
)

STRUCTURAL_REF_RE = re.compile(
    r"(?:"
    r"\b(?:fig(?:ure)?s?\.?|tab(?:le)?s?\.?|eq(?:uation)?s?\.?|sec(?:tion)?s?\.?|slide|step|phase|stage|part|aim|exp(?:eriment)?\.?|model|group|case|task|run|appendix|panel|q)\s*#?\(?[A-Za-z]?\d+(?:\.\d+)*[a-z]?\)?\b"
    r"|\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]"
    r"|(?:图|表|式|公式|第)\s*\d+(?:\.\d+)*\s*[页步节条题点组阶段]?"
    r")",
    re.I,
)


def strip_structural_refs(text):
    return STRUCTURAL_REF_RE.sub(" ", str(text or ""))


def format_speaker_notes(raw):
    if isinstance(raw, dict):
        parts = []
        for k, label in (("transition", "Transition"), ("emphasis", "Emphasis"), ("backup", "Backup")):
            v = str(raw.get(k) or "").strip()
            if v:
                parts.append(f"{label}: {v}")
        extra = str(raw.get("text") or raw.get("notes") or "").strip()
        if extra:
            parts.append(extra)
        return " | ".join(parts)
    return str(raw or "").strip()


def strip_staging_numbers(note_text):
    return STAGING_NUM_RE.sub(" ", str(note_text or ""))


def notes_jaccard(bullets, notes_text):
    b_toks = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", " ".join(bullets or []).lower()))
    n_toks = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", str(notes_text or "").lower()))
    if len(b_toks) < 6 or not n_toks:
        return 0.0
    return round(len(b_toks & n_toks) / float(len(b_toks | n_toks)), 3)


PM_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+\-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))\s*(?:±|\+/-)\s*"
    r"([+\-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))\s*"
    r"((?:%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|kWh|mWh|Wh|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|C|m|W|Pa|d|years?|stations?)(?:/(?:[μµumk]?g|[μµum]?L|m[lL]|mol|[μµunckm]?m(?:[²³]|\^?[23])?|s|min|d|h|yr|kWh|Wh|K))?)(?![a-zA-Z0-9_])"
)


def quantities(text):
    out = []
    for line in str(text).splitlines():
        # Scientific publishers group thousands with spaces.
        val = re.sub(
            r"(?<![\d.])(\d{1,3})(?:[ \u2009\u202f\u00a0]\d{3})+(?!\d)",
            lambda m: re.sub(r"\s", "", m[0]),
            norm(line),
        )
        pm_units = {}
        for pm in PM_UNIT_RE.finditer(val):
            u_shared = pm.group(3).replace("µ", "μ")
            if u_shared:
                pm_units[pm.start(1)] = u_shared
        for match in NUM.finditer(val):
            n, u = match.groups()
            nc = re.sub(r"^([+-]?)\.", r"\g<1>0.", n.replace(",", ""))
            if nc.startswith("+"):
                nc = nc[1:]
            uc = (u or "").replace("µ", "μ")
            if not uc and match.start(1) in pm_units:
                uc = pm_units[match.start(1)]
            out.append((nc, uc))
    return out


def _csv_grid(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(
            stream, delimiter="\t" if path.suffix.lower() == ".tsv" else ",", strict=True
        )
        header = next(reader, [])
        clean = [h.strip() for h in header]
        if not clean or not all(clean) or len(set(clean)) != len(clean):
            raise ValueError("ambiguous CSV headers")
        rows = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"row width mismatch at CSV line {reader.line_num}")
            rows.append(dict(zip(header, row)))
    return header, rows


def _header_unit(label):
    # Distinguish case-sensitive SI prefixes and preserve inverse area.
    parts = re.sub(r"[²]", "2", label.replace("µ","μ").replace("−","-"))
    suffix = re.search(r"(?:_|\()((?:mA|A|μA|nA|mW|μW|nW|kW|W|MW|mg|g|μg|ng|mV|V|μV|nV|mol|mmol|nm|mL|μL|mM|μM|MPa|mPa|kPa|Pa|°C|K|%))(?:[_/ ](cm|mm|m)-?2)?\)?$", parts)
    if suffix:
        return suffix[1] + ("/" + suffix[2] + "2" if suffix[2] else "")
    return _unit_from_col_header(label)


def _display_columns(headers, titles):
    if not isinstance(titles, list) or len(titles) != len(headers):
        return None, "supply one display header for each selected field"
    aliases = [str(h).strip() if isinstance(h,str) else "" for h in titles]
    if any(not h for h in aliases) or len({norm(t).casefold() for t in aliases}) != len(aliases):
        return None, "display headers must be distinct and non-empty"
    for name, label in zip(headers, aliases):
        first, second = _header_unit(name), _header_unit(label)
        if first != second:
            return None, f"unit mismatch for {name} and {label}"
    return aliases, ""


def table_data(root, cfg):
    """The renderer and evidence audit consume this single, explicit table selection."""

    def clean(v):
        if isinstance(v, (list, dict)):
            raise ValueError("table cells should be scalar")
        return re.sub(r"\*\*([^*]+)\*\*", r"\1", "" if v is None else str(v)).strip()

    if isinstance(cfg, list):
        if len(cfg) < 2 or not all(isinstance(r, list) for r in cfg):
            raise ValueError("Supply a header and at least one data row")
        cfg = {"headers": cfg[0], "rows": cfg[1:]}
    if not isinstance(cfg, dict):
        raise ValueError("Use rows and headers, or a CSV source for the table")
    source_meta = {}
    if cfg.get("source_rel"):
        path = source(root, cfg["source_rel"])
        header, records = _csv_grid(path)
        cols = cfg.get("columns", header)
        if (
            not isinstance(cols, list)
            or not cols
            or len(set(cols)) != len(cols)
            or any(c not in header for c in cols)
        ):
            raise ValueError("Choose distinct existing table columns")
        start = cfg.get("start_row", 1)
        count = cfg.get("max_rows", len(records))
        if type(start) != int or type(count) != int or start < 1 or count < 1 or start > len(records):
            raise ValueError("Invalid table row selection (start_row counts data records from 1)")
        selection = records[start - 1 : start - 1 + count]
        rows = [[clean(r[k]) for k in cols] for r in selection]
        source_meta = dict(
            source=cfg["source_rel"],
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            first_record=start,
            last_record=start + len(selection) - 1,
            total_rows=len(records),
            omitted_rows=len(records) - len(selection),
        )
    else:
        cols = cfg.get("headers") or cfg.get("columns") or []
        rows = cfg.get("rows") or cfg.get("data") or []
        if not isinstance(rows, list) or any(not isinstance(r, list) for r in rows):
            raise ValueError("Table rows must be lists")
        rows = [[clean(v) for v in r] for r in rows]
    if not isinstance(cols, list) or not cols or not rows or any(len(r) != len(cols) for r in rows):
        raise ValueError("Review table headers, row widths and empty selections")
    headers = [clean(v) for v in cols]
    if any(not h for h in headers) or len(headers) != len(set(headers)):
        raise ValueError("Use distinct non-empty column names")
    if source_meta:
        source_meta["source_headers"] = list(headers)
        if "display_headers" in cfg:
            titles, issue = _display_columns(headers, cfg.get("display_headers"))
            if issue:
                source_meta["header_review"] = issue
            else:
                headers = titles
    return dict(headers=headers, rows=rows, **source_meta)


def _paired_uncertainties(text):
    # Keep the estimate, spread and unit together, including '5 mg ± 2 mg'.
    for match in re.finditer(
        r"([+\-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+\-]?\d+)?\s*[μµA-Za-z°%‰²³/]*?)\s*(?:±|\+/-)\s*((?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+\-]?\d+)?\s*[μµA-Za-z°%‰²³/]*)",
        norm(text),
    ):
        a = quantities(match[1])
        b = quantities(match[2])
        if a and b:
            if a[0][1] and b[0][1] and a[0][1] != b[0][1]:
                raise ValueError("Mixed units in an uncertainty expression")
            yield (a[0][0], b[0][0], a[0][1] or b[0][1])


def _intervals(text):
    """Keep the level and the two ordered endpoints of each explicit CI together."""
    number = r"[+\-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+\-]?\d+)?"
    ci = (r"(?<![A-Za-z0-9_.])(?:(\d+(?:\.\d+)?)\s*%\s*)?"
          r"(?:CI|confidence interval|置信区间)\s*[:：=]?\s*[\[(（]\s*"
          rf"({number})\s*[,，]\s*({number})\s*[\])）]")
    for m in re.finditer(ci, norm(text), re.I):
        # A comma without a space may be a thousands separator.
        if len(quantities(m[0])) == 2 + bool(m[1]):
            yield (m[1], quantities(m[2])[0][0], quantities(m[3])[0][0])


def _unsupported_interval(line, cited):
    # Unrecognised source styles retain the normal number and unit checks.
    return bool(cited) and any(
        not any((not level or level == c) and (lo, hi) == (x, y) for c, x, y in cited)
        for level, lo, hi in _intervals(line)
    )


def _verify_inline_rows(table, spans):
    """Compare named table rows with the cited records if those records carry the same row labels."""
    if not table or table.get("source"):
        return []
    checks = []
    levels = [r[0] for r in table["rows"] if r and r[0] and not quantities(r[0])]
    if not levels or len(levels) != len(set(levels)):
        return []
    for i, row in enumerate(table["rows"], 1):
        label = row[0]
        if label not in levels:
            continue

        def mentions(s, t):
            return bool(re.search(r"(?<![A-Za-z0-9_])" + re.escape(t) + r"(?![A-Za-z0-9_])", s))

        matches = [
            (j, sp)
            for j, sp in enumerate(spans, 1)
            if mentions(sp["quote"], label)
            and not any(mentions(sp["quote"], other) for other in levels if other != label)
        ]
        if not matches:
            continue
        for k, value in enumerate(row[1:], 1):
            for num, unit in quantities(value):
                unit = unit or _unit_from_col_header(table["headers"][k])
                ids = [
                    j
                    for j, sp in matches
                    if any(
                        n == num and (not unit or unit == u)
                        for n, u in quantities(sp["quote"]) + sp.get("table_col_units", [])
                    )
                ]
                if not ids:
                    raise ValueError(
                        f"Check table row {label} and column {table['headers'][k]} against the cited value {num}{unit}"
                    )
                checks.append(dict(row=i, column=k + 1, anchor_ids=ids))
    return checks


def chart_rows(root, cfg):
    f = source(root, cfg["source_rel"])
    cols, rows = _csv_grid(f)
    key = cfg["category"]
    keys = cfg["series"]
    if (
        not isinstance(keys, list)
        or not keys
        or len(set(keys)) != len(keys)
        or not all(k in cols for k in [key, *keys])
    ):
        raise ValueError("invalid chart columns")
    if key in keys:
        raise ValueError("category cannot also be a data series")
    if str(cfg.get("kind", cfg.get("chart_type", ""))).lower() == "pie" and len(keys) != 1:
        raise ValueError("Choose one value series for a pie chart")
    labels = [r[key].strip() for r in rows]
    if not labels or len(set(labels)) != len(labels) or not all(labels):
        raise ValueError("category keys must be unique and nonempty")
    if any(s.startswith("=") for s in [*labels, *keys]):
        raise ValueError("Use literal category and series labels instead of workbook formulas")

    def number(token):
        from decimal import Decimal

        token = str(token).strip()
        if "," in token and not re.fullmatch(
            r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][+-]?\d+)?", token
        ):
            raise ValueError("Review thousands separators in the numeric chart column")
        clean_tok = token.replace(",", "")
        if not re.fullmatch(r"[+\-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+\-]?\d+)?", clean_tok):
            raise ValueError("Choose a numeric chart series")
        v = float(clean_tok)
        if math.isfinite(v) and abs(v) >= 2**53 and Decimal(clean_tok) != Decimal(str(v)):
            raise ValueError("Rescale the large chart value to preserve its significant digits")
        if v == 0 and Decimal(clean_tok) != 0:
            raise ValueError("chart underflow; rescale with declared units")
        return v

    values = {k: [number(r[k]) for r in rows] for k in keys}
    if not all(math.isfinite(x) for col in values.values() for x in col):
        raise ValueError("non-finite chart value")
    for fmt in (cfg.get("format"), cfg.get("axis_format")):
        # Spreadsheet percent formatting multiplies the original number by 100.
        if fmt and "%" in re.sub(r'"[^"]*"|\\%', "", str(fmt)):
            if any(_unit_from_col_header(k) == "%" for k in keys) or any(
                abs(v) > 1 for col in values.values() for v in col
            ):
                if cfg.get("value_scale") != "fraction":
                    raise ValueError(
                        "A percentage format scales the stored values. Use General for percentage points or declare fractional data."
                    )
    return {
        "source": cfg["source_rel"],
        "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        "category": key,
        "labels": labels,
        "values": values,
        "rows": [2, len(rows) + 1],
    }


def check_slide(slide, texts, root):
    anchors = slide.get("source_anchors") or []
    if not anchors:
        raise ValueError("no anchor")
    spans = []
    for a in anchors:
        if not isinstance(a, dict) or not a.get("source_rel"):
            raise ValueError("empty source")
        rel = a["source_rel"]
        if rel not in texts:
            raise ValueError("cannot read source text: " + rel)
        spans.append(locate(texts[rel], a))
    crop = slide.get("pdf_crop")
    if crop:
        if not slide.get("caption") or not any(
            a["source_rel"] == crop["source_rel"] and a.get("page") == crop["page"] for a in anchors
        ):
            raise ValueError("PDF crop requires caption and explicit same-page anchor")
    rows = chart_rows(root, slide["chart"]) if slide.get("chart") else None
    values = [quantities(x["context"]) + list(x.get("table_col_units") or []) for x in spans]
    notes_str = format_speaker_notes(slide.get("speaker_notes", ""))
    if any(not isinstance(k, dict) for k in (slide.get("kpi_cards") or [])):
        raise ValueError("Metric cards need label and value fields")
    tbl_cells = []
    table = table_data(root, slide["table"]) if slide.get("table") else None
    if table and not table.get("source"):
        tbl_cells.extend(table["headers"])
        for row in table["rows"]:
            tbl_cells.extend(row)
    table_checks = _verify_inline_rows(table, spans)
    kpi_cells = []
    for kc in slide.get("kpi_cards", []) or []:
        if isinstance(kc, dict):
            for kf in ("label", "value", "delta"):
                if kc.get(kf) is not None:
                    kpi_cells.append(str(kc[kf]))

    def _clean_md(s):
        return re.sub(r"\*\*([^*]+)\*\*", r"\1", str(s or ""))

    body = [
        _clean_md(slide.get("title", "")),
        *[_clean_md(b) for b in slide.get("bullets", [])],
        _clean_md(slide.get("caption", "")),
        _clean_md(notes_str),
        *[_clean_md(c) for c in tbl_cells],
        *[_clean_md(k) for k in kpi_cells],
    ]
    body.extend(p["new"] for p in slide.get("patches", []))
    # Strip pure structural references (Fig. 2, Table 1, Section 3) & speaker-note pacing markers before numeric grounding
    claim_sources = [
        strip_structural_refs(_clean_md(slide.get("title", ""))),
        *[strip_structural_refs(_clean_md(b)) for b in slide.get("bullets", [])],
        strip_structural_refs(_clean_md(slide.get("caption", ""))),
        strip_structural_refs(strip_staging_numbers(_clean_md(notes_str))),
        *[_clean_md(c) for c in tbl_cells],
        *[strip_structural_refs(_clean_md(k)) for k in kpi_cells],
    ]
    claim_sources.extend(p["new"] for p in slide.get("patches", []))
    chart = slide.get("chart", {})
    claim_sources.extend(
        strip_structural_refs(_clean_md(chart.get(k, ""))) for k in ("title", "axis_title")
    )
    body.extend(str(chart.get(k, "")) for k in ("title", "axis_title"))
    claims = quantities("\n".join(claim_sources))
    if table and not table.get("source"):
        col_units = _resolve_hdr_col_units(table["headers"])
        for row_values in table["rows"]:
            for val, u in zip(row_values, col_units):
                if u:
                    for num, explicit in quantities(val):
                        if explicit and explicit != u:
                            raise ValueError("Unit disagrees with the table column header")
                        claims.append((num, u))
    known_pm = {v for sp in spans for v in _paired_uncertainties(sp["context"])}
    known_ci = {v for sp in spans for v in _intervals(sp["context"])}
    for line in claim_sources:
        missing = next((v for v in _paired_uncertainties(line) if v not in known_pm), None)
        if missing or _unsupported_interval(line, known_ci):
            raise ValueError(
                "Estimate and uncertainty must come from the same observation: " + str(missing)
                if missing else "Check the confidence interval and level against one cited interval: " + line
            )
    for m in slide.get("verified_metrics", []):
        claims += quantities(m)

    # One matching number cannot justify reversing a threshold.
    def inequalities(line):
        line = norm(line).replace("<=", "≤").replace(">=", "≥")
        for m in NUM.finditer(line):
            prefix = line[: m.start()].rstrip()
            if prefix.endswith(("<", ">", "≤", "≥")):
                yield (
                    prefix[-1],
                    re.sub(r"^([+-]?)\.", r"\g<1>0.", m[1].replace(",", "")),
                    (m[2] or "").replace("µ", "μ"),
                )

    cited_limits = {v for sp in spans for v in inequalities(sp["context"])}
    for line in body:
        for limit in inequalities(line):
            if limit not in cited_limits:
                raise ValueError("unsupported threshold direction: " + "".join(limit))
    matched = []
    for num, unit in dict.fromkeys(claims):
        where = [
            j + 1
            for j, v in enumerate(values)
            if any(n == num and (not unit or u == unit) for n, u in v)
        ]
        if not where:
            raise ValueError("unsupported number or unit at cited lines: " + num + unit)
        matched.append({"value": num, "unit": unit, "anchor_ids": where})
    links = []
    for link in slide.get("claim_links", []):
        phrase = norm(link["text"])
        pos = link["anchor"]
        if type(pos) != int or not 1 <= pos <= len(spans):
            raise ValueError("invalid linked anchor")
        if not phrase or not any(phrase in norm(v) for v in body):
            raise ValueError("claim missing from slide: " + phrase)
        cited = spans[pos - 1]["quote"]
        if (not set(_paired_uncertainties(phrase)) <= set(_paired_uncertainties(cited))
                or _unsupported_interval(phrase, set(_intervals(cited)))):
            raise ValueError("The estimate and uncertainty or confidence interval are not paired in this quote")
        if not set(inequalities(phrase)) <= set(inequalities(cited)):
            raise ValueError("threshold not supported by linked quote")
        if not quantities(phrase) or not all(
            v in quantities(cited) + spans[pos - 1].get("table_col_units", [])
            for v in quantities(phrase)
        ):
            raise ValueError("linked number or unit not in specified quote: " + phrase)
        links.append(dict(text=phrase, anchor=pos))
    if rows:
        seen_cells = set()
        for b in slide["chart"].get("evidence", []):
            ident = (b["series"], b["label"])
            if ident in seen_cells:
                raise ValueError("duplicate chart evidence binding")
            seen_cells.add(ident)
            value = rows["values"][b["series"]][rows["labels"].index(b["label"])]
            pos = b["anchor"]
            if type(pos) != int or not 1 <= pos <= len(spans):
                raise ValueError("Unknown chart anchor")
            quote = spans[pos - 1]["quote"]
            categories = [
                v
                for v in rows["labels"]
                if re.search(r"(?<![A-Za-z0-9_])" + re.escape(v) + r"(?![A-Za-z0-9_])", quote)
            ]
            if categories and b["label"] not in categories:
                raise ValueError("Chart category disagrees with cited label")
            available = quantities(quote) + spans[pos - 1].get("table_col_units", [])
            if not any(
                float(n) == value and u == str(b.get("unit", "")).replace("µ", "μ") for n, u in available
            ):
                raise ValueError("chart cell differs from its source quote")
            links.append(dict(cell=[b["series"], b["label"]], anchor=pos, value=value))
        if slide["chart"].get("require_all_cells") and len(seen_cells) != len(rows["labels"]) * len(
            rows["values"]
        ):
            raise ValueError("missing chart evidence binding")
    if slide.get("seconds") is not None and (
        not math.isfinite(float(slide["seconds"])) or float(slide["seconds"]) <= 0
    ):
        raise ValueError("seconds must be positive")
    return {
        "slide": slide.get("slide_number"),
        "anchors": spans,
        "metrics": matched,
        "links": links,
        "chart": rows,
        "crop": crop,
        "table": table,
        "table_checks": table_checks,
    }
