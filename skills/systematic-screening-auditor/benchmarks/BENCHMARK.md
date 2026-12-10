# Deterministic PRISMA-Screening Ablation Benchmark (`systematic-screening-auditor`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Vague Exclusion Rationale Blocked**: Setting `rationale = "irrelevant"` -> `all_record_coded_screening = WARN`.
2. **Undefined Exclusion Reason Code Blocked**: Using `reason_code = "EX_UNKNOWN"` -> `all_record_coded_screening = WARN`.
3. **PRISMA Count-Closure Mismatch Caught**: Reporting `included = 99` when actual count is `2` -> `prisma_count_closure_exact = WARN`.
4. **Duplicate Cluster Double-Inclusion Caught**: Marking both `S01` and duplicate export `S02` as `included` -> `duplicate_cluster_integrity = WARN`.
5. **Unarbitrated Dual-Reviewer Disagreement Caught**: Removing `S05` from `arbitration_log[]` when `reviewer_a != reviewer_b` -> `dual_reviewer_arbitration = WARN`.
6. **Unnegated Live-Database / Global-Recall Overclaim Caught**: Claiming `"live database search achieved global recall verified"` -> `no_scope_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
