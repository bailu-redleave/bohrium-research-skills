#!/usr/bin/env python3
"""Shared utilities, geometry helpers, and stdout suppression for literature-document-parser."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

VERSION = "2.2.0"
SCHEMA_VERSION = "2.0"

PRINT_LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
})


class ParseError(RuntimeError):
    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


@contextmanager
def suppress_stdout() -> Iterator[None]:
    """Redirect noisy library stdout (e.g., PyMuPDF layout hints) so CLI stdout remains strict JSON."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        yield


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def as_float(value: Any) -> float | None:
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def bbox_round(bbox: Sequence[float]) -> list[float]:
    return [round(float(v), 3) for v in bbox]


def bbox_union(boxes: Iterable[Sequence[float]]) -> list[float]:
    box_list = [b for b in boxes if b and len(b) == 4]
    if not box_list:
        return [0.0, 0.0, 0.0, 0.0]
    return bbox_round([
        min(float(b[0]) for b in box_list),
        min(float(b[1]) for b in box_list),
        max(float(b[2]) for b in box_list),
        max(float(b[3]) for b in box_list),
    ])


def box_center(box: Sequence[float]) -> tuple[float, float]:
    return ((float(box[0]) + float(box[2])) / 2.0, (float(box[1]) + float(box[3])) / 2.0)


def box_area(box: Sequence[float]) -> float:
    return max(0.0, float(box[2]) - float(box[0])) * max(0.0, float(box[3]) - float(box[1]))


def box_intersection_area(a: Sequence[float], b: Sequence[float]) -> float:
    dx = min(float(a[2]), float(b[2])) - max(float(a[0]), float(b[0]))
    dy = min(float(a[3]), float(b[3])) - max(float(a[1]), float(b[1]))
    if dx <= 0.0 or dy <= 0.0:
        return 0.0
    return dx * dy


def box_iou(a: Sequence[float], b: Sequence[float]) -> float:
    inter = box_intersection_area(a, b)
    if inter <= 0.0:
        return 0.0
    union = box_area(a) + box_area(b) - inter
    return inter / union if union > 0.0 else 0.0


def box_containment(inner: Sequence[float], outer: Sequence[float]) -> float:
    area = box_area(inner)
    if area <= 0.0:
        return 0.0
    return box_intersection_area(inner, outer) / area


def point_in_box(point: tuple[float, float], box: Sequence[float], margin: float = 0.0) -> bool:
    return (
        float(box[0]) - margin <= point[0] <= float(box[2]) + margin
        and float(box[1]) - margin <= point[1] <= float(box[3]) + margin
    )


def is_cjk(text: str) -> bool:
    return any("\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" for char in text)


def nonempty_count(text: str) -> int:
    return sum(not char.isspace() for char in text)


def normalized_running_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).lower()
    normalized = re.sub(r"\d+", "#", normalized)
    return re.sub(r"\W+", "", normalized, flags=re.UNICODE)


def expand_ligatures(text: str) -> str:
    return text.translate(PRINT_LIGATURES)


def join_positioned_words(words: Sequence[dict[str, Any]]) -> str:
    """Reconstruct spaces from word/span geometry without altering stored glyphs."""
    output = ""
    previous: dict[str, Any] | None = None
    for word in words:
        text = str(word.get("text", ""))
        if not text:
            continue
        if previous is not None:
            if output.endswith((" ", "\t")) or text.startswith((" ", "\t")):
                output += text
                previous = word
                continue
            previous_box = previous["bbox"]
            box = word["bbox"]
            gap = float(box[0]) - float(previous_box[2])
            height = max(1.0, min(float(previous_box[3]) - float(previous_box[1]), float(box[3]) - float(box[1])))
            previous_text = str(previous.get("text", ""))
            no_space_punctuation = (
                text.startswith((",", ".", ";", ":", "!", "?", ")", "]", "}", "%"))
                or previous_text.endswith(("(", "[", "{", "/"))
            )
            adjacent_cjk = is_cjk(previous_text[-1:]) and is_cjk(text[:1])
            if gap > 0.06 * height and not no_space_punctuation and not (adjacent_cjk and gap < 0.30 * height):
                output += " "
        output += text
        previous = word
    return output


def join_sequenced_words(words: Sequence[dict[str, Any]]) -> str:
    """Join OCR words in engine sequence, preserving RTL and CJK adjacency."""
    output = ""
    previous_text = ""
    for word in sorted(words, key=lambda item: item["sequence"]):
        text = str(word["text"])
        if not text:
            continue
        if previous_text:
            punctuation_join = (
                text.startswith((",", ".", ";", ":", "!", "?", ")", "]", "}", "%"))
                or previous_text.endswith(("(", "[", "{"))
            )
            adjacent_cjk = is_cjk(previous_text[-1:]) and is_cjk(text[:1])
            if not punctuation_join and not adjacent_cjk:
                output += " "
        output += text
        previous_text = text
    return output


def import_pymupdf() -> Any | None:
    with suppress_stdout():
        try:
            import pymupdf  # type: ignore
            return pymupdf
        except ImportError:
            try:
                import fitz  # type: ignore
                return fitz
            except ImportError:
                return None


def tool_version(command: str, args: Sequence[str] = ("-v",)) -> str | None:
    executable = shutil.which(command)
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
        text = (result.stdout + "\n" + result.stderr).strip()
        return text.splitlines()[0] if text else None
    except (OSError, subprocess.SubprocessError):
        return None


def transformed_bbox(fitz: Any, matrix: Any, bbox: Sequence[float]) -> list[float]:
    rectangle = fitz.Rect(bbox) * matrix
    return bbox_round([rectangle.x0, rectangle.y0, rectangle.x1, rectangle.y1])


def transformed_point(fitz: Any, matrix: Any, point: Sequence[float]) -> list[float]:
    transformed = fitz.Point(point) * matrix
    return [round(float(transformed.x), 3), round(float(transformed.y), 3)]
