# Submission Summary — `research-materials-librarian` (`v1.0.0`)

- **Target Challenge**: `challenge-00e37955` — Research Materials Management Librarian
- **Summary**: Manage, deduplicate, version-chain, index, and archive real scientific document libraries (aliases, administrative version notes, companion metadata, and recovery/index workorders) into verifiable `/app/output/archive/` trees — enforcing byte-exact SHA-256 verification and rollback without altering `/input/` or fabricating original PDFs, private Zotero accounts, or publisher revisions.
- **Scope Guardrail**: Real local files only: never modify `/input/` or invent original PDFs, private Zotero accounts, or unprovided publisher revisions.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
