# Minimal Synthetic Demo（示意样例，非正式评测案例）

> **声明**：仅用于展示接口与调用流程，不冒充正式评测案例。

```bash
export SKILL_ROOT="/skills/weekly-skill"
python3 -B "$SKILL_ROOT/scripts/pipeline_engine.py" init --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B "$SKILL_ROOT/scripts/pipeline_engine.py" run --spec /app/work/pipeline-spec.json --report-template /app/work/report-template.md --case /input/case.json --input /input --work /app/work --output /app/output
```
