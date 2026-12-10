# Reviewer Guide — `ai-feature-context-judge` (`v1.0.0`)

1. **Native DOCX XML + Comment + Group Parsing** (`scripts/docx_candidate_judge.py`): Extracts `word/comments.xml`, comment ranges, `<w:highlight>` runs, tables, and `candidate_groups[]`.
2. **Strict Binary & No-Rewrite Guardrails**: Enforces `应修改`/`应保留` ONLY, exact candidate-ID matching, and blocks text rewriting.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
