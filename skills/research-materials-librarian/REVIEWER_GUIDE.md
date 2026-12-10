# Reviewer Guide — `research-materials-librarian` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-00e37955`.
2. **Scope Guardrail**: Real local files only: never modify `/input/` or invent original PDFs, private Zotero accounts, or unprovided publisher revisions.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
