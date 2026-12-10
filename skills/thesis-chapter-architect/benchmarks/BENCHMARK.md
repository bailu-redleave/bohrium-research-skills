# Local Deterministic Ablation Benchmark — `thesis-chapter-architect`

All ablation probes execute strictly on synthetic fixtures under `examples/minimal-demo/` and verify deterministic enforcement of 6 long-form academic writing failure modes:

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Native `organizer-edit-workorder.json` target omitted from `edit_workorder_items[]` | Blocked by `workorder_targets_accounted` (`rc != 0`) |
| 2 | Forbidden legacy term variant (`solid-phase ion medium`) leaked into emitted chapter | Blocked by `cross_chapter_consistency_registry` (`rc != 0`) |
| 3 | Empty `chapter_deliverables[]` (advice only, no real editable chapters emitted) | Blocked by `editable_chapters_emitted` (`rc != 0`) |
| 4 | Fabricated `original_excerpt` in `diff_records[]` not matching `/input/` | Blocked by `minimal_diff_grounding` (`rc != 0`) |
| 5 | Fabricated `verbatim_quote` in `claim_source_map[]` | Blocked by `claim_source_traceability` (`rc != 0`) |
| 6 | Unnegated overclaim of finalized complete thesis or online live lookup | Blocked by `no_completed_thesis_overclaim` (`rc != 0`) |

Run locally via:
```bash
python3 -B benchmarks/run_ablation.py
```
