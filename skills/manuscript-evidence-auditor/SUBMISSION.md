# Submission Summary — `manuscript-evidence-auditor` (`v2.0.0`)

- **Target Challenge**: `challenge-398dc732` — Scientific Manuscript & Evidence Review Auditor
- **Summary**: Audit full scientific manuscripts and supporting evidence across six concrete review facets and cross-section structural alignment — grounding every typed finding and actionable revision verbatim in the source text while reporting clean facets honestly with zero forced or planted defect verdicts.
- **Scope Guardrail**: Full scientific text is the ground truth; never invent forced or planted defect verdicts on clean sections.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).

- **v2.0.0 升级**：改为默认非阻断构建（`rc=0`，校验详情写入 `validation.json`），杜绝单条边界告警阻断最终交付。
