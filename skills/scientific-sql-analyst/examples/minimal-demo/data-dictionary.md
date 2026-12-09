# Data Dictionary (Synthetic SQLite/CSV Demo)

- `samples.csv` (Primary Key: `sample_id`):
  - `sample_id`: Unique sample identifier (non-aggregatable).
  - `mix_group`: Experimental formulation group (`A`, `B`).
  - `status_code`: Coded categorical QC status (`1`=valid, `2`=retest, `9`=rejected). **NEVER apply AVG or SUM to `status_code`!**
- `measurements.csv` (1-to-many child table keyed on `sample_id`):
  - `meas_id`: Unique measurement ID.
  - `sample_id`: Foreign key to `samples.sample_id` (multiple replicates per sample).
  - `strength_mpa`: Compressive strength in MPa (`NULL`/blank indicates sensor dropout).
