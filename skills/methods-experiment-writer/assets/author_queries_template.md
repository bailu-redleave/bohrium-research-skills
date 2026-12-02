# Author Queries & Discrepancy Resolution Template

Use this template when documenting unresolved gaps, conflicting sources, or unreadable/missing materials (automatically generated from `evidence_ledger.json` by `evidence_audit.py sync`, or refined manually).

| Query | Evidence ID | Type | Affected section / claim | Evidence boundary & inspected locators | Reproducibility / interpretation consequence | Minimal question for author |
|---|---|---|---|---|---|---|
| Q001 | E00X | `Not Reported` / `Missing Material` / `Conflict` / `Source Exception` | e.g., §3.2 Training seed | Inspected `config.yaml` (lines 1–24) and `train.log` (lines 1–180); seed is never logged or set. | Prevents bit-exact stochastic replication of training runs. | Please confirm the random seed(s) and repetition count used for the reported run. |

## Classification Rules

- **Not Reported:** All supplied files in scope were inspected and do not state the fact.
- **Missing Material:** An expected referenced artifact (e.g., supplement, split manifest, checkpoint config) was not supplied.
- **Conflict:** Two or more supplied sources disagree even after checking units, scopes, and override precedence; preserve all positions.
- **Source Exception:** A supplied file is empty (0 bytes), permission-denied, corrupted, or truncated (`> 2 MiB` head+tail scan).
