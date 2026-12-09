# Domain Rules: Deep Research & Multi-Source Evidence Synthesis

1. **Acyclic Question Decomposition (DAG)**: Decompose complex research questions into independently queryable sub-questions capturing target, mechanism/method, comparator, time scope, and required evidence, with valid acyclic `depends_on` links.
2. **Protocol & Step Replayability**: Define sequential vs parallel execution stages, inclusion/exclusion rules, cross-subquestion deduplication, and explicit stopping criteria; log every step's inputs, outputs, status, and fallback in `step_trace[]`.
3. **Sentence-to-Paragraph Provenance**: Every synthesis conclusion maps to a `sub_question_id`, graded `evidence_strength` (`high | moderate | low | insufficient`), and verbatim grounded source quotes (`snap_quote_5level`).
4. **Conflict Preservation**: Present both sides (`side_a`, `side_b`) with exact locations, verbatim quotes, and concrete `divergence_reason` — never cherry-pick or dismiss with vague "mixed results".
5. **Bounded Scope Honesty**: Distinguish corpus-bounded research gaps from global literature non-existence; never claim global completeness, global novelty, or completed physical/wet-lab experiments.
