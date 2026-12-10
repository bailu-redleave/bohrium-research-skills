# Synthetic Data Dictionary (Example Fixture Only)

- `sample_id`: Specimen identifier (`S01`..`S07`). Exact duplicate rows must be deduplicated before aggregation.
- `mix_group`: Experimental mix batch (`A` or `B`).
- `age_days`: Curing duration in days (`28`).
- `strength_mpa`: Compressive strength in MPa (`> 0`). `NA` and `-999` are sensor/recording missing sentinels and MUST NOT be replaced with `0`.
