# Submission Summary — `evidence-based-academic-writer` (`v2.0.0`)

- **Target Challenge**: `challenge-b810ef56` — Writing 05: Evidence-Based Academic Writing (文献证据驱动写作)
- **Architecture**: Zero-dependency Python 3.9+ engine (`scripts/paper_writer_engine.py`, `scripts/core_guardrails.py`) implementing 100% `/input/` source inventory, paragraph-level `snap_quote_5level` claim-to-quote grounding, verbatim numeric preservation (`check_literal_numbers_preserved`), bibliographic identity verification, anti-causal/anti-overclaim guardrails, and standalone `verify_paper_draft.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).

- **v2.0.0 升级**：默认非阻断构建避免多段落引用微差导致中断，保持段落级来源绑定、文献身份核验与认知强度校准。
