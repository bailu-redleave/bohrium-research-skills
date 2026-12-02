#!/usr/bin/env python3
"""Stage 2: Lossless compact-patch merger for sentence-level academic polishing.

Merges pre-segmented `units.jsonl` (from prepare_manuscript.py) with an Agent's
compact `edits-patch.jsonl` (or JSON array) containing ONLY edited or uncertainty-annotated
units. Automatically populates verbatim `source`, `source_ref`, and `keep` records for
all untouched units, supports contiguous sentence merging (`merge_with`), guards
protected blocks, and assembles the lossless polished manuscript preserving exact
inter-unit whitespace and structure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from typing import Any


ALLOWED_CATEGORIES = {
    "grammar", "syntax", "spelling", "collocation", "punctuation",
    "terminology", "style", "concision", "cohesion", "formatting",
    "translation", "none",
}

PASSTHROUGH_OPTIONAL_FIELDS = (
    "terms",
    "sources",
    "notes",
    "back_translation",
    "claim_check_note",
    "uncertainty_type",
)


def strict_json(text: str) -> Any:
    def unique_pairs(items):
        obj = {}
        for k, v in items:
            if k in obj:
                raise ValueError(f"duplicate JSON key: {k}")
            obj[k] = v
        return obj

    def reject_constant(val):
        raise ValueError(f"non-finite JSON constant: {val}")

    return json.loads(text, object_pairs_hook=unique_pairs, parse_constant=reject_constant)


def read_utf8_strict(path: Path) -> str:
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ValueError(f"NUL byte found in {path}")
    return raw.decode("utf-8-sig", errors="strict").replace("\r\n", "\n").replace("\r", "\n")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for lineno, line in enumerate(read_utf8_strict(path).split("\n"), start=1):
        if not line.strip():
            continue
        try:
            obj = strict_json(line)
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"{path}:{lineno}: expected JSON object")
        records.append(obj)
    return records


def load_patches(path: Path) -> list[dict[str, Any]]:
    """Accept either JSONL (one patch object per line) or a JSON array / {'edits': [...]} object."""
    text = read_utf8_strict(path).strip()
    if not text:
        return []
    if text.startswith("["):
        arr = strict_json(text)
        if not isinstance(arr, list) or any(not isinstance(x, dict) for x in arr):
            raise ValueError(f"{path}: JSON array must contain patch objects")
        return arr
    if text.startswith("{"):
        # Could be single-line JSONL object, multi-line JSONL, or wrapper {"edits": [...]}
        lines = [ln for ln in text.split("\n") if ln.strip()]
        if len(lines) == 1:
            obj = strict_json(lines[0])
            if isinstance(obj, dict) and isinstance(obj.get("edits"), list) and "id" not in obj:
                return obj["edits"]
            return [obj]
        try:
            obj = strict_json(text)
            if isinstance(obj, dict) and isinstance(obj.get("edits"), list) and "id" not in obj:
                return obj["edits"]
            if isinstance(obj, dict) and "id" in obj:
                return [obj]
        except ValueError:
            pass
    return load_jsonl(path)


def apply_patches(
    source_path: Path,
    units_path: Path,
    patches_path: Path,
    edits_out: Path,
    target_out: Path,
    overwrite: bool = False,
) -> dict[str, Any]:
    source = read_utf8_strict(source_path)
    units = load_jsonl(units_path)
    patches = load_patches(patches_path)

    if not units:
        raise ValueError("units.jsonl contains no units")
    if target_out.exists() and not overwrite:
        raise ValueError(f"target file already exists (pass --overwrite to replace): {target_out}")

    unit_by_id: dict[str, tuple[int, dict[str, Any]]] = {}
    for idx, unit in enumerate(units):
        uid = unit.get("id")
        if not isinstance(uid, str) or not uid:
            raise ValueError(f"unit at index {idx} missing valid id")
        if uid in unit_by_id:
            raise ValueError(f"duplicate unit id in units.jsonl: {uid}")
        unit_by_id[uid] = (idx, unit)

    patch_by_id: dict[str, dict[str, Any]] = {}
    consumed_by_merge: set[str] = set()
    for p_idx, patch in enumerate(patches):
        uid = patch.get("id")
        if not isinstance(uid, str) or uid not in unit_by_id:
            raise ValueError(f"patch {p_idx} references unknown unit id: {uid!r}")
        if uid in patch_by_id:
            raise ValueError(f"duplicate patch entry for unit id: {uid}")
        patch_by_id[uid] = patch

    # Validate contiguous merge_with requests
    for uid, patch in patch_by_id.items():
        merge_with = patch.get("merge_with")
        if merge_with is None:
            continue
        if not isinstance(merge_with, list) or not merge_with or any(not isinstance(m, str) for m in merge_with):
            raise ValueError(f"patch {uid}: merge_with must be a nonempty list of consecutive unit IDs")
        start_idx = unit_by_id[uid][0]
        for offset, m_id in enumerate(merge_with, start=1):
            if m_id not in unit_by_id:
                raise ValueError(f"patch {uid}: merge_with references unknown unit id {m_id!r}")
            m_idx = unit_by_id[m_id][0]
            if m_idx != start_idx + offset:
                raise ValueError(f"patch {uid}: merge_with must list immediately consecutive units; {m_id} is not consecutive")
            if m_id in patch_by_id:
                raise ValueError(f"patch {uid}: merged unit {m_id} cannot also have its own separate patch")
            if m_id in consumed_by_merge:
                raise ValueError(f"patch {uid}: unit {m_id} is already consumed by another merge")
            consumed_by_merge.add(m_id)

    records: list[dict[str, Any]] = []
    pieces: list[str] = []
    cursor = 0
    edited_count = 0
    kept_count = 0
    merged_groups = 0

    idx = 0
    while idx < len(units):
        unit = units[idx]
        uid = unit["id"]
        if uid in consumed_by_merge:
            idx += 1
            continue

        patch = patch_by_id.get(uid)
        if patch and patch.get("merge_with"):
            merged_ids = [uid] + list(patch["merge_with"])
            group_units = [unit_by_id[m][1] for m in merged_ids]
            if any(u.get("protected") for u in group_units) and not patch.get("allow_protected_edit"):
                raise ValueError(f"patch {uid}: cannot merge protected unit(s) without allow_protected_edit=true")
            g_start = group_units[0]["start"]
            g_end = group_units[-1]["end"]
            orig_text = source[g_start:g_end]
            polished = patch.get("polished")
            if not isinstance(polished, str) or not polished.strip():
                raise ValueError(f"patch {uid}: merged record requires nonempty polished string")
            categories = patch.get("categories")
            if not isinstance(categories, list) or not categories or "none" in categories or any(c not in ALLOWED_CATEGORIES for c in categories):
                raise ValueError(f"patch {uid}: merged edit requires valid non-none categories")
            reason = str(patch.get("reason", "")).strip()
            if not reason:
                raise ValueError(f"patch {uid}: merged edit requires a concrete reason")
            gid = f"G{uid[1:]}_{merged_ids[-1]}"
            rec: dict[str, Any] = {
                "id": gid,
                "source_ref": f"{group_units[0]['source_ref']} .. {group_units[-1]['source_ref']}",
                "source": orig_text,
                "polished": polished,
                "action": "edit",
                "categories": categories,
                "reason": reason,
                "uncertainty": str(patch.get("uncertainty", "")),
                "merged_ids": merged_ids,
            }
            for opt in PASSTHROUGH_OPTIONAL_FIELDS:
                if opt in patch and patch[opt] not in (None, "", []):
                    rec[opt] = patch[opt]
            records.append(rec)
            pieces.append(source[cursor:g_start])
            pieces.append(polished)
            cursor = g_end
            edited_count += 1
            merged_groups += 1
            idx += len(merged_ids)
            continue

        u_start = unit["start"]
        u_end = unit["end"]
        orig_text = source[u_start:u_end]
        if orig_text != unit["source"]:
            raise ValueError(f"unit {uid}: source offset mismatch against {source_path}")

        if patch is None:
            rec = {
                "id": uid,
                "source_ref": unit["source_ref"],
                "source": orig_text,
                "polished": orig_text,
                "action": "keep",
                "categories": ["none"],
                "reason": "",
                "uncertainty": "",
            }
            out_text = orig_text
            kept_count += 1
        else:
            polished = patch.get("polished", orig_text)
            if not isinstance(polished, str) or not polished.strip():
                raise ValueError(f"patch {uid}: polished must be a nonempty string")
            uncertainty = str(patch.get("uncertainty", ""))
            if polished == orig_text:
                rec = {
                    "id": uid,
                    "source_ref": unit["source_ref"],
                    "source": orig_text,
                    "polished": orig_text,
                    "action": "keep",
                    "categories": ["none"],
                    "reason": "",
                    "uncertainty": uncertainty,
                }
                for opt in PASSTHROUGH_OPTIONAL_FIELDS:
                    if opt in patch and patch[opt] not in (None, "", []):
                        rec[opt] = patch[opt]
                out_text = orig_text
                kept_count += 1
            else:
                if unit.get("protected") and not patch.get("allow_protected_edit"):
                    raise ValueError(
                        f"patch {uid}: unit is marked protected ({unit.get('unit_type')}); "
                        "do not alter code/math/metadata unless allow_protected_edit=true is explicitly set"
                    )
                if not unit.get("in_scope", True) and not patch.get("allow_out_of_scope_edit"):
                    raise ValueError(
                        f"patch {uid}: unit is outside requested --sections scope ({unit.get('section')})"
                    )
                categories = patch.get("categories")
                if (
                    not isinstance(categories, list)
                    or not categories
                    or "none" in categories
                    or any(c not in ALLOWED_CATEGORIES for c in categories)
                ):
                    raise ValueError(f"patch {uid}: edit requires valid non-none categories from {sorted(ALLOWED_CATEGORIES - {'none'})}")
                reason = str(patch.get("reason", "")).strip()
                if not reason:
                    raise ValueError(f"patch {uid}: edit requires a concrete verifiable reason")
                rec = {
                    "id": uid,
                    "source_ref": unit["source_ref"],
                    "source": orig_text,
                    "polished": polished,
                    "action": "edit",
                    "categories": categories,
                    "reason": reason,
                    "uncertainty": uncertainty,
                }
                for opt in PASSTHROUGH_OPTIONAL_FIELDS:
                    if opt in patch and patch[opt] not in (None, "", []):
                        rec[opt] = patch[opt]
                out_text = polished
                edited_count += 1

        records.append(rec)
        pieces.append(source[cursor:u_start])
        pieces.append(out_text)
        cursor = u_end
        idx += 1

    pieces.append(source[cursor:])
    assembled = "".join(pieces)

    edits_out.parent.mkdir(parents=True, exist_ok=True)
    target_out.parent.mkdir(parents=True, exist_ok=True)
    edits_text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    edits_out.write_text(edits_text, encoding="utf-8", newline="\n")
    target_out.write_text(assembled, encoding="utf-8", newline="\n")

    return {
        "status": "ok",
        "records_written": len(records),
        "edited_units": edited_count,
        "kept_units": kept_count,
        "merged_groups": merged_groups,
        "edits_out": str(edits_out),
        "target_out": str(target_out),
        "edits_sha256": hashlib.sha256(edits_text.encode("utf-8")).hexdigest(),
        "target_sha256": hashlib.sha256(assembled.encode("utf-8")).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="source.txt snapshot from prepare_manuscript.py")
    parser.add_argument("--units", required=True, type=Path, help="units.jsonl from prepare_manuscript.py")
    parser.add_argument("--patches", required=True, type=Path, help="Compact JSONL or JSON array of edited/annotated units")
    parser.add_argument("--edits-out", required=True, type=Path, help="Output canonical full-coverage change-log.jsonl")
    parser.add_argument("--target-out", required=True, type=Path, help="Output assembled polished manuscript")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing existing --target-out")
    args = parser.parse_args()

    try:
        summary = apply_patches(
            args.source, args.units, args.patches, args.edits_out, args.target_out, overwrite=args.overwrite
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
