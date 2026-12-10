#!/usr/bin/env python3
"""Synthetic minimal-demo analysis script (read-only input, zero external dependencies)."""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import statistics


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze synthetic concrete strength CSV read-only.")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    in_path = pathlib.Path(args.input)
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with in_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    raw_count = len(rows)
    seen = set()
    dedup_rows = []
    exact_dups = 0
    for r in rows:
        key = (r["sample_id"].strip(), r["mix_group"].strip(), r["age_days"].strip(), r["strength_mpa"].strip())
        if key in seen:
            exact_dups += 1
            continue
        seen.add(key)
        dedup_rows.append(r)

    clean_vals = []
    group_vals: dict[str, list[float]] = {}
    missing_excluded = 0
    for r in dedup_rows:
        raw_v = r["strength_mpa"].strip()
        if raw_v == "" or raw_v.lower() in {"na", "nan", "null", "-999"}:
            missing_excluded += 1
            continue
        val = float(raw_v)
        if val <= 0:
            missing_excluded += 1
            continue
        clean_vals.append(val)
        group_vals.setdefault(r["mix_group"].strip(), []).append(val)

    summary_rows = []
    for grp in sorted(group_vals):
        vals = group_vals[grp]
        summary_rows.append({
            "mix_group": grp,
            "n_valid": len(vals),
            "mean_strength_mpa": round(statistics.mean(vals), 4),
            "median_strength_mpa": round(statistics.median(vals), 4),
        })

    with out_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["mix_group", "n_valid", "mean_strength_mpa", "median_strength_mpa"])
        w.writeheader()
        w.writerows(summary_rows)

    metrics = {
        "rows_raw": raw_count,
        "exact_dups": exact_dups,
        "missing_excluded": missing_excluded,
        "rows_analyzed": len(clean_vals),
        "overall_mean_mpa": round(statistics.mean(clean_vals), 4),
        "group_a_mean_mpa": round(statistics.mean(group_vals["A"]), 4),
        "group_b_mean_mpa": round(statistics.mean(group_vals["B"]), 4),
    }
    print(json.dumps(metrics, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
