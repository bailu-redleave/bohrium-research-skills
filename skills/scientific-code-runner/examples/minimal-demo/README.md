# Minimal Synthetic Demo (`DEMO_CODE_RUNNER_SYNTHETIC_01`)

> **Illustrative example only**: All records in `dataset.csv` are synthetic fixture rows designed to show the 3-step `init -> run -> build` workflow and anti-silent-error checks. They are not official benchmark data or precomputed case answers.

## Expected Illustrative Metrics

- `rows_raw = 8`, `exact_dups = 1` (`S02`), `missing_excluded = 2` (`S03=NA`, `S06=-999`), `rows_analyzed = 5`
- Group A (`[34.5, 36.0]`): `group_a_mean_mpa = 35.25`
- Group B (`[41.0, 43.0, 42.0]`): `group_b_mean_mpa = 42.0`
- Overall (`[34.5, 36.0, 41.0, 43.0, 42.0]`): `overall_mean_mpa = 39.3`
