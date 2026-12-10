# Deterministic Retrieval-Governance Ablation Benchmark (`rq-driven-retriever`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Query DAG Cycle Rejection**: `SQ1 -> SQ2 -> SQ1` circular dependency -> Kahn sort detects cycle and fails `--strict`.
2. **Unscreened Record Omission**: Dropping `R04` from `screening_decisions[]` -> `all_record_screening_100pct = WARN` and fails `--strict`.
3. **Duplicate Cluster Double-Inclusion**: Marking both `R02` and its duplicate export `R03` (`10.1000/syn.002`) as `included` -> `duplicate_cluster_integrity = WARN`.
4. **Missing/Invalid Stopping Criterion**: Setting `stopping_decision.criterion = ""` -> `explicit_stopping_rule = WARN`.
5. **Fabricated Verbatim Quote**: Supplying a quote absent from `paper_alpha.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated Live-Database / Global-Recall Overclaim**: Claiming `"live remote database search achieved global recall 100%"` -> `no_scope_overclaim_guard = WARN` (whereas negated disclaimers pass cleanly).

Run:

```bash
python3 benchmarks/run_ablation.py
```
