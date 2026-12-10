# Domain Rules — Constraint-Bound Experimental Plan Generation & Refinement

## 1. Six Mandatory Plan Pillars

1. `hypotheses_and_variables[]`: Operational definitions, roles (`independent`, `dependent`, `controlled`, `confounder`), measurement methods, and units.
2. `controls[]`: `blank`, `positive`, `negative`, `dose_gradient`, or `baseline_comparator`, each naming exact `confounder_ruled_out`.
3. `equipment_and_materials[]`: Specific instrument models/ranges, reagent grades, and `substitutable` flags grounded in the resource contract.
4. `protocol_steps[]` + `cost_items[]`: Schedulable durations and itemized costs strictly reconciling within `deadline_hours` and `budget_cap`.
5. `parameter_domains[]`: Every `target_value` verified inside `[min_allowed, max_allowed]` with `basis_source` (`equipment_manual`, `pilot_data`, `literature`, `resource_contract`).
6. `risk_and_fallbacks[]`: Failure mode, quantitative `stop_loss_criterion`, and concrete `fallback_path` (no vague "be careful").

## 2. Prospective Scope Boundary

- Planning scenarios are never claimed as actual executed labs, live vendor quotes, signed EHS/IRB approvals, or measured future responses.
