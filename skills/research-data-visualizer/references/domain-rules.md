# Research Data Visualization Domain Rules

1. Profile every `/input/` CSV/TSV and SQLite table first; reconcile `reported_n` exactly with actual row counts.
2. Select chart types matched to data structure (`scatter`, `box`, `bar_with_error`, `line`, `histogram`, `heatmap_corr`) and justify rejected alternatives.
3. Enforce zero baselines on bar charts (`truncated_baseline: false`), explicit `error_bar_definition` (`sd`, `se`, `ci95`, `iqr`, `none`), and Okabe-Ito colorblind-safe palettes (`colorblind_safe_palette: true`).
4. Deliver standalone publication captions (`figure-captions.md`), editable `.svg`, `.pdf`, and 300-DPI `.png`, without relabeling legacy paper baselines or fabricating external approvals.
