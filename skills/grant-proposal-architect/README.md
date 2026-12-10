# `grant-proposal-architect` (`v1.0.0`)

Seven-element evidence-anchored research grant proposal drafting, 1-to-1 Objective-Content-Route-KPI alignment, completed-vs-proposed separation, honest external-author vs applicant attribution, and anti-hype verification.

## Key Capabilities

- **Native `/input/organizer-workorder.json` Ingestion**: Explicitly parses writing requirements and 7-element consistency constraints alongside `/input/case.json` and source papers.
- **Complete 7-Element Editable Draft**: Generates directly usable proposal chapters (`grant-draft-sections.md`) across Rationale, Scientific Questions, Objectives, Research Content, Prior-Work-Anchored Innovations, Technical Route with Fallbacks, and Research Foundation/Feasibility.
- **1-to-1 Cross-Element Alignment**: Verifies every `objective_id` maps to valid `content_ids`, `route_step_ids`, and `kpi_or_deliverable` in `element-alignment-matrix.csv`.
- **Attribution & Completion Honesty**: Strictly separates `completed` vs `proposed` vs `missing_evidence` and `external_author_source` vs `applicant_provided` vs `missing_applicant_evidence`, flagging missing applicant proofs in `applicant_confirmations_required[]`.
- **Anti-Hype & 3-Level Traceability**: Blocks unverifiable buzzwords ("国际领先", "填补空白", "first ever", "world-leading") and grounds proposal paragraphs verbatim to `/input/` sources via `snap_quote_5level`.
- **Standalone Verification CLI**: Emits `verify_grant_proposal.py` to audit 7-element completeness, alignment rows, draft presence, and SHA-256 input immutability.

## Quick Verification

```bash
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```
