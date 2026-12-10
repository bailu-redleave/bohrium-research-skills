# Scientific Paper Drafting Domain Rules

1. Account for 100pct of `/input/` materials in `material_index[]` and map each to target manuscript sections.
2. Populate all 9 standard sections (`abstract`, `introduction`, `methods`, `results`, `discussion`, `limitations`, `conclusions`, `references`, `data_availability`) using explicit `[MISSING_MATERIAL_FLAG]` where source data are absent.
3. Preserve all numbers, units, error intervals, sample sizes, and p-values verbatim across raw tables, captions, results, and abstract.
4. Bind every cited reference to a verified `/input/` source or explicitly mark it `missing_from_input_flagged`; never fabricate DOIs or live searches.
5. Never upgrade observational/correlational patterns into definitive causal proof.
