# Local Deterministic Ablation Benchmark — `research-mindmap-architect`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Two root nodes (`parent_id == ""`) | Blocked by `single_root_cycle_free_hierarchy` (`rc != 0`) |
| 2 | Orphan `parent_id` or hierarchy cycle | Blocked by `single_root_cycle_free_hierarchy` (`rc != 0`) |
| 3 | Dangling edge referencing nonexistent `node_id` | Blocked by `typed_edge_endpoint_integrity` (`rc != 0`) |
| 4 | Invalid `epistemic_type` on node | Blocked by `single_root_cycle_free_hierarchy` (`rc != 0`) |
| 5 | Fabricated verbatim quote on `fact` node | Blocked by `fact_node_and_edge_grounding` (`rc != 0`) |
| 6 | Unnegated overclaim of online external confirmation | Blocked by `no_external_fabrication_overclaim` (`rc != 0`) |
