#!/usr/bin/env python3
"""v3.0 tests for research-data-visualizer: 13-col heatmap (UCI Wine scale), grouped bar_with_error,
line with replicates + ci95 shaded ribbon, violin with Holm significance brackets, scatter 95pct CI band,
figure_data_summary.csv, accessibility-audit.json, and multi-panel figure_composite.png."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "viz_engine.py"


class TestVizV3(unittest.TestCase):
    def test_v3_wine13_heatmap_grouped_bar_line_ribbon_violin_composite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            # 13 numeric columns + 2 categorical factors + repeated age
            cols = ["grp", "batch", "age"] + [f"f{i}" for i in range(1, 14)]
            lines = [",".join(cols)]
            for idx in range(36):
                g = ["A", "B", "C"][idx % 3]
                b = ["M1", "M2"][(idx // 3) % 2]
                age = [7, 28, 90][(idx // 6) % 3]
                base = (idx % 3) * 10.0 + age * 0.15 + (idx % 5) * 0.4
                feats = [f"{base + j * 0.5 + math.sin(idx + j):.4f}" for j in range(1, 14)]
                lines.append(",".join([g, b, str(age)] + feats))
            (inp / "wine13.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "VIZ_V3"}), encoding="utf-8")

            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            digest = (work / "corpus-digest.md").read_text(encoding="utf-8")
            self.assertIn("`f13`", digest)

            spec = {
                "case_id": "VIZ_V3",
                "cleaning_rules": ["Retained all 36 observations with zero imputation."],
                "charts": [
                    {
                        "chart_id": "fig1", "basename": "wine_corr13", "chart_type": "heatmap_corr",
                        "source_rel": "wine13.csv", "columns": [f"f{i}" for i in range(1, 14)], "reported_n": 36,
                        "error_bar_definition": "none", "truncated_baseline": False, "colorblind_safe_palette": True,
                        "title": "13-Feature Correlation Matrix", "x_label": "Features", "y_label": "Features",
                        "figure_caption": "Pairwise Pearson correlation across all 13 numeric features (n=36).",
                    },
                    {
                        "chart_id": "fig2", "basename": "grouped_bar", "chart_type": "bar_with_error",
                        "source_rel": "wine13.csv", "x_col": "grp", "group_col": "batch", "y_col": "f1", "reported_n": 36,
                        "error_bar_definition": "ci95", "truncated_baseline": False, "colorblind_safe_palette": True,
                        "title": "Grouped Response by Batch", "x_label": "Group", "y_label": "f1 (units)",
                        "figure_caption": "Mean +/- 95pct CI across groups and batches (n=36).",
                    },
                    {
                        "chart_id": "fig3", "basename": "age_ribbon", "chart_type": "line",
                        "source_rel": "wine13.csv", "x_col": "age", "y_col": "f1", "group_col": "grp", "replicates": "mean",
                        "reported_n": 36, "error_bar_definition": "ci95", "truncated_baseline": False, "colorblind_safe_palette": True,
                        "title": "Age Trajectory with 95pct CI Ribbon", "x_label": "Age (days)", "y_label": "f1 (units)",
                        "figure_caption": "Mean +/- 95pct CI across curing age replicates (n=36).",
                    },
                    {
                        "chart_id": "fig4", "basename": "violin_holm", "chart_type": "violin",
                        "source_rel": "wine13.csv", "x_col": "grp", "y_col": "f1", "show_points": True,
                        "reported_n": 36, "error_bar_definition": "iqr", "truncated_baseline": False, "colorblind_safe_palette": True,
                        "title": "Group Violin Distribution", "x_label": "Group", "y_label": "f1 (units)",
                        "figure_caption": "Violin plot with median/IQR, individual points, and Holm pairwise brackets (n=36).",
                    },
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertTrue((out / "wine_corr13.svg").is_file())
            self.assertTrue((out / "grouped_bar.png").is_file())
            self.assertTrue((out / "age_ribbon.png").is_file())
            self.assertTrue((out / "violin_holm.png").is_file())
            self.assertTrue((out / "figure_composite.png").is_file())
            self.assertTrue((out / "figure_data_summary.csv").is_file())
            self.assertTrue((out / "accessibility-audit.json").is_file())
            repro = subprocess.run([sys.executable, "-B", str(out / "plot_repro.py"), str(inp), str(out / "repro")], capture_output=True, text=True)
            self.assertEqual(repro.returncode, 0, repro.stdout + repro.stderr)


if __name__ == "__main__":
    unittest.main()
