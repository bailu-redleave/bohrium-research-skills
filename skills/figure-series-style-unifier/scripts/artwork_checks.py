"""Local SVG resources. Each incomplete panel is reported separately by build."""
import re
import xml.etree.ElementTree as ET


class ReviewNeeded(ValueError):
    """A single panel needs repair. Other panels can still be produced."""


_REF = re.compile(r"""url\(\s*(["']?)\s*#([^\s'")]+)\s*\1\s*\)""", re.I)


def _references(doc, check=True):
    ids = [el.get("id") for el in doc.iter() if el.get("id")]
    if len(ids) != len(set(ids)):
        raise ReviewNeeded("duplicate SVG id")
    refs = []
    for el in doc.iter():
        name = el.tag.split("}")[-1]
        for k, v in el.attrib.items():
            if k.endswith("href") and v.startswith("#"):
                refs.append(v[1:])
            if k in ("aria-labelledby", "aria-describedby"):
                refs.extend(v.split())
            refs.extend(m[2] for m in _REF.finditer(v))
        if name == "style":
            refs.extend(m[2] for m in _REF.finditer(el.text or ""))
    dangling = sorted(set(refs) - set(ids))
    if check and dangling:
        raise ReviewNeeded("Missing SVG reference: " + ", ".join(dangling))
    return dict(ids=len(ids), references=len(refs), unresolved=dangling)


def _isolate_icon(icon, doc, index):
    """Keep each inserted drawing's paint servers, CSS selectors and references local."""
    _references(icon)
    occupied = {node.get("id") for node in doc.iter() if node.get("id")}
    occupied.update(c for node in doc.iter() for c in node.get("class", "").split())
    for node in doc.iter():
        if node.tag.split("}")[-1] == "style":
            occupied.update(re.findall(r"[.#]([\w-]+)", node.text or ""))
    source_ids = [node.get("id") for node in icon.iter() if node.get("id")]
    prefix = f"asset{index}_"
    while any(x.startswith(prefix) for x in occupied):
        prefix += "_"
    scope = prefix + "scope"
    while scope in {prefix + v for v in source_ids}:
        scope += "_"
    ids = {i: prefix + i for i in source_ids}
    if icon.get("id"):
        ids[icon.get("id")] = scope

    def rewrite(v):
        return _REF.sub(lambda m: "url(#" + ids[m[2]] + ")", v)

    def selector(raw):
        text = raw.strip()
        if any(k in text for k in ("(", "[", "\\")):
            raise ReviewNeeded("Use simple selectors for moveable icon styles")
        if not text:
            raise ReviewNeeded("Empty CSS selector")
        text = re.sub(r"#([A-Za-z_][\w-]*)", lambda m: "#" + ids.get(m[1], prefix + m[1]), text)
        text = re.sub(r"\.([A-Za-z_][\w-]*)", lambda m: "." + prefix + m[1], text)
        if re.match(r"^#" + re.escape(scope) + r"(?![\w-])", text):
            return text
        if re.match(r"^(?:svg|:root)(?=\s|[.:>#\[]|$)", text):
            return re.sub(r"^(?:svg|:root)", "#" + scope, text, count=1)
        return "#" + scope + " " + text

    def css(raw):
        raw = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
        rules = []
        pos = 0
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", raw):
            if raw[pos : m.start()].strip() or m[1].strip().startswith("@"):
                raise ReviewNeeded("Flatten nested CSS or at-rules in the icon before binding")
            rules.append(", ".join(selector(k) for k in m[1].split(",")) + " {" + rewrite(m[2]) + "}")
            pos = m.end()
        if raw[pos:].strip():
            raise ReviewNeeded("Review malformed icon stylesheet")
        return "\n".join(rules)

    for e in icon.iter():
        if e.tag.split("}")[-1] == "style" and e.text:
            e.text = css(e.text)
        for k, v in list(e.attrib.items()):
            if k == "id":
                v = ids[v]
            elif k == "class":
                v = " ".join(prefix + c for c in v.split())
            elif k.endswith("href") and v.startswith("#"):
                v = "#" + ids[v[1:]]
            elif k in ("aria-labelledby", "aria-describedby"):
                v = " ".join(ids[token] for token in v.split())
            e.set(k, rewrite(v))
    icon.set("id", scope)
    return scope, prefix


def _route_signature(doc):
    """Chemical notation and arrow direction can live in styles, text spans and referenced nodes."""
    attrs = (
        "class", "vector-effect", "writing-mode", "direction",
        "marker",
        "marker-start",
        "marker-mid",
        "marker-end",
        "clip-path",
        "mask",
        "filter",
        "transform",
        "transform-origin",
        "gradientTransform",
        "patternTransform",
        "gradientUnits",
        "markerUnits",
        "markerWidth",
        "markerHeight",
        "refX",
        "refY",
        "orient",
        "viewBox",
        "preserveAspectRatio",
        "display",
        "visibility",
        "opacity",
        "fill-opacity",
        "stroke-opacity",
        "stroke-dasharray",
        "stroke-dashoffset",
        "baseline-shift",
        "dominant-baseline",
        "dy",
        "dx",
        "rotate",
        "text-anchor",
        "textLength",
        "lengthAdjust",
        "startOffset",
        "href",
    )
    keep = set(attrs)
    out = []
    for e in doc.iter():
        tag = e.tag.split("}")[-1]
        direct = tuple(sorted((k, v) for k, v in e.attrib.items() if k.split("}")[-1] in keep))
        codes = e.get("style", "")
        if tag == "style":
            codes += " " + (e.text or "")
        styles = tuple(
            (k, v.strip())
            for k, v in re.findall(r"(?:^|[;{])\s*([\w-]+)\s*:\s*([^;}]+)", codes)
            if k in keep
        )
        style_rules = []
        if tag == "style":
            for key, body in re.findall(r"([^{}]+)\{([^{}]*)\}", codes):
                for prop in body.split(";"):
                    name, _, value = prop.partition(":")
                    if name.strip().lower() in keep:
                        style_rules.append((key.strip(), name.strip().lower(), value.strip()))
        out.append((tag, direct, styles, style_rules))
    return out


def _mask_artwork(raw, targets):
    # Ignore only the explicit slots. Compare everything else before and after inserting icons.
    root = ET.fromstring(raw)
    for parent in list(root.iter()):
        for child in list(parent):
            if child.get("id") in targets:
                slot = ET.Element("slot", id=child.get("id"))
                slot.tail = child.tail
                parent.insert(list(parent).index(child), slot)
                parent.remove(child)

    def signature(node):
        return (
            node.tag,
            tuple(sorted(node.attrib.items())),
            node.text or "",
            node.tail or "",
            tuple(map(signature, node)),
        )

    return signature(root)
